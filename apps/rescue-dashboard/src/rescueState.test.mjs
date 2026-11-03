import assert from "node:assert/strict";
import test from "node:test";

import {
  MAP_LAYERS,
  buildKpis,
  displayLabel,
  eventCoordinates,
  fitView,
  incidentCoordinates,
  isRescueEligible,
  prioritizeIncidents,
  projectMercator,
  readError,
  shortId,
  unprojectMercator,
  viewportBBox,
} from "./rescueState.ts";

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

test("rescue eligibility accepts only reviewed incident states", () => {
  assert.equal(isRescueEligible("corroborated"), true);
  assert.equal(isRescueEligible("verified"), true);
  assert.equal(isRescueEligible("unverified"), false);
  assert.equal(isRescueEligible("under_review"), false);
  assert.equal(isRescueEligible("rejected"), false);
  assert.equal(isRescueEligible("unknown"), false);
});

test("display labels preserve values and replace separators", () => {
  assert.equal(displayLabel("under_review"), "under review");
  assert.equal(displayLabel("verified"), "verified");
  assert.equal(displayLabel(""), "");
});

test("short identifiers are bounded without changing short values", () => {
  assert.equal(shortId("123456789"), "123456789");
  assert.equal(shortId("123456789012"), "123456789012");
  assert.equal(shortId("1234567890123"), "12345678…0123");
});

test("401 responses keep the server message and add sign-in guidance", async () => {
  const message = await readError(
    jsonResponse({ error: { message: "Authentication is required." } }, 401),
  );

  assert.equal(
    message,
    "Authentication is required. Sign in with a seeded verifier or rescue operator account.",
  );
});

test("401 responses without a server message still add sign-in guidance", async () => {
  const message = await readError(jsonResponse({}, 401));

  assert.equal(
    message,
    "Authentication is required. Sign in with a seeded verifier or rescue operator account.",
  );
});

test("non-authentication API errors return the server message", async () => {
  const message = await readError(
    jsonResponse({ error: { message: "Incident is not eligible." } }, 409),
  );

  assert.equal(message, "Incident is not eligible.");
});

test("malformed API errors return a safe fallback", async () => {
  const message = await readError(
    new Response("not json", { status: 500 }),
  );

  assert.equal(message, "The local API rejected the request.");
});

function incident(overrides = {}) {
  return {
    id: "10000000-0000-4000-8000-000000000001",
    category: "flood",
    description: "Demo flood report near the crossing.",
    location: { label: "Riverside", latitude: 12.9716, longitude: 77.5946 },
    observed_at: "2026-10-27T07:30:00Z",
    reported_at: "2026-10-27T07:35:00Z",
    observed_status: "active",
    estimated_risk: "high",
    verification_status: "verified",
    source: "seeded_demo",
    is_demo: true,
    ...overrides,
  };
}

test("KPI cards use loaded API data and mark missing facility data unavailable", () => {
  const cards = buildKpis({
    incidents: [
      incident(),
      incident({
        id: "2",
        observed_status: "triaged",
        estimated_risk: "elevated",
        verification_status: "corroborated",
      }),
    ],
    teams: [
      { id: "t1", name: "Delta-07", capability: "Water rescue", availability: "available", is_demo: true },
      { id: "t2", name: "Echo-12", capability: "Traffic support", availability: "monitoring", is_demo: true },
      { id: "t3", name: "Foxtrot-03", capability: "Medical support", availability: "available", is_demo: true },
    ],
    tasks: [
      { id: "k1", incident_id: "1", assigned_team_id: "t1", title: "Task", priority: "high", status: "assigned", is_demo: true, created_at: "", updated_at: "" },
      { id: "k2", incident_id: "2", assigned_team_id: "t3", title: "Task", priority: "medium", status: "completed", is_demo: true, created_at: "", updated_at: "" },
    ],
    teamsLoaded: true,
    tasksLoaded: true,
  });

  const byId = Object.fromEntries(cards.map((card) => [card.id, card]));
  assert.equal(cards.length, 6);
  assert.equal(byId["active-incidents"].value, "1");
  assert.equal(byId["high-risk"].value, "1");
  assert.equal(byId["available-teams"].value, "2");
  assert.equal(byId["assigned-tasks"].value, "1");
  assert.equal(byId.hospitals.available, false);
  assert.equal(byId.hospitals.value, "—");
  assert.equal(byId.shelters.available, false);
  assert.equal(byId.shelters.value, "—");
});

