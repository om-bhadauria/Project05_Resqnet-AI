from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta
from threading import Lock

from app.weather.schemas import WeatherContext


CACHE_KEY_PRECISION = 3


@dataclass(frozen=True)
class CacheEntry:
    context: WeatherContext
    stored_at: datetime


class WeatherContextCache:
    """Bounded, in-process TTL/LRU cache for successful weather context responses.

    Provider weather fields are model values on a several-kilometre grid, so the
    cache key rounds coordinates to roughly 110 m to coalesce nearby requests.
    Unavailable responses are never stored so provider recovery is not masked.
    """

    def __init__(self, ttl_seconds: int, max_entries: int) -> None:
        if ttl_seconds <= 0:
            raise ValueError("Weather cache TTL must be positive.")
        if max_entries <= 0:
            raise ValueError("Weather cache max entries must be positive.")
        self._ttl = timedelta(seconds=ttl_seconds)
        self._ttl_seconds = ttl_seconds
        self._max_entries = max_entries
        self._entries: OrderedDict[tuple[float, float], CacheEntry] = OrderedDict()
        self._lock = Lock()

    @property
    def ttl_seconds(self) -> int:
        return self._ttl_seconds

    @property
    def max_entries(self) -> int:
        return self._max_entries

    @property
    def key_precision_decimals(self) -> int:
        return CACHE_KEY_PRECISION

    @staticmethod
    def key_for(latitude: float, longitude: float) -> tuple[float, float]:
        return (
            round(latitude, CACHE_KEY_PRECISION) + 0.0,
            round(longitude, CACHE_KEY_PRECISION) + 0.0,
        )

    def get(self, key: tuple[float, float], now: datetime) -> CacheEntry | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if now - entry.stored_at >= self._ttl:
                del self._entries[key]
                return None
            self._entries.move_to_end(key)
            return entry

    def set(self, key: tuple[float, float], context: WeatherContext, now: datetime) -> None:
        with self._lock:
            self._entries[key] = CacheEntry(context=context, stored_at=now)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
