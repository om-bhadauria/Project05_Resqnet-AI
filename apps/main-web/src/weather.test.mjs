import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";

const ui = await loadTestModule();
const { weather } = ui;

function makeContext(overrides = {}) {
  const base = {
    status: "available",
    reason: null,
    message: "Weather context is available from provider model data.",
    location: { latitude: 28.6139, longitude: 77.209 },
    units: { precipitation: "mm", probability: "percent" },
    current: {
      time: "2026-11-03T03:30:00Z",
      precipitation_mm: 1.2,
      rain_mm: 1.1,
      showers_mm: 0.1,
      temperature_c: 24.6,
      apparent_temperature_c: 25.1,
      relative_humidity_percent: 63,
      wind_speed_kmh: 12.4,
      wind_gusts_kmh: 21.8,
      wind_direction_deg: 135,
      weather_code: 2,
      cloud_cover_percent: 40,
      data_kind: "model_current",
      note: "Provider model current conditions; not a rain-gauge observation.",
    },
    forecast: {
      start: "2026-11-03T04:00:00Z",
      end: "2026-11-03T10:00:00Z",
      precipitation_sum_mm: 2.4,
      max_probability_percent: 55,
      temperature_min_c: 22.1,
      temperature_max_c: 28.4,
      max_wind_speed_kmh: 16.2,
      data_kind: "model_forecast",
      note: "Provider model forecast; not an observed rainfall measurement.",
    },
    retrieved_at: "2026-11-03T03:44:27Z",
    freshness: "current",
    stale_after_minutes: 60,
    retry_after_seconds: null,
    cache: {
      status: "miss",
      cached_at: "2026-11-03T03:44:27Z",
      ttl_seconds: 60,
      age_seconds: 4,
      key_precision_decimals: 3,
    },
    provenance: {
      provider: "open_meteo",
      provider_url: "https://open-meteo.com/",
      attribution: "Weather data by Open-Meteo.com",
      license: "CC BY 4.0",
      retrieval: "backend_adapter",
      is_demo: false,
    },
    limitations: [
      "Weather values are model-derived context from the configured provider, not rain-gauge observations.",
    ],
  };
  const context = {
    ...base,
    ...overrides,
  };
  if (overrides.current) {
    context.current = { ...base.current, ...overrides.current };
  }
  if (overrides.forecast) {
    context.forecast = { ...base.forecast, ...overrides.forecast };
  }
  if (overrides.cache) {
    context.cache = { ...base.cache, ...overrides.cache };
  }
  return context;
}

test("WMO weather codes translate known values and label unknown codes", () => {
  assert.equal(weather.weatherCodeLabel(0), "Clear sky");
  assert.equal(weather.weatherCodeLabel(95), "Thunderstorm");
  assert.equal(weather.weatherCodeLabel(42), "WMO weather code 42 (unmapped)");
  assert.equal(
    weather.weatherCodeLabel(null),
    "Not reported by provider",
  );
});

test("wind bearings map to a 16-point compass without inventing a value", () => {
  assert.equal(weather.compassDirection(0), "N");
  assert.equal(weather.compassDirection(90), "E");
  assert.equal(weather.compassDirection(225), "SW");
  assert.equal(weather.compassDirection(360), "N");
  assert.equal(weather.compassDirection(null), null);
});

test("measurements never turn a missing provider value into zero", () => {
  assert.equal(weather.formatMeasurement(24.6, 1, "°C"), "24.6 °C");
  assert.equal(weather.formatMeasurement(0, 1, "mm"), "0.0 mm");
  assert.equal(
    weather.formatMeasurement(null, 1, "mm"),
    "Not reported by provider",
  );
  assert.equal(
    weather.formatMeasurement(undefined, 0, "%"),
    "Not reported by provider",
  );
});

test("current rows expose real conditions and flag absent provider fields", () => {
  const context = makeContext({
    current: { wind_direction_deg: null, relative_humidity_percent: null },
  });
  const rows = weather.weatherCurrentRows(context);
  const byKey = Object.fromEntries(rows.map((row) => [row.key, row]));

  assert.equal(byKey.temperature.value, "24.6 °C");
  assert.equal(byKey.temperature.available, true);
  assert.equal(byKey.wind_speed.value, "12.4 km/h");
  assert.equal(byKey.wind_gusts.value, "21.8 km/h");
  assert.equal(byKey.precipitation.value, "1.2 mm");
  assert.equal(byKey.conditions.value, "Partly cloudy");
  assert.equal(byKey.wind_direction.available, false);
  assert.equal(byKey.wind_direction.value, "Not reported by provider");
  assert.equal(byKey.humidity.available, false);
  assert.equal(byKey.humidity.value, "Not reported by provider");
});

