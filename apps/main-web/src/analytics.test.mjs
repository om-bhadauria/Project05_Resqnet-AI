import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";
import { NOW, makeEvent, makeProviderSource } from "./test/fixtures.mjs";

const ui = await loadTestModule();
const { analytics } = ui;

function event(overrides = {}) {
  return makeEvent(overrides);
}

function incident(overrides = {}) {
  return {
    id: "inc-1",
    category: "flood",
    summary: "Water across the road",
    location: {
      label: "Approximate area",
      latitude: 12.9,
      longitude: 77.5,
      precision: "approximate",
      precision_meters: 1000,
    },
    observed_at: "2026-10-30T06:00:00Z",
    reported_at: "2026-10-30T06:05:00Z",
    observed_status: "active",
    estimated_risk: "elevated",
    verification_status: "unverified",
    is_demo: false,
    data_classification: "operational",
    ...overrides,
  };
}

test("time windows resolve presets and inclusive custom dates", () => {
  const day = analytics.resolveTimeWindow("24h", "", "", NOW);
  assert.equal(day.fromMs, NOW - 24 * 60 * 60 * 1000);
  assert.equal(day.toMs, NOW);
  assert.equal(day.label, "Last 24 hours");
  assert.equal(day.invalid, false);

  const all = analytics.resolveTimeWindow("all", "", "", NOW);
  assert.equal(all.fromMs, null);
  assert.equal(all.toMs, null);
  assert.equal(all.label, "All loaded records");

  const custom = analytics.resolveTimeWindow(
    "custom",
    "2026-10-01",
    "2026-10-31",
    NOW,
  );
  assert.equal(custom.fromMs, Date.parse("2026-10-01T00:00:00Z"));
  assert.equal(custom.toMs, Date.parse("2026-10-31T23:59:59.999Z"));
  assert.equal(custom.label, "1 Oct 2026 – 31 Oct 2026");

  const reversed = analytics.resolveTimeWindow(
    "custom",
    "2026-10-31",
    "2026-10-01",
    NOW,
  );
  assert.equal(reversed.invalid, true);
  assert.equal(analytics.isInTimeWindow(NOW, reversed), false);

  const noDates = analytics.resolveTimeWindow("custom", "", "", NOW);
  assert.equal(noDates.preset, "all");
});

test("official analytics filters use event time, hazard, and provider", () => {
  const events = [
    event({
      id: "flood-gdacs",
      occurrence_at: "2026-10-29T08:00:00Z",
      sources: [
        makeProviderSource({ provider_id: "gdacs", provider_name: "GDACS" }),
      ],
    }),
    event({
      id: "quake-usgs",
      hazard: "earthquake",
      hazard_label: "Earthquake",
      occurrence_at: "2026-10-20T08:00:00Z",
      sources: [
        makeProviderSource({ provider_id: "usgs", provider_name: "USGS" }),
      ],
    }),
    event({
      id: "no-provider",
      occurrence_at: "2026-10-29T10:00:00Z",
      sources: [],
    }),
  ];
  const window = analytics.resolveTimeWindow("7d", "", "", NOW);

  assert.deepEqual(
    analytics
      .filterAnalyticsEvents(events, {
        window,
        hazard: "all",
        provider: "all",
      })
      .map((item) => item.id),
    ["flood-gdacs", "no-provider"],
  );
  assert.deepEqual(
    analytics
      .filterAnalyticsEvents(events, {
        window,
        hazard: "earthquake",
        provider: "all",
      })
      .map((item) => item.id),
    [],
  );
  assert.deepEqual(
    analytics
      .filterAnalyticsEvents(events, {
        window: analytics.resolveTimeWindow("all", "", "", NOW),
        hazard: "all",
        provider: "usgs",
      })
      .map((item) => item.id),
    ["quake-usgs"],
  );
  assert.deepEqual(
    analytics
      .filterAnalyticsEvents(events, {
        window: analytics.resolveTimeWindow("all", "", "", NOW),
        hazard: "all",
        provider: analytics.NO_PROVIDER_KEY,
      })
      .map((item) => item.id),
    ["no-provider"],
  );
});

test("hazard, severity, and quadrant distributions cover every filtered event", () => {
  const events = [
    event({
      id: "a",
      hazard: "flood",
      hazard_label: "Flood",
      source_severity: "Orange",
      location: { label: "North-east", latitude: 10, longitude: 10 },
    }),
    event({
      id: "b",
      hazard: "flood",
      hazard_label: "Flood",
      source_severity: "orange",
      location: { label: "South-west", latitude: -10, longitude: -10 },
    }),
    event({
      id: "c",
      hazard: "wildfire",
      hazard_label: "Wildfire",
      source_severity: null,
      location: { label: "Unknown", latitude: null, longitude: null },
    }),
  ];

  const hazards = analytics.hazardDistribution(events);
  assert.equal(analytics.sumDistribution(hazards), 3);
  assert.equal(hazards[0].label, "Flood");
  assert.equal(hazards[0].count, 2);
  assert.equal(hazards[0].share, 2 / 3);

  const severities = analytics.severityDistribution(events);
  assert.equal(analytics.sumDistribution(severities), 3);
  const orange = severities.find((entry) => entry.key === "orange");
  assert.equal(orange.count, 2);
  const notReported = severities.find(
    (entry) => entry.key === "not_reported",
  );
  assert.equal(notReported.count, 1);

  const quadrants = analytics.quadrantDistribution(events);
  assert.equal(analytics.sumDistribution(quadrants), 3);
  assert.equal(
    quadrants.find((entry) => entry.key === "NE").count,
    1,
  );
  assert.equal(
    quadrants.find((entry) => entry.key === "SW").count,
    1,
  );
  assert.equal(
    quadrants.find((entry) => entry.key === "not_reported").count,
    1,
  );
});

