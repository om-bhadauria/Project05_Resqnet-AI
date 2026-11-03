from __future__ import annotations

from datetime import datetime, timezone


def ensure_utc(value: datetime) -> datetime:
    """Attach UTC to SQLite's naive datetimes and normalize aware values."""

    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def utc_timestamp(value: datetime) -> str:
    """Serialize a timestamp as explicit RFC 3339 UTC with a ``Z`` suffix."""

    return ensure_utc(value).isoformat(timespec="microseconds").replace("+00:00", "Z")


def require_timezone(value: datetime, field_name: str = "timestamp") -> datetime:
    """Reject naive client input so an implicit server timezone is never assumed."""

    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must include a timezone offset")
    return value.astimezone(timezone.utc)
