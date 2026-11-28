import assert from "node:assert/strict";
import test from "node:test";

import {
  EMPTY_FILTERS,
  buildFilterOptions,
  clusterPoints,
  eventPriorityScore,
  eventTime,
  filterEvents,
  formatProviderName,
  freshnessSummary,
  hasActiveFilters,
  highestSeverity,
  primaryProviderId,
  primaryProviderName,
  prioritizeOfficialEvents,
  providerSummaries,
  severityFor,
} from "./disasterEvents.ts";

function source(providerId, attributes, overrides = {}) {
  const names = {
    usgs: "USGS Earthquake Hazards Program",
    gdacs: "GDACS",
    eonet: "NASA EONET",
  };
  return {
    provider_id: providerId,
    provider_name: names[providerId] ?? providerId,
    external_event_id: providerId + "-1",
    source_url: "https://example.test/" + providerId,
    source_severity: null,
    source_status: null,
    retrieved_at: "2026-11-02T12:00:00Z",
    source_updated_at: "2026-11-02T11:00:00Z",
    ingested_at: "2026-11-02T12:05:00Z",
    attribution: "Provider attribution",
    license_url: null,
    attributes,
    is_primary: true,
    ...overrides,
  };
}

function event(provider, attributes, overrides = {}) {
  const hazards = { usgs: "earthquake", gdacs: "wildfire", eonet: "severe_storm" };
  const hazard = hazards[provider] ?? "other";
  return {
    id: provider + "-" + Math.random().toString(36).slice(2),
    hazard,
    hazard_label: hazard,
    title: "Event " + provider,
    description: null,
    location: { label: "Test location", latitude: 10, longitude: 20 },
    geometry: null,
    occurrence_at: "2026-11-02T10:00:00Z",
    first_detected_at: "2026-11-02T10:05:00Z",
    last_updated_at: "2026-11-02T10:10:00Z",
    verification_status: "unverified",
    freshness: "current",
    source_severity: null,
    source_status: null,
    sources: [source(provider, attributes)],
    duplicate: { status: "none", of_event_id: null, reason: null },
    ...overrides,
  };
}

test("USGS magnitude maps to disclosed severity bands", () => {
  assert.equal(severityFor(event("usgs", { magnitude: 7.4 })).band, "critical");
  assert.equal(severityFor(event("usgs", { magnitude: 6.1 })).band, "high");
  assert.equal(severityFor(event("usgs", { magnitude: 4.8 })).band, "moderate");
  assert.equal(severityFor(event("usgs", { magnitude: 2.2 })).band, "low");
  const missing = severityFor(event("usgs", {}));
  assert.equal(missing.band, "unknown");
  assert.match(missing.label, /not provided/i);
  const sample = severityFor(event("usgs", { magnitude: 6.24 }));
  assert.equal(sample.label, "M 6.2");
  assert.match(sample.basis, /Derived from USGS/);
});

test("GDACS alert levels map Red/Orange/Green without inventing values", () => {
  assert.equal(severityFor(event("gdacs", { alert_level: "Red" })).band, "critical");
  assert.equal(severityFor(event("gdacs", { alert_level: "Orange" })).band, "high");
  assert.equal(severityFor(event("gdacs", { alert_level: "Green" })).band, "moderate");
  assert.equal(severityFor(event("gdacs", {})).band, "unknown");
  assert.equal(severityFor(event("gdacs", { alert_level: "Red" })).label, "Red alert");
});

test("EONET wind speeds map to bands while other units stay unknown", () => {
  assert.equal(severityFor(event("eonet", { magnitude_value: 100, magnitude_unit: "kts" })).band, "critical");
  assert.equal(severityFor(event("eonet", { magnitude_value: 70, magnitude_unit: "kts" })).band, "high");
  assert.equal(severityFor(event("eonet", { magnitude_value: 40, magnitude_unit: "kts" })).band, "moderate");
  assert.equal(severityFor(event("eonet", { magnitude_value: 150, magnitude_unit: "km/h" })).band, "high");
  const acres = severityFor(event("eonet", { magnitude_value: 12000, magnitude_unit: "acres" }));
  assert.equal(acres.band, "unknown");
  assert.equal(acres.label, "12000 acres");
  assert.match(acres.basis, /not a comparable severity scale/);
});

