import { useEffect, useMemo, useState } from "react";
import { Icon } from "./Icon";
import {
  loadAdvisoryMatches,
  loadTaskAssignments,
  loadTaskAudit,
} from "../api";
import {
  allowedTaskActions,
  activeTaskForIncident,
  displayLabel,
  EMPTY_TASK_FILTERS,
  filterTasks,
  isRescueEligible,
  resolveRescueCollectionNotice,
  shortId,
  sortTasks,
  teamName,
  type TaskFilters,
  type TaskLifecycleAction,
} from "../rescueState";
import { describeEvent, formatTimestamp } from "../format";
import type {
  AdvisoryMatchData,
  Incident,
  RescueTask,
  RescueTaskAssignmentRecord,
  RescueTaskOutcome,
  RescueTaskPriority,
  RescueTeamCreatePayload,
  Team,
  TeamAvailability,
} from "../types";

export interface TaskAuditRecord {
  id: string;
  action: string;
  entity_type: string;
  entity_id: string;
  actor_user_id: string | null;
  reason: string;
  details: Record<string, string>;
  created_at: string;
}

interface RescueCoordinationPanelProps {
  token: string | null;
  selectedIncident: Incident | null;
  teams: Team[];
  tasks: RescueTask[];
  teamsLoaded: boolean;
  tasksLoaded: boolean;
  operationsError: string | null;
  isMutating: boolean;
  operationFeedback: string;
  operationFeedbackTone?: "neutral" | "error";
  isOperator: boolean;
  userRole: string;
  organizationId?: string | null;
  onAssignTeam: (team: Team, explicitTaskId?: string) => void;
  onCreateTask: (payload: {
    incidentId: string;
    title: string;
    priority: RescueTaskPriority;
    reason: string;
    description?: string;
    initialStatus?: "draft" | "pending";
    teamId?: string;
  }) => Promise<boolean>;
  onUpdateTaskStatus: (
    taskId: string,
    status: string,
    reason: string,
    options?: {
      completion_notes?: string;
      outcome?: RescueTaskOutcome;
      expected_version?: number;
    },
  ) => Promise<boolean>;
  onOverrideTaskPriority: (
    taskId: string,
    priority: RescueTaskPriority,
    reason: string,
    expectedVersion?: number,
  ) => Promise<boolean>;
  onCreateTeam: (payload: RescueTeamCreatePayload) => Promise<boolean>;
  onChangeTeamAvailability: (
    teamId: string,
    availability: TeamAvailability,
    reason: string,
  ) => Promise<boolean>;
}

const OUTCOME_OPTIONS: { value: RescueTaskOutcome; label: string }[] = [
  { value: "resolved_on_site", label: "Resolved on site" },
  { value: "evacuated", label: "Evacuated" },
  { value: "stabilized", label: "Stabilized" },
  { value: "referred", label: "Referred to specialist agency" },
  { value: "false_alarm", label: "False alarm / cleared" },
  { value: "unable_to_locate", label: "Unable to locate" },
  { value: "other", label: "Other outcome" },
];

