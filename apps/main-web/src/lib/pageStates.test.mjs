import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "../test/harness.mjs";

const ui = await loadTestModule();
const {
  api,
  pageStates,
  weather,
  floodIntelligence,
  hospitals,
  resources,
} = ui;

test("resolveDirectoryState distinguishes all 8 operational UI states cleanly", () => {
  const loading = pageStates.resolveDirectoryState({
    entityPlural: "medical facilities",
    isLoading: true,
    totalCount: 0,
    visibleCount: 0,
    error: null,
    emptyRecordsMessage: "No facilities.",
  });
  assert.equal(loading?.kind, "loading");

  const unsigned = pageStates.resolveDirectoryState({
    entityPlural: "organization emergency resources",
    isLoading: false,
    totalCount: 0,
    visibleCount: 0,
    error: null,
    requiresAuth: true,
    signedIn: false,
    hasOrganization: false,
    authorizedRole: false,
    emptyRecordsMessage: "Empty.",
  });
  assert.equal(unsigned?.kind, "auth");

  const missingOrg = pageStates.resolveDirectoryState({
    entityPlural: "organization emergency resources",
    isLoading: false,
    totalCount: 0,
    visibleCount: 0,
    error: null,
    requiresAuth: true,
    signedIn: true,
    hasOrganization: false,
    authorizedRole: true,
    emptyRecordsMessage: "Empty.",
  });
  assert.equal(missingOrg?.kind, "organization");

  const denied = pageStates.resolveDirectoryState({
    entityPlural: "organization emergency resources",
    isLoading: false,
    totalCount: 0,
    visibleCount: 0,
    error: null,
    requiresAuth: true,
    signedIn: true,
    hasOrganization: true,
    authorizedRole: false,
    emptyRecordsMessage: "Empty.",
  });
  assert.equal(denied?.kind, "permission");

  const apiErr = pageStates.resolveDirectoryState({
    entityPlural: "shelters and safe zones",
    isLoading: false,
    totalCount: 0,
    visibleCount: 0,
    error: api.classifyApiError(new api.ApiError("network", "Connection failed.")),
    emptyRecordsMessage: "No shelters.",
  });
  assert.equal(apiErr?.kind, "network");

  const emptyRecords = pageStates.resolveDirectoryState({
    entityPlural: "public incidents",
    isLoading: false,
    totalCount: 0,
    visibleCount: 0,
    error: null,
    emptyRecordsMessage: "The API returned an empty public incident list.",
  });
  assert.equal(emptyRecords?.kind, "empty_records");

  const noVerified = pageStates.resolveDirectoryState({
    entityPlural: "medical facilities",
    isLoading: false,
    totalCount: 2,
    visibleCount: 0,
    verifiedCount: 0,
    error: null,
    emptyRecordsMessage: "No facilities.",
  });
  assert.equal(noVerified?.kind, "no_verified");

  const filtered = pageStates.resolveDirectoryState({
    entityPlural: "medical facilities",
    isLoading: false,
    totalCount: 2,
    visibleCount: 0,
    verifiedCount: 2,
    error: null,
    emptyRecordsMessage: "No facilities.",
  });
  assert.equal(filtered?.kind, "empty_filtered");

  const ready = pageStates.resolveDirectoryState({
    entityPlural: "medical facilities",
    isLoading: false,
    totalCount: 2,
    visibleCount: 1,
    verifiedCount: 2,
    error: null,
    emptyRecordsMessage: "No facilities.",
  });
  assert.equal(ready, null);
});

test("classifyApiError classifies 401, 403, 429, and missing org errors cleanly", () => {
  assert.equal(
    api.classifyApiError(new api.ApiError("http", "Auth required.", { status: 401 })).kind,
    "auth",
  );
  assert.equal(
    api.classifyApiError(new api.ApiError("http", "Forbidden.", { status: 403 })).kind,
    "permission",
  );
  const rl = api.classifyApiError(
    new api.ApiError("http", "Too many requests.", { status: 429, retryAfterSeconds: 45 }),
  );
  assert.equal(rl.kind, "rate_limited");
  assert.equal(rl.retryAfterSeconds, 45);
  assert.equal(
    api.classifyApiError(new api.ApiError("http", "Missing organization context.")).kind,
    "organization",
  );
});

