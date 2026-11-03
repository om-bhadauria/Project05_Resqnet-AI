"""Safe path construction for the storage root.

Provider identifiers are untrusted text. Components are reduced to a bounded
Windows-safe character set, and every resolved path must remain inside the
configured root.
"""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import re

from app.storage.errors import UnsafeStoragePathError


_RESERVED_WINDOWS_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{index}" for index in range(1, 10)),
    *(f"LPT{index}" for index in range(1, 10)),
}
_COMPONENT_PATTERN = re.compile(r"[^A-Za-z0-9._-]+")
_SAFE_COLLECTIONS = {"sentinel-1-grd", "sentinel-2-l2a"}


def safe_component(value: str, *, max_length: int = 120, label: str = "component") -> str:
    if not isinstance(value, str):
        raise UnsafeStoragePathError(f"The storage {label} must be text.")
    cleaned = _COMPONENT_PATTERN.sub("_", value.strip()).strip(" .")
    if not cleaned or cleaned in {".", ".."}:
        raise UnsafeStoragePathError(f"The storage {label} is not a safe name.")
    if cleaned.split(".")[0].upper() in _RESERVED_WINDOWS_NAMES:
        cleaned = f"_{cleaned}"
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(" .")
    if not cleaned:
        raise UnsafeStoragePathError(f"The storage {label} is not a safe name.")
    return cleaned


def safe_collection(value: str) -> str:
    if value not in _SAFE_COLLECTIONS:
        raise UnsafeStoragePathError("The satellite collection is not supported.")
    return value


def product_storage_key(provider_product_id: str) -> str:
    return safe_component(provider_product_id, max_length=100, label="product key")


def product_relative_path(
    collection: str,
    provider_product_id: str,
    acquired_at: datetime,
) -> str:
    collection_name = safe_collection(collection)
    key = product_storage_key(provider_product_id)
    year = int(acquired_at.year)
    if year < 1970 or year > 2200:
        raise UnsafeStoragePathError("The product acquisition year is implausible.")
    return f"raw/{collection_name}/{year}/{key}.zip"


def manifest_relative_path(provider_product_id: str) -> str:
    return f"manifests/{product_storage_key(provider_product_id)}.json"


def workflow_relative_path(name: str, identifier: str) -> str:
    return f"work/{safe_component(name, max_length=60, label='workflow')}/" + safe_component(
        identifier, max_length=100, label="workflow identifier"
    )


def ensure_within(root: Path, candidate: Path) -> Path:
    """Resolve ``candidate`` and refuse paths outside ``root``.

    Windows paths are compared case-insensitively. ``strict=False`` allows a
    target that does not exist yet while still resolving ``..`` segments.
    """

    try:
        resolved_root = root.resolve(strict=False)
        resolved = candidate.resolve(strict=False)
    except OSError as exc:
        raise UnsafeStoragePathError("The storage path could not be resolved.") from exc

    root_key = os.path.normcase(str(resolved_root)).rstrip(os.sep)
    candidate_key = os.path.normcase(str(resolved))
    if candidate_key == root_key:
        return resolved
    if not candidate_key.startswith(root_key + os.sep):
        raise UnsafeStoragePathError(
            "The storage path escapes the configured storage root."
        )
    return resolved
