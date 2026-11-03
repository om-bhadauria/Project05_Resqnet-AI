from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta

from app.core.timeutil import ensure_utc


# A disaster event is treated as stale when its provider timestamp is older
# than this window. The value is deliberately conservative and documented; it
# is not a provider-specific SLA.
EVENT_STALE_AFTER_MINUTES = 360

# Sources without an expected polling interval use a one-day staleness window.
SOURCE_DEFAULT_STALE_AFTER_MINUTES = 1440


def freshness_from_timestamps(
    timestamps: Iterable[datetime | None],
    *,
    now: datetime,
    stale_after_minutes: int,
) -> str:
    """Return ``current``, ``stale``, or ``unknown``.

    Missing timestamps are never treated as current. A single usable timestamp
    is enough to classify the record; future timestamps (clock skew) are
    treated as current rather than rejected.
    """

    usable = [ensure_utc(value) for value in timestamps if value is not None]
    if not usable:
        return "unknown"
    latest = max(usable)
    age = ensure_utc(now) - latest
    if age <= timedelta(minutes=stale_after_minutes):
        return "current"
    return "stale"


def source_stale_after_minutes(expected_update_interval_minutes: int | None) -> int:
    if expected_update_interval_minutes is None:
        return SOURCE_DEFAULT_STALE_AFTER_MINUTES
    return max(60, expected_update_interval_minutes * 2)