test("provider distribution counts multi-provider events once per provider", () => {
  const events = [
    event({
      id: "multi",
      sources: [
        makeProviderSource({ provider_id: "gdacs", provider_name: "GDACS" }),
        makeProviderSource({ provider_id: "eonet", provider_name: "EONET" }),
      ],
    }),
    event({
      id: "single",
      sources: [
        makeProviderSource({ provider_id: "gdacs", provider_name: "GDACS" }),
      ],
    }),
  ];
  const entries = analytics.providerDistribution(events);
  assert.equal(entries.find((entry) => entry.key === "gdacs").count, 2);
  assert.equal(entries.find((entry) => entry.key === "eonet").count, 1);
  assert.equal(analytics.sumDistribution(entries), 3);
  assert.equal(entries.find((entry) => entry.key === "gdacs").share, 1);
});

test("event trend fills zero buckets and keeps undated records separate", () => {
  const events = [
    event({ id: "d1", occurrence_at: "2026-10-01T02:00:00Z" }),
    event({ id: "d2", occurrence_at: "2026-10-03T02:00:00Z" }),
    event({ id: "nodate", occurrence_at: null, first_detected_at: null }),
  ];
  const window = analytics.resolveTimeWindow("all", "", "", NOW);
  const trend = analytics.buildEventTrend(events, window);

  assert.equal(trend.granularity, "day");
  assert.equal(trend.buckets.length, 3);
  assert.deepEqual(
    trend.buckets.map((bucket) => bucket.count),
    [1, 0, 1],
  );
  assert.equal(trend.undated, 1);

  const filtered = analytics.buildEventTrend(
    events,
    analytics.resolveTimeWindow(
      "custom",
      "2026-10-01",
      "2026-10-02",
      NOW,
    ),
  );
  assert.equal(analytics.sumDistribution(
    filtered.buckets.map((bucket) => ({
      key: bucket.key,
      label: bucket.label,
      count: bucket.count,
      share: 0,
    })),
  ), 1);

  const empty = analytics.buildEventTrend([], window);
  assert.deepEqual(empty.buckets, []);
  assert.equal(empty.undated, 0);
});

test("public incident analytics stay separate and filter by observed time", () => {
  const incidents = [
    incident({ id: "i1", category: "flood" }),
    incident({
      id: "i2",
      category: "urban_waterlogging",
      observed_at: "2026-09-01T06:00:00Z",
      verification_status: "verified",
      estimated_risk: "high",
      observed_status: "resolved",
      is_demo: true,
      data_classification: "demo",
      location: {
        label: "Coarse area",
        latitude: null,
        longitude: null,
        precision: "unavailable",
        precision_meters: null,
      },
    }),
  ];
  const recent = analytics.filterAnalyticsIncidents(
    incidents,
    analytics.resolveTimeWindow("7d", "", "", NOW),
  );
  assert.deepEqual(recent.map((item) => item.id), ["i1"]);

  const summary = analytics.summarizeAnalyticsIncidents(incidents);
  assert.equal(summary.total, 2);
  assert.equal(summary.operational, 1);
  assert.equal(summary.demo, 1);
  assert.equal(summary.active, 1);
  assert.equal(summary.awaitingReview, 1);
  assert.equal(summary.withCoordinates, 1);

  const categories = analytics.incidentCategoryDistribution(incidents);
  assert.equal(analytics.sumDistribution(categories), 2);
  const verification = analytics.incidentVerificationDistribution(incidents);
  assert.equal(analytics.sumDistribution(verification), 2);
  const risks = analytics.incidentRiskDistribution(incidents);
  assert.equal(analytics.sumDistribution(risks), 2);
  const observed = analytics.incidentObservedDistribution(incidents);
  assert.equal(analytics.sumDistribution(observed), 2);
  const modes = analytics.incidentModeDistribution(incidents);
  assert.equal(analytics.sumDistribution(modes), 2);
});

test("analytics definitions state denominators and never merge record classes", () => {
  const ids = analytics.ANALYTICS_DEFINITIONS.map((entry) => entry.id);
  assert.ok(ids.includes("event-hazard"));
  assert.ok(ids.includes("incident-category"));
  const incidentDefinition = analytics.ANALYTICS_DEFINITIONS.find(
    (entry) => entry.id === "incident-category",
  );
  assert.match(incidentDefinition.definition, /never combined/);
});