test("unknown capacity and unknown stock remain distinct from zero", () => {
  assert.equal(hospitals.formatBedMetric(null), "Unknown");
  assert.equal(hospitals.formatBedMetric(0), "0");
  assert.equal(resources.formatResourceQuantity(null, "litres"), "Unknown");
  assert.equal(resources.formatResourceQuantity(0, "litres"), "0 litres");
});

test("weather rate_limited unavailable state surfaces human-readable retry duration without fabricating rainfall", () => {
  assert.equal(weather.formatRetryDuration(45), "45 seconds");
  assert.equal(weather.formatRetryDuration(90), "1 minute 30 seconds");
  assert.equal(weather.formatRetryDuration(120), "2 minutes");

  const details = weather.describeWeatherUnavailable({
    status: "unavailable",
    reason: "rate_limited",
    message: "Open-Meteo quota limit hit.",
    retry_after_seconds: 90,
  });
  assert.ok(details);
  assert.equal(details.isRateLimited, true);
  assert.equal(details.retryDurationLabel, "1 minute 30 seconds");
  assert.match(details.detail, /1 minute 30 seconds/);
  assert.match(details.detail, /never fabricated/i);

  const floodNotice = floodIntelligence.extractFloodWeatherUnavailable({
    weather_inputs: {
      status: "unavailable",
      freshness: "unavailable",
      provider: "open_meteo",
      observation_at: null,
      retrieved_at: null,
      forecast_window_start: null,
      forecast_window_end: null,
      current_precipitation_mm: null,
      recent_24h_precipitation_mm: null,
      peak_hourly_intensity_mmh: null,
      forecast_6h_precipitation_mm: null,
      forecast_12h_precipitation_mm: null,
      forecast_max_probability_percent: null,
      temperature_c: null,
      relative_humidity_percent: null,
      weather_code: null,
      cache_status: null,
      external_keyed_provider_status: "unconfigured",
      unavailable_reason: "rate_limited",
      retry_after_seconds: 75,
    },
    limitations: ["Weather data unavailable (rate_limited); rainfall factors omitted."],
  });
  assert.ok(floodNotice);
  assert.equal(floodNotice.isRateLimited, true);
  assert.equal(floodNotice.retryDurationLabel, "1 minute 15 seconds");
  assert.equal(floodIntelligence.formatRainMm(null), "Unavailable");
});

test("resolveDirectoryState separates showcase/offline and unfetched states from empty collections", () => {
  const showcaseState = pageStates.resolveDirectoryState({
    entityPlural: "medical facilities",
    isLoading: false,
    totalCount: 0,
    visibleCount: 0,
    error: null,
    showcase: true,
    hasLoaded: false,
    emptyRecordsMessage: "No medical facilities.",
  });
  assert.equal(showcaseState?.kind, "showcase");
  assert.equal(showcaseState?.panelKind, "offline");

  const offlineState = pageStates.resolveDirectoryState({
    entityPlural: "shelters and safe zones",
    isLoading: false,
    totalCount: 0,
    visibleCount: 0,
    error: null,
    offline: true,
    hasLoaded: false,
    offlineDetail: "Backend probe failed.",
    emptyRecordsMessage: "No shelters.",
  });
  assert.equal(offlineState?.kind, "network");
  assert.equal(offlineState?.panelKind, "offline");
  assert.match(offlineState?.message ?? "", /Backend probe failed/);

  const unloadedState = pageStates.resolveDirectoryState({
    entityPlural: "shelters and safe zones",
    isLoading: false,
    totalCount: 0,
    visibleCount: 0,
    error: null,
    hasLoaded: false,
    emptyRecordsMessage: "No shelters.",
  });
  assert.equal(unloadedState?.kind, "network");

  const genuineEmpty = pageStates.resolveDirectoryState({
    entityPlural: "shelters and safe zones",
    isLoading: false,
    totalCount: 0,
    visibleCount: 0,
    error: null,
    hasLoaded: true,
    emptyRecordsMessage: "No verified public shelters.",
  });
  assert.equal(genuineEmpty?.kind, "empty_records");
  assert.match(genuineEmpty?.detail ?? "", /empty collection/i);
});
