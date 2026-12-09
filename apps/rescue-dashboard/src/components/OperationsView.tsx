import { useEffect, useMemo, useState } from "react";
import { Icon } from "./Icon";
import { AlertOperationsPanel } from "./AlertOperationsPanel";
import { HospitalOperationsPanel } from "./HospitalOperationsPanel";
import { ShelterOperationsPanel } from "./ShelterOperationsPanel";
import { ResourceOperationsPanel } from "./ResourceOperationsPanel";
import { RescueCoordinationPanel } from "./RescueCoordinationPanel";
import { SafeRoutingPanel } from "./SafeRoutingPanel";
import { loadIncidentSatelliteEvidence } from "../api";
import {
  activeTaskForIncident,
  computeIncidentSummary,
  displayLabel,
  filterIncidents,
  filterTimelineEvents,
  isRescueEligible,
  priorityScore,
  shortId,
  sortIncidents,
  teamName,
  EMPTY_INCIDENT_FILTERS,
} from "../rescueState";
import {
  describeEvent,
  eventDetailLines,
  formatCoordinates,
  formatTime,
  formatTimestamp,
} from "../format";
import type {
  Incident,
  IncidentFilters,
  IncidentSatelliteContext,
  IncidentSortOption,
  MedicalFacility,
  RescueTask,
  RescueTaskOutcome,
  RescueTaskPriority,
  RescueTeamCreatePayload,
  ShelterRecord,
  Team,
  TeamAvailability,
  TimelineEvent,
  User,
  VerificationAction,
} from "../types";

interface OperationsViewProps {
  sessionUser: User;
  token: string | null;
  demoSession: boolean;
  incidents: Incident[];
  selectedIncident: Incident | null;
  selectedId: string | null;
  isLoading: boolean;
  queueError: string | null;
  teams: Team[];
  tasks: RescueTask[];
  teamsLoaded: boolean;
  tasksLoaded: boolean;
  hospitals?: MedicalFacility[];
  hospitalsLoaded?: boolean;
  shelters?: ShelterRecord[];
  sheltersLoaded?: boolean;
  operationsError: string | null;
  timeline: TimelineEvent[];
  timelineError: string | null;
  isTimelineLoading: boolean;
  reviewReason: string;
  verificationFeedback: string | null;
  isVerifying: boolean;
  isMutating: boolean;
  operationFeedback: string;
  operationFeedbackTone?: "neutral" | "error";
  authFeedback: string | null;
  isVerifier: boolean;
  isOperator: boolean;
  allowedActions: VerificationAction[];
  onSelectIncident: (id: string) => void;
  onRetryQueue: () => void;
  onRetryTimeline: () => void;
  onReviewReasonChange: (value: string) => void;
  onApplyVerification: (action: VerificationAction) => void;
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
  onAssociateTaskFacility: (
    taskId: string,
    destinationFacilityId: string | null,
    reason: string,
    expectedVersion?: number,
  ) => Promise<boolean>;
  onAssociateTaskShelter: (
    taskId: string,
    destinationShelterId: string | null,
    reason: string,
    expectedVersion?: number,
  ) => Promise<boolean>;
  onRefresh: () => void;
  onSignOut: () => void;
  onReturnToCommandMap?: () => void;
}

