import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";

const ui = await loadTestModule();
const { incidentConsole: consoleHelpers } = ui;

function record(overrides = {}) {
  return {
    id: "incident-1",
    category: "flood",
    description: "Flood water is rising across the river road.",
    location: {
      label: "River Road",
      latitude: 12.97,
      longitude: 77.59,
    },
    observed_at: "2026-10-31T08:00:00Z",
    reported_at: "2026-10-31T08:05:00Z",
    observed_status: "reported",
    estimated_risk: "elevated",
    verification_status: "unverified",
    source: "citizen_report",
    is_demo: false,
    ...overrides,
  };
}

test("verification actions follow the backend state machine", () => {
  assert.deepEqual(
    consoleHelpers.verificationActions("unverified").map((a) => a.status),
    ["under_review"],
  );
  assert.deepEqual(
    consoleHelpers.verificationActions("under_review").map((a) => a.status),
    ["corroborated", "verified", "rejected"],
  );
  assert.deepEqual(
    consoleHelpers.verificationActions("corroborated").map((a) => a.status),
    ["verified", "rejected"],
  );
  assert.deepEqual(consoleHelpers.verificationActions("verified"), []);
  assert.deepEqual(consoleHelpers.verificationActions("rejected"), []);
});

test("verification and risk tones distinguish review state from severity", () => {
  assert.equal(consoleHelpers.verificationTone("verified"), "good");
  assert.equal(consoleHelpers.verificationTone("corroborated"), "good");
  assert.equal(consoleHelpers.verificationTone("under_review"), "warn");
  assert.equal(consoleHelpers.verificationTone("unverified"), "neutral");
  assert.equal(consoleHelpers.verificationTone("rejected"), "bad");

  assert.equal(consoleHelpers.riskTone("high"), "bad");
  assert.equal(consoleHelpers.riskTone("elevated"), "warn");
  assert.equal(consoleHelpers.riskTone("lower"), "neutral");
  assert.equal(consoleHelpers.riskTone("unknown"), "neutral");
});

test("operational and demo records are labelled distinctly", () => {
  assert.equal(consoleHelpers.recordMode(record()), "operational");
  assert.equal(consoleHelpers.recordMode(record({ is_demo: true })), "demo");
  assert.equal(
    consoleHelpers.recordModeLabel(record()),
    "Operational record",
  );
  assert.equal(
    consoleHelpers.recordModeLabel(record({ is_demo: true })),
    "Demo fixture",
  );
});

test("historical records are resolved or rejected, never merely low risk", () => {
  assert.equal(consoleHelpers.isHistorical(record()), false);
  assert.equal(
    consoleHelpers.isHistorical(record({ observed_status: "resolved" })),
    true,
  );
  assert.equal(
    consoleHelpers.isHistorical(record({ verification_status: "rejected" })),
    true,
  );
  assert.equal(
    consoleHelpers.historyLabel(record({ observed_status: "resolved" })),
    "Historical",
  );
});

test("only corroborated or verified incidents are rescue eligible", () => {
  assert.equal(consoleHelpers.isRescueEligible("unverified"), false);
  assert.equal(consoleHelpers.isRescueEligible("under_review"), false);
  assert.equal(consoleHelpers.isRescueEligible("corroborated"), true);
  assert.equal(consoleHelpers.isRescueEligible("verified"), true);
  assert.equal(consoleHelpers.isRescueEligible("rejected"), false);
});

test("review notes require a real explanation", () => {
  assert.match(consoleHelpers.reviewReasonError(""), /at least 3/);
  assert.match(consoleHelpers.reviewReasonError("  ab  "), /at least 3/);
  assert.equal(consoleHelpers.reviewReasonError("Verified with photos."), null);
  assert.match(
    consoleHelpers.reviewReasonError("x".repeat(501)),
    /500 characters/,
  );
});

test("queue queries only carry non-default filters", () => {
  assert.deepEqual(
    consoleHelpers.buildQueueQuery(consoleHelpers.EMPTY_FILTERS),
    {},
  );
  assert.deepEqual(
    consoleHelpers.buildQueueQuery({
      search: "  river road  ",
      verification: "under_review",
      observed: "active",
      risk: "high",
      mode: "operational",
      history: "active",
    }),
    {
      q: "river road",
      verification_status: "under_review",
      observed_status: "active",
      estimated_risk: "high",
      record_mode: "operational",
      history: "active",
    },
  );
});

test("queue summaries separate operational, demo, and historical records", () => {
  const summary = consoleHelpers.summarizeQueue([
    record(),
    record({
      id: "incident-2",
      is_demo: true,
      verification_status: "under_review",
    }),
    record({
      id: "incident-3",
      observed_status: "resolved",
      verification_status: "verified",
    }),
    record({ id: "incident-4", verification_status: "rejected" }),
  ]);

  assert.deepEqual(summary, {
    total: 4,
    operational: 3,
    demo: 1,
    historical: 2,
    awaitingReview: 2,
  });
});

test("timeline labels and actor display avoid inventing identity", () => {
  assert.equal(
    consoleHelpers.timelineActionLabel("incident.verification_changed"),
    "Verification changed",
  );
  assert.equal(
    consoleHelpers.timelineActionLabel("rescue_task.assigned"),
    "Team assigned",
  );
  assert.equal(consoleHelpers.timelineActionLabel("custom.event"), "custom · event");
  assert.equal(consoleHelpers.actorLabel(null), "System");
  assert.equal(consoleHelpers.actorLabel("abcdef1234567890"), "Actor abcdef12");
});

test("the console states the evidence limitation instead of implying uploads", () => {
  assert.match(consoleHelpers.EVIDENCE_LIMITATION, /No evidence attachments/);
  assert.doesNotMatch(consoleHelpers.EVIDENCE_LIMITATION, /uploaded successfully/i);
});
