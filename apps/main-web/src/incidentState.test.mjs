import assert from "node:assert/strict";
import test from "node:test";

import {
  errorAfterDetailOutcome,
  excludeHiddenIncidents,
  loadIncidentDetail,
  mappableIncidents,
  nextSelectedIdAfterRefresh,
  nextSelectedIncidentAfterRefresh,
  planDetailRequest,
  removeIncidentById,
  selectionAfterFeedFailure,
} from "./incidentState.ts";

function incident(id, latitude = 12.9, longitude = 77.5) {
  return { id, location: { latitude, longitude } };
}

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

test("successful detail fetch returns the public incident", async () => {
  const outcome = await loadIncidentDetail("/incidents/1", async () =>
    jsonResponse({ data: { id: "1", summary: "Verified flood observation." } }),
  );

  assert.deepEqual(outcome, {
    kind: "ok",
    incident: { id: "1", summary: "Verified flood observation." },
  });
});

test("hidden/rejected incident 404 is reported as hidden, not an outage", async () => {
  const outcome = await loadIncidentDetail("/incidents/1", async () =>
    new Response(null, { status: 404 }),
  );

  assert.deepEqual(outcome, { kind: "hidden" });
});

test("server-side failure is reported as an error", async () => {
  const outcome = await loadIncidentDetail("/incidents/1", async () =>
    new Response(null, { status: 503 }),
  );

  assert.equal(outcome.kind, "error");
  assert.equal(outcome.message, "Incident details are unavailable.");
});

test("network failure is reported as an error", async () => {
  const outcome = await loadIncidentDetail("/incidents/1", async () => {
    throw new TypeError("Failed to fetch");
  });

  assert.equal(outcome.kind, "error");
  assert.equal(outcome.message, "Incident details are unavailable.");
});

test("feed refresh removes a rejected incident and clears its selection", () => {
  const fresh = [incident("a"), incident("b")];

  assert.equal(nextSelectedIdAfterRefresh(fresh, "rejected"), null);
  assert.equal(nextSelectedIncidentAfterRefresh(fresh, incident("rejected")), null);
  assert.equal(
    mappableIncidents(fresh).some((item) => item.id === "rejected"),
    false,
  );
});

test("feed refresh keeps a public selection and refreshes its copy", () => {
  const fresh = [{ ...incident("a"), summary: "fresh" }];

  assert.equal(nextSelectedIdAfterRefresh(fresh, "a"), "a");
  assert.deepEqual(nextSelectedIncidentAfterRefresh(fresh, {
    ...incident("a"),
    summary: "stale",
  }), fresh[0]);
});

test("hidden detail removes the incident from feed state", () => {
  const feed = [incident("a"), incident("rejected")];

  const updated = removeIncidentById(feed, "rejected");

  assert.deepEqual(updated.map((item) => item.id), ["a"]);
  assert.equal(nextSelectedIdAfterRefresh(updated, "rejected"), null);
});

test("map pin cleanup drops the hidden incident and keeps mappable records", () => {
  const feed = [incident("a"), incident("rejected"), incident("no-coords", null, null)];

  assert.equal(mappableIncidents(feed).length, 2);

  const updated = removeIncidentById(feed, "rejected");

  assert.deepEqual(
    mappableIncidents(updated).map((item) => item.id),
    ["a"],
  );
});

test("a successful detail fetch clears a previous outage message", () => {
  const failure = errorAfterDetailOutcome({
    kind: "error",
    message: "Incident details are unavailable.",
  });

  assert.equal(failure, "Incident details are unavailable.");
  assert.equal(
    errorAfterDetailOutcome({ kind: "ok", incident: incident("a") }),
    null,
  );
});

test("a hidden 404 clears the banner instead of reporting an outage", () => {
  assert.equal(errorAfterDetailOutcome({ kind: "hidden" }), null);
});

test("a retry after a failed feed load selects the first incident", () => {
  const cleared = selectionAfterFeedFailure();
  assert.equal(cleared.selectedId, null);
  assert.equal(cleared.selectedIncident, null);

  const retried = [incident("a"), incident("b")];
  const selectedId = nextSelectedIdAfterRefresh(retried, cleared.selectedId);

  assert.equal(selectedId, "a");
  assert.equal(
    nextSelectedIncidentAfterRefresh(retried, cleared.selectedIncident),
    null,
  );
});

test("clicking the selected incident plans a detail retry", () => {
  assert.deepEqual(planDetailRequest("a", "a", 0), {
    kind: "retry",
    id: "a",
    attempt: 1,
  });
  assert.deepEqual(planDetailRequest("a", "a", 3), {
    kind: "retry",
    id: "a",
    attempt: 4,
  });
});

test("clicking a different incident plans a selection, not a retry", () => {
  assert.deepEqual(planDetailRequest("a", "b", 2), {
    kind: "select",
    id: "b",
  });
});

test("clicking with no current selection plans a selection", () => {
  assert.deepEqual(planDetailRequest(null, "a", 0), {
    kind: "select",
    id: "a",
  });
});

test("a retry plan keeps the same id so selection state does not change", () => {
  const plan = planDetailRequest("rejected-while-open", "rejected-while-open", 1);

  assert.equal(plan.kind, "retry");
  assert.equal(plan.id, "rejected-while-open");
  assert.equal(plan.attempt, 2);
});

test("a stale list response cannot reinsert a hidden incident", () => {
  const hidden = new Set(["rejected"]);
  const stale = [
    incident("a"),
    incident("rejected"),
    incident("no-coords", null, null),
  ];

  const applied = excludeHiddenIncidents(stale, hidden);

  assert.deepEqual(
    applied.map((item) => item.id),
    ["a", "no-coords"],
  );
  assert.equal(
    mappableIncidents(applied).some((item) => item.id === "rejected"),
    false,
  );
  assert.equal(nextSelectedIdAfterRefresh(applied, "rejected"), null);
});