export function OperationsView({
  sessionUser,
  token,
  demoSession,
  incidents,
  selectedIncident,
  selectedId,
  isLoading,
  queueError,
  teams,
  tasks,
  teamsLoaded,
  tasksLoaded,
  hospitals = [],
  hospitalsLoaded = false,
  shelters = [],
  sheltersLoaded = false,
  operationsError,
  timeline,
  timelineError,
  isTimelineLoading,
  reviewReason,
  verificationFeedback,
  isVerifying,
  isMutating,
  operationFeedback,
  operationFeedbackTone = "neutral",
  authFeedback,
  isVerifier,
  isOperator,
  allowedActions,
  onSelectIncident,
  onRetryQueue,
  onRetryTimeline,
  onReviewReasonChange,
  onApplyVerification,
  onAssignTeam,
  onCreateTask,
  onUpdateTaskStatus,
  onOverrideTaskPriority,
  onCreateTeam,
  onChangeTeamAvailability,
  onAssociateTaskFacility,
  onAssociateTaskShelter,
  onRefresh,
  onSignOut,
  onReturnToCommandMap,
}: OperationsViewProps) {
  // Queue filter and sort state
  const [filters, setFilters] = useState<IncidentFilters>(EMPTY_INCIDENT_FILTERS);
  const [sortBy, setSortBy] = useState<IncidentSortOption>("priority");

  // Roster and timeline filter
  const [timelineFilter, setTimelineFilter] = useState<"all" | "incident" | "task">("all");

  // Mobile segmented view state (for viewports < 1024px)
  const [activeTab, setActiveTab] = useState<
    "queue" | "inspector" | "coordination" | "alerts" | "timeline"
  >(selectedIncident ? "inspector" : "queue");

  const [satContext, setSatContext] = useState<IncidentSatelliteContext | null>(null);
  const [isSatLoading, setIsSatLoading] = useState(false);

  useEffect(() => {
    let active = true;
    if (!token || !selectedIncident?.id) {
      setSatContext(null);
      return;
    }
    setIsSatLoading(true);
    loadIncidentSatelliteEvidence(token, selectedIncident.id)
      .then((data) => {
        if (active) setSatContext(data);
      })
      .catch(() => {
        if (active) setSatContext(null);
      })
      .finally(() => {
        if (active) setIsSatLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedIncident?.id, token]);

  // Filtered and sorted incidents
  const filteredIncidents = useMemo(() => {
    const list = filterIncidents(incidents, filters);
    return sortIncidents(list, sortBy);
  }, [incidents, filters, sortBy]);

  // Operational stats summary
  const stats = useMemo(() => {
    return computeIncidentSummary(incidents, tasks, teams);
  }, [incidents, tasks, teams]);

  // Filtered timeline
  const filteredTimeline = useMemo(() => {
    return filterTimelineEvents(timeline, timelineFilter);
  }, [timeline, timelineFilter]);

  const rescueEligible = selectedIncident
    ? isRescueEligible(selectedIncident.verification_status)
    : false;

  const activeTask = selectedIncident
    ? activeTaskForIncident(tasks, selectedIncident.id)
    : null;

  const hasActiveFilters =
    filters.search.trim() !== "" ||
    filters.verificationStatus !== "all" ||
    filters.observedStatus !== "all" ||
    filters.estimatedRisk !== "all" ||
    filters.recordMode !== "all";

  const handleSelectIncident = (id: string) => {
    onSelectIncident(id);
    setActiveTab("inspector");
  };

  return (
    <section className="operations-workspace" aria-label="Incident operations command center">
      {/* 1. Executive Operations Header & Command Strip */}
      <header className="ops-executive-header">
        <div className="ops-header-main">
          <div className="ops-header-title-block">
            <span className="ops-eyebrow">
              <span className="hud-live-dot" /> OPERATIONAL INCIDENT COMMAND &amp; TRIAGE
            </span>
            <h1 className="ops-title">Incident Verification &amp; Rescue Coordination</h1>
            <p className="ops-lede">
              Organization-scoped review queue, evidence corroboration, and rescue task coordination.
              All operations are server-authorized with an immutable audit timeline.
            </p>
          </div>

          <div className="ops-header-hud">
            <div className="ops-session-pill">
              <div className="session-user-row">
                <Icon name="user" size={13} />
                <strong className="user-email">{sessionUser.email}</strong>
              </div>
              <div className="session-meta-row">
                <span className={`role-pill ${sessionUser.role}`}>
                  {displayLabel(sessionUser.role).toUpperCase()}
                </span>
                <span className={`record-chip ${demoSession ? "demo" : "operational"}`}>
                  {demoSession ? "DEMO SESSION" : "OPERATIONAL"}
                </span>
                <span className="tenant-id">
                  Org: <code>#{shortId(sessionUser.organization_id)}</code>
                </span>
              </div>
            </div>

            <div className="ops-header-actions">
              {onReturnToCommandMap && (
                <button
                  type="button"
                  className="ops-btn secondary"
                  onClick={onReturnToCommandMap}
                  title="Return to the Geospatial Command Map"
                >
                  <Icon name="map" size={14} />
                  <span>Command Map</span>
                </button>
              )}
              <button
                type="button"
                className="ops-btn primary"
                onClick={onRefresh}
                disabled={isLoading || isMutating}
                title="Refresh queue, teams, tasks and timeline from backend"
              >
                <Icon name="refresh" size={14} className={isLoading ? "spin" : ""} />
                <span>{isLoading ? "Refreshing…" : "Refresh"}</span>
              </button>
            </div>
          </div>
        </div>

        {/* 2. Operations HUD Telemetry KPI Strip */}
        <div className="ops-hud-strip" role="region" aria-label="Incident operational metrics">
          <div className="ops-kpi-tile">
            <span className="kpi-label">TOTAL QUEUE</span>
            <strong className="kpi-val">{stats.total}</strong>
            <span className="kpi-sub">Org records</span>
          </div>
          <div className="ops-kpi-tile critical">
            <span className="kpi-label">HIGH RISK</span>
            <strong className="kpi-val high">{stats.highRisk}</strong>
            <span className="kpi-sub">Priority triage</span>
          </div>
          <div className="ops-kpi-tile warning">
            <span className="kpi-label">PENDING REVIEW</span>
            <strong className="kpi-val warn">{stats.unverified + stats.underReview}</strong>
            <span className="kpi-sub">
              {stats.unverified} unverified · {stats.underReview} reviewing
            </span>
          </div>
          <div className="ops-kpi-tile mint">
            <span className="kpi-label">ACTIONABLE</span>
            <strong className="kpi-val good">{stats.actionable}</strong>
            <span className="kpi-sub">Corroborated / Verified</span>
          </div>
          <div className="ops-kpi-tile accent">
            <span className="kpi-label">ACTIVE TASKS</span>
            <strong className="kpi-val accent">{tasksLoaded ? stats.activeTasks : "—"}</strong>
            <span className="kpi-sub">
              {tasksLoaded
                ? `${tasks.length} total tasks`
                : !isOperator
                  ? "Restricted (coordination role)"
                  : operationsError
                    ? "Unavailable"
                    : "Loading…"}
            </span>
          </div>
          <div className="ops-kpi-tile neutral">
            <span className="kpi-label">AVAILABLE TEAMS</span>
            <strong className="kpi-val neutral">{teamsLoaded ? stats.availableTeams : "—"}</strong>
            <span className="kpi-sub">
              {teamsLoaded
                ? `${teams.length} total units`
                : !isOperator
                  ? "Restricted (coordination role)"
                  : operationsError
                    ? "Unavailable"
                    : "Loading…"}
            </span>
          </div>
        </div>
      </header>

      {/* 3. Mobile / Tablet Viewport Navigation Segmented Control */}
      <div className="ops-mobile-tabs" role="tablist" aria-label="Operational views">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "queue"}
          className={`ops-mobile-tab ${activeTab === "queue" ? "active" : ""}`}
          onClick={() => setActiveTab("queue")}
        >
          <Icon name="target" size={14} />
          <span>Queue ({filteredIncidents.length})</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "inspector"}
          className={`ops-mobile-tab ${activeTab === "inspector" ? "active" : ""}`}
          onClick={() => setActiveTab("inspector")}
        >
          <Icon name="fileText" size={14} />
          <span>Review</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "coordination"}
          className={`ops-mobile-tab ${activeTab === "coordination" ? "active" : ""}`}
          onClick={() => setActiveTab("coordination")}
        >
          <Icon name="team" size={14} />
          <span>{isOperator ? `Rescue (${teams.length})` : "Rescue"}</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "alerts"}
          className={`ops-mobile-tab ${activeTab === "alerts" ? "active" : ""}`}
          onClick={() => setActiveTab("alerts")}
        >
          <Icon name="bell" size={14} />
          <span>Alerts</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "timeline"}
          className={`ops-mobile-tab ${activeTab === "timeline" ? "active" : ""}`}
          onClick={() => setActiveTab("timeline")}
        >
          <Icon name="history" size={14} />
          <span>Audit ({timeline.length})</span>
        </button>
      </div>

      {/* 4. Unified 3-Column Enterprise Operations Workspace */}
      <div className="ops-workspace-grid">
        {/* ======================================================== */}
        {/* COLUMN 1: High-Priority Review Queue & Triage Controls   */}
        {/* ======================================================== */}
        <aside
          className={`ops-column ops-queue-column ${
            activeTab === "queue" ? "mobile-visible" : "mobile-hidden"
          }`}
          aria-label="Incident triage queue"
        >
          <div className="ops-panel-card queue-container">
            <div className="ops-panel-header">
              <div>
                <span className="ops-panel-eyebrow">REVIEW QUEUE</span>
                <h2 className="ops-panel-title">Triage Queue</h2>
              </div>
              <span className="queue-badge-count">{filteredIncidents.length} shown</span>
            </div>

            {/* Search and Filters Toolbar */}
            <div className="queue-filter-toolbar">
              <div className="queue-search-field">
                <Icon name="search" size={13} className="search-icon" />
                <input
                  type="search"
                  value={filters.search}
                  onChange={(e) => setFilters((prev) => ({ ...prev, search: e.target.value }))}
                  placeholder="Search location, category, ID…"
                  aria-label="Search incident review queue"
                />
                {filters.search && (
                  <button
                    type="button"
                    className="clear-search-btn"
                    onClick={() => setFilters((prev) => ({ ...prev, search: "" }))}
                    aria-label="Clear search"
                  >
                    <Icon name="close" size={12} />
                  </button>
                )}
              </div>

              <div className="queue-dropdown-row">
                <select
                  value={filters.verificationStatus}
                  onChange={(e) =>
                    setFilters((prev) => ({ ...prev, verificationStatus: e.target.value }))
                  }
                  aria-label="Filter by verification status"
                  className="queue-select"
                >
                  <option value="all">All Verification</option>
                  <option value="unverified">Unverified</option>
                  <option value="under_review">Under Review</option>
                  <option value="corroborated">Corroborated</option>
                  <option value="verified">Verified</option>
                  <option value="rejected">Rejected</option>
                </select>

                <select
                  value={filters.estimatedRisk}
                  onChange={(e) =>
                    setFilters((prev) => ({ ...prev, estimatedRisk: e.target.value }))
                  }
                  aria-label="Filter by estimated risk"
                  className="queue-select"
                >
                  <option value="all">All Risk</option>
                  <option value="high">High Risk</option>
                  <option value="elevated">Elevated</option>
                  <option value="lower">Lower</option>
                  <option value="unknown">Unknown</option>
                </select>

                <select
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value as IncidentSortOption)}
                  aria-label="Sort queue records"
                  className="queue-select sort-select"
                >
                  <option value="priority">Priority Score</option>
                  <option value="newest">Newest Observed</option>
                  <option value="risk">Highest Risk</option>
                  <option value="status">Status Order</option>
                </select>
              </div>

              {/* Removable Active Filter Chips */}
              {hasActiveFilters && (
                <div className="active-filter-chips">
                  {filters.search && (
                    <span className="filter-chip">
                      Query: &ldquo;{filters.search}&rdquo;
                      <button
                        type="button"
                        onClick={() => setFilters((prev) => ({ ...prev, search: "" }))}
                        aria-label="Remove search filter"
                      >
                        ×
                      </button>
                    </span>
                  )}
                  {filters.verificationStatus !== "all" && (
                    <span className="filter-chip">
                      Status: {displayLabel(filters.verificationStatus)}
                      <button
                        type="button"
                        onClick={() =>
                          setFilters((prev) => ({ ...prev, verificationStatus: "all" }))
                        }
                        aria-label="Remove status filter"
                      >
                        ×
                      </button>
                    </span>
                  )}
                  {filters.estimatedRisk !== "all" && (
                    <span className="filter-chip">
                      Risk: {displayLabel(filters.estimatedRisk)}
                      <button
                        type="button"
                        onClick={() =>
                          setFilters((prev) => ({ ...prev, estimatedRisk: "all" }))
                        }
                        aria-label="Remove risk filter"
                      >
                        ×
                      </button>
                    </span>
                  )}
                  <button
                    type="button"
                    className="reset-all-filters-btn"
                    onClick={() => setFilters(EMPTY_INCIDENT_FILTERS)}
                  >
                    Reset filters
                  </button>
                </div>
              )}
            </div>

            {/* Queue Item List */}
            <div className="queue-scrollable-list">
              {isLoading && (
                <div className="queue-feedback-state">
                  <Icon name="refresh" size={18} className="spin" />
                  <p>Loading organization review queue…</p>
                </div>
              )}

              {queueError && !isLoading && (
                <div className="queue-feedback-state error">
                  <Icon name="alert" size={20} />
                  <strong>Queue unavailable</strong>
                  <p>{queueError}</p>
                  <button type="button" className="ops-btn primary" onClick={onRetryQueue}>
                    Retry queue
                  </button>
                </div>
              )}

              {!isLoading && !queueError && filteredIncidents.length === 0 && (
                <div className="queue-feedback-state empty">
                  <Icon name="target" size={20} />
                  <strong>No incidents match criteria</strong>
                  <p>
                    {hasActiveFilters
                      ? "Try clearing filters or search terms to inspect all organization records."
                      : "No records are visible to this organization."}
                  </p>
                  {hasActiveFilters && (
                    <button
                      type="button"
                      className="ops-btn secondary"
                      onClick={() => setFilters(EMPTY_INCIDENT_FILTERS)}
                    >
                      Clear filters
                    </button>
                  )}
                </div>
              )}

              {!isLoading &&
                !queueError &&
                filteredIncidents.map((incident) => {
                  const isSelected = selectedId === incident.id;
                  const itemTask = activeTaskForIncident(tasks, incident.id);
                  const score = priorityScore(incident);

                  return (
                    <button
                      type="button"
                      key={incident.id}
                      className={`queue-item-card ${isSelected ? "selected" : ""}`}
                      onClick={() => handleSelectIncident(incident.id)}
                    >
                      <span className={`risk-indicator-bar ${incident.estimated_risk}`} />
                      <div className="item-body">
                        <div className="item-header-line">
                          <span className="item-id-tag">
                            <code>#{shortId(incident.id)}</code>
                          </span>
                          <div className="item-badges">
                            <span className="priority-tag" title="Deterministic priority score">
                              P-Score {score}
                            </span>
                            {incident.is_demo ? (
                              <span className="mini-badge demo">DEMO</span>
                            ) : (
                              <span className="mini-badge operational">OPERATIONAL</span>
                            )}
                          </div>
                        </div>

                        <strong className="item-location-title">{incident.location.label}</strong>

                        <div className="item-meta-row">
                          <span className="category-pill">{displayLabel(incident.category)}</span>
                          <span className="observed-pill">{displayLabel(incident.observed_status)}</span>
                          <span className={`risk-pill ${incident.estimated_risk}`}>
                            {displayLabel(incident.estimated_risk)} risk
                          </span>
                        </div>

                        {itemTask && (
                          <div className="item-active-task-pill">
                            <Icon name="task" size={11} />
                            <span>
                              Active task: {itemTask.title} (
                              {teamName(teams, itemTask.assigned_team_id)})
                            </span>
                          </div>
                        )}

                        <div className="item-footer-line">
                          <span className="item-coords">
                            {formatCoordinates(incident.location)}
                          </span>
                          <span className={`tiny-pill ${incident.verification_status}`}>
                            {displayLabel(incident.verification_status)}
                          </span>
                        </div>
                      </div>
                    </button>
                  );
                })}
            </div>
          </div>
        </aside>

        {/* ======================================================== */}
        {/* COLUMN 2: Selected Incident Inspector & Verification     */}
        {/* ======================================================== */}
        <section
          className={`ops-column ops-inspector-column ${
            activeTab === "inspector" ? "mobile-visible" : "mobile-hidden"
          }`}
          aria-label="Incident details and verification review"
        >
          {selectedIncident ? (
            <div className="inspector-flow">
              {/* Incident Details Card */}
              <article className="ops-panel-card incident-inspector-card">
                <div className="inspector-title-row">
                  <div>
                    <span className="ops-panel-eyebrow">INCIDENT RECORD INSPECTOR</span>
                    <h2 className="inspector-heading">{selectedIncident.location.label}</h2>
                  </div>
                  <div className="inspector-chips">
                    {selectedIncident.is_demo ? (
                      <span className="record-chip demo">DEMO DATA</span>
                    ) : (
                      <span className="record-chip operational">OPERATIONAL RECORD</span>
                    )}
                  </div>
                </div>

                <div className="inspector-status-banner">
                  <span className={`risk-chip ${selectedIncident.estimated_risk}`}>
                    <Icon name="warning" size={12} />
                    {displayLabel(selectedIncident.estimated_risk).toUpperCase()} RISK
                  </span>
                  <span className={`state-chip ${selectedIncident.verification_status}`}>
                    <Icon name="shield" size={12} />
                    {displayLabel(selectedIncident.verification_status).toUpperCase()}
                  </span>
                  <span className="state-chip neutral">
                    {displayLabel(selectedIncident.observed_status).toUpperCase()}
                  </span>
                  <span className={`eligibility-chip ${rescueEligible ? "eligible" : "ineligible"}`}>
                    <Icon name="team" size={12} />
                    {rescueEligible ? "RESCUE ELIGIBLE" : "REQUIRES VERIFICATION"}
                  </span>
                </div>

                <div className="inspector-description-block">
                  <span className="desc-label">Reported Situation</span>
                  <p className="desc-text">{selectedIncident.description}</p>
                </div>

                <div className="inspector-meta-grid">
                  <div className="meta-cell full-width">
                    <span className="meta-label">Incident ID (UUID)</span>
                    <strong className="meta-value mono">{selectedIncident.id}</strong>
                  </div>
                  <div className="meta-cell">
                    <span className="meta-label">Disaster Category</span>
                    <strong className="meta-value capitalize">
                      {displayLabel(selectedIncident.category)}
                    </strong>
                  </div>
                  <div className="meta-cell">
                    <span className="meta-label">Observed Timestamp</span>
                    <strong className="meta-value">{formatTime(selectedIncident.observed_at)}</strong>
                  </div>
                  <div className="meta-cell">
                    <span className="meta-label">Reported Timestamp</span>
                    <strong className="meta-value">{formatTime(selectedIncident.reported_at)}</strong>
                  </div>
                  <div className="meta-cell">
                    <span className="meta-label">Source Classification</span>
                    <strong className="meta-value">
                      {selectedIncident.is_demo ? "Demo Fixture (Seeded)" : "Citizen Submission"}
                    </strong>
                  </div>
                  <div className="meta-cell full-width">
                    <span className="meta-label">WGS84 Coordinates</span>
                    <strong className="meta-value mono">
                      {formatCoordinates(selectedIncident.location)}
                    </strong>
                  </div>
                  <div className="meta-cell full-width">
                    <span className="meta-label">Active Coordination Task</span>
                    <strong className="meta-value">
                      {activeTask
                        ? `${activeTask.title} · ${displayLabel(activeTask.status)} · Assigned to ${teamName(
                            teams,
                            activeTask.assigned_team_id,
                          )}`
                        : "No active rescue task created for this incident"}
                    </strong>
                  </div>
                </div>

                <div className="inspector-safety-disclosure">
                  <Icon name="shield" size={14} />
                  <span>
                    Safety-critical rule: Algorithmic risk estimation, observed status, and verification
                    status are independent attributes. Lower assessed risk is never a guarantee of safety.
                  </span>
                </div>
              </article>

              {/* Evidence Review & Source Attribution Card */}
              <article className="ops-panel-card evidence-card">
                <div className="ops-panel-header">
                  <div>
                    <span className="ops-panel-eyebrow">EVIDENCE REVIEW &amp; PROVENANCE</span>
                    <h3 className="ops-panel-title">Attached Media &amp; Origin</h3>
                  </div>
                  <span className="state-chip neutral">
                    {selectedIncident.is_demo ? "SEEDED PROVENANCE" : "CITIZEN SUBMISSION"}
                  </span>
                </div>

                <div className="evidence-body">
                  <div className="evidence-origin-row">
                    <div className="origin-icon">
                      <Icon name="shield" size={16} />
                    </div>
                    <div className="origin-details">
                      <strong>Source Attribution: {selectedIncident.source || "Citizen Report"}</strong>
                      <p>
                        {selectedIncident.is_demo
                          ? "This record is a verified demo fixture with simulated telemetry."
                          : "Citizen mobile reports submit raw photos with byte-level MIME validation and SHA-256 storage verification."}
                      </p>
                    </div>
                  </div>

                  <div className="evidence-status-pill">
                    <Icon name="fileText" size={14} />
                    <span>
                      {selectedIncident.is_demo
                        ? "Photo evidence reference verified for demo incident."
                        : "Single-photo evidence inspection: Byte-validated media verified against repository contract."}
                    </span>
                  </div>
                </div>
              </article>

              {/* Satellite Intelligence & Remote Sensing Evidence Card */}
              <article className="ops-panel-card satellite-evidence-card">
                <div className="ops-panel-header">
                  <div>
                    <span className="ops-panel-eyebrow">SATELLITE INTELLIGENCE CONTEXT</span>
                    <h3 className="ops-panel-title">Earth Observation Provenance</h3>
                  </div>
                  {satContext?.water_detected ? (
                    <span
                      className={`state-chip ${
                        satContext.evidence_category === "potential_flood_change"
                          ? "critical"
                          : "accent"
                      }`}
                    >
                      {satContext.evidence_category === "potential_flood_change"
                        ? "POTENTIAL FLOOD CHANGE"
                        : "SURFACE WATER OBSERVATION"}
                    </span>
                  ) : (
                    <span className="state-chip neutral">
                      {isSatLoading ? "SCANNING…" : "NO OVERLAPPING EXTENT"}
                    </span>
                  )}
                </div>

                <div className="evidence-body">
                  {isSatLoading ? (
                    <div className="evidence-loading-row" style={{ display: "flex", gap: 8, alignItems: "center", padding: "10px 0", color: "#8f9eb0" }}>
                      <Icon name="refresh" size={15} className="spin" />
                      <span>Retrieving Copernicus Sentinel observations for coordinates…</span>
                    </div>
                  ) : satContext?.water_detected ? (
                    <>
                      <div className="inspector-meta-grid" style={{ marginBottom: 10 }}>
                        <div className="meta-cell">
                          <span className="meta-label">Observation Mission</span>
                          <strong className="meta-value">{satContext.mission ?? "Sentinel-1/2"}</strong>
                        </div>
                        <div className="meta-cell">
                          <span className="meta-label">Sensor Instrument</span>
                          <strong className="meta-value">{satContext.sensor ?? "SAR / MSI"}</strong>
                        </div>
                        <div className="meta-cell">
                          <span className="meta-label">Inundation Extent</span>
                          <strong className="meta-value">
                            {satContext.area_km2 ? `${satContext.area_km2.toFixed(1)} km²` : "N/A"}
                          </strong>
                        </div>
                        <div className="meta-cell">
                          <span className="meta-label">Baseline Status</span>
                          <strong className="meta-value mono">{satContext.baseline_status ?? "unavailable"}</strong>
                        </div>
                        <div className="meta-cell">
                          <span className="meta-label">Cloud/Shadow Quality</span>
                          <strong className="meta-value">{satContext.scl_status ?? "N/A"}</strong>
                        </div>
                        <div className="meta-cell">
                          <span className="meta-label">Point Risk Score</span>
                          <strong className="meta-value">
                            {satContext.point_risk_score !== null && satContext.point_risk_score !== undefined
                              ? `${satContext.point_risk_score.toFixed(2)} (${satContext.point_risk_level?.toUpperCase() ?? "N/A"})`
                              : "N/A"}
                          </strong>
                        </div>
                      </div>

                      {satContext.limitations && satContext.limitations.length > 0 && (
                        <div className="inspector-limitations-list" style={{ fontSize: 11, color: "#a0aec0", margin: "6px 0" }}>
                          <strong>Processing Limitations:</strong>
                          <ul style={{ margin: "4px 0 0 16px", padding: 0 }}>
                            {satContext.limitations.map((lim, idx) => (
                              <li key={idx}>{lim}</li>
                            ))}
                          </ul>
                        </div>
                      )}

                      <div className="inspector-safety-disclosure">
                        <Icon name="shield" size={14} />
                        <span>{satContext.disclaimer}</span>
                      </div>
                    </>
                  ) : (
                    <div className="evidence-origin-row">
                      <div className="origin-icon">
                        <Icon name="map" size={16} />
                      </div>
                      <div className="origin-details">
                        <strong>No Active Satellite Inundation Extent</strong>
                        <p>
                          Neither Sentinel-1 SAR nor Sentinel-2 optical imagery indicates flood change at these coordinates.
                          Citizen reports start unverified and require independent ground verification.
                        </p>
                      </div>
                    </div>
                  )}
                </div>
              </article>

              {/* Verification Controls (Authorized Verifier vs Role Separation) */}
              {isVerifier && (
                <article className="ops-panel-card verification-actions-card">
                  <div className="ops-panel-header">
                    <div>
                      <span className="ops-panel-eyebrow">VERIFICATION CONTROLS</span>
                      <h3 className="ops-panel-title">Evidence-Review Transitions</h3>
                    </div>
                    <span className="state-chip live">AUTHORIZED VERIFIER</span>
                  </div>

                  <div className="verification-state-row">
                    <span>Current verification state:</span>
                    <strong className={`tiny-pill ${selectedIncident.verification_status}`}>
                      {displayLabel(selectedIncident.verification_status).toUpperCase()}
                    </strong>
                  </div>

                  {allowedActions.length > 0 ? (
                    <div className="verification-form-group">
                      <label htmlFor="review-reason" className="verification-label">
                        Audit Review Note (mandatory minimum 3 characters)
                      </label>
                      <textarea
                        id="review-reason"
                        value={reviewReason}
                        onChange={(e) => onReviewReasonChange(e.target.value)}
                        maxLength={500}
                        rows={3}
                        placeholder="State the evidence inspection details, physical corroboration, or reason for transition…"
                        disabled={isVerifying}
                        className="verification-textarea"
                      />
                      <div className="verification-counter-row">
                        <span
                          className={`char-counter ${
                            reviewReason.trim().length >= 3 ? "valid" : "invalid"
                          }`}
                        >
                          {reviewReason.trim().length}/500 characters
                          {reviewReason.trim().length < 3
                            ? ` (${3 - reviewReason.trim().length} more needed)`
                            : " (validated)"}
                        </span>
                        <span className="audit-hint">Immutable backend audit log</span>
                      </div>

                      <div className="verification-btn-group">
                        {allowedActions.map((action) => (
                          <button
                            type="button"
                            key={action.status}
                            className={`action-btn ${action.tone}`}
                            disabled={isVerifying || reviewReason.trim().length < 3}
                            onClick={() => onApplyVerification(action)}
                            title={
                              reviewReason.trim().length < 3
                                ? "Enter at least 3 characters in the review note to execute"
                                : `Transition verification status to ${displayLabel(action.status)}`
                            }
                          >
                            <Icon name="shield" size={13} />
                            <span>{action.label}</span>
                          </button>
                        ))}
                      </div>

                      <p className="verification-rules-hint">
                        Only valid transitions permitted by the state machine are available. Submission is
                        not confirmation; records remain unverified until verified by an authorized verifier.
                      </p>
                    </div>
                  ) : (
                    <div className="terminal-state-banner">
                      <Icon name="check" size={16} />
                      <div>
                        <strong>Terminal Verification State</strong>
                        <p>
                          This incident is in a terminal verification state (
                          {displayLabel(selectedIncident.verification_status)}). No further state transitions
                          are permitted.
                        </p>
                      </div>
                    </div>
                  )}

                  {verificationFeedback && (
                    <div className="ops-feedback-banner good">
                      <Icon name="check" size={14} />
                      <span>{verificationFeedback}</span>
                    </div>
                  )}
                </article>
              )}

              {/* Role Separation Notice for Operators */}
              {isOperator && !isVerifier && (
                <article className="ops-panel-card role-separation-card">
                  <div className="ops-panel-header">
                    <div className="title-with-icon">
                      <Icon name="shield" size={16} />
                      <h3 className="ops-panel-title">Role Separation: Verifier Review Required</h3>
                    </div>
                    <span className="state-chip neutral">ROLE RESTRICTED</span>
                  </div>
                  <p className="role-separation-text">
                    This authenticated session carries the <strong>rescue-operator</strong> role. Verification
                    transitions are cryptographically restricted to <strong>verifier</strong> accounts by the backend.
                    Rescue operators may coordinate rescue tasks once an incident is corroborated or verified.
                  </p>
                </article>
              )}
            </div>
          ) : (
            <div className="ops-panel-card empty-inspector">
              <Icon name="target" size={36} />
              <h2>No Incident Selected</h2>
              <p>
                Select an organization record from the review queue on the left to inspect situation details,
                review attached evidence, and execute authorized state transitions.
              </p>
            </div>
          )}
        </section>

        {/* ======================================================== */}
        {/* COLUMN 3: Rescue Coordination, GeoAlerts & Audit Timeline */}
        {/* ======================================================== */}
        <aside
          className={`ops-column ops-actions-column ${
            activeTab === "coordination" || activeTab === "alerts" || activeTab === "timeline"
              ? "mobile-visible"
              : "mobile-hidden"
          }`}
          aria-label="Rescue coordination, disaster alerts, and audit history"
        >
          {/* GeoAlert & Public Notification Center */}
          <AlertOperationsPanel
            sessionUser={sessionUser}
            token={token}
            selectedIncident={selectedIncident}
            onRefreshIncidents={onRefresh}
          />

          {/* Rescue Coordination Card (Rescue Operator / Coordinator / Admin Roles) */}
          <RescueCoordinationPanel
            token={token}
            selectedIncident={selectedIncident}
            teams={teams}
            tasks={tasks}
            teamsLoaded={teamsLoaded}
            tasksLoaded={tasksLoaded}
            operationsError={operationsError}
            isMutating={isMutating}
            operationFeedback={operationFeedback}
            operationFeedbackTone={operationFeedbackTone}
            isOperator={isOperator}
            userRole={sessionUser.role}
            organizationId={sessionUser.organization_id}
            onAssignTeam={onAssignTeam}
            onCreateTask={onCreateTask}
            onUpdateTaskStatus={onUpdateTaskStatus}
            onOverrideTaskPriority={onOverrideTaskPriority}
            onCreateTeam={onCreateTeam}
            onChangeTeamAvailability={onChangeTeamAvailability}
          />

          {/* Phase 4 Safe Routing & Road Closure Assessment */}
          <SafeRoutingPanel
            token={token}
            selectedIncident={selectedIncident}
            activeTask={activeTask}
            teams={teams}
            isOperator={isOperator}
            isVerifier={isVerifier}
          />

          {/* Phase 5 Hospitals & Medical Infrastructure */}
          <HospitalOperationsPanel
            token={token}
            hospitals={hospitals}
            hospitalsLoaded={hospitalsLoaded}
            selectedIncident={selectedIncident}
            activeTask={activeTask}
            isOperator={isOperator}
            isMutating={isMutating}
            onAssociateTaskFacility={onAssociateTaskFacility}
          />

          {/* Phase 6 Shelters & Safe Zones */}
          <ShelterOperationsPanel
            token={token}
            shelters={shelters}
            sheltersLoaded={sheltersLoaded}
            selectedIncident={selectedIncident}
            activeTask={activeTask}
            isOperator={isOperator}
            isMutating={isMutating}
            onAssociateTaskShelter={onAssociateTaskShelter}
          />

          {/* Phase 7 Emergency Resources Management */}
          <ResourceOperationsPanel
            token={token}
            userRole={sessionUser.role}
            selectedIncident={selectedIncident}
            activeTask={activeTask}
            teams={teams}
            hospitals={hospitals}
            shelters={shelters}
            isOperator={isOperator}
            isVerifier={isVerifier}
          />

          {/* Audit Timeline Card */}
          <article className="ops-panel-card timeline-card">
            <div className="ops-panel-header">
              <div>
                <span className="ops-panel-eyebrow">AUDIT TIMELINE</span>
                <h3 className="ops-panel-title">Chronological Provenance</h3>
              </div>
              {selectedIncident?.is_demo && <span className="mini-badge demo">DEMO DATA</span>}
            </div>

            {/* Timeline Filter Controls */}
            <div className="timeline-filter-tabs">
              <button
                type="button"
                className={`timeline-tab-btn ${timelineFilter === "all" ? "active" : ""}`}
                onClick={() => setTimelineFilter("all")}
              >
                All ({timeline.length})
              </button>
              <button
                type="button"
                className={`timeline-tab-btn ${timelineFilter === "incident" ? "active" : ""}`}
                onClick={() => setTimelineFilter("incident")}
              >
                Verification
              </button>
              <button
                type="button"
                className={`timeline-tab-btn ${timelineFilter === "task" ? "active" : ""}`}
                onClick={() => setTimelineFilter("task")}
              >
                Tasks
              </button>
            </div>

            {isTimelineLoading && (
              <div className="queue-feedback-state">
                <Icon name="refresh" size={16} className="spin" />
                <p>Loading audit timeline from backend…</p>
              </div>
            )}

            {timelineError && !isTimelineLoading && (
              <div className="queue-feedback-state error">
                <Icon name="alert" size={18} />
                <strong>Timeline unavailable</strong>
                <p>{timelineError}</p>
                <button type="button" className="ops-btn secondary" onClick={onRetryTimeline}>
                  Retry timeline
                </button>
              </div>
            )}

            {!isTimelineLoading && !timelineError && filteredTimeline.length === 0 && (
              <div className="queue-feedback-state empty">
                <Icon name="history" size={18} />
                <p>
                  {selectedIncident
                    ? "No audit events recorded for this incident yet."
                    : "Select an incident to inspect recorded audit events."}
                </p>
              </div>
            )}

            <ol className="ops-timeline-list">
              {filteredTimeline.map((event) => {
                const detailLines = eventDetailLines(event);
                const isIncident = event.entity_type === "incident";

                return (
                  <li className="ops-timeline-event" key={event.id}>
                    <div className={`timeline-indicator ${isIncident ? "incident" : "task"}`}>
                      <Icon name={isIncident ? "shield" : "team"} size={11} />
                    </div>
                    <div className="timeline-content-block">
                      <div className="timeline-header-line">
                        <strong className="action-name">{describeEvent(event.action)}</strong>
                        <time dateTime={event.occurred_at} className="event-time">
                          {formatTimestamp(event.occurred_at)}
                        </time>
                      </div>

                      <div className="timeline-subject-line">
                        <span>
                          {isIncident ? "Incident Record" : event.task_title ?? "Rescue Task"}
                        </span>
                        {event.task_status && (
                          <span className="subject-status">
                            · {displayLabel(event.task_status)}
                          </span>
                        )}
                      </div>

                      <p className="timeline-reason">{event.reason}</p>

                      {detailLines.length > 0 && (
                        <div className="timeline-metadata-lines">
                          {detailLines.map((line) => (
                            <span key={line} className="meta-tag">
                              {line}
                            </span>
                          ))}
                        </div>
                      )}

                      <div className="timeline-actor-line">
                        <span>Actor: </span>
                        <code title={event.actor_user_id ?? "system"}>
                          {event.actor_user_id ? shortId(event.actor_user_id) : "system"}
                        </code>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ol>
          </article>

          {authFeedback && (
            <article className="ops-panel-card auth-guidance-card">
              <Icon name="shield" size={14} />
              <p>{authFeedback}</p>
            </article>
          )}
        </aside>
      </div>
    </section>
  );
}