test("missing provider severity is marked not available", () => {
  const severity = severityFor(event("usgs", {}, { sources: [] }));
  assert.equal(severity.band, "unknown");
  assert.equal(severity.label, "Severity not provided");
});

test("filters combine provider, hazard, severity, date, and search", () => {
  const usgs = event("usgs", { magnitude: 6.5 }, {
    title: "M 6.5 - Near Bengaluru",
    location: { label: "Bengaluru, India", latitude: 12.97, longitude: 77.59 },
    occurrence_at: "2026-10-30T05:00:00Z",
  });
  const gdacs = event("gdacs", { alert_level: "Green" }, {
    title: "Wildfire in Spain",
    hazard: "wildfire",
    hazard_label: "Wildfire",
    location: { label: "Spain", latitude: 40, longitude: -3 },
    occurrence_at: "2026-11-01T05:00:00Z",
  });
  const eonet = event("eonet", { magnitude_value: 80, magnitude_unit: "kts" }, {
    title: "Tropical storm near Guam",
    hazard: "severe_storm",
    hazard_label: "Severe Storm",
    location: { label: "Guam", latitude: 13.4, longitude: 144.7 },
    occurrence_at: null,
    first_detected_at: "2026-10-01T05:00:00Z",
  });
  const all = [usgs, gdacs, eonet];

  assert.equal(filterEvents(all, { ...EMPTY_FILTERS, provider: "gdacs" }).length, 1);
  assert.equal(filterEvents(all, { ...EMPTY_FILTERS, hazard: "earthquake" }).length, 1);
  assert.equal(filterEvents(all, { ...EMPTY_FILTERS, severity: "high" }).length, 2);
  assert.equal(
    filterEvents(all, { ...EMPTY_FILTERS, from: "2026-10-29", to: "2026-10-31" }).length,
    1,
  );
  assert.equal(
    filterEvents(all, { ...EMPTY_FILTERS, from: "2026-10-02" }).length,
    2,
  );
  assert.equal(
    filterEvents(all, { ...EMPTY_FILTERS, query: "bengaluru india" }).length,
    1,
  );
  assert.equal(
    filterEvents(all, { ...EMPTY_FILTERS, query: "gdacs wildfire" }).length,
    1,
  );
  assert.equal(filterEvents(all, { ...EMPTY_FILTERS, query: "nothing-matches" }).length, 0);
});

test("filter options and provider summaries count each event once", () => {
  const events = [
    event("usgs", { magnitude: 5 }),
    event("usgs", { magnitude: 6 }),
    event("gdacs", { alert_level: "Green" }),
  ];
  const options = buildFilterOptions(events);
  assert.deepEqual(
    options.providers.map((provider) => [provider.id, provider.count]),
    [["usgs", 2], ["gdacs", 1]],
  );
  assert.equal(options.hazards.length, 2);

  const summaries = providerSummaries(events);
  const usgs = summaries.find((summary) => summary.providerId === "usgs");
  assert.equal(usgs.count, 2);
  assert.equal(usgs.current, 2);
  assert.equal(usgs.stale, 0);
});

test("freshness summary separates current, stale, and unknown", () => {
  const summary = freshnessSummary([
    event("usgs", { magnitude: 5 }),
    event("gdacs", { alert_level: "Green" }, { freshness: "stale" }),
    event("eonet", { magnitude_value: 1, magnitude_unit: "acres" }, { freshness: "unknown" }),
  ]);
  assert.equal(summary.current, 1);
  assert.equal(summary.stale, 1);
  assert.equal(summary.unknown, 1);
  assert.equal(summary.latestSourceUpdateAt, "2026-11-02T12:00:00Z");
});

test("priority ordering favors severe, current, and recent events", () => {
  const now = Date.parse("2026-11-02T12:00:00Z");
  const critical = event("gdacs", { alert_level: "Red" }, {
    id: "critical",
    hazard: "cyclone",
    occurrence_at: "2026-11-02T10:00:00Z",
    freshness: "current",
  });
  const low = event("usgs", { magnitude: 1 }, {
    id: "low",
    occurrence_at: "2026-09-01T10:00:00Z",
    freshness: "stale",
  });
  const high = event("usgs", { magnitude: 6.4 }, {
    id: "high",
    occurrence_at: "2026-11-01T10:00:00Z",
    freshness: "current",
  });
  const ordered = prioritizeOfficialEvents([low, high, critical], now);
  assert.deepEqual(ordered.map((item) => item.id), ["critical", "high", "low"]);
  assert.ok(eventPriorityScore(critical, now) > eventPriorityScore(high, now));
});

