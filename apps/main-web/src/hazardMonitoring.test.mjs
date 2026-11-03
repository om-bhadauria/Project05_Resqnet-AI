import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";
import { makeEvent, makeProviderSource } from "./test/fixtures.mjs";

const ui = await loadTestModule();
const { hazardMonitoring } = ui;

function earthquake(overrides = {}, attributes = {}) {
  return makeEvent({
    id: "evt-quake",
    hazard: "earthquake",
    hazard_label: "Earthquake",
    title: "Earthquake near Ridge",
    location: { label: "Ridge", latitude: 35.2, longitude: 139.1 },
    freshness: "current",
    sources: [
      makeProviderSource({
        provider_id: "usgs",
        provider_name: "USGS",
        external_event_id: "us7000",
        source_severity: null,
        attributes,
      }),
    ],
    ...overrides,
  });
}

function alertEvent(overrides = {}, attributes = {}) {
  return makeEvent({
    hazard: "cyclone",
    hazard_label: "Cyclone",
    title: "Tropical cyclone offshore",
    sources: [
      makeProviderSource({
        provider_id: "gdacs",
        provider_name: "GDACS",
        external_event_id: "GDACS-1",
        attributes,
      }),
    ],
    ...overrides,
  });
}

test("module definitions request only the existing taxonomy values", () => {
  assert.deepEqual(
    hazardMonitoring.HAZARD_MODULES.earthquake.hazardIds,
    ["earthquake"],
  );
  assert.deepEqual(
    hazardMonitoring.HAZARD_MODULES.cyclone.hazardIds,
    ["cyclone", "tropical_storm"],
  );
  assert.deepEqual(
    hazardMonitoring.HAZARD_MODULES.wildfire.hazardIds,
    ["wildfire"],
  );
});

test("earthquake metrics read provider magnitude and depth", () => {
  const event = earthquake(
    {},
    { magnitude: 6.1, depth_km: 12.3, magnitude_type: "mw", tsunami: false },
  );
  assert.equal(hazardMonitoring.earthquakeMagnitude(event), 6.1);
  assert.equal(hazardMonitoring.earthquakeDepthKm(event), 12.3);
  assert.equal(
    hazardMonitoring.hazardRowMetricLine(event, "earthquake"),
    "M 6.1 · Depth 12.3 km",
  );

  const rows = hazardMonitoring.hazardMetricRows(event, "earthquake");
  const byKey = Object.fromEntries(rows.map((row) => [row.key, row.value]));
  assert.equal(byKey.magnitude, "6.1");
  assert.equal(byKey.depth_km, "12.3 km");
  assert.equal(byKey.magnitude_type, "mw");
  assert.equal(byKey.tsunami, "No");
});

test("missing magnitude and depth are never defaulted", () => {
  const event = earthquake();
  assert.equal(hazardMonitoring.earthquakeMagnitude(event), null);
  assert.equal(hazardMonitoring.earthquakeDepthKm(event), null);
  assert.equal(
    hazardMonitoring.hazardRowMetricLine(event, "earthquake"),
    null,
  );

  const withMagnitude = earthquake({}, { magnitude: 4.2 });
  assert.equal(
    hazardMonitoring.hazardRowMetricLine(withMagnitude, "earthquake"),
    "M 4.2 · Depth not reported by provider",
  );
});

test("magnitude bands filter records and report unknown magnitudes separately", () => {
  const major = earthquake({ id: "major" }, { magnitude: 5.2, depth_km: 9 });
  const moderate = earthquake(
    { id: "moderate" },
    { magnitude: 3.4, depth_km: 9 },
  );
  const minor = earthquake({ id: "minor" }, { magnitude: 1.2, depth_km: 9 });
  const unknown = earthquake({ id: "unknown" });
  const events = [major, moderate, minor, unknown];

  assert.deepEqual(
    events
      .filter((event) =>
        hazardMonitoring.matchesHazardSeverity(event, "earthquake", "major"),
      )
      .map((event) => event.id),
    ["major"],
  );
  assert.deepEqual(
    events
      .filter((event) =>
        hazardMonitoring.matchesHazardSeverity(
          event,
          "earthquake",
          "moderate",
        ),
      )
      .map((event) => event.id),
    ["moderate"],
  );
  assert.deepEqual(
    events
      .filter((event) =>
        hazardMonitoring.matchesHazardSeverity(event, "earthquake", "unknown"),
      )
      .map((event) => event.id),
    ["unknown"],
  );

  const options = hazardMonitoring.hazardSeverityOptions("earthquake", events);
  assert.deepEqual(
    options.map((option) => [option.value, option.count]),
    [
      ["all", 4],
      ["major", 1],
      ["moderate", 1],
      ["minor", 1],
      ["unknown", 1],
    ],
  );
});

