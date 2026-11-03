"""Structured storage errors.

Every error carries a stable ``category`` used in API responses, audit details,
and database columns. Messages never include credentials, absolute server
paths, or provider payloads.
"""

from __future__ import annotations


class StorageError(RuntimeError):
    """Base error for storage configuration and operation failures."""

    category = "storage_error"

    def __init__(self, detail: str, *, category: str | None = None) -> None:
        super().__init__(detail)
        if category is not None:
            self.category = category
        self.detail = detail


class StorageConfigurationError(StorageError):
    category = "storage_configuration_invalid"


class StorageDisabledError(StorageError):
    category = "storage_disabled"


class StorageRootError(StorageError):
    category = "storage_root_invalid"


class StoragePermissionError(StorageError):
    category = "storage_permission_denied"


class UnsafeStoragePathError(StorageError):
    category = "unsafe_storage_path"


class InsufficientVolumeSpaceError(StorageError):
    category = "insufficient_volume_space"


class QuotaExceededError(StorageError):
    category = "quota_exceeded"


class ProductTooLargeError(StorageError):
    category = "product_too_large"


class WorkspaceLimitExceededError(StorageError):
    category = "workspace_limit_exceeded"


class ChecksumMissingError(StorageError):
    category = "checksum_missing"


class ChecksumMismatchError(StorageError):
    category = "checksum_mismatch"


class StorageIntegrityError(StorageError):
    category = "storage_integrity_conflict"


class StorageSizeMismatchError(StorageError):
    category = "storage_size_mismatch"


class DuplicateDownloadError(StorageError):
    category = "duplicate_download"


class DownloadInProgressError(StorageError):
    category = "download_in_progress"


class DownloadUnavailableError(StorageError):
    category = "download_unavailable"


class DownloadInterruptedError(StorageError):
    category = "download_interrupted"


class ManifestError(StorageError):
    category = "manifest_invalid"


class RetentionConfirmationError(StorageError):
    """Raised when a destructive retention action lacks explicit intent."""

    category = "retention_confirmation_required"