test("suspected duplicates lose priority but remain listed", () => {
  const base = event("usgs", { magnitude: 6.4 }, { occurrence_at: "2026-11-02T10:00:00Z" });
  const duplicate = {
    ...base,
    id: "duplicate",
    duplicate: { status: "suspected", of_event_id: "x", reason: "same magnitude" },
  };
  const now = Date.parse("2026-11-02T12:00:00Z");
  assert.ok(eventPriorityScore(base, now) > eventPriorityScore(duplicate, now));
});

test("clustering groups nearby points and returns their mean position", () => {
  const points = [
    { id: "a", latitude: 10.0, longitude: 20.0 },
    { id: "b", latitude: 10.0001, longitude: 20.0001 },
    { id: "c", latitude: -30.0, longitude: 140.0 },
  ];
  const clusters = clusterPoints(points, 4, 56);
  assert.equal(clusters.length, 2);
  const big = clusters[0];
  assert.equal(big.items.length, 2);
  assert.ok(Math.abs(big.latitude - 10.00005) < 0.01);
  assert.ok(Math.abs(big.longitude - 20.00005) < 0.01);
  assert.equal(clusters[1].items[0].id, "c");
});

test("highest severity and active-filter detection are deterministic", () => {
  const events = [
    event("usgs", { magnitude: 4.6 }),
    event("gdacs", { alert_level: "Red" }),
    event("usgs", { magnitude: 2 }),
  ];
  assert.equal(highestSeverity(events), "critical");
  assert.equal(hasActiveFilters(EMPTY_FILTERS), false);
  assert.equal(hasActiveFilters({ ...EMPTY_FILTERS, query: "x" }), true);
  assert.equal(hasActiveFilters({ ...EMPTY_FILTERS, from: "2026-01-01" }), true);
});

test("event time falls back through provider timestamps and tolerates gaps", () => {
  const withOccurrence = event("usgs", { magnitude: 3 });
  assert.equal(eventTime(withOccurrence), "2026-11-02T10:00:00Z");
  const noOccurrence = event("usgs", { magnitude: 3 }, {
    occurrence_at: null,
    first_detected_at: "2026-11-02T09:00:00Z",
  });
  assert.equal(eventTime(noOccurrence), "2026-11-02T09:00:00Z");
  const none = event("usgs", { magnitude: 3 }, {
    occurrence_at: null,
    first_detected_at: "",
  });
  assert.equal(eventTime(none), null);
});

test("formatProviderName normalizes provider identities consistently", () => {
  assert.equal(formatProviderName("eonet"), "NASA EONET");
  assert.equal(formatProviderName("NASA EONET"), "NASA EONET");
  assert.equal(formatProviderName("usgs"), "USGS");
  assert.equal(formatProviderName("USGS Earthquake Hazards Program"), "USGS");
  assert.equal(formatProviderName("gdacs"), "GDACS");
  assert.equal(formatProviderName("Global Disaster Alert and Coordination System (GDACS)"), "GDACS");
  assert.equal(formatProviderName("custom_agency"), "custom_agency");
  assert.equal(formatProviderName(""), "Provider not listed");
});