test("metric coverage counts loaded provider values without a percentage claim", () => {
  const events = [
    earthquake({ id: "a" }, { magnitude: 4.5, depth_km: 10 }),
    earthquake({ id: "b" }, { magnitude: 2.1 }),
    earthquake({ id: "c" }),
  ];
  const coverage = hazardMonitoring.hazardMetricCoverage(
    events,
    "earthquake",
  );
  const byKey = Object.fromEntries(coverage.map((row) => [row.key, row]));
  assert.deepEqual(byKey.magnitude, {
    key: "magnitude",
    label: "Magnitude",
    count: 2,
    total: 3,
  });
  assert.deepEqual(byKey.depth_km, {
    key: "depth_km",
    label: "Depth",
    count: 1,
    total: 3,
  });
});

test("largest-magnitude sorting puts missing magnitudes last", () => {
  const events = [
    earthquake({ id: "small" }, { magnitude: 1.1 }),
    earthquake({ id: "missing" }),
    earthquake({ id: "large" }, { magnitude: 6.4 }),
  ];
  assert.deepEqual(
    hazardMonitoring
      .sortHazardEvents(events, "earthquake", "magnitude_desc")
      .map((event) => event.id),
    ["large", "small", "missing"],
  );
});

test("provider alert levels filter and preserve unmapped values", () => {
  const red = alertEvent({ id: "red" }, { alert_level: "Red" });
  const orange = alertEvent({ id: "orange" }, {});
  orange.source_severity = "Orange";
  const green = alertEvent({ id: "green" }, { alert_level: "green" });
  const other = alertEvent({ id: "other" }, { alert_level: "Purple" });
  const numericOnly = alertEvent({ id: "numeric" }, { severity_value: 42 });
  const unknown = alertEvent({ id: "unknown" }, {});
  const events = [red, orange, green, other, numericOnly, unknown];

  assert.equal(
    hazardMonitoring.providerAlertLevel(red)?.normalized,
    "red",
  );
  assert.equal(
    hazardMonitoring.providerAlertLevel(orange)?.normalized,
    "orange",
  );
  assert.equal(hazardMonitoring.providerAlertLevel(other)?.normalized, null);

  const ids = (filter) =>
    events
      .filter((event) =>
        hazardMonitoring.matchesHazardSeverity(event, "cyclone", filter),
      )
      .map((event) => event.id);

  assert.deepEqual(ids("red"), ["red"]);
  assert.deepEqual(ids("orange"), ["orange"]);
  assert.deepEqual(ids("green"), ["green"]);
  assert.deepEqual(ids("other"), ["other", "numeric"]);
  assert.deepEqual(ids("unknown"), ["unknown"]);

  const options = hazardMonitoring.hazardSeverityOptions("cyclone", events);
  assert.deepEqual(
    options.map((option) => [option.value, option.count]),
    [
      ["all", 6],
      ["red", 1],
      ["orange", 1],
      ["green", 1],
      ["other", 2],
      ["unknown", 1],
    ],
  );
});

test("alert sorting orders red, orange, green, then unmapped levels", () => {
  const events = [
    alertEvent({ id: "green" }, { alert_level: "Green" }),
    alertEvent({ id: "red" }, { alert_level: "Red" }),
    alertEvent({ id: "orange" }, { alert_level: "Orange" }),
    alertEvent({ id: "other" }, { alert_level: "Purple" }),
  ];
  assert.deepEqual(
    hazardMonitoring
      .sortHazardEvents(events, "wildfire", "alert_desc")
      .map((event) => event.id),
    ["red", "orange", "green", "other"],
  );
});

test("cyclone tracks are unavailable unless stored geometry or attributes exist", () => {
  const point = alertEvent({}, { alert_level: "Red" });
  assert.equal(
    hazardMonitoring.cycloneTrackAvailability(point).available,
    false,
  );
  assert.match(
    hazardMonitoring.cycloneTrackAvailability(point).detail,
    /does not draw or predict a cyclone path/,
  );

  const line = alertEvent(
    { geometry: { type: "LineString", coordinates: [] } },
    { alert_level: "Red" },
  );
  assert.equal(
    hazardMonitoring.cycloneTrackAvailability(line).available,
    true,
  );

  const attributed = alertEvent({}, { forecast_track: "provider value" });
  assert.equal(
    hazardMonitoring.cycloneTrackAvailability(attributed).available,
    true,
  );
});

test("wildfire footprints never claim RESQNET hotspot detection", () => {
  const point = alertEvent(
    {
      hazard: "wildfire",
      hazard_label: "Wildfire",
      title: "Forest fire",
      geometry: null,
    },
    { alert_level: "Green" },
  );
  const unavailable = hazardMonitoring.wildfireFootprintAvailability(point);
  assert.equal(unavailable.available, false);
  assert.match(unavailable.detail, /No satellite hotspot/);

  const polygon = alertEvent(
    {
      hazard: "wildfire",
      geometry: { type: "Polygon", coordinates: [] },
    },
    {},
  );
  const stored = hazardMonitoring.wildfireFootprintAvailability(polygon);
  assert.equal(stored.available, true);
  assert.match(stored.detail, /not a RESQNET satellite hotspot detection/);
});

test("earthquake workspaces expose capability availability as null", () => {
  const event = earthquake({}, { magnitude: 4.1 });
  assert.equal(
    hazardMonitoring.hazardCapabilityAvailability(event, "earthquake"),
    null,
  );
});
