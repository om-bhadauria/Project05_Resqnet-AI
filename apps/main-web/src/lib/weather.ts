/**
 * Presentation helpers for point weather context.
 *
 * Every value here comes from the backend response. A missing provider field
 * renders as "Not reported" rather than zero, and no forecast value is ever
 * derived from a different field. The weather code translation is the public
 * WMO code table used by Open-Meteo, not a RESQNET severity judgement.
 */

import { formatCoordinate, formatTimestamp } from "./format";
import type { WeatherContext, WeatherCurrent, WeatherForecast } from "./types";

export interface WeatherTarget {
  latitude: number;
  longitude: number;
}

export interface WeatherRow {
  key: string;
  label: string;
  value: string;
  /** False when the provider did not supply this field. */
  available: boolean;
  note?: string;
}

const NOT_REPORTED = "Not reported by provider";

const WMO_CONDITIONS: Record<number, string> = {
  0: "Clear sky",
  1: "Mainly clear",
  2: "Partly cloudy",
  3: "Overcast",
  45: "Fog",
  48: "Depositing rime fog",
  51: "Light drizzle",
  53: "Moderate drizzle",
  55: "Dense drizzle",
  56: "Light freezing drizzle",
  57: "Dense freezing drizzle",
  61: "Slight rain",
  63: "Moderate rain",
  65: "Heavy rain",
  66: "Light freezing rain",
  67: "Heavy freezing rain",
  71: "Slight snowfall",
  73: "Moderate snowfall",
  75: "Heavy snowfall",
  77: "Snow grains",
  80: "Slight rain showers",
  81: "Moderate rain showers",
  82: "Violent rain showers",
  85: "Slight snow showers",
  86: "Heavy snow showers",
  95: "Thunderstorm",
  96: "Thunderstorm with slight hail",
  99: "Thunderstorm with heavy hail",
};

const COMPASS_POINTS = [
  "N",
  "NNE",
  "NE",
  "ENE",
  "E",
  "ESE",
  "SE",
  "SSE",
  "S",
  "SSW",
  "SW",
  "WSW",
  "W",
  "WNW",
  "NW",
  "NNW",
];

/** WMO weather interpretation code, as supplied by Open-Meteo. */
export function weatherCodeLabel(code: number | null | undefined): string {
  if (typeof code !== "number" || !Number.isFinite(code)) {
    return NOT_REPORTED;
  }
  return WMO_CONDITIONS[code] ?? `WMO weather code ${code} (unmapped)`;
}

/** 16-point compass label for a provider wind bearing. */
export function compassDirection(
  degrees: number | null | undefined,
): string | null {
  if (typeof degrees !== "number" || !Number.isFinite(degrees)) {
    return null;
  }
  const normalized = ((degrees % 360) + 360) % 360;
  return COMPASS_POINTS[Math.round(normalized / 22.5) % 16];
}

export function formatMeasurement(
  value: number | null | undefined,
  digits: number,
  unit: string,
): string {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    return NOT_REPORTED;
  }
  const formatted = new Intl.NumberFormat("en-US", {
    maximumFractionDigits: digits,
    minimumFractionDigits: digits > 0 ? Math.min(digits, 1) : 0,
  }).format(value);
  return unit ? `${formatted} ${unit}` : formatted;
}

function available(value: unknown): boolean {
  return value !== null && value !== undefined && value !== "";
}

function currentRows(current: WeatherCurrent): WeatherRow[] {
  const hasDirection =
    typeof current.wind_direction_deg === "number" &&
    Number.isFinite(current.wind_direction_deg);
  const direction = hasDirection
    ? `${compassDirection(current.wind_direction_deg)} (${Math.round(
        current.wind_direction_deg as number,
      )}°)`
    : NOT_REPORTED;

  return [
    {
      key: "temperature",
      label: "Temperature",
      value: formatMeasurement(current.temperature_c, 1, "°C"),
      available: available(current.temperature_c),
      note: "Provider model air temperature at 2 m.",
    },
    {
      key: "apparent_temperature",
      label: "Feels like",
      value: formatMeasurement(current.apparent_temperature_c, 1, "°C"),
      available: available(current.apparent_temperature_c),
      note: "Provider apparent-temperature field; not a heat-index calculation by RESQNET.",
    },
    {
      key: "humidity",
      label: "Relative humidity",
      value: formatMeasurement(current.relative_humidity_percent, 0, "%"),
      available: available(current.relative_humidity_percent),
    },
    {
      key: "precipitation",
      label: "Precipitation",
      value: formatMeasurement(current.precipitation_mm, 1, "mm"),
      available: available(current.precipitation_mm),
      note: "Provider current interval total; not a rain-gauge observation.",
    },
    {
      key: "rain",
      label: "Rain",
      value: formatMeasurement(current.rain_mm, 1, "mm"),
      available: available(current.rain_mm),
    },
    {
      key: "showers",
      label: "Showers",
      value: formatMeasurement(current.showers_mm, 1, "mm"),
      available: available(current.showers_mm),
    },
    {
      key: "wind_speed",
      label: "Wind speed",
      value: formatMeasurement(current.wind_speed_kmh, 1, "km/h"),
      available: available(current.wind_speed_kmh),
      note: "Provider model wind at 10 m.",
    },
    {
      key: "wind_gusts",
      label: "Wind gusts",
      value: formatMeasurement(current.wind_gusts_kmh, 1, "km/h"),
      available: available(current.wind_gusts_kmh),
    },
    {
      key: "wind_direction",
      label: "Wind direction",
      value: direction,
      available: hasDirection,
    },
    {
      key: "cloud_cover",
      label: "Cloud cover",
      value: formatMeasurement(current.cloud_cover_percent, 0, "%"),
      available: available(current.cloud_cover_percent),
    },
    {
      key: "conditions",
      label: "Conditions",
      value: weatherCodeLabel(current.weather_code),
      available: available(current.weather_code),
      note: "WMO weather interpretation code supplied by the provider.",
    },
  ];
}

