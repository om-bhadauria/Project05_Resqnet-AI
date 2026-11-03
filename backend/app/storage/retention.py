"""Explicit retention and cleanup.

Nothing in the capacity path calls this module. Cleanup runs only when an
operator or a scheduled maintenance task invokes it. Planning is read-only and
``apply``/``purge_trash`` are dry runs unless both ``dry_run=False`` and
``confirm=True`` are supplied.

A required ``protected_paths`` provider reports files referenced by active
database records (for example products with ``storage_status == "stored"``).
Those paths are never moved or purged: the provider is consulted before the
plan is executed and again immediately before each move.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import shutil
from typing import Callable, Iterable
from uuid import uuid4

from app.storage.config import RetentionPolicy
from app.storage.errors import RetentionConfirmationError
from app.storage.paths import ensure_within
from app.storage.service import StorageService


ProtectedPathProvider = Callable[[], Iterable[str]]


@dataclass(frozen=True)
class CleanupCandidate:
    relative_path: str
    size_bytes: int
    modified_at: datetime
    rule: str


@dataclass(frozen=True)
class CleanupResult:
    dry_run: bool
    candidates: tuple[CleanupCandidate, ...]
    moved: tuple[str, ...]
    purged: tuple[str, ...]
    manifest_path: str | None
    skipped_protected: tuple[str, ...] = ()


@dataclass(frozen=True)
class PurgeResult:
    dry_run: bool
    purged: tuple[str, ...]
    skipped_protected: tuple[str, ...] = ()


class RetentionService:
    def __init__(
        self,
        storage: StorageService,
        protected_paths: ProtectedPathProvider,
        *,
        policy: RetentionPolicy | None = None,
        clock=None,
    ) -> None:
        if not callable(protected_paths):
            raise ValueError(
                "Retention requires a protected-paths provider for stored records."
            )
        self._storage = storage
        self._protected_paths = protected_paths
        self._policy = policy or storage.config.retention
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def plan(self) -> list[CleanupCandidate]:
        now = self._clock()
        rules: tuple[tuple[str, timedelta, str, bool], ...] = (
            ("incoming", timedelta(hours=self._policy.incoming_hours), "incoming_expired", True),
            ("raw", timedelta(hours=self._policy.raw_hours), "raw_expired", False),
            ("derived", timedelta(days=self._policy.derived_days), "derived_expired", False),
            ("outputs", timedelta(days=self._policy.output_days), "output_expired", False),
            ("quarantine", timedelta(days=self._policy.quarantine_days), "quarantine_expired", False),
        )
        candidates: list[CleanupCandidate] = []
        root = self._storage.root
        for directory, age, rule, parts_only in rules:
            base = root / directory
            if not base.is_dir():
                continue
            cutoff = now - age
            for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
                dirnames[:] = [
                    item
                    for item in dirnames
                    if not os.path.islink(os.path.join(dirpath, item))
                ]
                for filename in filenames:
                    if parts_only and not _is_partial_name(filename):
                        continue
                    path = Path(dirpath) / filename
                    try:
                        stat = path.lstat()
                    except OSError:
                        continue
                    if not path.is_file() or path.is_symlink():
                        continue
                    modified = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
                    if modified <= cutoff:
                        candidates.append(
                            CleanupCandidate(
                                relative_path=path.relative_to(root).as_posix(),
                                size_bytes=stat.st_size,
                                modified_at=modified,
                                rule=rule,
                            )
                        )
        return sorted(candidates, key=lambda item: item.relative_path)

    def apply(
        self,
        *,
        dry_run: bool = True,
        confirm: bool = False,
        candidates: list[CleanupCandidate] | None = None,
    ) -> CleanupResult:
        """Move expired files to ``.trash``.

        The safe default is a dry run. Execution requires both
        ``dry_run=False`` (an explicit execution intent) and ``confirm=True``.
        Candidates referenced by stored database records are skipped.
        """

        selected = list(candidates) if candidates is not None else self.plan()
        if dry_run:
            return CleanupResult(
                dry_run=True,
                candidates=tuple(selected),
                moved=(),
                purged=(),
                manifest_path=None,
            )
        if not confirm:
            raise RetentionConfirmationError(
                "Retention execution requires dry_run=False and confirm=True."
            )

        now = self._clock()
        stamp = now.strftime("%Y%m%dT%H%M%SZ")
        key = f"cleanup-{stamp}-{uuid4().hex[:8]}"
        protected = _normalize_paths(self._protected_paths())
        planned: list[str] = []
        skipped: list[str] = []
        for candidate in selected:
            normalized = _normalize_path(candidate.relative_path)
            if normalized in protected:
                skipped.append(candidate.relative_path)
                continue
            planned.append(candidate.relative_path)

        # Audit intent before the first rename so a crash mid-run still leaves
        # a manifest describing what was authorized.
        base_document = {
            "kind": "retention_cleanup",
            "status": "planned",
            "confirmed": True,
            "policy": _policy_document(self._policy),
            "candidates": len(selected),
            "planned": planned,
            "skipped_protected": skipped,
            "protected_records": len(protected),
        }
        stored = self._storage.write_manifest(key, base_document)
        manifest_path = stored.relative_path

        moved: list[str] = []
        for relative in planned:
            # Re-read the protected provider immediately before the move so a
            # record that became ``stored`` after planning is not displaced.
            if _normalize_path(relative) in _normalize_paths(self._protected_paths()):
                skipped.append(relative)
                continue
            source = self._storage.resolve(relative)
            if not source.is_file():
                continue
            destination = ensure_within(
                self._storage.root,
                self._storage.root / ".trash" / "retention" / stamp / Path(relative),
            )
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, destination)
            moved.append(relative)

        self._storage.write_manifest(
            key,
            {
                **base_document,
                "status": "completed",
                "moved": moved,
                "skipped_protected": skipped,
            },
        )
        return CleanupResult(
            dry_run=False,
            candidates=tuple(selected),
            moved=tuple(moved),
            purged=(),
            manifest_path=manifest_path,
            skipped_protected=tuple(skipped),
        )

    def purge_trash(
        self,
        *,
        dry_run: bool = True,
        confirm: bool = False,
    ) -> PurgeResult:
        """Delete trash entries older than the retention window.

        Scoped strictly to ``.trash``. The safe default is a dry run and
        execution requires ``dry_run=False`` and ``confirm=True``. A trash
        entry is skipped when it contains a path referenced by a stored
        record, even though such a reference would itself be a defect.
        """

        if not dry_run and not confirm:
            raise RetentionConfirmationError(
                "Trash purge requires dry_run=False and confirm=True."
            )
        trash = self._storage.root / ".trash"
        if not trash.is_dir():
            return PurgeResult(dry_run=dry_run, purged=())
        cutoff = self._clock() - timedelta(days=self._policy.trash_days)
        protected = _normalize_paths(self._protected_paths())
        purged: list[str] = []
        skipped: list[str] = []
        for child in sorted(trash.iterdir()):
            if child.resolve(strict=False) == trash.resolve(strict=False):
                continue
            try:
                relative = child.relative_to(self._storage.root).as_posix()
            except ValueError:
                continue
            normalized = _normalize_path(relative)
            if any(
                item == normalized or item.startswith(normalized + "/")
                for item in protected
            ):
                skipped.append(relative)
                continue
            if child.is_symlink():
                # Remove the link itself; never follow it out of the tree.
                if not dry_run:
                    child.unlink(missing_ok=True)
                    purged.append(relative)
                continue
            try:
                modified = datetime.fromtimestamp(child.stat().st_mtime, tz=timezone.utc)
            except OSError:
                continue
            if modified > cutoff:
                continue
            if not dry_run:
                if child.is_dir():
                    shutil.rmtree(child)
                else:
                    child.unlink(missing_ok=True)
            purged.append(relative)
        return PurgeResult(
            dry_run=dry_run,
            purged=tuple(purged),
            skipped_protected=tuple(skipped),
        )


def _policy_document(policy: RetentionPolicy) -> dict[str, int]:
    return {
        "incoming_hours": policy.incoming_hours,
        "raw_hours": policy.raw_hours,
        "derived_days": policy.derived_days,
        "output_days": policy.output_days,
        "quarantine_days": policy.quarantine_days,
        "trash_days": policy.trash_days,
    }


def _is_partial_name(filename: str) -> bool:
    return filename.endswith(".part") or filename.endswith(".part.json")


def _normalize_path(value: str) -> str:
    """Normalize a storage-relative path for case-insensitive comparison."""

    normalized = os.path.normpath(value)
    return os.path.normcase(normalized).replace("\\", "/")


def _normalize_paths(values: Iterable[str]) -> set[str]:
    return {_normalize_path(str(value)) for value in values}