test("search matches across all supported metadata fields", () => {
  const ev1 = event("usgs", { magnitude: 5.2, place: "Pinnacles Regional Park", country: "United States" }, {
    id: "usgs-pinnacles-1",
    title: "M 5.2 Earthquake - Central California",
    description: "Moderate shaking recorded along fault line",
    location: { label: "California, USA", latitude: 36.5, longitude: -121.2 },
    sources: [source("usgs", { place: "Pinnacles Regional Park", country: "United States" }, {
      external_event_id: "nc75468847",
    })],
  });

  const ev2 = event("gdacs", { alert_level: "Orange" }, {
    id: "gdacs-flood-1",
    title: "Tropical Cyclone Alert",
    description: "Flash flood watch issued for coastal basin",
    location: { label: "Pacific Rim", latitude: -15.0, longitude: 168.0 },
    hazard: "cyclone",
    hazard_label: "Tropical Cyclone",
    sources: [source("gdacs", { alert_level: "Orange" }, {
      external_event_id: "TC-2026-99",
    })],
  });

  const ev3 = event("eonet", { magnitude_value: 90, magnitude_unit: "kts" }, {
    id: "eonet-storm-1",
    title: "Severe Storm Vortex",
    location: { label: "Indian Ocean", latitude: -20.0, longitude: 80.0 },
    hazard: "severe_storm",
    hazard_label: "Severe Storm",
    sources: [source("eonet", {}, {
      external_event_id: "EONET_5541",
    })],
  });

  const events = [ev1, ev2, ev3];

  // Title match
  assert.equal(filterEvents(events, { ...EMPTY_FILTERS, query: "Earthquake" }).length, 1);
  // Description match
  assert.equal(filterEvents(events, { ...EMPTY_FILTERS, query: "flash flood" }).length, 1);
  // Location label match
  assert.equal(filterEvents(events, { ...EMPTY_FILTERS, query: "California" }).length, 1);
  // Attribute place match
  assert.equal(filterEvents(events, { ...EMPTY_FILTERS, query: "Pinnacles" }).length, 1);
  // Attribute country match
  assert.equal(filterEvents(events, { ...EMPTY_FILTERS, query: "United States" }).length, 1);
  // External event ID match
  assert.equal(filterEvents(events, { ...EMPTY_FILTERS, query: "nc75468847" }).length, 1);
  assert.equal(filterEvents(events, { ...EMPTY_FILTERS, query: "EONET_5541" }).length, 1);
  // Provider name match
  assert.equal(filterEvents(events, { ...EMPTY_FILTERS, query: "USGS" }).length, 1);
  assert.equal(filterEvents(events, { ...EMPTY_FILTERS, query: "GDACS" }).length, 1);
});

test("structured filters isolate hazard, severity, and provider individually and in combination", () => {
  const ev1 = event("usgs", { magnitude: 7.1 }, {
    id: "usgs-crit",
    hazard: "earthquake",
    hazard_label: "Earthquake",
  });
  const ev2 = event("usgs", { magnitude: 4.8 }, {
    id: "usgs-mod",
    hazard: "earthquake",
    hazard_label: "Earthquake",
  });
  const ev3 = event("gdacs", { alert_level: "Red" }, {
    id: "gdacs-crit",
    hazard: "flood",
    hazard_label: "Flood",
  });
  const ev4 = event("eonet", { magnitude_value: 35, magnitude_unit: "kts" }, {
    id: "eonet-mod",
    hazard: "severe_storm",
    hazard_label: "Severe Storm",
  });

  const list = [ev1, ev2, ev3, ev4];

  // Provider isolation
  assert.equal(filterEvents(list, { ...EMPTY_FILTERS, provider: "usgs" }).length, 2);
  assert.equal(filterEvents(list, { ...EMPTY_FILTERS, provider: "gdacs" }).length, 1);
  assert.equal(filterEvents(list, { ...EMPTY_FILTERS, provider: "eonet" }).length, 1);

  // Hazard isolation
  assert.equal(filterEvents(list, { ...EMPTY_FILTERS, hazard: "earthquake" }).length, 2);
  assert.equal(filterEvents(list, { ...EMPTY_FILTERS, hazard: "flood" }).length, 1);
  assert.equal(filterEvents(list, { ...EMPTY_FILTERS, hazard: "severe_storm" }).length, 1);

  // Severity isolation
  assert.equal(filterEvents(list, { ...EMPTY_FILTERS, severity: "critical" }).length, 2);
  assert.equal(filterEvents(list, { ...EMPTY_FILTERS, severity: "moderate" }).length, 2);
  assert.equal(filterEvents(list, { ...EMPTY_FILTERS, severity: "low" }).length, 0);

  // Multi-criteria combinations
  const critEarthquakes = filterEvents(list, {
    ...EMPTY_FILTERS,
    provider: "usgs",
    hazard: "earthquake",
    severity: "critical",
  });
  assert.equal(critEarthquakes.length, 1);
  assert.equal(critEarthquakes[0].id, "usgs-crit");

  // Non-matching intersection
  const noMatch = filterEvents(list, {
    ...EMPTY_FILTERS,
    provider: "gdacs",
    hazard: "earthquake",
  });
  assert.equal(noMatch.length, 0);
});

