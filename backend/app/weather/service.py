from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Callable

from app.core.config import Settings
from app.weather.cache import CacheEntry, WeatherContextCache
from app.weather.provider import (
    OPEN_METEO_ATTRIBUTION,
    OPEN_METEO_LICENSE,
    OPEN_METEO_PROVIDER,
    OPEN_METEO_PROVIDER_URL,
    OpenMeteoProvider,
    ProviderWeather,
    WeatherProvider,
    WeatherProviderError,
)
from app.weather.schemas import (
    WeatherCacheInfo,
    WeatherContext,
    WeatherCurrent,
    WeatherForecast,
    WeatherLocation,
    WeatherProvenance,
    WeatherRecentRainfall,
    WeatherUnavailableReason,
)


CURRENT_NOTE = "Provider model current conditions; not a rain-gauge observation."
RECENT_RAINFALL_NOTE = (
    "Provider model trailing 24h precipitation estimate; not a physical rain-gauge accumulation."
)
FORECAST_NOTE = "Provider model forecast; not an observed rainfall measurement."
LIMITATIONS = [
    "Weather values are model-derived context from the configured provider, not rain-gauge observations.",
    "Temperature, wind, and rainfall are point values for the requested coordinates and are not station observations.",
    "Rainfall context alone does not confirm flooding and does not determine incident verification or risk levels.",
    "Provider data is point-based and may not represent street-level conditions.",
    "This context never triggers alerts, dispatch, or changes to incident records.",
]


