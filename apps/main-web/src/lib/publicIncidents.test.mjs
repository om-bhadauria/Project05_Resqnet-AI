import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "../test/harness.mjs";

const ui = await loadTestModule();
const publicHelpers = ui.publicIncidents;

function record(overrides = {}) {
  return {
    id: "10000000-0000-4000-8000-000000000003",
    category: "flood",
    summary:
      "Unverified flood report. Exact location and free-text details are withheld from the public feed.",
    location: {
      label: "Approximate area — flood report",
      latitude: 12.97,
      longitude: 77.6,
      precision: "coarse",
      precision_meters: 1100,
    },
    observed_at: "2026-10-27T06:20:00Z",
    reported_at: "2026-10-27T06:25:00Z",
    observed_status: "reported",
    estimated_risk: "lower",
    verification_status: "unverified",
    is_demo: true,
    data_classification: "demo",
    ...overrides,
  };
}

const operational = record({
  id: "20000000-0000-4000-8000-000000000009",
  category: "urban_waterlogging",
  summary: "Water is pooling across the underpass after heavy rain.",
  location: {
    label: "Approximate area — underpass",
    latitude: null,
    longitude: null,
    precision: "unavailable",
    precision_meters: null,
  },
  observed_status: "active",
  estimated_risk: "high",
  verification_status: "verified",
  is_demo: false,
  data_classification: "operational",
});

test("default filters keep every public record", () => {
  const records = [record(), operational];
  assert.deepEqual(
    publicHelpers
      .filterPublicIncidents(records, publicHelpers.EMPTY_PUBLIC_FILTERS)
      .map((item) => item.id),
    records.map((item) => item.id),
  );
});

test("search matches summary, location, category label and incident id", () => {
  const records = [record(), operational];
  const search = (query) =>
    publicHelpers
      .filterPublicIncidents(records, {
        ...publicHelpers.EMPTY_PUBLIC_FILTERS,
        search: query,
      })
      .map((item) => item.id);

  assert.deepEqual(search("underpass"), [operational.id]);
  assert.deepEqual(search("urban waterlogging"), [operational.id]);
  assert.deepEqual(search("FLOOD"), [record().id]);
  assert.deepEqual(search("20000000"), [operational.id]);
  assert.deepEqual(search("nothing matches"), []);
});

test("state filters narrow verification, observed status, risk and record mode", () => {
  const records = [record(), operational];
  const only = (patch) =>
    publicHelpers
      .filterPublicIncidents(records, {
        ...publicHelpers.EMPTY_PUBLIC_FILTERS,
        ...patch,
      })
      .map((item) => item.id);

  assert.deepEqual(only({ verification: "verified" }), [operational.id]);
  assert.deepEqual(only({ observed: "reported" }), [record().id]);
  assert.deepEqual(only({ risk: "high" }), [operational.id]);
  assert.deepEqual(only({ mode: "demo" }), [record().id]);
  assert.deepEqual(only({ mode: "operational" }), [operational.id]);
});

test("summary counts are derived only from the fetched records", () => {
  const summary = publicHelpers.summarizePublicIncidents([
    record(),
    operational,
    record({ id: "third", verification_status: "under_review" }),
  ]);

  assert.deepEqual(summary, {
    total: 3,
    operational: 1,
    demo: 2,
    awaitingReview: 2,
    active: 1,
  });
});

test("location labels never claim more precision than the API publishes", () => {
  assert.equal(
    publicHelpers.locationPrecisionLabel(record()),
    "Coarse area · ±1.1 km",
  );
  assert.equal(
    publicHelpers.locationPrecisionLabel(
      record({
        location: {
          label: "Approximate area",
          latitude: 12.9,
          longitude: 77.5,
          precision: "approximate",
          precision_meters: 110,
        },
      }),
    ),
    "Approximate area · ±110 m",
  );
  assert.equal(
    publicHelpers.locationPrecisionLabel(operational),
    "Location precision unavailable",
  );
  assert.equal(publicHelpers.formatPrecisionMeters(1500), "±1.5 km");
  assert.equal(publicHelpers.formatPrecisionMeters(12000), "±12 km");
  assert.equal(publicHelpers.formatPrecisionMeters(0), null);
  assert.equal(publicHelpers.formatPrecisionMeters(null), null);
});

test("missing published coordinates are shown as unavailable", () => {
  assert.equal(publicHelpers.hasPublishedCoordinates(operational), false);
  assert.equal(publicHelpers.publicCoordinateLabel(operational), "Not published");
  assert.equal(publicHelpers.hasPublishedCoordinates(record()), true);
  assert.match(publicHelpers.publicCoordinateLabel(record()), /12\.97/);
});

test("record mode and short id helpers keep the public row readable", () => {
  assert.equal(publicHelpers.recordModeOf(record()), "demo");
  assert.equal(publicHelpers.recordModeLabel(record()), "Demo fixture");
  assert.equal(publicHelpers.recordModeLabel(operational), "Operational");
  assert.equal(
    publicHelpers.shortIncidentId("10000000-0000-4000-8000-000000000003"),
    "10000000",
  );
  assert.equal(publicHelpers.shortIncidentId("abc"), "abc");
});

test("formatRescueSummaryMetrics renders honest redacted summary or unavailable fallback", () => {
  const unavailable = publicHelpers.formatRescueSummaryMetrics(null);
  assert.equal(unavailable.activeTasks, "Unavailable");
  assert.equal(unavailable.unitsStatus, "Unavailable");

  const ready = publicHelpers.formatRescueSummaryMetrics({
    total_tasks: 5,
    active_tasks: 2,
    completed_tasks: 3,
    cancelled_tasks: 0,
    rejected_tasks: 0,
    tasks_by_status: { assigned: 2, completed: 3 },
    tasks_by_priority: { high: 3, medium: 2 },
    teams_total: 4,
    teams_available: 2,
    teams_assigned: 2,
    teams_unavailable: 0,
    active_incident_count: 2,
    demo_tasks: 3,
    operational_tasks: 2,
    computed_at: "2026-12-06T18:00:00Z",
    disclaimer: "Read-only summary",
  });
  assert.equal(ready.activeTasks, "2");
  assert.equal(ready.completedTasks, "3");
  assert.equal(ready.unitsStatus, "2 available / 2 assigned (4 total)");
  assert.equal(ready.classificationNote, "2 operational · 3 demo");
});

test("formatRescueSummaryMetrics guards malformed arrays and missing numeric fields without fabricating zeros", () => {
  const malformedArray = publicHelpers.formatRescueSummaryMetrics([]);
  assert.equal(malformedArray.activeTasks, "Unavailable");
  assert.equal(malformedArray.completedTasks, "Unavailable");
  assert.equal(malformedArray.unitsStatus, "Unavailable");
  assert.equal(malformedArray.coordinatedIncidents, "Unavailable");

  const partial = publicHelpers.formatRescueSummaryMetrics({
    active_tasks: Number.NaN,
    completed_tasks: -1,
    teams_available: undefined,
    teams_assigned: 0,
    teams_total: 0,
    active_incident_count: null,
    operational_tasks: 2,
    demo_tasks: undefined,
    computed_at: null,
  });
  assert.equal(partial.activeTasks, "Unavailable");
  assert.equal(partial.completedTasks, "Unavailable");
  assert.equal(partial.unitsStatus, "Unavailable");
  assert.equal(partial.coordinatedIncidents, "Unavailable");
  assert.equal(partial.classificationNote, "Task breakdown unavailable");
  assert.equal(partial.computedAtLabel, "Unavailable");
});
