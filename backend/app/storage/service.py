"""Volume-aware storage service with quotas, atomic writes, and manifests."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import stat
from typing import Callable, Iterable
from uuid import uuid4

from app.storage.config import (
    QUOTA_DIRECTORIES,
    STORAGE_DIRECTORIES,
    StorageConfig,
)
from app.storage.downloads import PartialDownload
from app.storage.errors import (
    ChecksumMismatchError,
    ChecksumMissingError,
    DuplicateDownloadError,
    InsufficientVolumeSpaceError,
    ManifestError,
    ProductTooLargeError,
    QuotaExceededError,
    StorageConfigurationError,
    StorageDisabledError,
    StorageError,
    StorageIntegrityError,
    StoragePermissionError,
    StorageRootError,
    StorageSizeMismatchError,
    UnsafeStoragePathError,
    WorkspaceLimitExceededError,
)
from app.storage.paths import ensure_within, manifest_relative_path, safe_component


_HASH_CHUNK_SIZE = 1024 * 1024
_DOWNLOAD_LOCK_NAME = ".download.lock"
_PARTIAL_NAME_PATTERN = re.compile(r"[A-Za-z0-9._-]+")
# Failures that invalidate or cannot safely preserve an incomplete payload.
# Every other failure retains the temp file and sidecar for recovery scanning.
_DISCARD_PARTIAL_CATEGORIES = {
    "checksum_missing",
    "insufficient_volume_space",
    "product_too_large",
    "quota_exceeded",
    "storage_configuration_invalid",
    "storage_disabled",
    "storage_integrity_conflict",
    "storage_permission_denied",
    "storage_root_invalid",
    "storage_size_mismatch",
    "unsafe_storage_path",
    "workspace_limit_exceeded",
}
logger = logging.getLogger("resqnet.storage")


@dataclass(frozen=True)
class StoredFile:
    relative_path: str
    path: Path
    size_bytes: int
    sha256: str


@dataclass(frozen=True)
class Allocation:
    required_bytes: int
    workspace_bytes: int
    total_required_bytes: int
    volume_free_bytes: int
    usage_bytes: int
    quota_bytes: int
    reserve_bytes: int
    work_used_bytes: int
    work_cap_bytes: int

    @property
    def quota_remaining_bytes(self) -> int:
        return max(0, self.quota_bytes - self.usage_bytes)

    @property
    def free_after_allocation_bytes(self) -> int:
        return max(0, self.volume_free_bytes - self.total_required_bytes)


@dataclass(frozen=True)
class StorageSnapshot:
    enabled: bool
    ready: bool
    root_exists: bool
    root_writable: bool
    volume_total_bytes: int | None
    volume_free_bytes: int | None
    quota_bytes: int
    used_bytes: int
    reserve_bytes: int
    work_used_bytes: int
    work_cap_bytes: int
    max_product_bytes: int
    max_concurrent_downloads: int
    missing_directories: tuple[str, ...]
    configuration_error: str | None = None

    @property
    def quota_remaining_bytes(self) -> int:
        return max(0, self.quota_bytes - self.used_bytes)

    @property
    def usable_before_reserve_bytes(self) -> int:
        if self.volume_free_bytes is None:
            return 0
        return max(0, self.volume_free_bytes - self.reserve_bytes)


def _positive_int(value: object, label: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise StorageConfigurationError(f"{label} must be an integer of at least {minimum}.")
    return value


class StorageService:
    """Filesystem operations bounded by one approved root.

    Capacity checks never delete or clean files. Reclaiming space requires an
    explicit retention or operator action.
    """

    def __init__(
        self,
        config: StorageConfig,
        *,
        disk_usage: Callable[[Path], object] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._config = config
        self._disk_usage = disk_usage or shutil.disk_usage
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    @property
    def config(self) -> StorageConfig:
        return self._config

    @property
    def root(self) -> Path:
        return self._config.root

    # Validation ----------------------------------------------------------

    def validate(self, *, require_directories: bool = True) -> None:
        self._config.validate()
        if not self._config.enabled:
            raise StorageDisabledError("Satellite storage is disabled by configuration.")
        root = self._config.root
        try:
            exists = root.exists()
        except OSError as exc:
            raise StorageRootError("The storage root could not be inspected.") from exc
        if not exists:
            raise StorageRootError("The configured storage root does not exist.")
        if not root.is_dir():
            raise StorageRootError("The configured storage root is not a directory.")
        if require_directories:
            missing = self.missing_directories()
            if missing:
                raise StorageRootError(
                    "The storage layout is incomplete: " + ", ".join(missing) + "."
                )
        if not os.access(root, os.W_OK):
            raise StoragePermissionError(
                "The service account cannot write to the storage root."
            )
        try:
            volume_total = int(self._disk_usage(root).total)
        except (OSError, TypeError, ValueError) as exc:
            raise StorageRootError(
                "The storage volume capacity could not be read."
            ) from exc
        self._config.validate_capacity(volume_total)

    def ensure_layout(self) -> StorageSnapshot:
        """Create the approved layout. Intended for explicit provisioning only."""

        self._config.validate()
        if not self._config.enabled:
            raise StorageDisabledError("Satellite storage is disabled by configuration.")
        root = self._config.root
        parent = root.parent
        if not parent.exists():
            raise StorageRootError("The parent volume for the storage root is missing.")
        try:
            volume_total = int(self._disk_usage(parent).total)
        except (OSError, TypeError, ValueError) as exc:
            raise StorageRootError(
                "The storage volume capacity could not be read."
            ) from exc
        self._config.validate_capacity(volume_total)
        try:
            root.mkdir(parents=True, exist_ok=True)
            for name in STORAGE_DIRECTORIES:
                (root / name).mkdir(parents=True, exist_ok=True)
            probe = root / ".trash" / f".probe-{uuid4().hex}"
            probe.write_bytes(b"ok")
            probe.unlink()
        except OSError as exc:
            raise StoragePermissionError(
                "The storage layout could not be created or written."
            ) from exc
        return self.snapshot()

    def missing_directories(self) -> tuple[str, ...]:
        root = self._config.root
        if not root.exists():
            return STORAGE_DIRECTORIES
        return tuple(name for name in STORAGE_DIRECTORIES if not (root / name).is_dir())

    def snapshot(self) -> StorageSnapshot:
        enabled = bool(self._config.enabled)
        configuration_error: str | None = None
        try:
            self._config.validate()
        except StorageConfigurationError as exc:
            configuration_error = exc.detail
            enabled = False

        root = self._config.root
        root_exists = root.exists() and root.is_dir()
        root_writable = root_exists and os.access(root, os.W_OK)
        missing = self.missing_directories() if root_exists else STORAGE_DIRECTORIES

        total: int | None = None
        free: int | None = None
        if root_exists:
            try:
                usage = self._disk_usage(root)
                total = int(usage.total)
                free = int(usage.free)
            except OSError:
                total = None
                free = None

        if enabled and total is not None:
            try:
                self._config.validate_capacity(total)
            except StorageConfigurationError as exc:
                configuration_error = configuration_error or exc.detail
                enabled = False

        used = self.used_bytes() if root_exists else 0
        work_used = self.work_used_bytes() if root_exists else 0
        ready = (
            enabled
            and root_exists
            and root_writable
            and not missing
            and total is not None
            and free is not None
        )
        return StorageSnapshot(
            enabled=enabled,
            ready=ready,
            root_exists=root_exists,
            root_writable=root_writable,
            volume_total_bytes=total,
            volume_free_bytes=free,
            quota_bytes=self._config.quota_bytes,
            used_bytes=used,
            reserve_bytes=self._config.reserve_bytes,
            work_used_bytes=work_used,
            work_cap_bytes=self._config.work_cap_bytes,
            max_product_bytes=self._config.max_product_bytes,
            max_concurrent_downloads=self._config.max_concurrent_downloads,
            missing_directories=missing,
            configuration_error=configuration_error,
        )

    # Usage ---------------------------------------------------------------

    def used_bytes(self) -> int:
        return self._scan_bytes(QUOTA_DIRECTORIES)

    def work_used_bytes(self) -> int:
        return self._scan_bytes(("work",))

    def _scan_bytes(self, directories: Iterable[str]) -> int:
        total = 0
        root = self._config.root
        for name in directories:
            base = root / name
            if not base.is_dir():
                continue
            for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
                dirnames[:] = [
                    item
                    for item in dirnames
                    if not os.path.islink(os.path.join(dirpath, item))
                ]
                for filename in filenames:
                    path = os.path.join(dirpath, filename)
                    try:
                        stat_result = os.lstat(path)
                    except OSError:
                        continue
                    if stat.S_ISREG(stat_result.st_mode):
                        total += stat_result.st_size
        return total

    # Allocation ----------------------------------------------------------

    def check_allocation(
        self,
        required_bytes: int,
        *,
        kind: str = "product",
        workspace_bytes: int = 0,
    ) -> Allocation:
        """Apply the ordered capacity gates for one operation.

        Order: actual volume free space, application quota, per-product limit,
        processing workspace limit, minimum reserve. No file is deleted.
        """

        if kind not in {"product", "workspace"}:
            raise StorageConfigurationError("Storage allocation kind is not supported.")
        required = _positive_int(required_bytes, "Required bytes", minimum=1)
        workspace = _positive_int(workspace_bytes, "Workspace bytes", minimum=0)
        self.validate()

        root = self._config.root
        try:
            disk = self._disk_usage(root)
        except OSError as exc:
            raise StorageRootError("The storage volume could not be inspected.") from exc
        free = int(disk.free)
        used = self.used_bytes()
        work_used = self.work_used_bytes()
        total_required = required + workspace

        if total_required > free:
            raise InsufficientVolumeSpaceError(
                "The target volume does not have enough actual free space."
            )
        if used + total_required > self._config.quota_bytes:
            raise QuotaExceededError(
                "The application storage quota would be exceeded."
            )
        if kind == "product" and required > self._config.max_product_bytes:
            raise ProductTooLargeError(
                "The satellite product exceeds the per-product storage limit."
            )
        workspace_needed = workspace if kind == "product" else required
        if workspace_needed > self._config.work_cap_bytes - work_used:
            raise WorkspaceLimitExceededError(
                "The processing workspace limit would be exceeded."
            )
        if free - total_required < self._config.reserve_bytes:
            raise InsufficientVolumeSpaceError(
                "The operation would consume the minimum free-space reserve."
            )
        return Allocation(
            required_bytes=required,
            workspace_bytes=workspace,
            total_required_bytes=total_required,
            volume_free_bytes=free,
            usage_bytes=used,
            quota_bytes=self._config.quota_bytes,
            reserve_bytes=self._config.reserve_bytes,
            work_used_bytes=work_used,
            work_cap_bytes=self._config.work_cap_bytes,
        )

    def check_download(self, product_bytes: int, *, workspace_bytes: int = 0) -> Allocation:
        return self.check_allocation(
            product_bytes, kind="product", workspace_bytes=workspace_bytes
        )

    def check_workspace(self, required_bytes: int) -> Allocation:
        return self.check_allocation(required_bytes, kind="workspace")

    # Paths ---------------------------------------------------------------

    def resolve(self, relative_path: str | Path) -> Path:
        if not isinstance(relative_path, (str, Path)):
            raise UnsafeStoragePathError("The storage path must be text.")
        candidate = Path(relative_path)
        if candidate.is_absolute():
            full = candidate
        else:
            full = self._config.root / candidate
        return ensure_within(self._config.root, full)

    # Checksums -----------------------------------------------------------

    @staticmethod
    def sha256_bytes(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    @staticmethod
    def sha256_file(path: Path, *, chunk_size: int = _HASH_CHUNK_SIZE) -> str:
        digest = hashlib.sha256()
        try:
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(chunk_size), b""):
                    digest.update(chunk)
        except OSError as exc:
            raise StorageError("The file could not be read for checksum verification.") from exc
        return digest.hexdigest()

    # Atomic writes -------------------------------------------------------

    def atomic_write_bytes(
        self,
        relative_target: str,
        data: bytes,
        *,
        expected_sha256: str | None = None,
        overwrite: bool = False,
    ) -> StoredFile:
        if not isinstance(data, (bytes, bytearray)):
            raise StorageConfigurationError("Atomic byte writes require bytes.")
        payload = bytes(data)
        return self._atomic_write(
            relative_target,
            [payload],
            expected_size=len(payload),
            expected_sha256=expected_sha256 or self.sha256_bytes(payload),
            overwrite=overwrite,
        )

    def store_stream(
        self,
        relative_target: str,
        chunks: Iterable[bytes],
        *,
        expected_sha256: str,
        expected_size: int,
        overwrite: bool = False,
        progress: Callable[[int], None] | None = None,
        partial_key: str | None = None,
        partial_metadata: dict | None = None,
    ) -> StoredFile:
        """Stream bytes into an incoming temp file, verify, then finalize.

        The target is never written directly. A checksum mismatch moves the
        temporary file to quarantine and raises; the target is never created.
        Final placement never overwrites an existing file. When ``partial_key``
        is supplied, a discoverable sidecar is written next to the temporary
        file so a crash leaves recovery metadata.
        """

        _require_sha256(expected_sha256)
        expected = _positive_int(expected_size, "Expected size", minimum=0)
        file = self._atomic_write(
            relative_target,
            chunks,
            expected_size=expected,
            expected_sha256=expected_sha256,
            overwrite=overwrite,
            progress=progress,
            partial_key=partial_key,
            partial_metadata=partial_metadata,
            capacity_guard=True,
        )
        return file

    def _atomic_write(
        self,
        relative_target: str,
        chunks: Iterable[bytes],
        *,
        expected_size: int,
        expected_sha256: str,
        overwrite: bool,
        progress: Callable[[int], None] | None = None,
        partial_key: str | None = None,
        partial_metadata: dict | None = None,
        capacity_guard: bool = False,
    ) -> StoredFile:
        self.validate()
        target = self.resolve(relative_target)
        if target.exists() and not overwrite:
            raise DuplicateDownloadError(
                "A stored file already exists at the target location."
            )
        parent = target.parent
        try:
            parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise StoragePermissionError("The target directory could not be created.") from exc
        ensure_within(self._config.root, parent)

        incoming = ensure_within(self._config.root, self._config.root / "incoming")
        try:
            incoming.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise StoragePermissionError("The incoming area is not writable.") from exc

        suffix = uuid4().hex
        temp_name = f".{safe_component(target.stem, max_length=60, label='file')}-{suffix}.part"
        temp_path = incoming / temp_name
        digest = hashlib.sha256()
        written = 0
        handle = None
        if partial_key is not None:
            metadata = dict(partial_metadata or {})
            metadata.setdefault("key", partial_key)
            metadata.setdefault("started_at", _isoformat(self._clock()))
            # Record what the download was meant to produce so recovery can
            # verify an interrupted file without re-reading provider metadata.
            metadata.setdefault("expected_size", expected_size)
            metadata.setdefault("expected_sha256", expected_sha256.lower())
            metadata["partial_name"] = temp_path.name
            self._write_partial_sidecar(temp_path, metadata)
        try:
            handle = temp_path.open("xb")
            for chunk in chunks:
                if not isinstance(chunk, (bytes, bytearray, memoryview)):
                    raise StorageSizeMismatchError(
                        "The download stream produced a non-binary chunk."
                    )
                payload = bytes(chunk)
                if not payload:
                    continue
                written += len(payload)
                if written > expected_size:
                    raise StorageSizeMismatchError(
                        "The download exceeded its declared size limit."
                    )
                handle.write(payload)
                digest.update(payload)
                if progress is not None:
                    progress(written)
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            handle = None

            if written != expected_size:
                raise StorageSizeMismatchError(
                    "The download did not match its declared size."
                )
            actual_sha = digest.hexdigest()
            if actual_sha != expected_sha256.lower():
                quarantined = self._quarantine_temp(temp_path, target.stem)
                self._remove_partial_sidecar(temp_path, partial_key)
                raise ChecksumMismatchError(
                    "The downloaded file failed SHA-256 verification and was quarantined "
                    f"as {quarantined}."
                )
            if target.exists() and not overwrite:
                raise DuplicateDownloadError(
                    "A stored file already exists at the target location."
                )
            # The reserve and quota can change while bytes stream. Re-check
            # them immediately before finalization; this is a guard, not a
            # cross-process reservation.
            if capacity_guard:
                self._guard_finalize_capacity()
            if overwrite:
                os.replace(temp_path, target)
            else:
                _place_without_overwrite(temp_path, target)
            _fsync_directory(parent)
            if partial_key is not None:
                # Keep the sidecar until the caller commits its database state.
                # It records the verified size/checksum so a crash between
                # finalization and commit can be reconciled without a re-hash
                # source.
                self._mark_partial_finalized(
                    temp_path,
                    {**dict(partial_metadata or {}), "key": partial_key},
                    target=target,
                    size=written,
                    sha256=actual_sha,
                )
            else:
                self._remove_partial_sidecar(temp_path, None)
        except DuplicateDownloadError:
            _unlink_quietly(temp_path)
            self._remove_partial_sidecar(temp_path, partial_key)
            raise
        except ChecksumMismatchError:
            raise
        except (StorageError, OSError) as exc:
            if handle is not None:
                try:
                    handle.close()
                except OSError:
                    pass
            category = getattr(exc, "category", None)
            if partial_key is not None and category not in _DISCARD_PARTIAL_CATEGORIES:
                # A transport interruption (for example ConnectionError) is not
                # a rejection: retain the incomplete temp file and its sidecar
                # so recovery scanning and retention can find them.
                logger.warning(
                    "Interrupted download retained for recovery as %s.",
                    temp_path.name,
                )
            else:
                _unlink_quietly(temp_path)
                self._remove_partial_sidecar(temp_path, partial_key)
            raise
        except Exception:
            if handle is not None:
                try:
                    handle.close()
                except OSError:
                    pass
            if partial_key is None:
                _unlink_quietly(temp_path)
                self._remove_partial_sidecar(temp_path, partial_key)
            else:
                logger.warning(
                    "Interrupted download retained for recovery as %s.",
                    temp_path.name,
                )
            raise

        return StoredFile(
            relative_path=_relative_to_root(self._config.root, target),
            path=target,
            size_bytes=written,
            sha256=actual_sha,
        )

    def _guard_finalize_capacity(self) -> None:
        root = self._config.root
        try:
            usage = self._disk_usage(root)
        except OSError as exc:
            raise StorageRootError("The storage volume could not be inspected.") from exc
        if int(usage.free) < self._config.reserve_bytes:
            raise InsufficientVolumeSpaceError(
                "Finalizing the file would consume the minimum free-space reserve."
            )
        if self.used_bytes() > self._config.quota_bytes:
            raise QuotaExceededError(
                "The application storage quota would be exceeded at finalization."
            )

    def _quarantine_temp(self, temp_path: Path, label: str) -> str:
        quarantine = self._config.root / "quarantine"
        quarantine.mkdir(parents=True, exist_ok=True)
        stamp = self._clock().strftime("%Y%m%dT%H%M%SZ")
        target = quarantine / f"{stamp}-{safe_component(label, max_length=60, label='file')}-{uuid4().hex[:8]}.part"
        try:
            os.replace(temp_path, target)
        except OSError as exc:
            _unlink_quietly(temp_path)
            raise StorageError("The rejected file could not be quarantined.") from exc
        return f"quarantine/{target.name}"

    # Manifests -----------------------------------------------------------

    def write_manifest(self, key: str, payload: dict) -> StoredFile:
        if not isinstance(payload, dict):
            raise ManifestError("A download manifest must be a JSON object.")
        document = dict(payload)
        document.setdefault("manifest_version", 1)
        document.setdefault("written_at", _isoformat(self._clock()))
        data = json.dumps(document, indent=2, sort_keys=True, default=str).encode("utf-8")
        return self.atomic_write_bytes(
            manifest_relative_path(key),
            data,
            overwrite=True,
        )

    def read_manifest(self, key: str) -> dict:
        path = self.resolve(manifest_relative_path(key))
        if not path.is_file():
            raise ManifestError("No download manifest exists for this product.")
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ManifestError("The download manifest could not be read.") from exc
        if not isinstance(document, dict):
            raise ManifestError("The download manifest is not a JSON object.")
        return document

    # Partial recovery ----------------------------------------------------

    def partial_metadata_path(self, key: str, *, partial_name: str | None = None) -> Path:
        """Return the sidecar path for one incomplete download.

        A sidecar always sits next to its temporary file (``<temp>.part.json``)
        so scan, discard, and retention can pair them deterministically. The
        legacy key-addressed form remains for callers that have no temporary
        file name yet; it is only written by ``write_partial_metadata``.
        """

        incoming = ensure_within(
            self._config.root, self._config.root / "incoming"
        )
        if partial_name is not None:
            if not _PARTIAL_NAME_PATTERN.fullmatch(partial_name) or not partial_name.endswith(
                ".part"
            ):
                raise UnsafeStoragePathError(
                    "A partial file name must be a plain <name>.part value."
                )
            return ensure_within(incoming, incoming / f"{partial_name}.json")
        name = safe_component(key, max_length=100, label="partial key")
        return ensure_within(incoming, incoming / f"{name}.part.json")

    def _write_partial_sidecar(self, temp_path: Path, metadata: dict) -> None:
        """Best-effort recovery metadata next to an incomplete temp file.

        The sidecar is advisory: a failure here is logged and the download
        continues because checksum and size verification remain mandatory.
        """

        document = dict(metadata)
        document["partial_name"] = temp_path.name
        document.setdefault("phase", "active")
        document.setdefault("started_at", _isoformat(self._clock()))
        self._write_sidecar_document(temp_path, document)

    def _mark_partial_finalized(
        self,
        temp_path: Path,
        metadata: dict,
        *,
        target: Path,
        size: int,
        sha256: str,
    ) -> None:
        document = dict(metadata)
        document.update(
            {
                "partial_name": temp_path.name,
                "phase": "finalized",
                "final_relative_path": _relative_to_root(self._config.root, target),
                "size_bytes": size,
                "sha256": sha256,
                "finalized_at": _isoformat(self._clock()),
            }
        )
        self._write_sidecar_document(temp_path, document)

    def _write_sidecar_document(self, temp_path: Path, document: dict) -> None:
        sidecar = ensure_within(
            self._config.root, temp_path.with_name(temp_path.name + ".json")
        )
        try:
            data = json.dumps(
                document, indent=2, sort_keys=True, default=str
            ).encode("utf-8")
            scratch = sidecar.with_name(sidecar.name + ".tmp")
            with scratch.open("wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(scratch, sidecar)
        except OSError:
            logger.warning(
                "Partial download recovery metadata could not be written for %s.",
                temp_path.name,
            )

    def recovery_metadata_for(self, key: str) -> dict | None:
        """Return finalized recovery metadata recorded for ``key``, if any."""

        incoming = self._config.root / "incoming"
        if not incoming.is_dir():
            return None
        for sidecar in incoming.glob("*.part.json"):
            metadata = _read_json_object(sidecar)
            if str(metadata.get("key")) == key and metadata.get("phase") == "finalized":
                return metadata
        return None

    def _remove_partial_sidecar(
        self, temp_path: Path, partial_key: str | None = None
    ) -> None:
        _unlink_quietly(temp_path.with_name(temp_path.name + ".json"))
        if partial_key is not None:
            # Remove sidecars written by the legacy key-addressed API for this
            # same download key. They cannot describe a different temp file.
            _unlink_quietly(self.partial_metadata_path(partial_key))

    def write_partial_metadata(
        self,
        key: str,
        payload: dict,
        *,
        partial_name: str | None = None,
    ) -> StoredFile:
        """Write recovery metadata for an incomplete download.

        Prefer passing ``partial_name`` so the sidecar is paired with the temp
        file. Callers that cannot know the temp name yet get the legacy
        key-addressed sidecar, which scan and retention also understand.
        """

        document = dict(payload)
        document.setdefault("key", key)
        document.setdefault("started_at", _isoformat(self._clock()))
        if partial_name is not None:
            document["partial_name"] = partial_name
        data = json.dumps(document, indent=2, sort_keys=True, default=str).encode("utf-8")
        target = self.partial_metadata_path(key, partial_name=partial_name)
        relative = _relative_to_root(self._config.root, target)
        return self.atomic_write_bytes(relative, data, overwrite=True)

    def clear_partial_metadata(self, key: str) -> None:
        """Remove recovery sidecars for a terminal download state.

        Only our own sidecars are removed: the legacy key-addressed sidecar and
        any adjacent sidecar whose metadata names this key.
        """

        _unlink_quietly(self.partial_metadata_path(key))
        incoming = self._config.root / "incoming"
        if not incoming.is_dir():
            return
        for sidecar in incoming.glob("*.part.json"):
            metadata = _read_json_object(sidecar)
            if str(metadata.get("key")) == key:
                _unlink_quietly(sidecar)

    def scan_partials(self) -> list[PartialDownload]:
        """Discover incomplete downloads and orphaned recovery sidecars.

        A partial is any ``*.part`` file in ``incoming``. Its sidecar is the
        adjacent ``<name>.part.json`` or, for legacy rows, the sidecar whose
        ``partial_name`` names it. Sidecars without a matching temp file are
        reported separately so operators can discard them without deleting
        unknown data.
        """

        incoming = self._config.root / "incoming"
        if not incoming.is_dir():
            return []
        sidecars: dict[str, tuple[Path, dict]] = {}
        orphan_sidecars: list[Path] = []
        for sidecar in sorted(incoming.glob("*.part.json")):
            if not sidecar.is_file():
                continue
            metadata = _read_json_object(sidecar)
            partial_name = metadata.get("partial_name")
            paired_name = (
                partial_name
                if isinstance(partial_name, str)
                and _PARTIAL_NAME_PATTERN.fullmatch(partial_name)
                else sidecar.name.removesuffix(".json")
            )
            part_path = incoming / paired_name
            if part_path.is_file():
                sidecars[paired_name] = (sidecar, metadata)
            else:
                orphan_sidecars.append(sidecar)

        results: list[PartialDownload] = []
        for path in sorted(incoming.glob("*.part")):
            if not path.is_file():
                continue
            sidecar, metadata = sidecars.get(path.name, (None, {}))
            try:
                size = path.stat().st_size
            except OSError:
                size = 0
            results.append(
                PartialDownload(
                    key=str(metadata.get("key") or path.stem),
                    relative_path=_relative_to_root(self._config.root, path),
                    size_bytes=size,
                    expected_sha256=metadata.get("expected_sha256"),
                    started_at=_parse_optional_datetime(metadata.get("started_at")),
                    metadata_present=sidecar is not None,
                )
            )
        for sidecar in orphan_sidecars:
            metadata = _read_json_object(sidecar)
            results.append(
                PartialDownload(
                    key=str(metadata.get("key") or sidecar.stem),
                    relative_path=_relative_to_root(self._config.root, sidecar),
                    size_bytes=0,
                    expected_sha256=metadata.get("expected_sha256"),
                    started_at=_parse_optional_datetime(metadata.get("started_at")),
                    metadata_present=True,
                    metadata_orphaned=True,
                )
            )
        return results

    def discard_partial(self, relative_path: str) -> str:
        """Move an incomplete incoming file and its sidecar to trash.

        Accepts either the ``*.part`` file or an orphaned ``*.part.json``
        sidecar. Data is moved, never deleted, and the trash path is returned.
        """

        source = self.resolve(relative_path)
        incoming = (self._config.root / "incoming").resolve(strict=False)
        try:
            source.relative_to(incoming)
        except ValueError:
            raise StorageIntegrityError(
                "Only incoming partial files can be discarded."
            ) from None
        if source.suffix != ".part" and not source.name.endswith(".part.json"):
            raise StorageIntegrityError(
                "Only incoming partial files and their sidecars can be discarded."
            )
        if not source.is_file():
            raise StorageError("The incomplete download file is missing.")
        stamp = self._clock().strftime("%Y%m%dT%H%M%SZ")
        target_dir = self._config.root / ".trash" / "partials" / stamp
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / source.name
        os.replace(source, target)
        if source.name.endswith(".part.json"):
            # An orphaned sidecar has no temp file to move with it.
            return _relative_to_root(self._config.root, target)
        sidecar = source.with_name(source.name + ".json")
        if sidecar.is_file():
            os.replace(sidecar, target_dir / sidecar.name)
        return _relative_to_root(self._config.root, target)

    def quarantine_file(self, relative_path: str, *, reason: str) -> str:
        source = self.resolve(relative_path)
        if not source.is_file():
            raise StorageError("The file to quarantine is missing.")
        quarantine = self._config.root / "quarantine"
        quarantine.mkdir(parents=True, exist_ok=True)
        stamp = self._clock().strftime("%Y%m%dT%H%M%SZ")
        target = quarantine / f"{stamp}-{safe_component(source.name, max_length=80, label='file')}"
        if target.exists():
            target = quarantine / f"{stamp}-{uuid4().hex[:8]}-{safe_component(source.name, max_length=80, label='file')}"
        os.replace(source, target)
        return _relative_to_root(self._config.root, target)


def _place_without_overwrite(temp_path: Path, target: Path) -> None:
    """Publish a verified temp file without ever replacing an existing target.

    ``os.link`` fails atomically when the destination exists, unlike ``replace``.
    The temporary name is unlinked only after the hard link is visible.
    """

    try:
        os.link(temp_path, target)
    except FileExistsError as exc:
        raise DuplicateDownloadError(
            "A stored file already exists at the target location."
        ) from exc
    except OSError as exc:
        raise StorageIntegrityError(
            "The verified file could not be finalized without overwriting."
        ) from exc
    _unlink_quietly(temp_path)


def _read_json_object(path: Path) -> dict:
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _require_sha256(value: str) -> None:
    if not isinstance(value, str) or len(value) != 64:
        raise ChecksumMissingError(
            "A 64-character SHA-256 checksum is required before finalization."
        )
    try:
        int(value, 16)
    except ValueError:
        raise ChecksumMissingError(
            "A 64-character SHA-256 checksum is required before finalization."
        ) from None


def _fsync_directory(path: Path) -> None:
    """Best-effort directory metadata flush. Windows does not support this."""

    if os.name == "nt":
        return
    try:
        descriptor = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


def _unlink_quietly(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _relative_to_root(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _isoformat(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_optional_datetime(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)