class WeatherService:
    def __init__(
        self,
        provider: WeatherProvider | None,
        stale_after_minutes: int,
        now_factory: Callable[[], datetime] | None = None,
        cache: WeatherContextCache | None = None,
    ) -> None:
        self._provider = provider
        self._stale_after_minutes = stale_after_minutes
        self._now = now_factory or (lambda: datetime.now(timezone.utc))
        self._cache = cache

    def get_context(self, latitude: float, longitude: float) -> WeatherContext:
        retrieved_at = self._now()
        if retrieved_at.tzinfo is None:
            retrieved_at = retrieved_at.replace(tzinfo=timezone.utc)
        retrieved_at = retrieved_at.astimezone(timezone.utc)

        if self._provider is None:
            return self._unavailable(
                latitude=latitude,
                longitude=longitude,
                retrieved_at=retrieved_at,
                reason="disabled",
                message="Weather context is disabled by server configuration.",
                provenance=WeatherProvenance(
                    provider="disabled",
                    provider_url="",
                    attribution="No external weather data was retrieved.",
                    license="n/a",
                ),
                cache=self._cache_info("bypass"),
            )

        provenance = WeatherProvenance(
            provider=OPEN_METEO_PROVIDER,
            provider_url=OPEN_METEO_PROVIDER_URL,
            attribution=OPEN_METEO_ATTRIBUTION,
            license=OPEN_METEO_LICENSE,
        )

        # Provider data is grid-based, so send only the same rounded point used
        # for cache lookup rather than the caller's exact coordinates.
        provider_latitude, provider_longitude = WeatherContextCache.key_for(
            latitude,
            longitude,
        )
        cache_key = None
        if self._cache is not None:
            cache_key = (provider_latitude, provider_longitude)
            cached = self._cache.get(cache_key, retrieved_at)
            if cached is not None:
                return self._cached_context(cached, latitude, longitude, retrieved_at)

        try:
            weather = self._provider.fetch(provider_latitude, provider_longitude)
        except WeatherProviderError as exc:
            return self._unavailable(
                latitude=latitude,
                longitude=longitude,
                retrieved_at=retrieved_at,
                reason=exc.reason,  # type: ignore[arg-type]
                message=str(exc),
                provenance=provenance,
                retry_after_seconds=exc.retry_after_seconds,
                cache=self._cache_info("bypass"),
            )

        context = self._available(latitude, longitude, retrieved_at, weather, provenance)
        if self._cache is not None and cache_key is not None:
            self._cache.set(cache_key, context, retrieved_at)
            context = context.model_copy(
                update={"cache": self._cache_info("miss", cached_at=retrieved_at, age_seconds=0.0)}
            )
        return context

    def _cached_context(
        self,
        entry: CacheEntry,
        latitude: float,
        longitude: float,
        now: datetime,
    ) -> WeatherContext:
        update: dict[str, object] = {
            "location": WeatherLocation(latitude=latitude, longitude=longitude),
            "cache": self._cache_info(
                "hit",
                cached_at=entry.stored_at,
                age_seconds=max(0.0, (now - entry.stored_at).total_seconds()),
            ),
        }
        if (
            entry.context.current is not None
            and now - entry.context.current.time > timedelta(minutes=self._stale_after_minutes)
        ):
            update["freshness"] = "stale"
            update["message"] = "Weather context is stale; values may not reflect current conditions."
        return entry.context.model_copy(update=update)

    def _cache_info(
        self,
        status: str,
        cached_at: datetime | None = None,
        age_seconds: float | None = None,
    ) -> WeatherCacheInfo | None:
        if self._cache is None:
            return None
        return WeatherCacheInfo(
            status=status,  # type: ignore[arg-type]
            cached_at=cached_at,
            ttl_seconds=self._cache.ttl_seconds,
            age_seconds=age_seconds,
            key_precision_decimals=self._cache.key_precision_decimals,
        )

    def _available(
        self,
        latitude: float,
        longitude: float,
        retrieved_at: datetime,
        weather: ProviderWeather,
        provenance: WeatherProvenance,
    ) -> WeatherContext:
        age = retrieved_at - weather.current.time
        is_stale = age > timedelta(minutes=self._stale_after_minutes)

        return WeatherContext(
            status="available",
            message=(
                "Weather context is stale; values may not reflect current conditions."
                if is_stale
                else "Weather context is available from provider model data."
            ),
            location=WeatherLocation(latitude=latitude, longitude=longitude),
            current=WeatherCurrent(
                time=weather.current.time,
                precipitation_mm=weather.current.precipitation_mm,
                rain_mm=weather.current.rain_mm,
                showers_mm=weather.current.showers_mm,
                temperature_c=weather.current.temperature_c,
                apparent_temperature_c=weather.current.apparent_temperature_c,
                relative_humidity_percent=weather.current.relative_humidity_percent,
                wind_speed_kmh=weather.current.wind_speed_kmh,
                wind_gusts_kmh=weather.current.wind_gusts_kmh,
                wind_direction_deg=weather.current.wind_direction_deg,
                weather_code=weather.current.weather_code,
                cloud_cover_percent=weather.current.cloud_cover_percent,
                note=CURRENT_NOTE,
            ),
            recent_rainfall=(recent := _recent_rainfall_window(weather, weather.current.time)),
            forecast=_forecast_window(weather, weather.current.time),
            max_hourly_intensity_mmh=_peak_hourly_intensity(weather.current.precipitation_mm, recent),
            retrieved_at=retrieved_at,
            freshness="stale" if is_stale else "current",
            stale_after_minutes=self._stale_after_minutes,
            provenance=provenance,
            limitations=list(LIMITATIONS),
        )

    def _unavailable(
        self,
        latitude: float,
        longitude: float,
        retrieved_at: datetime,
        reason: WeatherUnavailableReason,
        message: str,
        provenance: WeatherProvenance,
        retry_after_seconds: int | None = None,
        cache: WeatherCacheInfo | None = None,
    ) -> WeatherContext:
        return WeatherContext(
            status="unavailable",
            reason=reason,
            message=message,
            location=WeatherLocation(latitude=latitude, longitude=longitude),
            retrieved_at=retrieved_at,
            freshness="unavailable",
            stale_after_minutes=self._stale_after_minutes,
            retry_after_seconds=retry_after_seconds,
            cache=cache,
            provenance=provenance,
            limitations=list(LIMITATIONS),
        )


