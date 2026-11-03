"""Satellite catalogue-to-storage integration.

Catalogue metadata (already persisted by Phase 2A discovery) stays separate
from file metadata. This module only marks a product stored after capacity
checks, a complete stream, SHA-256 verification, atomic finalization, and a
manifest write. No network transport is configured in Phase 3, so the public
download route fails closed with ``download_unavailable``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
from typing import Iterable, Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import commit_or_raise
from app.core.models import AuditEventModel, SatelliteProductModel, UserModel
from app.satellite.repository import SatelliteRepository, SatelliteValidationError
from app.satellite.schemas import (
    ProductStorageResponse,
    SatelliteStorageStatus,
    StorageStatusResponse,
)
from app.storage.downloads import DownloadManager, DownloadState
from app.storage.errors import (
    DownloadInProgressError,
    DownloadInterruptedError,
    DownloadUnavailableError,
    DuplicateDownloadError,
    ManifestError,
    StorageError,
    StorageIntegrityError,
)
from app.storage.paths import (
    product_relative_path,
    product_storage_key,
)
from app.storage.service import StorageService


logger = logging.getLogger("resqnet.satellite.storage")

STORAGE_LIMITATIONS: tuple[str, ...] = (
    "Satellite downloads remain disabled until an operator configures a "
    "download transport; no imagery is fetched in Phase 3.",
    "The application quota is logical and F: shares one physical disk with the "
    "development workspace; it is not independent backup capacity.",
    "One backend process per storage root is supported. Startup takes an "
    "exclusive OS lock and a second process fails closed; one download runs at "
    "a time inside that process.",
    "Capacity checks and finalization are guarded, not cross-process "
    "reservations. The single-instance lock is what makes that safe.",
    "Interrupted downloads keep a discoverable partial file and sidecar; "
    "retries restart from the beginning because byte-range resume is not "
    "implemented.",
    "A stored file is not evidence of flooding, usable pixels, or scene quality.",
)


@dataclass(frozen=True)
class DownloadSource:
    """One bounded provider response.

    ``chunks`` must produce exactly ``size_bytes`` bytes whose SHA-256 matches
    ``sha256``. The transport is responsible for bounding the response length.
    """

    chunks: Iterable[bytes]
    size_bytes: int
    sha256: str


class DownloadTransport(Protocol):
    def open(self, product: SatelliteProductModel) -> DownloadSource: ...


@dataclass(frozen=True)
class StorageReconciliation:
    """Counts from one file/database reconciliation pass."""

    checked: int = 0
    adopted: int = 0
    quarantined: int = 0
    missing: int = 0
    unchanged: int = 0


class SatelliteRetrievalService:
    def __init__(
        self,
        session: Session,
        *,
        settings: Settings,
        storage: StorageService,
        downloads: DownloadManager,
        transport: DownloadTransport | None = None,
        now_factory=lambda: datetime.now(timezone.utc),
    ) -> None:
        self._repository = SatelliteRepository(session)
        self._session = session
        self._settings = settings
        self._storage = storage
        self._downloads = downloads
        self._transport = transport
        self._now = now_factory

    # Status --------------------------------------------------------------

    @property
    def session(self) -> Session:
        return self._session

    def storage_status(self) -> StorageStatusResponse:
        snapshot = self._storage.snapshot()
        return StorageStatusResponse(
            enabled=snapshot.enabled,
            ready=snapshot.ready,
            root_label=self._storage.root.name or "storage",
            volume_total_bytes=snapshot.volume_total_bytes,
            volume_free_bytes=snapshot.volume_free_bytes,
            quota_bytes=snapshot.quota_bytes,
            used_bytes=snapshot.used_bytes,
            quota_remaining_bytes=snapshot.quota_remaining_bytes,
            reserve_bytes=snapshot.reserve_bytes,
            max_product_bytes=snapshot.max_product_bytes,
            work_cap_bytes=snapshot.work_cap_bytes,
            work_used_bytes=snapshot.work_used_bytes,
            max_concurrent_downloads=snapshot.max_concurrent_downloads,
            missing_directories=list(snapshot.missing_directories),
            download_transport_configured=self._transport is not None,
            limitations=list(STORAGE_LIMITATIONS),
        )

    def product_storage(
        self, product_id: UUID, organization_id: str
    ) -> ProductStorageResponse:
        product = self._repository.get_product_model(product_id, organization_id)
        return self._storage_response(product)

    # Download ------------------------------------------------------------

    def request_download(
        self,
        product_id: UUID,
        actor: UserModel,
        reason: str,
    ) -> ProductStorageResponse:
        product = self._repository.get_product_model(product_id, actor.organization_id)
        ensure_supported_download(product.collection)
        self._storage.validate()
        if self._transport is None:
            raise DownloadUnavailableError(
                "No satellite download transport is configured on this server."
            )

        key = product_storage_key(product.provider_product_id)
        self._check_existing(product)
        self._downloads.acquire(key)

        try:
            source = self._transport.open(product)
            self._validate_source(source)
            relative_target = product_relative_path(
                product.collection,
                product.provider_product_id,
                _as_utc(product.acquired_at),
            )
            if self._storage.resolve(relative_target).exists():
                raise StorageIntegrityError(
                    "A file already exists at the product target and will not be overwritten."
                )
            self._storage.check_download(source.size_bytes)
            return self._store(
                product, actor, reason, key, relative_target, source
            )
        except StorageError as exc:
            self._release_if_active(key, category=exc.category, detail=exc.detail)
            raise
        except Exception as exc:
            self._release_if_active(
                key,
                category="download_interrupted",
                detail="The download could not be started.",
            )
            logger.warning(
                "Satellite download could not start for product %s (%s)",
                product.id,
                type(exc).__name__,
            )
            raise DownloadInterruptedError(
                "The download could not be started."
            ) from exc

    def _check_existing(self, product: SatelliteProductModel) -> None:
        status = product.storage_status or "not_stored"
        now = self._now()
        if status in {"downloading", "verifying"}:
            started = _aware(product.download_started_at)
            threshold = timedelta(minutes=self._settings.storage_download_stale_after_minutes)
            if started is not None and now - started < threshold:
                raise DownloadInProgressError(
                    "This satellite product is already being downloaded."
                )
            product.storage_status = "interrupted"
            product.download_error_category = "download_interrupted"
            product.download_error_detail = "A stale download attempt was recovered."
            commit_or_raise(self._session)
            status = "interrupted"

        # Reconcile the row with whatever reached the filesystem. This never
        # deletes a file: a verified orphan is adopted, an unverifiable orphan
        # is quarantined and the row becomes retryable.
        was_stored = status == "stored"
        action = self._reconcile_product(product, verify_stored_checksum=True)
        if action != "none":
            commit_or_raise(self._session)
            key = product_storage_key(product.provider_product_id)
            if action in {"adopted", "verified"}:
                self._storage.clear_partial_metadata(key)

        if was_stored and action == "quarantined":
            raise StorageIntegrityError(
                "The stored file failed verification and was quarantined."
            )
        if product.storage_status == "stored":
            raise DuplicateDownloadError(
                "This satellite product is already stored and checksum-verified."
            )

    def _reconcile_product(
        self,
        product: SatelliteProductModel,
        *,
        verify_stored_checksum: bool,
    ) -> str:
        """Repair one row against the filesystem.

        Returns ``adopted``, ``quarantined``, ``missing``, ``verified`` or
        ``none``. Files are never deleted and an existing valid file is never
        overwritten.
        """

        locator = product.storage_locator
        if not locator:
            return "none"
        key = product_storage_key(product.provider_product_id)
        status = product.storage_status or "not_stored"
        try:
            path = self._storage.resolve(locator)
        except StorageError:
            path = None
        if path is None or not path.is_file():
            if status == "stored":
                product.storage_status = "interrupted"
                product.download_error_category = "storage_missing"
                product.download_error_detail = (
                    "The recorded stored file is missing; a new download is required."
                )
                self._system_audit(
                    product,
                    "satellite.storage_reconciled",
                    "The stored file was missing during reconciliation.",
                    {"outcome": "missing", "locator": locator},
                )
                return "missing"
            return "none"

        if status == "stored":
            if not verify_stored_checksum:
                return "verified"
            if not product.storage_sha256:
                return self._quarantine_reconciled(
                    product,
                    locator,
                    reason="missing_recorded_checksum",
                    from_stored=True,
                )
            if self._storage.sha256_file(path) == product.storage_sha256:
                return "verified"
            return self._quarantine_reconciled(
                product,
                locator,
                reason="checksum_mismatch",
                from_stored=True,
            )

        expected_sha, expected_size = self._expected_final_metadata(key, locator)
        if expected_sha is not None:
            try:
                actual_size = path.stat().st_size
            except OSError:
                actual_size = None
            if (
                actual_size is not None
                and (expected_size is None or actual_size == expected_size)
                and self._storage.sha256_file(path) == expected_sha
            ):
                verified_at = self._manifest_verified_at(key) or self._now()
                product.storage_status = "stored"
                product.storage_size_bytes = actual_size
                product.storage_sha256 = expected_sha
                product.storage_verified_at = verified_at
                product.download_completed_at = verified_at
                product.download_progress_percent = 100
                product.download_error_category = None
                product.download_error_detail = None
                self._system_audit(
                    product,
                    "satellite.storage_reconciled",
                    "A verified orphaned file was adopted as the stored copy.",
                    {
                        "outcome": "adopted",
                        "locator": locator,
                        "sha256": expected_sha,
                    },
                )
                return "adopted"

        return self._quarantine_reconciled(
            product,
            locator,
            reason="unverified_orphan",
            from_stored=False,
        )

    def _expected_final_metadata(
        self, key: str, locator: str
    ) -> tuple[str | None, int | None]:
        """Return the expected checksum/size for a finalized orphan, if known."""

        manifest: dict | None = None
        try:
            manifest = self._storage.read_manifest(key)
        except ManifestError:
            manifest = None
        if manifest is not None:
            file_doc = manifest.get("file")
            if isinstance(file_doc, dict) and file_doc.get("path") == locator:
                sha = str(file_doc.get("sha256") or "").lower()
                size = file_doc.get("size_bytes")
                if len(sha) == 64:
                    return sha, size if isinstance(size, int) else None
        sidecar = self._storage.recovery_metadata_for(key)
        if sidecar is not None and sidecar.get("final_relative_path") == locator:
            sha = str(sidecar.get("sha256") or "").lower()
            size = sidecar.get("size_bytes")
            if len(sha) == 64:
                return sha, size if isinstance(size, int) else None
        return None, None

    def _manifest_verified_at(self, key: str) -> datetime | None:
        try:
            manifest = self._storage.read_manifest(key)
        except ManifestError:
            return None
        return _parse_datetime(manifest.get("verified_at"))

    def _quarantine_reconciled(
        self,
        product: SatelliteProductModel,
        locator: str,
        *,
        reason: str,
        from_stored: bool,
    ) -> str:
        quarantined = self._storage.quarantine_file(locator, reason=reason)
        product.storage_locator = None
        product.storage_size_bytes = None
        product.storage_sha256 = None
        product.storage_verified_at = None
        product.download_completed_at = None
        product.download_progress_percent = 0
        if from_stored:
            product.storage_status = "quarantined"
            product.download_error_category = "checksum_mismatch"
            product.download_error_detail = (
                f"The stored file failed verification and was moved to {quarantined}."
            )
        else:
            # Keep the row retryable: no target file remains in the way.
            product.storage_status = "interrupted"
            product.download_error_category = "storage_reconciliation_quarantined"
            product.download_error_detail = (
                "An unverified leftover file was moved to "
                f"{quarantined}; a new download is required."
            )
        self._system_audit(
            product,
            "satellite.storage_reconciled",
            "An unverifiable file was quarantined during reconciliation.",
            {
                "outcome": "quarantined",
                "reason": reason,
                "quarantined_as": quarantined,
            },
        )
        return "quarantined"

    def reconcile_storage(
        self, *, verify_stored_checksum: bool = False
    ) -> StorageReconciliation:
        """Reconcile every file-backed row. Intended for startup recovery."""

        rows = self._session.scalars(
            select(SatelliteProductModel).where(
                SatelliteProductModel.storage_locator.is_not(None),
                SatelliteProductModel.storage_status.in_(
                    ("stored", "downloading", "verifying", "interrupted", "failed")
                ),
            )
        ).all()
        adopted_keys: list[str] = []
        changed = False
        counts = {
            "adopted": 0,
            "quarantined": 0,
            "missing": 0,
            "unchanged": 0,
        }
        for product in rows:
            action = self._reconcile_product(
                product, verify_stored_checksum=verify_stored_checksum
            )
            if action == "none":
                continue
            if action in {"adopted", "quarantined", "missing"}:
                changed = True
            if action in {"adopted", "verified"}:
                adopted_keys.append(
                    product_storage_key(product.provider_product_id)
                )
            if action in counts:
                counts[action] += 1
        if changed:
            commit_or_raise(self._session)
        for key in adopted_keys:
            self._storage.clear_partial_metadata(key)
        return StorageReconciliation(
            checked=len(rows),
            adopted=counts["adopted"],
            quarantined=counts["quarantined"],
            missing=counts["missing"],
            unchanged=counts["unchanged"],
        )

    def _validate_source(self, source: DownloadSource) -> None:
        if not isinstance(source, DownloadSource):
            raise StorageIntegrityError("The download transport returned no bounded source.")
        if isinstance(source.size_bytes, bool) or not isinstance(source.size_bytes, int):
            raise StorageIntegrityError("The download source size is invalid.")
        if source.size_bytes < 0:
            raise StorageIntegrityError("The download source size is invalid.")
        if not isinstance(source.sha256, str) or len(source.sha256) != 64:
            raise StorageIntegrityError(
                "The download source must declare a SHA-256 checksum."
            )

    def _store(
        self,
        product: SatelliteProductModel,
        actor: UserModel,
        reason: str,
        key: str,
        relative_target: str,
        source: DownloadSource,
    ) -> ProductStorageResponse:
        now = self._now()
        product.storage_status = "downloading"
        product.storage_locator = relative_target
        product.storage_size_bytes = None
        product.storage_sha256 = None
        product.download_started_at = now
        product.download_completed_at = None
        product.storage_verified_at = None
        product.download_progress_percent = 0
        product.download_error_category = None
        product.download_error_detail = None
        self._audit(
            actor,
            "satellite.download_started",
            product,
            reason,
            {"bytes": str(source.size_bytes), "collection": product.collection},
        )

        try:
            # Persist the active state before bytes move so a crash leaves a
            # recoverable ``downloading`` row rather than a silently idle one.
            commit_or_raise(self._session)

            def progress(received: int) -> None:
                self._downloads.update(key, received_bytes=received)
                if source.size_bytes > 0:
                    percent = min(100, int(received * 100 / source.size_bytes))
                    if percent != product.download_progress_percent:
                        product.download_progress_percent = percent

            # The sidecar is written next to the temporary file, before bytes
            # move, so a crash leaves paired recovery metadata that the scan
            # can find.
            stored = self._storage.store_stream(
                relative_target,
                source.chunks,
                expected_sha256=source.sha256,
                expected_size=source.size_bytes,
                progress=progress,
                partial_key=key,
                partial_metadata={
                    "product_id": product.id,
                    "organization_id": product.organization_id,
                    "provider_product_id": product.provider_product_id,
                    "locator": relative_target,
                    "expected_size": source.size_bytes,
                    "expected_sha256": source.sha256,
                    "started_at": _isoformat(now),
                },
            )
            self._downloads.update(
                key,
                state=DownloadState.verifying,
                received_bytes=stored.size_bytes,
            )
            completed_at = self._now()
            self._storage.write_manifest(
                key,
                {
                    "kind": "satellite_product",
                    "product_id": product.id,
                    "organization_id": product.organization_id,
                    "provider": product.provider,
                    "provider_product_id": product.provider_product_id,
                    "collection": product.collection,
                    "platform": product.platform,
                    "instrument": product.instrument,
                    "acquired_at": _isoformat(_as_utc(product.acquired_at)),
                    "catalog_size_bytes": product.size_bytes,
                    "file": {
                        "path": stored.relative_path,
                        "size_bytes": stored.size_bytes,
                        "sha256": stored.sha256,
                    },
                    "verified_at": _isoformat(completed_at),
                    "attribution": "Contains modified Copernicus Sentinel data",
                    "license": "Copernicus Data Space Ecosystem terms",
                    "is_demo": False,
                },
            )

            product.storage_status = "stored"
            product.storage_size_bytes = stored.size_bytes
            product.storage_sha256 = stored.sha256
            product.storage_verified_at = completed_at
            product.download_completed_at = completed_at
            product.download_progress_percent = 100
            product.download_error_category = None
            product.download_error_detail = None
            self._downloads.finish(key)
            self._audit(
                actor,
                "satellite.download_completed",
                product,
                reason,
                {
                    "bytes": str(stored.size_bytes),
                    "sha256": stored.sha256,
                    "locator": stored.relative_path,
                },
            )
            # Commit the stored state before removing recovery metadata: a
            # crash in this window leaves a finalized sidecar that the next
            # reconciliation can verify instead of blocking the product.
            commit_or_raise(self._session)
            self._storage.clear_partial_metadata(key)
            return self._storage_response(product)
        except StorageError as exc:
            self._fail(product, actor, reason, key, exc.category, exc.detail)
            raise
        except Exception as exc:
            logger.warning(
                "Satellite download interrupted for product %s (%s)",
                product.id,
                type(exc).__name__,
            )
            self._fail(
                product,
                actor,
                reason,
                key,
                "download_interrupted",
                "The download was interrupted before finalization.",
                interrupted=True,
            )
            raise DownloadInterruptedError(
                "The download was interrupted before finalization."
            ) from exc

    def _release_if_active(
        self, key: str, *, category: str, detail: str
    ) -> None:
        if any(ticket.key == key for ticket in self._downloads.active_tickets()):
            try:
                self._downloads.fail(key, category=category, detail=detail)
            except KeyError:
                pass

    def _fail(
        self,
        product: SatelliteProductModel,
        actor: UserModel,
        reason: str,
        key: str,
        category: str,
        detail: str,
        *,
        interrupted: bool = False,
    ) -> None:
        detail = detail[:200]
        product.storage_status = "interrupted" if interrupted else "failed"
        product.download_error_category = category
        product.download_error_detail = detail
        product.storage_size_bytes = None
        product.storage_sha256 = None
        product.storage_verified_at = None
        try:
            if interrupted:
                self._downloads.mark_interrupted(key, detail=detail)
            else:
                self._downloads.fail(key, category=category, detail=detail)
        except KeyError:
            pass
        # Recovery sidecars are intentionally left in place. A checksum or
        # capacity rejection already removed its temporary file and sidecar;
        # an interruption or a failure after finalization keeps metadata that
        # reconciliation can verify.
        self._audit(
            actor,
            "satellite.download_failed",
            product,
            reason,
            {"category": category},
        )
        self._persist_failure()

    def _persist_failure(self) -> None:
        try:
            commit_or_raise(self._session)
        except Exception as exc:  # pragma: no cover - defensive
            self._session.rollback()
            logger.error("Download failure state could not be persisted (%s)", type(exc).__name__)

    # Recovery ------------------------------------------------------------

    def recover_interrupted_downloads(self) -> int:
        threshold = timedelta(minutes=self._settings.storage_download_stale_after_minutes)
        now = self._now()
        rows = self._session.scalars(
            select(SatelliteProductModel).where(
                SatelliteProductModel.storage_status.in_(("downloading", "verifying"))
            )
        ).all()
        recovered = 0
        for product in rows:
            started = _aware(product.download_started_at)
            if started is not None and now - started < threshold:
                continue
            product.storage_status = "interrupted"
            product.download_error_category = "download_interrupted"
            product.download_error_detail = (
                "The server restarted or the download stalled before finalization."
            )
            recovered += 1
        if recovered:
            commit_or_raise(self._session)
        # File/database reconciliation runs after stale rows are marked, so an
        # orphaned but verified file is adopted and an unverifiable leftover is
        # quarantined instead of blocking a retry forever.
        self.reconcile_storage(verify_stored_checksum=False)
        return recovered

    # Helpers -------------------------------------------------------------

    def _storage_response(self, product: SatelliteProductModel) -> ProductStorageResponse:
        locator = product.storage_locator
        file_present = False
        if locator:
            try:
                file_present = self._storage.resolve(locator).is_file()
            except StorageError:
                file_present = False
        status = product.storage_status or "not_stored"
        try:
            parsed_status = SatelliteStorageStatus(status)
        except ValueError:
            parsed_status = SatelliteStorageStatus.failed
        return ProductStorageResponse(
            product_id=UUID(product.id),
            status=parsed_status,
            locator=locator,
            catalog_size_bytes=product.size_bytes,
            file_size_bytes=product.storage_size_bytes,
            sha256=product.storage_sha256,
            checksum_verified=bool(
                product.storage_sha256 and product.storage_verified_at
            ),
            file_present=file_present,
            progress_percent=max(0, min(100, product.download_progress_percent or 0)),
            download_started_at=product.download_started_at,
            download_completed_at=product.download_completed_at,
            verified_at=product.storage_verified_at,
            error_category=product.download_error_category,
            error_detail=product.download_error_detail,
        )

    def _audit(
        self,
        actor: UserModel,
        action: str,
        product: SatelliteProductModel,
        reason: str,
        details: dict[str, str],
    ) -> None:
        _add_audit(self._session, actor, action, product, reason, details)

    def _system_audit(
        self,
        product: SatelliteProductModel,
        action: str,
        reason: str,
        details: dict[str, str],
    ) -> None:
        """Record a reconciliation event with no human actor."""

        self._session.add(
            AuditEventModel(
                organization_id=product.organization_id,
                actor_user_id=None,
                action=action,
                entity_type="satellite_product",
                entity_id=product.id,
                reason=reason[:500],
                details={key: str(value)[:500] for key, value in details.items()},
            )
        )


def _add_audit(
    session: Session,
    actor: UserModel,
    action: str,
    product: SatelliteProductModel,
    reason: str,
    details: dict[str, str],
) -> None:
    # Reuse the satellite repository audit helper so the event shape matches
    # every other satellite action.
    SatelliteRepository(session).record_audit(
        actor,
        action,
        "satellite_product",
        product.id,
        reason,
        details,
    )


def stored_storage_paths(session: Session) -> set[str]:
    """Storage-relative paths referenced by active ``stored`` product rows.

    Pass this to ``RetentionService(protected_paths=...)`` so cleanup can never
    move or purge a file the database still presents as available.
    """

    locators = session.scalars(
        select(SatelliteProductModel.storage_locator).where(
            SatelliteProductModel.storage_status == "stored",
            SatelliteProductModel.storage_locator.is_not(None),
        )
    ).all()
    return {str(locator) for locator in locators if locator}


def ensure_supported_download(collection: str) -> None:
    if collection != "sentinel-1-grd":
        raise SatelliteValidationError(
            "Only Sentinel-1 GRD products can be downloaded in Phase 3."
        )


def _parse_datetime(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return _aware(parsed)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    aware = _aware(value)
    return aware if aware is not None else datetime.now(timezone.utc)


def _isoformat(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


__all__ = [
    "DownloadSource",
    "DownloadTransport",
    "SatelliteRetrievalService",
    "StorageReconciliation",
    "ensure_supported_download",
    "stored_storage_paths",
    "SatelliteValidationError",
]
