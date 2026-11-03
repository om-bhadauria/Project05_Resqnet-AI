"""Reusable satellite storage infrastructure.

This package owns disk capacity checks, application quotas, atomic writes,
checksums, manifests, download lifecycle state, recovery, and retention. It is
independent of the satellite domain so the same primitives can be reused by a
future raster processor.
"""

from app.storage.config import (
    GIB,
    STORAGE_DIRECTORIES,
    RetentionPolicy,
    StorageConfig,
)
from app.storage.downloads import (
    DownloadManager,
    DownloadState,
    DownloadTicket,
    PartialDownload,
)
from app.storage.errors import (
    ChecksumMismatchError,
    ChecksumMissingError,
    DownloadInProgressError,
    DownloadInterruptedError,
    DownloadUnavailableError,
    DuplicateDownloadError,
    InsufficientVolumeSpaceError,
    ProductTooLargeError,
    QuotaExceededError,
    RetentionConfirmationError,
    StorageConfigurationError,
    StorageError,
    StorageIntegrityError,
    StoragePermissionError,
    StorageRootError,
    StorageSizeMismatchError,
    UnsafeStoragePathError,
    WorkspaceLimitExceededError,
)
from app.storage.instance import StorageInstanceLock
from app.storage.retention import (
    CleanupCandidate,
    CleanupResult,
    PurgeResult,
    RetentionService,
)
from app.storage.service import Allocation, StorageService, StorageSnapshot, StoredFile

__all__ = [
    "GIB",
    "STORAGE_DIRECTORIES",
    "Allocation",
    "ChecksumMismatchError",
    "ChecksumMissingError",
    "CleanupCandidate",
    "CleanupResult",
    "DownloadInProgressError",
    "DownloadInterruptedError",
    "DownloadManager",
    "DownloadState",
    "DownloadTicket",
    "DownloadUnavailableError",
    "DuplicateDownloadError",
    "InsufficientVolumeSpaceError",
    "PartialDownload",
    "ProductTooLargeError",
    "PurgeResult",
    "QuotaExceededError",
    "RetentionConfirmationError",
    "RetentionPolicy",
    "RetentionService",
    "StorageConfig",
    "StorageInstanceLock",
    "StorageConfigurationError",
    "StorageError",
    "StorageIntegrityError",
    "StoragePermissionError",
    "StorageRootError",
    "StorageService",
    "StorageSizeMismatchError",
    "StorageSnapshot",
    "StoredFile",
    "UnsafeStoragePathError",
    "WorkspaceLimitExceededError",
]