test("an old response without temperature or wind still renders honestly", () => {
  const context = makeContext({
    current: {
      temperature_c: undefined,
      apparent_temperature_c: undefined,
      relative_humidity_percent: undefined,
      wind_speed_kmh: undefined,
      wind_gusts_kmh: undefined,
      wind_direction_deg: undefined,
      weather_code: undefined,
      cloud_cover_percent: undefined,
    },
  });
  const rows = weather.weatherCurrentRows(context);
  const temperature = rows.find((row) => row.key === "temperature");
  const wind = rows.find((row) => row.key === "wind_speed");
  assert.equal(temperature.available, false);
  assert.equal(temperature.value, "Not reported by provider");
  assert.equal(wind.available, false);
});

test("forecast rows are shown only when the provider returned a forecast", () => {
  assert.deepEqual(weather.weatherForecastRows(makeContext({ forecast: null })), []);

  const rows = weather.weatherForecastRows(makeContext());
  const byKey = Object.fromEntries(rows.map((row) => [row.key, row]));
  assert.equal(byKey.forecast_precipitation.value, "2.4 mm");
  assert.equal(byKey.forecast_probability.value, "55 %");
  assert.equal(byKey.forecast_temperature_min.value, "22.1 °C");
  assert.equal(byKey.forecast_temperature_max.value, "28.4 °C");
  assert.equal(byKey.forecast_wind.value, "16.2 km/h");
  assert.match(byKey.forecast_window.value, /03 Nov 2026/);
});

test("freshness, status, and cache copy state the provider window", () => {
  assert.equal(
    weather.weatherStatusLabel(makeContext()),
    "Available · current",
  );
  assert.equal(
    weather.weatherStatusLabel(makeContext({ freshness: "stale" })),
    "Available · stale",
  );
  assert.match(
    weather.weatherFreshnessExplanation(makeContext()),
    /60-minute freshness window/,
  );
  assert.match(
    weather.weatherFreshnessExplanation(makeContext({ freshness: "stale" })),
    /historical context/,
  );
  assert.match(weather.weatherCacheSummary(makeContext()), /Cache miss/);
  assert.match(weather.weatherCacheSummary(makeContext()), /60 s TTL/);
  assert.equal(
    weather.weatherCacheSummary(makeContext({ cache: null })),
    "Cache metadata not reported.",
  );
});

test("unavailable responses name the failure without substituting values", () => {
  const context = makeContext({
    status: "unavailable",
    reason: "timeout",
    freshness: "unavailable",
    current: null,
    forecast: null,
  });
  assert.equal(weather.weatherStatusLabel(context), "Unavailable");
  assert.match(
    weather.weatherUnavailableReasonLabel(context.reason),
    /timeout/,
  );
  assert.match(
    weather.weatherFreshnessExplanation(context),
    /No weather values are substituted/,
  );
  assert.deepEqual(weather.weatherCurrentRows(context), []);
});

test("weather targets come only from a complete valid coordinate pair", () => {
  assert.deepEqual(
    weather.weatherTargetFromQuery(
      new URLSearchParams("lat=15.1&lon=80.5"),
    ),
    { latitude: 15.1, longitude: 80.5 },
  );
  assert.equal(
    weather.weatherTargetFromQuery(new URLSearchParams("lat=15.1")),
    null,
  );
  assert.equal(
    weather.weatherTargetFromQuery(
      new URLSearchParams("lat=999&lon=80.5"),
    ),
    null,
  );
  assert.equal(weather.validWeatherTarget(90, 180), true);
  assert.equal(weather.validWeatherTarget(90.1, 0), false);
});

test("selecting a target writes rounded coordinates into the query", () => {
  const query = weather.withWeatherTarget(
    new URLSearchParams("panel=open"),
    { latitude: 15.123456, longitude: 80.987654 },
  );
  assert.equal(query.get("lat"), "15.1235");
  assert.equal(query.get("lon"), "80.9877");
  assert.equal(query.get("panel"), "open");

  const cleared = weather.withWeatherTarget(query, null);
  assert.equal(cleared.get("lat"), null);
  assert.equal(cleared.get("lon"), null);
  assert.equal(cleared.get("panel"), "open");
});
