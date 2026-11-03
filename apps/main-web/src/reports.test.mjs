import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";
import { NOW, makeEvent, makeProviderSource } from "./test/fixtures.mjs";

const ui = await loadTestModule();
const { analytics, reports } = ui;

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

const ALL_WINDOW = analytics.resolveTimeWindow("all", "", "", NOW);

test("event reports filter by search, hazard, provider, verification, and time", () => {
  const events = [
    makeEvent({
      id: "evt-flood",
      occurrence_at: "2026-10-29T08:00:00Z",
      verification_status: "verified",
      sources: [
        makeProviderSource({ provider_id: "gdacs", provider_name: "GDACS" }),
      ],
    }),
    makeEvent({
      id: "evt-quake",
      hazard: "earthquake",
      hazard_label: "Earthquake",
      title: "Ridge quake",
      occurrence_at: "2026-01-01T08:00:00Z",
      verification_status: "unverified",
      sources: [
        makeProviderSource({
          provider_id: "usgs",
          provider_name: "USGS",
          external_event_id: "us7000",
        }),
      ],
    }),
  ];

  assert.deepEqual(
    reports
      .filterEventReports(
        events,
        {
          ...reports.EMPTY_EVENT_REPORT_FILTERS,
          search: "ridge",
        },
        ALL_WINDOW,
      )
      .map((item) => item.id),
    ["evt-quake"],
  );
  assert.deepEqual(
    reports
      .filterEventReports(
        events,
        { ...reports.EMPTY_EVENT_REPORT_FILTERS, hazard: "earthquake" },
        ALL_WINDOW,
      )
      .map((item) => item.id),
    ["evt-quake"],
  );
  assert.deepEqual(
    reports
      .filterEventReports(
        events,
        { ...reports.EMPTY_EVENT_REPORT_FILTERS, provider: "gdacs" },
        ALL_WINDOW,
      )
      .map((item) => item.id),
    ["evt-flood"],
  );
  assert.deepEqual(
    reports
      .filterEventReports(
        events,
        { ...reports.EMPTY_EVENT_REPORT_FILTERS, verification: "verified" },
        ALL_WINDOW,
      )
      .map((item) => item.id),
    ["evt-flood"],
  );
  assert.deepEqual(
    reports
      .filterEventReports(
        events,
        reports.EMPTY_EVENT_REPORT_FILTERS,
        analytics.resolveTimeWindow("7d", "", "", NOW),
      )
      .map((item) => item.id),
    ["evt-flood"],
  );
});

test("incident reports filter only public projection fields", () => {
  const incidents = [
    incident(),
    incident({
      id: "inc-2",
      category: "urban_waterlogging",
      summary: "Standing water near market",
      observed_at: "2026-09-01T06:00:00Z",
      verification_status: "verified",
      observed_status: "resolved",
      estimated_risk: "lower",
      is_demo: true,
      data_classification: "demo",
    }),
  ];

  assert.deepEqual(
    reports
      .filterIncidentReports(
        incidents,
        { ...reports.EMPTY_INCIDENT_REPORT_FILTERS, search: "market" },
        ALL_WINDOW,
      )
      .map((item) => item.id),
    ["inc-2"],
  );
  assert.deepEqual(
    reports
      .filterIncidentReports(
        incidents,
        { ...reports.EMPTY_INCIDENT_REPORT_FILTERS, mode: "demo" },
        ALL_WINDOW,
      )
      .map((item) => item.id),
    ["inc-2"],
  );
  assert.deepEqual(
    reports
      .filterIncidentReports(
        incidents,
        { ...reports.EMPTY_INCIDENT_REPORT_FILTERS, risk: "elevated" },
        ALL_WINDOW,
      )
      .map((item) => item.id),
    ["inc-1"],
  );
  assert.deepEqual(
    reports
      .filterIncidentReports(
        incidents,
        reports.EMPTY_INCIDENT_REPORT_FILTERS,
        analytics.resolveTimeWindow("7d", "", "", NOW),
      )
      .map((item) => item.id),
    ["inc-1"],
  );
});

test("event CSV uses a fixed public column set and escapes formula prefixes", () => {
  const csv = reports.buildEventsCsv([
    makeEvent({
      id: "evt-1",
      title: '=HYPERLINK("https://example.test")',
      location: { label: "Test Basin", latitude: -12.5, longitude: 77.5 },
    }),
  ]);

  assert.equal(
    csv.split("\r\n")[0],
    reports.OFFICIAL_EVENT_CSV_COLUMNS.map((column) => `"${column}"`).join(","),
  );
  assert.ok(csv.includes("\"'=HYPERLINK(\"\"https://example.test\"\")\""));
  assert.ok(csv.includes('"-12.5"'));
  assert.ok(csv.includes('"77.5"'));
  assert.ok(!csv.toLowerCase().includes("reporter"));
  assert.ok(!csv.toLowerCase().includes("organization"));
});

test("incident CSV contains only the public projection fields", () => {
  const csv = reports.buildIncidentsCsv([incident()]);
  const header = csv.split("\r\n")[0];
  assert.equal(
    header,
    reports.PUBLIC_INCIDENT_CSV_COLUMNS.map((column) => `"${column}"`).join(","),
  );
  for (const forbidden of [
    "description",
    "reporter",
    "organization",
    "evidence",
    "source_url",
  ]) {
    assert.ok(!header.includes(forbidden), `${forbidden} must not be exported`);
  }
  assert.ok(csv.includes('"Approximate area"'));
  assert.ok(csv.includes('"1000"'));
});

test("report filenames and observed spans are derived from real timestamps", () => {
  assert.equal(
    reports.reportFilename("events", "2026-11-03T12:00:00.000Z"),
    "resqnet-official-events-2026-11-03.csv",
  );
  assert.equal(
    reports.reportFilename("incidents", "2026-11-03T12:00:00.000Z"),
    "resqnet-public-incidents-2026-11-03.csv",
  );

  const span = reports.reportTimeSpan([
    Date.parse("2026-10-01T00:00:00Z"),
    Date.parse("2026-10-31T00:00:00Z"),
    null,
  ]);
  assert.equal(span.label, "1 Oct 2026 – 31 Oct 2026");
  assert.equal(span.undated, 1);

  const empty = reports.reportTimeSpan([]);
  assert.equal(empty.label, "No dated records");
});