export function RescueCoordinationPanel({
  token,
  selectedIncident,
  teams,
  tasks,
  teamsLoaded,
  tasksLoaded,
  operationsError,
  isMutating,
  operationFeedback,
  operationFeedbackTone = "neutral",
  isOperator,
  userRole,
  organizationId = null,
  onAssignTeam,
  onCreateTask,
  onUpdateTaskStatus,
  onOverrideTaskPriority,
  onCreateTeam,
  onChangeTeamAvailability,
}: RescueCoordinationPanelProps) {
  const [teamSearch, setTeamSearch] = useState("");
  const [teamAvailabilityFilter, setTeamAvailabilityFilter] = useState("all");
  const [showNewTeamForm, setShowNewTeamForm] = useState(false);
  const [newTeamName, setNewTeamName] = useState("");
  const [newTeamCapability, setNewTeamCapability] = useState("Water rescue");
  const [newTeamSpecialization, setNewTeamSpecialization] = useState("");
  const [newTeamLeader, setNewTeamLeader] = useState("");
  const [newTeamMembers, setNewTeamMembers] = useState("4");
  const [newTeamArea, setNewTeamArea] = useState("");

  const [showNewTaskForm, setShowNewTaskForm] = useState(false);
  const [taskTitle, setTaskTitle] = useState("");
  const [taskPriority, setTaskPriority] = useState<RescueTaskPriority>("medium");
  const [taskInitialStatus, setTaskInitialStatus] = useState<"pending" | "draft">("pending");
  const [taskInitialTeamId, setTaskInitialTeamId] = useState("");
  const [taskDescription, setTaskDescription] = useState("");
  const [taskReason, setTaskReason] = useState("Created operational rescue task for field dispatch.");

  const [taskFilters, setTaskFilters] = useState<TaskFilters>(EMPTY_TASK_FILTERS);
  const [visibleTaskLimit, setVisibleTaskLimit] = useState(8);

  const [advisory, setAdvisory] = useState<AdvisoryMatchData | null>(null);
  const [isAdvisoryLoading, setIsAdvisoryLoading] = useState(false);

  const [completingTaskId, setCompletingTaskId] = useState<string | null>(null);
  const [completionOutcome, setCompletionOutcome] = useState<RescueTaskOutcome>("resolved_on_site");
  const [completionNotes, setCompletionNotes] = useState("");
  const [completionReason, setCompletionReason] = useState("Field team confirmed resolution.");

  const [priorityEditTaskId, setPriorityEditTaskId] = useState<string | null>(null);
  const [overridePriorityValue, setOverridePriorityValue] = useState<RescueTaskPriority>("high");
  const [overridePriorityReason, setOverridePriorityReason] = useState("");

  const [assignTargetTaskId, setAssignTargetTaskId] = useState<string | null>(null);
  const [assignTargetTeamId, setAssignTargetTeamId] = useState("");

  const [inspectedTaskId, setInspectedTaskId] = useState<string | null>(null);
  const [taskAssignments, setTaskAssignments] = useState<RescueTaskAssignmentRecord[]>([]);
  const [taskAudit, setTaskAudit] = useState<TaskAuditRecord[]>([]);
  const [isTaskHistoryLoading, setIsTaskHistoryLoading] = useState(false);
  const [taskHistoryError, setTaskHistoryError] = useState<string | null>(null);

  const rescueEligible = selectedIncident
    ? isRescueEligible(selectedIncident.verification_status)
    : false;
  const activeTask = selectedIncident
    ? activeTaskForIncident(tasks, selectedIncident.id)
    : null;

  useEffect(() => {
    if (!selectedIncident) {
      setAdvisory(null);
      return;
    }
    setTaskTitle(`Coordination: ${selectedIncident.location.label}`);
    setTaskPriority(
      selectedIncident.estimated_risk === "high" ? "high" : "medium",
    );
    if (!token || !isOperator || !isRescueEligible(selectedIncident.verification_status)) {
      setAdvisory(null);
      return;
    }
    let active = true;
    setIsAdvisoryLoading(true);
    loadAdvisoryMatches(token, selectedIncident.id)
      .then((data) => {
        if (!active) return;
        setAdvisory(data);
        setTaskPriority(data.suggested_priority);
      })
      .catch(() => {
        if (active) setAdvisory(null);
      })
      .finally(() => {
        if (active) setIsAdvisoryLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedIncident, token, isOperator, tasks.length]);

  useEffect(() => {
    if (!token || !inspectedTaskId || !isOperator) {
      setTaskAssignments([]);
      setTaskAudit([]);
      setTaskHistoryError(null);
      return;
    }
    let active = true;
    setIsTaskHistoryLoading(true);
    setTaskHistoryError(null);
    Promise.all([
      loadTaskAssignments(token, inspectedTaskId),
      loadTaskAudit(token, inspectedTaskId),
    ])
      .then(([assignments, audit]) => {
        if (!active) return;
        setTaskAssignments(assignments);
        setTaskAudit(audit);
      })
      .catch((err) => {
        if (!active) return;
        setTaskHistoryError(
          err instanceof Error ? err.message : "Could not load task history.",
        );
      })
      .finally(() => {
        if (active) setIsTaskHistoryLoading(false);
      });
    return () => {
      active = false;
    };
  }, [token, inspectedTaskId, isOperator, tasks]);

  const filteredTeams = useMemo(() => {
    const query = teamSearch.toLowerCase().trim();
    return teams.filter((team) => {
      if (teamAvailabilityFilter !== "all" && team.availability !== teamAvailabilityFilter) {
        return false;
      }
      if (!query) return true;
      return (
        team.name.toLowerCase().includes(query) ||
        team.capability.toLowerCase().includes(query) ||
        (team.specialization ?? "").toLowerCase().includes(query) ||
        (team.operating_area ?? "").toLowerCase().includes(query) ||
        team.availability.toLowerCase().includes(query)
      );
    });
  }, [teams, teamSearch, teamAvailabilityFilter]);

  const visibleTasks = useMemo(() => {
    const filtered = filterTasks(
      tasks,
      taskFilters,
      selectedIncident?.id ?? null,
    );
    return sortTasks(filtered);
  }, [tasks, taskFilters, selectedIncident]);

  const paginatedTasks = visibleTasks.slice(0, visibleTaskLimit);

  const inspectedTask = useMemo(
    () => tasks.find((item) => item.id === inspectedTaskId) ?? null,
    [tasks, inspectedTaskId],
  );

  if (!organizationId || !organizationId.trim()) {
    return (
      <article className="ops-panel-card role-separation-card">
        <div className="ops-panel-header">
          <div className="title-with-icon">
            <Icon name="team" size={16} />
            <h3 className="ops-panel-title">Rescue Coordination</h3>
          </div>
          <span className="state-chip warn">ORGANIZATION REQUIRED</span>
        </div>
        <p className="role-separation-text">
          Missing organization context: rescue team rosters and task queues are strictly scoped to an active organization session and cannot query across tenants.
        </p>
      </article>
    );
  }

  if (!isOperator) {
    return (
      <article className="ops-panel-card role-separation-card">
        <div className="ops-panel-header">
          <div className="title-with-icon">
            <Icon name="team" size={16} />
            <h3 className="ops-panel-title">Rescue Coordination</h3>
          </div>
          <span className="state-chip neutral">COORDINATION ROLE ONLY</span>
        </div>
        <p className="role-separation-text">
          Team management, advisory matching, and rescue task lifecycle transitions
          require an authorized <strong>rescue_operator</strong>,{" "}
          <strong>coordinator</strong>, or <strong>administrator</strong> account.
          This <strong>{displayLabel(userRole)}</strong> session is scoped to
          incident verification and evidence review.
        </p>
      </article>
    );
  }

  async function submitNewTeam(event: React.FormEvent) {
    event.preventDefault();
    const ok = await onCreateTeam({
      name: newTeamName.trim(),
      capability: newTeamCapability.trim(),
      specialization: newTeamSpecialization.trim() || newTeamCapability.trim(),
      team_leader: newTeamLeader.trim() || null,
      member_count: Math.max(1, Number.parseInt(newTeamMembers, 10) || 4),
      operating_area: newTeamArea.trim() || null,
      is_demo: selectedIncident?.is_demo ?? true,
      reason: "Registered new response team from rescue operations console.",
    });
    if (ok) {
      setNewTeamName("");
      setNewTeamSpecialization("");
      setNewTeamLeader("");
      setNewTeamArea("");
      setShowNewTeamForm(false);
    }
  }

  async function submitNewTask(event: React.FormEvent) {
    event.preventDefault();
    if (!selectedIncident) return;
    const ok = await onCreateTask({
      incidentId: selectedIncident.id,
      title: taskTitle.trim(),
      priority: taskPriority,
      reason: taskReason.trim(),
      description: taskDescription.trim() || undefined,
      initialStatus: taskInitialStatus,
      teamId: taskInitialTeamId || undefined,
    });
    if (ok) {
      setTaskDescription("");
      setTaskInitialTeamId("");
      setShowNewTaskForm(false);
    }
  }

  function handleActionClick(task: RescueTask, action: TaskLifecycleAction) {
    if (action.status === "completed") {
      setCompletingTaskId(task.id);
      setCompletionNotes("");
      setCompletionReason(action.defaultReason);
      return;
    }
    void onUpdateTaskStatus(task.id, action.status, action.defaultReason, {
      expected_version: task.version,
    });
  }

  return (
    <article className="ops-panel-card rescue-coordination-card">
      <div className="ops-panel-header">
        <div>
          <span className="ops-panel-eyebrow">RESCUE COORDINATION</span>
          <h3 className="ops-panel-title">Task &amp; Team Operations</h3>
        </div>
        <span className="simulation-label">NO REAL DISPATCH</span>
      </div>

      {/* Eligibility & Action Bar */}
      <div
        className={`eligibility-notice ${
          !selectedIncident
            ? "neutral"
            : rescueEligible
              ? "eligible"
              : "ineligible"
        }`}
      >
        <Icon name={rescueEligible ? "check" : "alert"} size={14} />
        <span>
          {!selectedIncident
            ? "Select a corroborated or verified incident to create tasks and view advisory matches."
            : rescueEligible
              ? activeTask
                ? `Active task (${displayLabel(activeTask.status)}) exists for this incident. Assigning an available team records an audited reassignment.`
                : `Incident is ${displayLabel(selectedIncident.verification_status)}. Eligible for task creation and advisory matching.`
              : `Incident status is '${displayLabel(selectedIncident.verification_status)}'. Only corroborated or verified incidents can receive rescue tasks.`}
        </span>
      </div>

      {operationFeedback && (
        <div
          className={`ops-feedback-banner ${
            operationFeedbackTone === "error" ? "error" : "neutral"
          }`}
          role={operationFeedbackTone === "error" ? "alert" : "status"}
        >
          <Icon name={operationFeedbackTone === "error" ? "alert" : "shield"} size={13} />
          <span>{operationFeedback}</span>
        </div>
      )}

      {/* Create Custom Task Toggle & Form */}
      {selectedIncident && rescueEligible && (
        <div className="coord-subsection">
          <div className="roster-header">
            <h4>Create Coordination Task</h4>
            <button
              type="button"
              className="secondary-btn"
              onClick={() => setShowNewTaskForm((prev) => !prev)}
            >
              {showNewTaskForm ? "Close Form" : "+ New Task"}
            </button>
          </div>
          {showNewTaskForm && (
            <form className="coord-form" onSubmit={submitNewTask}>
              <label className="coord-field">
                <span>Task title</span>
                <input
                  type="text"
                  required
                  minLength={5}
                  maxLength={240}
                  value={taskTitle}
                  onChange={(e) => setTaskTitle(e.target.value)}
                />
              </label>
              <div className="coord-form-row">
                <label className="coord-field">
                  <span>Priority</span>
                  <select
                    value={taskPriority}
                    onChange={(e) => setTaskPriority(e.target.value as RescueTaskPriority)}
                  >
                    <option value="critical">Critical</option>
                    <option value="high">High</option>
                    <option value="medium">Medium</option>
                    <option value="low">Low</option>
                  </select>
                </label>
                <label className="coord-field">
                  <span>Initial stage</span>
                  <select
                    value={taskInitialStatus}
                    onChange={(e) =>
                      setTaskInitialStatus(e.target.value as "pending" | "draft")
                    }
                  >
                    <option value="pending">Pending queue</option>
                    <option value="draft">Draft</option>
                  </select>
                </label>
              </div>
              <label className="coord-field">
                <span>Assign immediately (optional)</span>
                <select
                  value={taskInitialTeamId}
                  onChange={(e) => setTaskInitialTeamId(e.target.value)}
                >
                  <option value="">Leave unassigned in queue</option>
                  {teams
                    .filter((t) => t.availability === "available")
                    .map((team) => (
                      <option key={team.id} value={team.id}>
                        {team.name} — {team.specialization ?? team.capability}
                      </option>
                    ))}
                </select>
              </label>
              <label className="coord-field">
                <span>Operational notes (optional)</span>
                <textarea
                  rows={2}
                  maxLength={2000}
                  value={taskDescription}
                  onChange={(e) => setTaskDescription(e.target.value)}
                  placeholder="Access constraints, water depth, staging point…"
                />
              </label>
              <label className="coord-field">
                <span>Audit reason</span>
                <input
                  type="text"
                  required
                  minLength={3}
                  maxLength={500}
                  value={taskReason}
                  onChange={(e) => setTaskReason(e.target.value)}
                />
              </label>
              <button type="submit" className="team-assign-btn" disabled={isMutating}>
                Create Coordination Task
              </button>
            </form>
          )}
        </div>
      )}

      {/* Advisory Matching Card */}
      {selectedIncident && rescueEligible && (
        <div className="coord-subsection advisory-box">
          <div className="roster-header">
            <h4>Advisory Team Matching</h4>
            {advisory && (
              <span className="roster-count">
                Suggested: {displayLabel(advisory.suggested_priority)} ({advisory.suggested_priority_score}/100)
              </span>
            )}
          </div>
          {isAdvisoryLoading && <p className="muted-text">Computing advisory unit ranking…</p>}
          {advisory && (
            <>
              <p className="advisory-disclaimer">{advisory.disclaimer}</p>
              <div className="advisory-match-list">
                {advisory.matches.slice(0, 3).map((match) => {
                  const matchedTeam = teams.find((t) => t.id === match.team_id);
                  return (
                    <div key={match.team_id} className="advisory-match-item">
                      <div className="team-header-row">
                        <div>
                          <strong>{match.team_name}</strong>
                          <span className="team-cap">
                            Score {match.advisory_score} ·{" "}
                            {match.straight_line_distance_km !== null
                              ? `${match.straight_line_distance_km} km straight-line (not road route)`
                              : "Coordinates N/A"}
                          </span>
                        </div>
                        <span className={`availability-pill ${match.availability}`}>
                          {displayLabel(match.availability)}
                        </span>
                      </div>
                      <p className="advisory-reasons">{match.reasons.join(" ")}</p>
                      {matchedTeam && match.eligible_for_assignment && (
                        <button
                          type="button"
                          className="team-assign-btn"
                          disabled={isMutating || activeTask?.assigned_team_id === match.team_id}
                          onClick={() => onAssignTeam(matchedTeam)}
                        >
                          {activeTask?.assigned_team_id === match.team_id
                            ? "Assigned"
                            : activeTask
                              ? "Reassign Recommended Unit"
                              : "Confirm & Assign Unit"}
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            </>
          )}
        </div>
      )}

      {/* Team Roster with Creation & Availability Controls */}
      <div className="team-roster-section">
        <div className="roster-header">
          <h4>Organization Rescue Teams ({filteredTeams.length})</h4>
          <button
            type="button"
            className="secondary-btn"
            onClick={() => setShowNewTeamForm((prev) => !prev)}
          >
            {showNewTeamForm ? "Cancel" : "+ Register Team"}
          </button>
        </div>

        {showNewTeamForm && (
          <form className="coord-form" onSubmit={submitNewTeam}>
            <div className="coord-form-row">
              <label className="coord-field">
                <span>Team callsign</span>
                <input
                  type="text"
                  required
                  minLength={2}
                  maxLength={120}
                  value={newTeamName}
                  onChange={(e) => setNewTeamName(e.target.value)}
                  placeholder="Sierra-04"
                />
              </label>
              <label className="coord-field">
                <span>Primary capability</span>
                <input
                  type="text"
                  required
                  minLength={2}
                  value={newTeamCapability}
                  onChange={(e) => setNewTeamCapability(e.target.value)}
                />
              </label>
            </div>
            <div className="coord-form-row">
              <label className="coord-field">
                <span>Specialization</span>
                <input
                  type="text"
                  value={newTeamSpecialization}
                  onChange={(e) => setNewTeamSpecialization(e.target.value)}
                  placeholder="Swiftwater boat"
                />
              </label>
              <label className="coord-field">
                <span>Team leader</span>
                <input
                  type="text"
                  value={newTeamLeader}
                  onChange={(e) => setNewTeamLeader(e.target.value)}
                  placeholder="Unit Lead"
                />
              </label>
            </div>
            <div className="coord-form-row">
              <label className="coord-field">
                <span>Members</span>
                <input
                  type="number"
                  min={1}
                  max={500}
                  value={newTeamMembers}
                  onChange={(e) => setNewTeamMembers(e.target.value)}
                />
              </label>
              <label className="coord-field">
                <span>Operating area</span>
                <input
                  type="text"
                  value={newTeamArea}
                  onChange={(e) => setNewTeamArea(e.target.value)}
                  placeholder="Ward 4 Sector"
                />
              </label>
            </div>
            <button type="submit" className="team-assign-btn" disabled={isMutating}>
              Save Rescue Team
            </button>
          </form>
        )}

        <div className="coord-filter-row">
          <div className="team-search-field">
            <Icon name="search" size={12} className="search-icon" />
            <input
              type="search"
              value={teamSearch}
              onChange={(e) => setTeamSearch(e.target.value)}
              placeholder="Search teams, specialization, area…"
              aria-label="Search rescue teams"
            />
            {teamSearch && (
              <button
                type="button"
                className="clear-search-btn"
                onClick={() => setTeamSearch("")}
              >
                <Icon name="close" size={11} />
              </button>
            )}
          </div>
          <select
            className="coord-select-compact"
            value={teamAvailabilityFilter}
            onChange={(e) => setTeamAvailabilityFilter(e.target.value)}
            aria-label="Filter teams by availability"
          >
            <option value="all">All states</option>
            <option value="available">Available</option>
            <option value="assigned">Assigned</option>
            <option value="en_route">En route</option>
            <option value="on_scene">On scene</option>
            <option value="monitoring">Monitoring</option>
            <option value="unavailable">Unavailable</option>
            <option value="offline">Offline</option>
          </select>
        </div>

        {(() => {
          const teamNotice = resolveRescueCollectionNotice({
            entityPlural: "rescue teams",
            organizationId,
            isOperator,
            loaded: teamsLoaded,
            totalCount: teams.length,
            visibleCount: filteredTeams.length,
            error: operationsError,
          });
          if (!teamNotice) return null;
          return (
            <p
              className={
                teamNotice.kind === "error" || teamNotice.kind === "organization"
                  ? "ops-error-text"
                  : "muted-text"
              }
              role={teamNotice.kind === "error" ? "alert" : "status"}
            >
              {teamNotice.message}
            </p>
          );
        })()}

        <div className="team-roster-list">
          {filteredTeams.map((team) => {
            const assignedToThis = activeTask?.assigned_team_id === team.id;
            const canAssign =
              rescueEligible && team.availability === "available" && !assignedToThis;

            return (
              <div className="team-card" key={team.id}>
                <div className="team-header-row">
                  <div>
                    <strong className="team-name">{team.name}</strong>
                    <span className="team-cap">
                      {team.specialization || team.capability} ·{" "}
                      {team.member_count ?? 1} members
                      {team.operating_area ? ` · ${team.operating_area}` : ""}
                    </span>
                    {team.team_leader && (
                      <span className="team-cap">Lead: {team.team_leader}</span>
                    )}
                  </div>
                  <span className={`availability-pill ${team.availability}`}>
                    {displayLabel(team.availability)}
                  </span>
                </div>

                <div className="team-action-row">
                  {team.is_demo && <span className="mini-badge demo">DEMO</span>}
                  <select
                    aria-label={`Availability for ${team.name}`}
                    className="coord-select-compact"
                    disabled={isMutating}
                    value={team.availability}
                    onChange={(e) => {
                      const next = e.target.value as TeamAvailability;
                      void onChangeTeamAvailability(
                        team.id,
                        next,
                        `Operator updated ${team.name} availability to ${next}.`,
                      );
                    }}
                  >
                    <option value="available">Available</option>
                    <option value="monitoring">Monitoring</option>
                    <option value="unavailable">Unavailable</option>
                    <option value="offline">Offline</option>
                    {(team.availability === "assigned" ||
                      team.availability === "en_route" ||
                      team.availability === "on_scene" ||
                      team.availability === "busy") && (
                      <option value={team.availability}>
                        {displayLabel(team.availability)}
                      </option>
                    )}
                  </select>
                  <button
                    type="button"
                    className="team-assign-btn"
                    disabled={isMutating || !canAssign}
                    onClick={() => onAssignTeam(team)}
                  >
                    {!rescueEligible
                      ? "Ineligible"
                      : assignedToThis
                        ? "Assigned"
                        : team.availability !== "available"
                          ? "Busy / Offline"
                          : activeTask
                            ? "Reassign Unit"
                            : "Assign Unit"}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Task Queue Filtering, Lifecycle Actions & History */}
      <div className="task-records-section">
        <div className="roster-header">
          <h4>
            Coordination Tasks ({visibleTasks.length}/{tasks.length})
          </h4>
          {selectedIncident && (
            <label className="coord-checkbox-label">
              <input
                type="checkbox"
                checked={taskFilters.onlySelectedIncident}
                onChange={(e) =>
                  setTaskFilters((prev) => ({
                    ...prev,
                    onlySelectedIncident: e.target.checked,
                  }))
                }
              />
              <span>Selected incident only</span>
            </label>
          )}
        </div>

        <div className="coord-filter-row">
          <input
            type="search"
            className="coord-input-compact"
            value={taskFilters.search}
            onChange={(e) =>
              setTaskFilters((prev) => ({ ...prev, search: e.target.value }))
            }
            placeholder="Search tasks…"
            aria-label="Search coordination tasks"
          />
          <select
            className="coord-select-compact"
            value={taskFilters.status}
            onChange={(e) =>
              setTaskFilters((prev) => ({ ...prev, status: e.target.value }))
            }
            aria-label="Filter tasks by status"
          >
            <option value="all">All statuses</option>
            <option value="active">Active only</option>
            <option value="draft">Draft</option>
            <option value="pending">Pending</option>
            <option value="assigned">Assigned</option>
            <option value="accepted">Accepted</option>
            <option value="en_route">En route</option>
            <option value="on_scene">On scene</option>
            <option value="in_progress">In progress</option>
            <option value="completed">Completed</option>
            <option value="rejected">Rejected</option>
            <option value="cancelled">Cancelled</option>
          </select>
          <select
            className="coord-select-compact"
            value={taskFilters.priority}
            onChange={(e) =>
              setTaskFilters((prev) => ({ ...prev, priority: e.target.value }))
            }
            aria-label="Filter tasks by priority"
          >
            <option value="all">All priorities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
        </div>

        {(() => {
          const taskNotice = resolveRescueCollectionNotice({
            entityPlural: "coordination tasks",
            organizationId,
            isOperator,
            loaded: tasksLoaded,
            totalCount: tasks.length,
            visibleCount: visibleTasks.length,
            error: operationsError,
          });
          if (!taskNotice) return null;
          return (
            <p
              className={
                taskNotice.kind === "error" || taskNotice.kind === "organization"
                  ? "ops-error-text"
                  : "muted-text"
              }
              role={taskNotice.kind === "error" ? "alert" : "status"}
            >
              {taskNotice.message}
            </p>
          );
        })()}

        <div className="task-cards-list">
          {paginatedTasks.map((task) => {
            const actions = allowedTaskActions(task.status);
            const isClosed = ["completed", "cancelled"].includes(task.status);
            const canAssignTask = !isClosed;

            return (
              <div key={task.id} className="task-card">
                <div className="task-header-row">
                  <strong className="task-title">{task.title}</strong>
                  <span className={`task-status-pill ${task.status}`}>
                    {displayLabel(task.status)}
                  </span>
                </div>

                <div className="task-meta-line">
                  <span>Unit: {teamName(teams, task.assigned_team_id)}</span>
                  <span>
                    · {displayLabel(task.priority)} priority
                    {task.priority_score !== undefined && task.priority_score !== null
                      ? ` (Score ${task.priority_score})`
                      : ""}
                  </span>
                  <span>· v{task.version ?? 1}</span>
                  {task.is_demo ? (
                    <span className="mini-badge demo">DEMO</span>
                  ) : (
                    <span className="mini-badge operational">OPERATIONAL</span>
                  )}
                </div>

                {task.description && (
                  <p className="task-note-text">{task.description}</p>
                )}
                {task.completion_notes && (
                  <p className="task-note-text">
                    <strong>Outcome ({displayLabel(task.outcome ?? "resolved")}):</strong>{" "}
                    {task.completion_notes}
                  </p>
                )}
                {task.rejection_reason && (
                  <p className="task-note-text">
                    <strong>Rejection reason:</strong> {task.rejection_reason}
                  </p>
                )}

                <div className="task-actions-row">
                  {actions.map((action) => (
                    <button
                      key={action.status}
                      type="button"
                      className={`task-action-btn ${action.tone}`}
                      disabled={isMutating}
                      onClick={() => handleActionClick(task, action)}
                    >
                      {action.label}
                    </button>
                  ))}

                  {canAssignTask && (
                    <button
                      type="button"
                      className="task-action-btn neutral"
                      disabled={isMutating}
                      onClick={() => {
                        setAssignTargetTaskId(
                          assignTargetTaskId === task.id ? null : task.id,
                        );
                        setAssignTargetTeamId("");
                      }}
                    >
                      {task.assigned_team_id ? "Reassign" : "Assign Unit"}
                    </button>
                  )}

                  {!isClosed && (
                    <button
                      type="button"
                      className="task-action-btn neutral"
                      disabled={isMutating}
                      onClick={() => {
                        setPriorityEditTaskId(
                          priorityEditTaskId === task.id ? null : task.id,
                        );
                        setOverridePriorityValue(
                          task.priority as RescueTaskPriority,
                        );
                        setOverridePriorityReason("");
                      }}
                    >
                      Priority
                    </button>
                  )}

                  <button
                    type="button"
                    className="task-action-btn neutral"
                    onClick={() =>
                      setInspectedTaskId(
                        inspectedTaskId === task.id ? null : task.id,
                      )
                    }
                  >
                    {inspectedTaskId === task.id ? "Hide Audit" : "Audit"}
                  </button>
                </div>

                {/* Inline Team Assignment for this specific task */}
                {assignTargetTaskId === task.id && (
                  <div className="inline-subpanel">
                    <select
                      className="coord-select-compact"
                      value={assignTargetTeamId}
                      onChange={(e) => setAssignTargetTeamId(e.target.value)}
                    >
                      <option value="">Select available team…</option>
                      {teams
                        .filter(
                          (t) =>
                            t.availability === "available" &&
                            t.id !== task.assigned_team_id,
                        )
                        .map((t) => (
                          <option key={t.id} value={t.id}>
                            {t.name} ({t.specialization ?? t.capability})
                          </option>
                        ))}
                    </select>
                    <button
                      type="button"
                      className="team-assign-btn"
                      disabled={isMutating || !assignTargetTeamId}
                      onClick={() => {
                        const target = teams.find((t) => t.id === assignTargetTeamId);
                        if (target) {
                          onAssignTeam(target, task.id);
                          setAssignTargetTaskId(null);
                        }
                      }}
                    >
                      Confirm Assignment
                    </button>
                  </div>
                )}

                {/* Inline Completion Notes + Outcome Capture */}
                {completingTaskId === task.id && (
                  <div className="inline-subpanel">
                    <select
                      className="coord-select-compact"
                      value={completionOutcome}
                      onChange={(e) =>
                        setCompletionOutcome(e.target.value as RescueTaskOutcome)
                      }
                    >
                      {OUTCOME_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                    <textarea
                      rows={2}
                      placeholder="Completion notes (people evacuated, hazards mitigated…)"
                      value={completionNotes}
                      onChange={(e) => setCompletionNotes(e.target.value)}
                    />
                    <div className="task-actions-row">
                      <button
                        type="button"
                        className="task-action-btn complete"
                        disabled={isMutating}
                        onClick={async () => {
                          const ok = await onUpdateTaskStatus(
                            task.id,
                            "completed",
                            completionReason.trim() || "Operator confirmed completion.",
                            {
                              outcome: completionOutcome,
                              completion_notes: completionNotes.trim() || undefined,
                              expected_version: task.version,
                            },
                          );
                          if (ok) setCompletingTaskId(null);
                        }}
                      >
                        Submit Completion
                      </button>
                      <button
                        type="button"
                        className="task-action-btn neutral"
                        onClick={() => setCompletingTaskId(null)}
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}

                {/* Inline Priority Override */}
                {priorityEditTaskId === task.id && (
                  <div className="inline-subpanel">
                    <select
                      className="coord-select-compact"
                      value={overridePriorityValue}
                      onChange={(e) =>
                        setOverridePriorityValue(e.target.value as RescueTaskPriority)
                      }
                    >
                      <option value="critical">Critical</option>
                      <option value="high">High</option>
                      <option value="medium">Medium</option>
                      <option value="low">Low</option>
                    </select>
                    <input
                      type="text"
                      placeholder="Reason for priority override (min 3 chars)"
                      value={overridePriorityReason}
                      onChange={(e) => setOverridePriorityReason(e.target.value)}
                    />
                    <button
                      type="button"
                      className="team-assign-btn"
                      disabled={isMutating || overridePriorityReason.trim().length < 3}
                      onClick={async () => {
                        const ok = await onOverrideTaskPriority(
                          task.id,
                          overridePriorityValue,
                          overridePriorityReason.trim(),
                          task.version,
                        );
                        if (ok) setPriorityEditTaskId(null);
                      }}
                    >
                      Save Priority Override
                    </button>
                  </div>
                )}

                {/* Task Audit & Assignment History Drawer */}
                {inspectedTask?.id === task.id && (
                  <div className="inline-subpanel audit-drawer">
                    <strong>Task Audit &amp; Assignment History ({shortId(task.id)})</strong>
                    {isTaskHistoryLoading && <p className="muted-text">Loading history…</p>}
                    {taskHistoryError && <p className="ops-error-text">{taskHistoryError}</p>}
                    {!isTaskHistoryLoading && !taskHistoryError && (
                      <>
                        {taskAssignments.length > 0 && (
                          <div className="history-block">
                            <span className="muted-text">Assignments:</span>
                            {taskAssignments.map((rec) => (
                              <div key={rec.id} className="history-line">
                                {rec.previous_team_id
                                  ? `${teamName(teams, rec.previous_team_id)} → `
                                  : ""}
                                <strong>{teamName(teams, rec.assigned_team_id)}</strong> ·{" "}
                                {formatTimestamp(rec.assigned_at)} — {rec.reason}
                              </div>
                            ))}
                          </div>
                        )}
                        {taskAudit.length > 0 && (
                          <div className="history-block">
                            <span className="muted-text">Audit trail:</span>
                            {taskAudit.map((ev) => (
                              <div key={ev.id} className="history-line">
                                <strong>{describeEvent(ev.action)}</strong> ·{" "}
                                {formatTimestamp(ev.created_at)} — {ev.reason}
                              </div>
                            ))}
                          </div>
                        )}
                      </>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {visibleTasks.length > visibleTaskLimit && (
          <button
            type="button"
            className="secondary-btn load-more-tasks-btn"
            onClick={() => setVisibleTaskLimit((prev) => prev + 8)}
          >
            Load More Tasks ({visibleTasks.length - visibleTaskLimit} remaining)
          </button>
        )}
      </div>
    </article>
  );
}
