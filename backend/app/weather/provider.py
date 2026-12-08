from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from typing import Protocol

import httpx


OPEN_METEO_PROVIDER = "open_meteo"
OPEN_METEO_PROVIDER_URL = "https://open-meteo.com/"
OPEN_METEO_ATTRIBUTION = "Weather data by Open-Meteo.com"
OPEN_METEO_LICENSE = "CC BY 4.0"


class WeatherProviderError(Exception):
    reason = "provider_error"

    def __init__(self, message: str, retry_after_seconds: int | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class WeatherTimeout(WeatherProviderError):
    reason = "timeout"


class WeatherRateLimited(WeatherProviderError):
    reason = "rate_limited"


class WeatherProviderUnavailable(WeatherProviderError):
    reason = "provider_error"


class WeatherMalformedResponse(WeatherProviderError):
    reason = "invalid_response"


@dataclass(frozen=True)
class ProviderCurrent:
    time: datetime
    precipitation_mm: float
    rain_mm: float | None
    showers_mm: float | None
    temperature_c: float | None = None
    apparent_temperature_c: float | None = None
    relative_humidity_percent: float | None = None
    wind_speed_kmh: float | None = None
    wind_gusts_kmh: float | None = None
    wind_direction_deg: float | None = None
    weather_code: int | None = None
    cloud_cover_percent: float | None = None


@dataclass(frozen=True)
class ProviderHour:
    time: datetime
    precipitation_mm: float | None
    probability_percent: float | None
    temperature_c: float | None = None
    wind_speed_kmh: float | None = None
    wind_direction_deg: float | None = None
    weather_code: int | None = None
    humidity_percent: float | None = None


@dataclass(frozen=True)
class ProviderWeather:
    current: ProviderCurrent
    hourly: tuple[ProviderHour, ...]


class WeatherProvider(Protocol):
    def fetch(self, latitude: float, longitude: float) -> ProviderWeather: ...


class OpenMeteoProvider:
    """Read-only adapter for the Open-Meteo forecast API.

    Open-Meteo's free endpoint requires no API key. The base URL is configurable so
    the adapter can be pointed at a proxy or test double without changing clients.
    """

    def __init__(
        self,
        base_url: str,
        timeout_seconds: float = 5.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url
        self._timeout_seconds = timeout_seconds
        self._client = client

    def fetch(self, latitude: float, longitude: float) -> ProviderWeather:
        params = {
            "latitude": f"{latitude:.6f}",
            "longitude": f"{longitude:.6f}",
            "current": (
                "temperature_2m,apparent_temperature,relative_humidity_2m,"
                "wind_speed_10m,wind_gusts_10m,wind_direction_10m,"
                "weather_code,cloud_cover,precipitation,rain,showers"
            ),
            "hourly": (
                "temperature_2m,relative_humidity_2m,precipitation,precipitation_probability,"
                "wind_speed_10m,wind_direction_10m,weather_code"
            ),
            "past_hours": "24",
            "forecast_hours": "12",
            "timezone": "UTC",
            "wind_speed_unit": "kmh",
        }
        headers = {"User-Agent": "RESQNET-AI-local-demo/0.2"}

        try:
            if self._client is not None:
                response = self._client.get(self._base_url, params=params, headers=headers)
            else:
                with httpx.Client(timeout=self._timeout_seconds) as client:
                    response = client.get(self._base_url, params=params, headers=headers)
        except httpx.TimeoutException:
            raise WeatherTimeout("Weather provider timed out.") from None
        except httpx.HTTPError:
            raise WeatherProviderUnavailable("Weather provider is unreachable.") from None

        return self._parse_response(response)

    def _parse_response(self, response: httpx.Response) -> ProviderWeather:
        if response.status_code == 429:
            raise WeatherRateLimited(
                "Weather provider rate limit reached.",
                retry_after_seconds=_parse_retry_after(response.headers.get("Retry-After")),
            )
        if response.status_code >= 400:
            raise WeatherProviderUnavailable("Weather provider returned an error.")

        try:
            payload = response.json()
        except ValueError:
            raise WeatherMalformedResponse("Weather provider returned unreadable data.") from None

        if not isinstance(payload, dict):
            raise WeatherMalformedResponse("Weather provider returned an unexpected payload.")

        current_payload = payload.get("current")
        if not isinstance(current_payload, dict):
            raise WeatherMalformedResponse("Weather provider omitted current conditions.")

        current = ProviderCurrent(
            time=_parse_time(current_payload.get("time")),
            precipitation_mm=_parse_mm(current_payload.get("precipitation")),
            rain_mm=_parse_optional_mm(current_payload.get("rain")),
            showers_mm=_parse_optional_mm(current_payload.get("showers")),
            temperature_c=_parse_optional_number(
                current_payload.get("temperature_2m"),
                minimum=-100,
                maximum=80,
                label="temperature",
                numeric_type=float,
            ),
            apparent_temperature_c=_parse_optional_number(
                current_payload.get("apparent_temperature"),
                minimum=-100,
                maximum=80,
                label="apparent temperature",
                numeric_type=float,
            ),
            relative_humidity_percent=_parse_optional_number(
                current_payload.get("relative_humidity_2m"),
                minimum=0,
                maximum=100,
                label="relative humidity",
                numeric_type=float,
            ),
            wind_speed_kmh=_parse_optional_number(
                current_payload.get("wind_speed_10m"),
                minimum=0,
                maximum=500,
                label="wind speed",
                numeric_type=float,
            ),
            wind_gusts_kmh=_parse_optional_number(
                current_payload.get("wind_gusts_10m"),
                minimum=0,
                maximum=500,
                label="wind gusts",
                numeric_type=float,
            ),
            wind_direction_deg=_parse_optional_number(
                current_payload.get("wind_direction_10m"),
                minimum=0,
                maximum=360,
                label="wind direction",
                numeric_type=float,
            ),
            weather_code=_parse_optional_code(current_payload.get("weather_code")),
            cloud_cover_percent=_parse_optional_number(
                current_payload.get("cloud_cover"),
                minimum=0,
                maximum=100,
                label="cloud cover",
                numeric_type=float,
            ),
        )
        hourly = _parse_hourly(payload.get("hourly"))
        return ProviderWeather(current=current, hourly=hourly)


def _parse_hourly(value: object) -> tuple[ProviderHour, ...]:
    if value is None:
        return ()
    if not isinstance(value, dict):
        raise WeatherMalformedResponse("Weather provider returned an invalid hourly block.")

    times = value.get("time")
    precipitation = value.get("precipitation")
    probabilities = value.get("precipitation_probability")
    if not isinstance(times, list) or not isinstance(precipitation, list):
        raise WeatherMalformedResponse("Weather provider omitted hourly precipitation data.")
    if len(times) != len(precipitation):
        raise WeatherMalformedResponse("Weather provider returned mismatched hourly series.")
    if probabilities is not None and (
        not isinstance(probabilities, list) or len(probabilities) != len(times)
    ):
        raise WeatherMalformedResponse("Weather provider returned mismatched probability data.")

    optional_series = {
        "temperature_2m": _optional_series(value, "temperature_2m", len(times)),
        "relative_humidity_2m": _optional_series(value, "relative_humidity_2m", len(times)),
        "wind_speed_10m": _optional_series(value, "wind_speed_10m", len(times)),
        "wind_direction_10m": _optional_series(value, "wind_direction_10m", len(times)),
        "weather_code": _optional_series(value, "weather_code", len(times)),
    }

    hours: list[ProviderHour] = []
    for index, raw_time in enumerate(times):
        raw_precipitation = precipitation[index]
        raw_probability = probabilities[index] if isinstance(probabilities, list) else None
        raw_temperature = _series_value(optional_series["temperature_2m"], index)
        raw_humidity = _series_value(optional_series["relative_humidity_2m"], index)
        raw_wind_speed = _series_value(optional_series["wind_speed_10m"], index)
        raw_wind_direction = _series_value(optional_series["wind_direction_10m"], index)
        raw_weather_code = _series_value(optional_series["weather_code"], index)
        hours.append(
            ProviderHour(
                time=_parse_time(raw_time),
                precipitation_mm=(
                    None
                    if raw_precipitation is None
                    else _parse_mm(raw_precipitation)
                ),
                probability_percent=_parse_optional_percent(raw_probability),
                temperature_c=_parse_optional_number(
                    raw_temperature,
                    minimum=-100,
                    maximum=80,
                    label="hourly temperature",
                    numeric_type=float,
                ),
                wind_speed_kmh=_parse_optional_number(
                    raw_wind_speed,
                    minimum=0,
                    maximum=500,
                    label="hourly wind speed",
                    numeric_type=float,
                ),
                wind_direction_deg=_parse_optional_number(
                    raw_wind_direction,
                    minimum=0,
                    maximum=360,
                    label="hourly wind direction",
                    numeric_type=float,
                ),
                weather_code=_parse_optional_code(raw_weather_code),
                humidity_percent=_parse_optional_percent(raw_humidity),
            )
        )
    return tuple(sorted(hours, key=lambda hour: hour.time))


def _optional_series(
    payload: dict[str, object],
    key: str,
    expected_length: int,
) -> list[object] | None:
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, list) or len(value) != expected_length:
        raise WeatherMalformedResponse(
            f"Weather provider returned mismatched hourly {key} data."
        )
    return value


def _series_value(series: list[object] | None, index: int) -> object | None:
    return series[index] if series is not None else None


def _parse_time(value: object) -> datetime:
    if not isinstance(value, str):
        raise WeatherMalformedResponse("Weather provider returned an invalid timestamp.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise WeatherMalformedResponse("Weather provider returned an invalid timestamp.") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _parse_mm(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise WeatherMalformedResponse("Weather provider returned a non-numeric value.")
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise WeatherMalformedResponse("Weather provider returned an invalid value.")
    return number


def _parse_optional_mm(value: object) -> float | None:
    if value is None:
        return None
    return _parse_mm(value)


def _parse_optional_percent(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise WeatherMalformedResponse("Weather provider returned a non-numeric probability.")
    number = float(value)
    if not math.isfinite(number) or number < 0 or number > 100:
        raise WeatherMalformedResponse("Weather provider returned an invalid probability.")
    return number


def _parse_optional_number(
    value: object,
    *,
    minimum: float,
    maximum: float,
    label: str,
    numeric_type: type[float] | type[int] = float,
) -> float | int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise WeatherMalformedResponse(f"Weather provider returned a non-numeric {label}.")
    number = float(value)
    if not math.isfinite(number) or number < minimum or number > maximum:
        raise WeatherMalformedResponse(f"Weather provider returned an invalid {label}.")
    return int(number) if numeric_type is int else number


def _parse_optional_code(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise WeatherMalformedResponse("Weather provider returned an invalid condition code.")
    number = float(value)
    if not math.isfinite(number) or not number.is_integer() or number < 0 or number > 99:
        raise WeatherMalformedResponse("Weather provider returned an invalid condition code.")
    return int(number)


def _parse_retry_after(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        seconds = int(value.strip())
    except ValueError:
        return None
    return seconds if seconds >= 0 else None