/** Current-condition rows including explicit unavailable values. */
export function weatherCurrentRows(
  context: WeatherContext,
): WeatherRow[] {
  return context.current ? currentRows(context.current) : [];
}

function forecastRows(forecast: WeatherForecast): WeatherRow[] {
  return [
    {
      key: "forecast_window",
      label: "Forecast window",
      value: `${formatTimestamp(forecast.start)} → ${formatTimestamp(
        forecast.end,
      )}`,
      available: true,
      note: "UTC window returned by the provider adapter for the next hourly entries.",
    },
    {
      key: "forecast_precipitation",
      label: "Precipitation sum",
      value: formatMeasurement(forecast.precipitation_sum_mm, 1, "mm"),
      available: available(forecast.precipitation_sum_mm),
      note: "Provider model forecast; not an observed measurement.",
    },
    {
      key: "forecast_probability",
      label: "Maximum probability",
      value: formatMeasurement(forecast.max_probability_percent, 0, "%"),
      available: available(forecast.max_probability_percent),
    },
    {
      key: "forecast_temperature_min",
      label: "Minimum temperature",
      value: formatMeasurement(forecast.temperature_min_c, 1, "°C"),
      available: available(forecast.temperature_min_c),
    },
    {
      key: "forecast_temperature_max",
      label: "Maximum temperature",
      value: formatMeasurement(forecast.temperature_max_c, 1, "°C"),
      available: available(forecast.temperature_max_c),
    },
    {
      key: "forecast_wind",
      label: "Maximum wind speed",
      value: formatMeasurement(forecast.max_wind_speed_kmh, 1, "km/h"),
      available: available(forecast.max_wind_speed_kmh),
    },
  ];
}

/** Forecast rows, or an empty list when the provider returned no window. */
export function weatherForecastRows(context: WeatherContext): WeatherRow[] {
  return context.forecast ? forecastRows(context.forecast) : [];
}

export function weatherStatusLabel(context: WeatherContext): string {
  if (context.status === "unavailable") {
    return "Unavailable";
  }
  if (context.freshness === "current") {
    return "Available · current";
  }
  if (context.freshness === "stale") {
    return "Available · stale";
  }
  return "Available · freshness unavailable";
}

export function weatherFreshnessExplanation(context: WeatherContext): string {
  if (context.status === "unavailable") {
    return "No provider response is available. No weather values are substituted.";
  }
  if (context.freshness === "stale") {
    return `The provider response is older than the ${context.stale_after_minutes}-minute freshness window. Treat it as historical context, not current conditions.`;
  }
  if (context.freshness === "unavailable") {
    return "The backend could not establish provider freshness for this response.";
  }
  return `The provider response is inside the ${context.stale_after_minutes}-minute freshness window.`;
}

const CACHE_STATUS_LABELS: Record<string, string> = {
  hit: "Cache hit",
  miss: "Cache miss",
  bypass: "Cache bypass",
};

function formatAge(seconds: number | null | undefined): string {
  if (typeof seconds !== "number" || !Number.isFinite(seconds)) {
    return "age not reported";
  }
  if (seconds < 60) {
    return `${Math.max(0, Math.round(seconds))} s old`;
  }
  return `${Math.round(seconds / 60)} min old`;
}

export function weatherCacheSummary(context: WeatherContext): string {
  const cache = context.cache;
  if (!cache) {
    return "Cache metadata not reported.";
  }
  return `${CACHE_STATUS_LABELS[cache.status] ?? cache.status} · ${formatAge(
    cache.age_seconds,
  )} · ${cache.ttl_seconds} s TTL`;
}