test("KPI cards do not present zero when a protected roster is not loaded", () => {
  const cards = buildKpis({
    incidents: [],
    teams: [],
    tasks: [],
    teamsLoaded: false,
    tasksLoaded: false,
  });

  const byId = Object.fromEntries(cards.map((card) => [card.id, card]));
  assert.equal(byId["available-teams"].value, "—");
  assert.equal(byId["available-teams"].available, false);
  assert.equal(byId["assigned-tasks"].value, "—");
  assert.equal(byId["assigned-tasks"].available, false);
});

test("incident prioritization is deterministic and risk/state aware", () => {
  const ordered = prioritizeIncidents([
    incident({ id: "lower", observed_status: "reported", estimated_risk: "lower", verification_status: "unverified" }),
    incident({ id: "high", observed_status: "active", estimated_risk: "high", verification_status: "verified" }),
    incident({ id: "elevated", observed_status: "triaged", estimated_risk: "elevated", verification_status: "corroborated" }),
  ]);

  assert.deepEqual(
    ordered.map((item) => item.id),
    ["high", "elevated", "lower"],
  );
});

test("Mercator projection round-trips a WGS84 point", () => {
  const projected = projectMercator(12.9716, 77.5946, 11);
  const restored = unprojectMercator(projected.x, projected.y, 11);

  assert.ok(Math.abs(restored.latitude - 12.9716) < 1e-9);
  assert.ok(Math.abs(restored.longitude - 77.5946) < 1e-9);
});

test("fitView centers real points and produces a bounded zoom", () => {
  const view = fitView(
    { minLat: 12.9661, minLon: 77.5887, maxLat: 12.9859, maxLon: 77.6071 },
    1200,
    600,
  );

  assert.ok(view.zoom >= 10 && view.zoom <= 16);
  assert.ok(view.latitude > 12.96 && view.latitude < 12.99);
  assert.ok(view.longitude > 77.58 && view.longitude < 77.61);
});

test("fitView never invents a location when no points exist", () => {
  const view = fitView(null, 1000, 500);
  assert.equal(view.latitude, 12.9716);
  assert.equal(view.longitude, 77.5946);
  assert.equal(view.zoom, 11);
});

test("viewport bbox is ordered west,south,east,north", () => {
  const bbox = viewportBBox(12.9716, 77.5946, 12, 900, 500);
  assert.ok(bbox[0] < bbox[2]);
  assert.ok(bbox[1] < bbox[3]);
  assert.ok(bbox[0] <= 77.5946 && bbox[2] >= 77.5946);
  assert.ok(bbox[1] <= 12.9716 && bbox[3] >= 12.9716);
});

test("coordinate readers reject missing and out-of-range values", () => {
  assert.equal(incidentCoordinates(incident({ location: { label: "x", latitude: null, longitude: null } })), null);
  assert.equal(incidentCoordinates(incident({ location: { label: "x", latitude: 91, longitude: 0 } })), null);
  assert.deepEqual(incidentCoordinates(incident()), { latitude: 12.9716, longitude: 77.5946 });

  const event = {
    id: "e1",
    hazard: "flood",
    hazard_label: "Flood",
    title: "Event",
    description: null,
    location: { label: null, latitude: null, longitude: null },
    geometry: { type: "Point", coordinates: [77.6, 12.98] },
    occurrence_at: null,
    first_detected_at: "",
    last_updated_at: "",
    verification_status: "unverified",
    freshness: "unknown",
    source_severity: null,
    source_status: null,
    sources: [],
  };
  assert.deepEqual(eventCoordinates(event), { latitude: 12.98, longitude: 77.6 });
  assert.equal(eventCoordinates({ ...event, geometry: null }), null);
});

test("unavailable map layers are explicit and never fabricated", () => {
  const byId = Object.fromEntries(MAP_LAYERS.map((layer) => [layer.id, layer]));
  assert.equal(byId.incidents.available, true);
  assert.equal(byId.events.available, true);
  for (const id of ["teams", "hospitals", "shelters", "safe-zones", "routes", "blocked-roads"]) {
    assert.equal(byId[id].available, false);
    assert.ok(byId[id].note.length > 20);
  }
});

test("403 responses explain that the role is restricted", async () => {
  const message = await readError(
    jsonResponse({ error: { message: "Insufficient role permission." } }, 403),
  );
  assert.match(message, /not available to the current role/);
});