def _recent_rainfall_window(
    weather: ProviderWeather, current_time: datetime
) -> WeatherRecentRainfall | None:
    """Aggregate trailing 24h model precipitation strictly before current_time."""
    cutoff = current_time - timedelta(hours=24)
    trailing = [
        hour
        for hour in weather.hourly
        if cutoff <= hour.time < current_time and hour.precipitation_mm is not None
    ][-24:]
    if not trailing:
        return None
    precip_values = [
        hour.precipitation_mm for hour in trailing if hour.precipitation_mm is not None
    ]
    humidities = [
        hour.humidity_percent for hour in trailing if hour.humidity_percent is not None
    ]
    return WeatherRecentRainfall(
        start=trailing[0].time,
        end=trailing[-1].time + timedelta(hours=1),
        hours_count=len(trailing),
        precipitation_sum_mm=round(sum(precip_values), 2),
        max_hourly_mmh=round(max(precip_values), 2) if precip_values else None,
        average_humidity_percent=(
            round(sum(humidities) / len(humidities), 1) if humidities else None
        ),
        note=RECENT_RAINFALL_NOTE,
    )


def _peak_hourly_intensity(
    current_precip_mm: float | None,
    recent: WeatherRecentRainfall | None,
) -> float | None:
    candidates: list[float] = []
    if current_precip_mm is not None:
        candidates.append(current_precip_mm)
    if recent is not None and recent.max_hourly_mmh is not None:
        candidates.append(recent.max_hourly_mmh)
    return round(max(candidates), 2) if candidates else None


def _forecast_window(weather: ProviderWeather, start_after: datetime) -> WeatherForecast | None:
    all_upcoming = [
        hour
        for hour in weather.hourly
        if hour.time >= start_after and hour.precipitation_mm is not None
    ]
    upcoming = all_upcoming[:6]
    if not upcoming:
        return None
    horizon_12 = all_upcoming[:12]

    probabilities = [
        hour.probability_percent
        for hour in upcoming
        if hour.probability_percent is not None
    ]
    temperatures = [
        hour.temperature_c
        for hour in upcoming
        if hour.temperature_c is not None
    ]
    wind_speeds = [
        hour.wind_speed_kmh
        for hour in upcoming
        if hour.wind_speed_kmh is not None
    ]
    hourly_rates = [
        hour.precipitation_mm
        for hour in horizon_12
        if hour.precipitation_mm is not None
    ]
    return WeatherForecast(
        start=upcoming[0].time,
        end=upcoming[-1].time + timedelta(hours=1),
        precipitation_sum_mm=round(sum(hour.precipitation_mm or 0.0 for hour in upcoming), 2),
        precipitation_12h_mm=round(sum(hour.precipitation_mm or 0.0 for hour in horizon_12), 2),
        max_hourly_mmh=round(max(hourly_rates), 2) if hourly_rates else None,
        horizon_hours=len(horizon_12),
        max_probability_percent=max(probabilities) if probabilities else None,
        temperature_min_c=min(temperatures) if temperatures else None,
        temperature_max_c=max(temperatures) if temperatures else None,
        max_wind_speed_kmh=max(wind_speeds) if wind_speeds else None,
        note=FORECAST_NOTE,
    )


def build_weather_service(settings: Settings) -> WeatherService:
    provider = None
    if settings.weather_provider == "open_meteo":
        provider = OpenMeteoProvider(
            base_url=settings.weather_base_url,
            timeout_seconds=settings.weather_timeout_seconds,
        )

    cache = None
    if settings.weather_cache_ttl_seconds > 0 and settings.weather_cache_max_entries > 0:
        cache = WeatherContextCache(
            ttl_seconds=settings.weather_cache_ttl_seconds,
            max_entries=settings.weather_cache_max_entries,
        )

    return WeatherService(
        provider=provider,
        stale_after_minutes=settings.weather_stale_after_minutes,
        cache=cache,
    )