export function weatherUnavailableReasonLabel(
  reason: WeatherContext["reason"],
): string {
  switch (reason) {
    case "disabled":
      return "The provider adapter is disabled for this backend.";
    case "timeout":
      return "The provider did not answer before the adapter timeout.";
    case "rate_limited":
      return "The weather provider rate-limited requests.";
    case "provider_error":
      return "The provider returned an error.";
    case "invalid_response":
      return "The provider response was not valid for this contract.";
    default:
      return "The provider did not return a usable response.";
  }
}

/**
 * Format a retry interval in whole seconds into human-readable text without
 * fabricating intervals when none was provided.
 */
export function formatRetryDuration(
  seconds: number | null | undefined,
): string | null {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds <= 0) {
    return null;
  }
  const whole = Math.ceil(seconds);
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  const secs = whole % 60;
  const parts: string[] = [];
  if (hours > 0) {
    parts.push(`${hours} ${hours === 1 ? "hour" : "hours"}`);
  }
  if (minutes > 0) {
    parts.push(`${minutes} ${minutes === 1 ? "minute" : "minutes"}`);
  }
  if (secs > 0 && hours === 0) {
    parts.push(`${secs} ${secs === 1 ? "second" : "seconds"}`);
  }
  return parts.join(" ") || "1 second";
}

export interface WeatherUnavailableDetails {
  title: string;
  message: string;
  detail: string;
  isRateLimited: boolean;
  retryAfterSeconds: number | null;
  retryDurationLabel: string | null;
}

export function describeWeatherUnavailable(
  context: Pick<
    WeatherContext,
    "status" | "reason" | "message" | "retry_after_seconds"
  >,
  activeCooldownSeconds: number | null = null,
): WeatherUnavailableDetails | null {
  if (context.status !== "unavailable") {
    return null;
  }
  const isRateLimited = context.reason === "rate_limited";
  const effectiveSeconds =
    activeCooldownSeconds && activeCooldownSeconds > 0
      ? activeCooldownSeconds
      : context.retry_after_seconds ?? null;
  const duration = formatRetryDuration(effectiveSeconds);
  const reasonLine = weatherUnavailableReasonLabel(context.reason);
  const retrySentence = isRateLimited
    ? duration
      ? ` Wait ${duration} before retrying to avoid repeated rate-limit rejections.`
      : " Wait before retrying to avoid repeated rate-limit rejections."
    : "";
  return {
    title: isRateLimited
      ? "Weather provider rate-limited"
      : "Weather context unavailable",
    message: context.message || reasonLine,
    detail: `${reasonLine}${retrySentence} Missing rainfall and forecast values stay explicitly unavailable and are never fabricated.`,
    isRateLimited,
    retryAfterSeconds: effectiveSeconds,
    retryDurationLabel: duration,
  };
}

export function validWeatherTarget(
  latitude: number | null | undefined,
  longitude: number | null | undefined,
): boolean {
  return (
    typeof latitude === "number" &&
    typeof longitude === "number" &&
    Number.isFinite(latitude) &&
    Number.isFinite(longitude) &&
    Math.abs(latitude) <= 90 &&
    Math.abs(longitude) <= 180
  );
}

function parseCoordinate(value: string | null): number | null {
  if (value === null || !value.trim()) {
    return null;
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

/**
 * Read a requested point from `?lat=&lon=`. Invalid or partial pairs return
 * null so the page can fall back to a loaded event instead of requesting a
 * guessed location.
 */
export function weatherTargetFromQuery(
  query: URLSearchParams,
): WeatherTarget | null {
  const latitude = parseCoordinate(query.get("lat"));
  const longitude = parseCoordinate(query.get("lon"));
  if (!validWeatherTarget(latitude, longitude)) {
    return null;
  }
  return { latitude: latitude as number, longitude: longitude as number };
}

export function withWeatherTarget(
  query: URLSearchParams,
  target: WeatherTarget | null,
): URLSearchParams {
  const next = new URLSearchParams(query);
  if (!target || !validWeatherTarget(target.latitude, target.longitude)) {
    next.delete("lat");
    next.delete("lon");
    return next;
  }
  next.set("lat", target.latitude.toFixed(4));
  next.set("lon", target.longitude.toFixed(4));
  return next;
}

export function weatherTargetLabel(target: WeatherTarget): string {
  return formatCoordinate(target.latitude, target.longitude);
}

export function weatherTargetPrecise(target: WeatherTarget): string {
  return `${target.latitude.toFixed(4)}, ${target.longitude.toFixed(
    4,
  )} (WGS84)`;
}

export function weatherCurrentTimestamp(
  context: WeatherContext,
): string | null {
  return context.current?.time ?? null;
}
