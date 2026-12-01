"""Storage configuration, limits, and retention policy values."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from app.storage.errors import StorageConfigurationError

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.core.config import Settings


GIB = 1024**3
MIB = 1024**2

STORAGE_DIRECTORIES: tuple[str, ...] = (
    "incoming",
    "raw",
    "work",
    "derived",
    "outputs",
    "manifests",
    "logs",
    "quarantine",
    "backups",
    ".trash",
)

# Directories that count toward the application quota. The trash area is
# excluded so an operator can see the real reclaimable difference, and backups
# are included because they also consume the approved volume.
QUOTA_DIRECTORIES: tuple[str, ...] = (
    "incoming",
    "raw",
    "work",
    "derived",
    "outputs",
    "manifests",
    "logs",
    "quarantine",
    "backups",
    # Citizen incident evidence is created lazily below the same approved
    # root. It is not part of the required layout, so an older root without it
    # still validates, but its bytes always count toward the application quota.
    "evidence",
)


@dataclass(frozen=True)
class RetentionPolicy:
    """Conservative defaults for one bounded pilot pair.

    Cleanup is never automatic. Retention is applied only when an operator
    explicitly invokes the retention service, and files are moved to ``.trash``
    before any purge.
    """

    incoming_hours: int = 24
    raw_hours: int = 168
    derived_days: int = 30
    output_days: int = 90
    quarantine_days: int = 30
    trash_days: int = 7

    def validate(self) -> None:
        values = {
            "incoming_hours": self.incoming_hours,
            "raw_hours": self.raw_hours,
            "derived_days": self.derived_days,
            "output_days": self.output_days,
            "quarantine_days": self.quarantine_days,
            "trash_days": self.trash_days,
        }
        for name, value in values.items():
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise StorageConfigurationError(
                    f"Retention value {name} must be a non-negative integer."
                )


@dataclass(frozen=True)
class StorageConfig:
    """Validated storage limits.

    ``quota_bytes`` is a logical application limit, not additional physical
    capacity. The volume free-space check and the reserve are always evaluated
    against the actual target volume.
    """

    enabled: bool
    root: Path
    quota_bytes: int
    reserve_bytes: int
    max_product_bytes: int
    work_cap_bytes: int
    max_concurrent_downloads: int = 1
    download_stale_after_minutes: int = 60
    retention: RetentionPolicy = RetentionPolicy()

    def validate(self) -> "StorageConfig":
        if not isinstance(self.enabled, bool):
            raise StorageConfigurationError("Storage enabled flag must be boolean.")
        if not isinstance(self.root, Path):
            raise StorageConfigurationError("Storage root must be a filesystem path.")
        if not str(self.root).strip() or (self.enabled and not self.root.is_absolute()):
            raise StorageConfigurationError("Storage root must be an absolute path.")
        for name, value, minimum in (
            ("quota", self.quota_bytes, 1),
            ("reserve", self.reserve_bytes, 0),
            ("max_product", self.max_product_bytes, 1),
            ("work_cap", self.work_cap_bytes, 1),
            ("max_concurrent_downloads", self.max_concurrent_downloads, 1),
            ("download_stale_after_minutes", self.download_stale_after_minutes, 1),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
                raise StorageConfigurationError(
                    f"Storage {name} must be an integer of at least {minimum}."
                )
        if self.max_product_bytes > self.quota_bytes:
            raise StorageConfigurationError(
                "The per-product limit cannot exceed the total storage quota."
            )
        if self.work_cap_bytes > self.quota_bytes:
            raise StorageConfigurationError(
                "The processing workspace cap cannot exceed the total storage quota."
            )
        if self.max_concurrent_downloads > 1:
            raise StorageConfigurationError(
                "Phase 3 supports at most one concurrent download."
            )
        self.retention.validate()
        return self

    def validate_capacity(self, volume_total_bytes: int) -> "StorageConfig":
        """Reject a quota that cannot fit on the target volume.

        The quota and reserve are logical limits, but together they must leave
        filesystem headroom on the actual volume. Comparing against the volume
        total, rather than current free space, keeps startup deterministic while
        every allocation still checks live free space and the reserve.
        """

        if (
            isinstance(volume_total_bytes, bool)
            or not isinstance(volume_total_bytes, int)
            or volume_total_bytes <= 0
        ):
            raise StorageConfigurationError(
                "The storage volume capacity must be a positive integer."
            )
        required = self.quota_bytes + self.reserve_bytes
        if required > volume_total_bytes:
            raise StorageConfigurationError(
                "Storage quota and reserve exceed the volume capacity: "
                f"quota {self.quota_bytes:,} bytes + reserve "
                f"{self.reserve_bytes:,} bytes = {required:,} bytes, but the "
                f"volume has {volume_total_bytes:,} bytes. Lower "
                "RESQNET_STORAGE_QUOTA_GIB or RESQNET_STORAGE_RESERVE_GIB, or "
                "use a larger volume. No existing file was changed."
            )
        return self

    @classmethod
    def from_settings(cls, settings: "Settings") -> "StorageConfig":
        return cls(
            enabled=settings.storage_enabled,
            root=Path(settings.storage_root),
            quota_bytes=settings.storage_quota_bytes,
            reserve_bytes=settings.storage_reserve_bytes,
            max_product_bytes=settings.storage_max_product_bytes,
            work_cap_bytes=settings.storage_work_cap_bytes,
            max_concurrent_downloads=settings.storage_max_concurrent_downloads,
            download_stale_after_minutes=settings.storage_download_stale_after_minutes,
            retention=RetentionPolicy(
                incoming_hours=settings.storage_incoming_retention_hours,
                raw_hours=settings.storage_raw_retention_hours,
                derived_days=settings.storage_derived_retention_days,
                output_days=settings.storage_output_retention_days,
                quarantine_days=settings.storage_quarantine_retention_days,
                trash_days=settings.storage_trash_retention_days,
            ),
        ).validate()
