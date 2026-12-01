import assert from "node:assert/strict";
import test from "node:test";

import {
  DEFAULT_LOCAL_API_BASE_URL,
  EMPTY_INCIDENT_FILTERS,
  MAP_LAYERS,
  VERIFICATION_TRANSITIONS,
  activeTaskForIncident,
  buildKpis,
  computeIncidentSummary,
  computeSessionExpiresAt,
  displayLabel,
  eventCoordinates,
  filterIncidents,
  filterTimelineEvents,
  fitView,
  incidentCoordinates,
  isRescueEligible,
  isRescueSessionExpired,
  parseLoginData,
  prioritizeIncidents,
  projectMercator,
  readError,
  resolveRescueApiBaseUrl,
  shortId,
  sortIncidents,
  teamName,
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

test("filterIncidents isolates by verification status, observed status, risk level, record mode, and search", () => {
  const items = [
    incident({
      id: "inc-1",
      category: "flood",
      description: "Severe urban flooding on North Bridge",
      location: { label: "North Bridge", latitude: 12.9, longitude: 77.5 },
      observed_status: "active",
      estimated_risk: "high",
      verification_status: "verified",
      is_demo: false,
    }),
    incident({
      id: "inc-2",
      category: "urban_waterlogging",
      description: "Subway drainage backup",
      location: { label: "Central Metro", latitude: 12.91, longitude: 77.51 },
      observed_status: "reported",
      estimated_risk: "elevated",
      verification_status: "unverified",
      is_demo: true,
    }),
    incident({
      id: "inc-3",
      category: "landslide",
      description: "Mudslide risk on Hill Road",
      location: { label: "Hillside Sector", latitude: 12.92, longitude: 77.52 },
      observed_status: "triaged",
      estimated_risk: "lower",
      verification_status: "corroborated",
      is_demo: false,
    }),
  ];

  // Search by location
  assert.equal(filterIncidents(items, { ...EMPTY_INCIDENT_FILTERS, search: "North" }).length, 1);
  // Search by description
  assert.equal(filterIncidents(items, { ...EMPTY_INCIDENT_FILTERS, search: "drainage" }).length, 1);
  // Search by category
  assert.equal(filterIncidents(items, { ...EMPTY_INCIDENT_FILTERS, search: "landslide" }).length, 1);
  // Search by ID
  assert.equal(filterIncidents(items, { ...EMPTY_INCIDENT_FILTERS, search: "inc-2" }).length, 1);

  // Filter by verification status
  assert.equal(
    filterIncidents(items, { ...EMPTY_INCIDENT_FILTERS, verificationStatus: "unverified" }).length,
    1,
  );
  assert.equal(
    filterIncidents(items, { ...EMPTY_INCIDENT_FILTERS, verificationStatus: "verified" }).length,
    1,
  );

  // Filter by estimated risk
  assert.equal(
    filterIncidents(items, { ...EMPTY_INCIDENT_FILTERS, estimatedRisk: "high" }).length,
    1,
  );

  // Filter by record mode
  assert.equal(
    filterIncidents(items, { ...EMPTY_INCIDENT_FILTERS, recordMode: "operational" }).length,
    2,
  );
  assert.equal(
    filterIncidents(items, { ...EMPTY_INCIDENT_FILTERS, recordMode: "demo" }).length,
    1,
  );

  // Combined intersection
  const combined = filterIncidents(items, {
    search: "North",
    verificationStatus: "verified",
    observedStatus: "active",
    estimatedRisk: "high",
    recordMode: "operational",
  });
  assert.equal(combined.length, 1);
  assert.equal(combined[0].id, "inc-1");
});

test("sortIncidents orders deterministic triage by priority score, newest, highest risk, and status", () => {
  const items = [
    incident({
      id: "low",
      observed_at: "2026-10-27T06:00:00Z",
      observed_status: "reported",
      estimated_risk: "lower",
      verification_status: "unverified",
    }),
    incident({
      id: "critical",
      observed_at: "2026-10-27T08:00:00Z",
      observed_status: "active",
      estimated_risk: "high",
      verification_status: "verified",
    }),
    incident({
      id: "mid",
      observed_at: "2026-10-27T07:00:00Z",
      observed_status: "triaged",
      estimated_risk: "elevated",
      verification_status: "corroborated",
    }),
  ];

  const byPriority = sortIncidents(items, "priority");
  assert.deepEqual(byPriority.map((i) => i.id), ["critical", "mid", "low"]);

  const byNewest = sortIncidents(items, "newest");
  assert.deepEqual(byNewest.map((i) => i.id), ["critical", "mid", "low"]);

  const byRisk = sortIncidents(items, "risk");
  assert.deepEqual(byRisk.map((i) => i.id), ["critical", "mid", "low"]);

  const byStatus = sortIncidents(items, "status");
  assert.deepEqual(byStatus.map((i) => i.id), ["low", "mid", "critical"]);
});

test("computeIncidentSummary calculates exact totals, risk counts, actionable count, and unit availability", () => {
  const incidents = [
    incident({ id: "1", estimated_risk: "high", verification_status: "unverified" }),
    incident({ id: "2", estimated_risk: "high", verification_status: "under_review" }),
    incident({ id: "3", estimated_risk: "elevated", verification_status: "corroborated" }),
    incident({ id: "4", estimated_risk: "lower", verification_status: "verified" }),
    incident({ id: "5", estimated_risk: "unknown", verification_status: "rejected" }),
  ];

  const tasks = [
    { id: "k1", incident_id: "3", assigned_team_id: "t1", title: "Task 1", priority: "high", status: "assigned", is_demo: false, created_at: "", updated_at: "" },
    { id: "k2", incident_id: "4", assigned_team_id: "t2", title: "Task 2", priority: "high", status: "in_progress", is_demo: false, created_at: "", updated_at: "" },
    { id: "k3", incident_id: "4", assigned_team_id: "t2", title: "Task 3", priority: "low", status: "completed", is_demo: false, created_at: "", updated_at: "" },
  ];

  const teams = [
    { id: "t1", name: "Team Alpha", capability: "Water", availability: "assigned", is_demo: false },
    { id: "t2", name: "Team Bravo", capability: "Medical", availability: "available", is_demo: false },
    { id: "t3", name: "Team Charlie", capability: "Logistics", availability: "available", is_demo: false },
  ];

  const stats = computeIncidentSummary(incidents, tasks, teams);
  assert.equal(stats.total, 5);
  assert.equal(stats.unverified, 1);
  assert.equal(stats.underReview, 1);
  assert.equal(stats.actionable, 2); // corroborated + verified
  assert.equal(stats.highRisk, 2);
  assert.equal(stats.activeTasks, 2); // assigned + in_progress
  assert.equal(stats.availableTeams, 2);
});

test("VERIFICATION_TRANSITIONS preserves the exact finite state machine", () => {
  // unverified -> under_review only
  assert.deepEqual(
    VERIFICATION_TRANSITIONS.unverified.map((a) => a.status),
    ["under_review"],
  );

  // under_review -> corroborated, verified, rejected
  assert.deepEqual(
    VERIFICATION_TRANSITIONS.under_review.map((a) => a.status),
    ["corroborated", "verified", "rejected"],
  );

  // corroborated -> verified, rejected
  assert.deepEqual(
    VERIFICATION_TRANSITIONS.corroborated.map((a) => a.status),
    ["verified", "rejected"],
  );

  // verified and rejected are terminal
  assert.deepEqual(VERIFICATION_TRANSITIONS.verified, []);
  assert.deepEqual(VERIFICATION_TRANSITIONS.rejected, []);
});

test("filterTimelineEvents filters by entity_type", () => {
  const events = [
    { id: "e1", occurred_at: "", entity_type: "incident", entity_id: "1", action: "verification_changed", actor_user_id: "u1", reason: "note", details: {}, task_title: null, task_status: null, team_name: null, previous_team_name: null },
    { id: "e2", occurred_at: "", entity_type: "rescue-task", entity_id: "2", action: "task_assigned", actor_user_id: "u2", reason: "assign", details: {}, task_title: "Task", task_status: "assigned", team_name: "Alpha", previous_team_name: null },
    { id: "e3", occurred_at: "", entity_type: "incident", entity_id: "1", action: "observed_status_changed", actor_user_id: "u1", reason: "active", details: {}, task_title: null, task_status: null, team_name: null, previous_team_name: null },
  ];

  assert.equal(filterTimelineEvents(events, "all").length, 3);
  assert.equal(filterTimelineEvents(events, "incident").length, 2);
  assert.equal(filterTimelineEvents(events, "task").length, 1);
});

test("activeTaskForIncident resolves active coordination task", () => {
  const tasks = [
    { id: "t1", incident_id: "inc-1", assigned_team_id: "tm-1", title: "Active 1", priority: "high", status: "assigned", is_demo: false, created_at: "", updated_at: "" },
    { id: "t2", incident_id: "inc-2", assigned_team_id: "tm-2", title: "Done", priority: "medium", status: "completed", is_demo: false, created_at: "", updated_at: "" },
  ];

  assert.equal(activeTaskForIncident(tasks, "inc-1")?.id, "t1");
  assert.equal(activeTaskForIncident(tasks, "inc-2"), null);
  assert.equal(activeTaskForIncident(tasks, "inc-unknown"), null);
});

test("teamName resolves assigned team or falls back to short identifier", () => {
  const teams = [
    { id: "10000000-0000-4000-8000-000000000099", name: "Alpha Squad", capability: "Rescue", availability: "available", is_demo: false },
  ];

  assert.equal(teamName(teams, null), "Unassigned");
  assert.equal(teamName(teams, "10000000-0000-4000-8000-000000000099"), "Alpha Squad");
  assert.equal(teamName(teams, "20000000-0000-4000-8000-000000000088"), "20000000…0088");
});

test("resolveRescueApiBaseUrl fails closed in production and normalizes trailing slashes", () => {
  assert.equal(resolveRescueApiBaseUrl({}, false), "");
  assert.equal(resolveRescueApiBaseUrl({ VITE_API_BASE_URL: "   " }, false), "");
  assert.equal(resolveRescueApiBaseUrl({}, true), DEFAULT_LOCAL_API_BASE_URL);
  assert.equal(
    resolveRescueApiBaseUrl(
      { VITE_API_BASE_URL: " https://api.resqnet.example/api/v1/// " },
      false,
    ),
    "https://api.resqnet.example/api/v1",
  );
});

test("parseLoginData validates the backend auth contract and rejects malformed payloads", () => {
  const valid = parseLoginData({
    access_token: "tok.sig",
    token_type: "bearer",
    expires_in: 3600,
    user: {
      id: "u-1",
      organization_id: "org-1",
      email: "operator@agency.example",
      role: "rescue_operator",
    },
  });
  assert.equal(valid.access_token, "tok.sig");
  assert.equal(valid.user.role, "rescue_operator");

  for (const bad of [
    null,
    {},
    { access_token: "", token_type: "bearer", expires_in: 3600, user: {} },
    { access_token: "tok", token_type: "basic", expires_in: 3600, user: { id: "1", organization_id: "o", email: "a@b", role: "verifier" } },
    { access_token: "tok", token_type: "bearer", expires_in: 0, user: { id: "1", organization_id: "o", email: "a@b", role: "verifier" } },
    { access_token: "tok", token_type: "bearer", expires_in: 3600, user: { id: "1" } },
  ]) {
    assert.throws(() => parseLoginData(bad));
  }
});

test("isRescueSessionExpired enforces expiry skew", () => {
  const now = 1_000_000;
  const expiresAt = computeSessionExpiresAt(60, now);
  assert.equal(isRescueSessionExpired(null, now), false);
  assert.equal(isRescueSessionExpired(expiresAt, now), false);
  assert.equal(isRescueSessionExpired(expiresAt, expiresAt - 5_000), true);
  assert.equal(isRescueSessionExpired(expiresAt, expiresAt + 1), true);
});

test("readError uses production-appropriate messages when isProd is true", async () => {
  const msg401 = await readError(
    jsonResponse({ error: { message: "Invalid email or password." } }, 401),
    { isProd: true },
  );
  assert.equal(
    msg401,
    "Invalid email or password. Sign in with an authorized verifier or rescue operator account.",
  );
  assert.doesNotMatch(msg401, /seeded/i);

  const msg500 = await readError(new Response("bad gateway", { status: 502 }), {
    isProd: true,
  });
  assert.equal(msg500, "The API rejected the request.");
  assert.doesNotMatch(msg500, /local API/i);
});
