import assert from "node:assert/strict";
import test from "node:test";

import {
  activeTaskForIncident,
  allowedTaskActions,
  filterTasks,
  filterTimelineEvents,
  isCoordinationRole,
  resolveRescueCollectionNotice,
  sortTasks,
} from "./rescueState.ts";

test("isCoordinationRole allows operators, coordinators, and administrators only", () => {
  assert.equal(isCoordinationRole("rescue_operator"), true);
  assert.equal(isCoordinationRole("coordinator"), true);
  assert.equal(isCoordinationRole("administrator"), true);
  assert.equal(isCoordinationRole("verifier"), false);
  assert.equal(isCoordinationRole("citizen"), false);
  assert.equal(isCoordinationRole(null), false);
});

test("filterTimelineEvents matches backend underscore entity_type rescue_task", () => {
  const events = [
    { entity_type: "incident", action: "incident.verification_changed" },
    { entity_type: "rescue_task", action: "rescue_task.created" },
    { entity_type: "rescue_team", action: "rescue_team.created" },
  ];
  assert.equal(filterTimelineEvents(events, "incident").length, 1);
  assert.equal(filterTimelineEvents(events, "task").length, 2);
  assert.equal(filterTimelineEvents(events, "all").length, 3);
});

test("filterTasks, sortTasks, and allowedTaskActions handle full Phase 3 lifecycle", () => {
  const tasks = [
    {
      id: "t-done",
      incident_id: "inc-1",
      assigned_team_id: "team-1",
      title: "Cleared crossing",
      priority: "critical",
      status: "completed",
      is_demo: true,
      created_at: "2026-12-06T10:00:00Z",
      updated_at: "2026-12-06T11:00:00Z",
    },
    {
      id: "t-med",
      incident_id: "inc-1",
      assigned_team_id: "team-1",
      title: "Medical triage",
      priority: "medium",
      status: "en_route",
      is_demo: false,
      created_at: "2026-12-06T10:00:00Z",
      updated_at: "2026-12-06T10:30:00Z",
    },
    {
      id: "t-crit",
      incident_id: "inc-2",
      assigned_team_id: null,
      title: "Boat evacuation",
      priority: "critical",
      status: "pending",
      is_demo: false,
      created_at: "2026-12-06T10:00:00Z",
      updated_at: "2026-12-06T10:15:00Z",
    },
  ];

  const active = filterTasks(tasks, {
    search: "",
    status: "active",
    priority: "all",
    onlySelectedIncident: false,
  });
  assert.deepEqual(
    sortTasks(active).map((item) => item.id),
    ["t-crit", "t-med"],
  );
  assert.equal(activeTaskForIncident(tasks, "inc-1")?.id, "t-med");

  const assignedActions = allowedTaskActions("assigned").map((a) => a.status);
  assert.ok(assignedActions.includes("accepted"));
  assert.ok(assignedActions.includes("rejected"));
  assert.ok(assignedActions.includes("in_progress"));
  assert.deepEqual(allowedTaskActions("completed"), []);

  const rejectedActions = allowedTaskActions("rejected").map((a) => a.status);
  assert.deepEqual(rejectedActions, ["pending", "cancelled"]);
  assert.deepEqual(allowedTaskActions("cancelled"), []);
});

test("requeued pending task without rejecting team is active and ready for reassignment", () => {
  const tasks = [
    {
      id: "t-requeued",
      incident_id: "inc-9",
      assigned_team_id: null,
      title: "Re-queued access evacuation",
      priority: "high",
      status: "pending",
      is_demo: true,
      version: 4,
      created_at: "2026-12-06T10:00:00Z",
      updated_at: "2026-12-06T10:20:00Z",
    },
  ];
  const active = activeTaskForIncident(tasks, "inc-9");
  assert.equal(active?.id, "t-requeued");
  assert.equal(active?.assigned_team_id, null);
  assert.equal(active?.version, 4);
});

test("resolveRescueCollectionNotice separates org context, permission, error, loading, empty org, and filtered states", () => {
  assert.equal(
    resolveRescueCollectionNotice({
      entityPlural: "rescue teams",
      organizationId: "",
      isOperator: true,
      loaded: true,
      totalCount: 0,
      visibleCount: 0,
      error: null,
    })?.kind,
    "organization",
  );
  assert.equal(
    resolveRescueCollectionNotice({
      entityPlural: "rescue teams",
      organizationId: "org-1",
      isOperator: false,
      loaded: true,
      totalCount: 0,
      visibleCount: 0,
      error: null,
    })?.kind,
    "permission",
  );
  assert.equal(
    resolveRescueCollectionNotice({
      entityPlural: "rescue teams",
      organizationId: "org-1",
      isOperator: true,
      loaded: false,
      totalCount: 0,
      visibleCount: 0,
      error: "API unreachable",
    })?.kind,
    "error",
  );
  assert.equal(
    resolveRescueCollectionNotice({
      entityPlural: "rescue teams",
      organizationId: "org-1",
      isOperator: true,
      loaded: false,
      totalCount: 0,
      visibleCount: 0,
      error: null,
    })?.kind,
    "loading",
  );
  assert.equal(
    resolveRescueCollectionNotice({
      entityPlural: "rescue teams",
      organizationId: "org-1",
      isOperator: true,
      loaded: true,
      totalCount: 0,
      visibleCount: 0,
      error: null,
    })?.kind,
    "empty_records",
  );
  assert.equal(
    resolveRescueCollectionNotice({
      entityPlural: "rescue teams",
      organizationId: "org-1",
      isOperator: true,
      loaded: true,
      totalCount: 2,
      visibleCount: 0,
      error: null,
    })?.kind,
    "empty_filtered",
  );
  assert.equal(
    resolveRescueCollectionNotice({
      entityPlural: "rescue teams",
      organizationId: "org-1",
      isOperator: true,
      loaded: true,
      totalCount: 2,
      visibleCount: 1,
      error: null,
    }),
    null,
  );
});