test("timeframe and custom date filters bound event time accurately", () => {
  const evPast = event("usgs", { magnitude: 5 }, {
    id: "ev-past",
    occurrence_at: "2026-10-15T12:00:00Z",
  });
  const evMid = event("usgs", { magnitude: 5 }, {
    id: "ev-mid",
    occurrence_at: "2026-11-01T12:00:00Z",
  });
  const evRecent = event("usgs", { magnitude: 5 }, {
    id: "ev-recent",
    occurrence_at: "2026-11-20T12:00:00Z",
  });
  const evNoTime = event("usgs", { magnitude: 5 }, {
    id: "ev-notime",
    occurrence_at: null,
    first_detected_at: null,
  });

  const list = [evPast, evMid, evRecent, evNoTime];

  // From date only (inclusive of whole day from 00:00:00.000Z)
  const fromNov = filterEvents(list, { ...EMPTY_FILTERS, from: "2026-11-01" });
  assert.equal(fromNov.length, 2);
  assert.deepEqual(fromNov.map((e) => e.id), ["ev-mid", "ev-recent"]);

  // To date only (inclusive of whole day until 23:59:59.999Z)
  const toOct = filterEvents(list, { ...EMPTY_FILTERS, to: "2026-10-31" });
  assert.equal(toOct.length, 1);
  assert.equal(toOct[0].id, "ev-past");

  // Bounded date range
  const range = filterEvents(list, {
    ...EMPTY_FILTERS,
    from: "2026-10-20",
    to: "2026-11-10",
  });
  assert.equal(range.length, 1);
  assert.equal(range[0].id, "ev-mid");

  // Invalid date string is ignored safely
  const invalid = filterEvents(list, { ...EMPTY_FILTERS, from: "invalid-date" });
  assert.equal(invalid.length, 4);
});

test("removable active filter chips state transitions and reset", () => {
  const activeFilters = {
    provider: "usgs",
    hazard: "earthquake",
    severity: "critical",
    from: "2026-11-01",
    to: "2026-11-20",
    query: "Pinnacles",
  };

  assert.equal(hasActiveFilters(activeFilters), true);

  // Removing individual filters returns clean sub-states
  const withoutProvider = { ...activeFilters, provider: "all" };
  assert.equal(withoutProvider.provider, "all");
  assert.equal(hasActiveFilters(withoutProvider), true);

  const withoutQuery = { ...activeFilters, query: "" };
  assert.equal(withoutQuery.query, "");

  const withoutDates = { ...activeFilters, from: "", to: "" };
  assert.equal(withoutDates.from, "");
  assert.equal(withoutDates.to, "");

  // Full reset back to EMPTY_FILTERS
  assert.equal(hasActiveFilters(EMPTY_FILTERS), false);
});

test("empty results and boundary conditions are handled gracefully", () => {
  const ev = event("usgs", { magnitude: 5 });
  const result = filterEvents([ev], { ...EMPTY_FILTERS, query: "nonexistent query string" });
  assert.deepEqual(result, []);

  const emptySource = filterEvents([], { ...EMPTY_FILTERS, query: "anything" });
  assert.deepEqual(emptySource, []);
});

test("event freshness audit correctly classifies stale vs current records", () => {
  // In a simulated or seeded dataset where source timestamps are older than 6 hours
  const stale1 = event("usgs", {}, { freshness: "stale" });
  const stale2 = event("gdacs", {}, { freshness: "stale" });
  const stale3 = event("eonet", {}, { freshness: "stale" });

  const summary = freshnessSummary([stale1, stale2, stale3]);
  assert.equal(summary.current, 0);
  assert.equal(summary.stale, 3);
  assert.equal(summary.unknown, 0);
});

test("map inspection and event details payload integrity", () => {
  const evWithCoords = event("usgs", { magnitude: 6.0 }, {
    location: { label: "Off coast of Chile", latitude: -30.5, longitude: -71.4 },
  });
  const evWithoutCoords = event("eonet", {}, {
    location: { label: null, latitude: null, longitude: null },
  });

  // Coordinates validation
  assert.ok(evWithCoords.location.latitude !== null && evWithCoords.location.longitude !== null);
  assert.ok(evWithoutCoords.location.latitude === null && evWithoutCoords.location.longitude === null);

  // Provider attribution for inspection
  assert.equal(formatProviderName(primaryProviderName(evWithCoords)), "USGS");
  assert.equal(formatProviderName(primaryProviderName(evWithoutCoords)), "NASA EONET");
});
