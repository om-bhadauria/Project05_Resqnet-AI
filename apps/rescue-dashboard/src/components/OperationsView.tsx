import { Icon } from "./Icon";
import {
  activeTaskForIncident,
  displayLabel,
  isRescueEligible,
  shortId,
  teamName,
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
  RescueTask,
  Team,
  TimelineEvent,
  User,
  VerificationAction,
} from "../types";

interface OperationsViewProps {
  sessionUser: User;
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
  operationsError: string | null;
  timeline: TimelineEvent[];
  timelineError: string | null;
  isTimelineLoading: boolean;
  reviewReason: string;
  verificationFeedback: string | null;
  isVerifying: boolean;
  isMutating: boolean;
  operationFeedback: string;
  authFeedback: string | null;
  isVerifier: boolean;
  isOperator: boolean;
  allowedActions: VerificationAction[];
  onSelectIncident: (id: string) => void;
  onRetryQueue: () => void;
  onRetryTimeline: () => void;
  onReviewReasonChange: (value: string) => void;
  onApplyVerification: (action: VerificationAction) => void;
  onAssignTeam: (team: Team) => void;
  onUpdateTaskStatus: (
    taskId: string,
    status: string,
    reason: string,
  ) => void;
  onRefresh: () => void;
  onSignOut: () => void;
}

export function OperationsView({
  sessionUser,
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
  operationsError,
  timeline,
  timelineError,
  isTimelineLoading,
  reviewReason,
  verificationFeedback,
  isVerifying,
  isMutating,
  operationFeedback,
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
  onUpdateTaskStatus,
  onRefresh,
  onSignOut,
}: OperationsViewProps) {
  const rescueEligible = selectedIncident
    ? isRescueEligible(selectedIncident.verification_status)
    : false;
  const activeTask = selectedIncident
    ? activeTaskForIncident(tasks, selectedIncident.id)
    : null;

  return (
    <section className="operations-workspace" aria-label="Incident operations">
      <div className="module-heading">
        <div>
          <p className="eyebrow">INCIDENT OPERATIONS</p>
          <h2>Verification, coordination and audit</h2>
          <p className="module-lede">
            Organization-scoped review queue and rescue coordination. Every
            transition is recorded by the local backend audit log.
          </p>
        </div>
        <div className="module-actions">
          <span className={"record-chip " + (demoSession ? "demo" : "operational")}>
            {demoSession ? "DEMO SESSION" : displayLabel(sessionUser.role).toUpperCase()}
          </span>
          <button type="button" onClick={onRefresh} disabled={isLoading || isMutating}>
            <Icon name="refresh" size={15} /> Refresh operations
          </button>
          <button type="button" onClick={onSignOut}>
            <Icon name="logout" size={15} /> Sign out
          </button>
        </div>
      </div>

      <div className="ops-grid">
        <aside className="surface queue-panel">
          <div className="section-heading">
            <div>
              <p className="eyebrow">REVIEW QUEUE</p>
              <h3>Organization records</h3>
            </div>
            <span className="queue-count">{incidents.length}</span>
          </div>

          {isLoading && <p className="muted">Loading organization queue…</p>}
          {queueError && !isLoading && (
            <div className="error-box">
              <strong>Queue unavailable</strong>
              <p>{queueError}</p>
              <button type="button" onClick={onRetryQueue}>
                Retry
              </button>
            </div>
          )}
          {!isLoading && !queueError && incidents.length === 0 && (
            <p className="muted">No records are visible to this organization.</p>
          )}

          <div className="queue-list">
            {incidents.map((incident) => (
              <button
                type="button"
                className={
                  "queue-item " + (selectedId === incident.id ? "active" : "")
                }
                key={incident.id}
                onClick={() => onSelectIncident(incident.id)}
              >
                <span className={"risk-bar " + incident.estimated_risk} />
                <div>
                  <span className="queue-meta">
                    <code>#{shortId(incident.id)}</code>
                    {incident.is_demo ? (
                      <span className="demo-mini">DEMO</span>
                    ) : (
                      <span className="operational-mini">OPERATIONAL</span>
                    )}
                  </span>
                  <strong>{incident.location.label}</strong>
                  <span>
                    {displayLabel(incident.category)} ·{" "}
                    {displayLabel(incident.observed_status)} ·{" "}
                    {displayLabel(incident.estimated_risk)} risk
                  </span>
                  <span className="coordinate-text">
                    {formatCoordinates(incident.location)}
                  </span>
                </div>
                <span
                  className={"tiny-pill " + incident.verification_status}
                >
                  {displayLabel(incident.verification_status)}
                </span>
              </button>
            ))}
          </div>
        </aside>

        <section className="ops-center">
          <div className="ops-session-strip">
            <div>
              <span className="eyebrow">AUTHENTICATED SESSION</span>
              <strong>{sessionUser.email}</strong>
              <span>
                Role {displayLabel(sessionUser.role)} · organization{" "}
                {shortId(sessionUser.organization_id)}
              </span>
            </div>
            <span className="state-chip live">SERVER-ENFORCED SCOPE</span>
          </div>

          {selectedIncident ? (
            <article className="surface incident-detail">
              <p className="eyebrow">INCIDENT REVIEW</p>
              <div className="title-row">
                <h2>{selectedIncident.location.label}</h2>
                {selectedIncident.is_demo ? (
                  <span className="demo-chip">DEMO DATA</span>
                ) : (
                  <span className="operational-mini">OPERATIONAL</span>
                )}
              </div>
              <p className="description">{selectedIncident.description}</p>

              <dl className="detail-grid">
                <div className="wide">
                  <dt>Incident ID</dt>
                  <dd className="mono">{selectedIncident.id}</dd>
                </div>
                <div>
                  <dt>Category</dt>
                  <dd className="capitalize">
                    {displayLabel(selectedIncident.category)}
                  </dd>
                </div>
                <div>
                  <dt>Observed status</dt>
                  <dd className="capitalize">
                    {displayLabel(selectedIncident.observed_status)}
                  </dd>
                </div>
                <div>
                  <dt>Estimated risk</dt>
                  <dd
                    className={
                      "capitalize risk-text " + selectedIncident.estimated_risk
                    }
                  >
                    {displayLabel(selectedIncident.estimated_risk)}
                  </dd>
                </div>
                <div>
                  <dt>Verification</dt>
                  <dd>
                    <span
                      className={
                        "tiny-pill " + selectedIncident.verification_status
                      }
                    >
                      {displayLabel(selectedIncident.verification_status)}
                    </span>
                  </dd>
                </div>
                <div>
                  <dt>Record type</dt>
                  <dd>
                    {selectedIncident.is_demo
                      ? "Demo fixture"
                      : "Operational record"}
                  </dd>
                </div>
                <div>
                  <dt>Observed at</dt>
                  <dd>{formatTime(selectedIncident.observed_at)}</dd>
                </div>
                <div className="wide">
                  <dt>Coordinates</dt>
                  <dd className="mono">
                    {formatCoordinates(selectedIncident.location)}
                  </dd>
                </div>
                <div className="wide">
                  <dt>Active coordination task</dt>
                  <dd>
                    {activeTask
                      ? activeTask.title +
                        " · " +
                        displayLabel(activeTask.status) +
                        " · " +
                        teamName(teams, activeTask.assigned_team_id)
                      : "None recorded for this incident"}
                  </dd>
                </div>
              </dl>

              <p className="risk-note">
                Estimated risk, observed status and verification are separate
                indicators. Lower assessed risk is not a safety guarantee.
              </p>
            </article>
          ) : (
            <article className="surface empty-access">
              <p className="eyebrow">INCIDENT REVIEW</p>
              <h2>{isLoading ? "Loading review queue" : "No incident selected"}</h2>
              <p>
                {isLoading
                  ? "The organization queue is being loaded from the local API."
                  : "Select an organization record from the review queue."}
              </p>
            </article>
          )}

          {isVerifier && selectedIncident && (
            <article className="surface verification-card">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">VERIFICATION REVIEW</p>
                  <h2>Evidence-review actions</h2>
                </div>
                <span className="demo-chip">AUTHENTICATED API</span>
              </div>

              <div className="verification-current">
                <span>Current verification state</span>
                <strong
                  className={"tiny-pill " + selectedIncident.verification_status}
                >
                  {displayLabel(selectedIncident.verification_status)}
                </strong>
              </div>

              {allowedActions.length > 0 ? (
                <>
                  <label className="review-note" htmlFor="review-reason">
                    Review note (recorded with the audit event)
                    <textarea
                      id="review-reason"
                      value={reviewReason}
                      onChange={(event) =>
                        onReviewReasonChange(event.target.value)
                      }
                      maxLength={500}
                      rows={3}
                      placeholder="Describe the evidence or reason for this transition."
                      disabled={isVerifying}
                    />
                    <span className="hint">
                      {reviewReason.trim().length}/500 characters · minimum 3
                    </span>
                  </label>
                  <div className="verification-actions">
                    {allowedActions.map((action) => (
                      <button
                        type="button"
                        key={action.status}
                        className={"action-btn " + action.tone}
                        disabled={
                          isVerifying || reviewReason.trim().length < 3
                        }
                        onClick={() => onApplyVerification(action)}
                      >
                        {action.label}
                      </button>
                    ))}
                  </div>
                  <p className="hint">
                    Only transitions accepted by the backend state machine are
                    shown. A failed transition refreshes the recorded state.
                  </p>
                </>
              ) : (
                <p className="terminal-note">
                  This record is in a terminal verification state. No further
                  verification actions are permitted.
                </p>
              )}

              {verificationFeedback && (
                <p className="assignment-notice">{verificationFeedback}</p>
              )}
              <p className="risk-note">
                Submission is not confirmation. A citizen report stays unverified
                until this authenticated action succeeds and the backend records
                it.
              </p>
            </article>
          )}

          {isOperator && selectedIncident && !selectedIncident.is_demo && (
            <article className="surface verification-card">
              <div className="intel-heading">
                <span className="intel-icon">
                  <Icon name="shield" size={16} />
                </span>
                <h3>Verifier review required</h3>
                <span className="state-chip neutral">ROLE SEPARATION</span>
              </div>
              <p className="hint">
                This session has the rescue-operator role. Verification
                transitions are restricted to verifier accounts and are enforced
                by the backend; the operator can coordinate reviewed incidents
                only.
              </p>
            </article>
          )}
        </section>

        <aside className="ops-side">
          {isOperator ? (
            <article className="surface assignment-card">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">RESCUE COORDINATION</p>
                  <h2>Team assignment</h2>
                </div>
                <span className="simulation-label">NO REAL DISPATCH</span>
              </div>

              <p className={rescueEligible ? "hint" : "risk-note"}>
                {!selectedIncident
                  ? "Select a corroborated or verified incident to create a coordination task."
                  : rescueEligible
                    ? activeTask
                      ? "An active task exists. Assigning another available team records a reassignment in the audit history."
                      : "This incident is " +
                        displayLabel(selectedIncident.verification_status) +
                        " and may be converted into a rescue task."
                    : "This incident is " +
                      displayLabel(selectedIncident.verification_status) +
                      ". Only corroborated or verified incidents may become a rescue task; continue the verification review first."}
              </p>

              {!teamsLoaded && !operationsError && (
                <p className="muted">Loading organization team roster…</p>
              )}
              {operationsError && !teamsLoaded && (
                <p className="intel-error">{operationsError}</p>
              )}

              <div className="team-grid">
                {teams.map((team) => {
                  const assignedToThis = activeTask?.assigned_team_id === team.id;
                  const canAssign =
                    rescueEligible &&
                    team.availability === "available" &&
                    !assignedToThis;
                  return (
                    <div className="team" key={team.id}>
                      <div>
                        <strong>{team.name}</strong>
                        <span>{team.capability}</span>
                        {team.is_demo && <span className="demo-mini">DEMO</span>}
                      </div>
                      <span
                        className={"availability " + team.availability}
                      >
                        {displayLabel(team.availability)}
                      </span>
                      <button
                        type="button"
                        disabled={isMutating || !canAssign}
                        onClick={() => onAssignTeam(team)}
                        title={
                          canAssign
                            ? activeTask
                              ? "Reassign the active coordination task to this team"
                              : "Create a coordination task and assign this team"
                            : "Only available teams on a corroborated or verified incident can be assigned"
                        }
                      >
                        {!rescueEligible
                          ? "Not eligible"
                          : assignedToThis
                            ? "Assigned"
                            : team.availability !== "available"
                              ? "Unavailable"
                              : activeTask
                                ? "Reassign"
                                : "Assign team"}
                      </button>
                    </div>
                  );
                })}
              </div>
              <p className="assignment-notice">{operationFeedback}</p>
            </article>
          ) : (
            <article className="surface assignment-card">
              <div className="intel-heading">
                <span className="intel-icon">
                  <Icon name="team" size={16} />
                </span>
                <h3>Rescue coordination</h3>
                <span className="state-chip neutral">OPERATOR ONLY</span>
              </div>
              <p className="hint">
                Team assignment and task status updates require the rescue-operator
                role. This verifier session can review incidents and record
                verification transitions.
              </p>
            </article>
          )}

          {isOperator && (
            <article className="surface task-panel">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">TASK RECORDS</p>
                  <h3>Coordination status</h3>
                </div>
                <span className="queue-count">{tasks.length}</span>
              </div>
              {!tasksLoaded && !operationsError && (
                <p className="muted">Loading task records…</p>
              )}
              {tasksLoaded && tasks.length === 0 && (
                <p className="muted">No coordination tasks recorded yet.</p>
              )}
              <div className="task-list">
                {tasks.map((task) => (
                  <div key={task.id} className="task-item">
                    <div>
                      <strong>{task.title}</strong>
                      <span>
                        {teamName(teams, task.assigned_team_id)} ·{" "}
                        {displayLabel(task.priority)} priority ·{" "}
                        {displayLabel(task.status)}
                      </span>
                      <span
                        className={
                          task.is_demo ? "demo-mini" : "operational-mini"
                        }
                      >
                        {task.is_demo ? "DEMO" : "OPERATIONAL"}
                      </span>
                    </div>
                    <div className="task-actions">
                      {task.status === "assigned" && (
                        <>
                          <button
                            type="button"
                            disabled={isMutating}
                            onClick={() =>
                              onUpdateTaskStatus(
                                task.id,
                                "in_progress",
                                "Operator started task execution.",
                              )
                            }
                          >
                            Start
                          </button>
                          <button
                            type="button"
                            disabled={isMutating}
                            onClick={() =>
                              onUpdateTaskStatus(
                                task.id,
                                "cancelled",
                                "Operator cancelled task.",
                              )
                            }
                          >
                            Cancel
                          </button>
                        </>
                      )}
                      {task.status === "in_progress" && (
                        <>
                          <button
                            type="button"
                            disabled={isMutating}
                            onClick={() =>
                              onUpdateTaskStatus(
                                task.id,
                                "completed",
                                "Operator completed task.",
                              )
                            }
                          >
                            Complete
                          </button>
                          <button
                            type="button"
                            disabled={isMutating}
                            onClick={() =>
                              onUpdateTaskStatus(
                                task.id,
                                "cancelled",
                                "Operator cancelled task.",
                              )
                            }
                          >
                            Cancel
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </article>
          )}

          <article className="surface timeline-card">
            <div className="section-heading">
              <div>
                <p className="eyebrow">AUDIT TIMELINE</p>
                <h3>Chronological history</h3>
              </div>
              {selectedIncident?.is_demo && (
                <span className="demo-chip">DEMO DATA</span>
              )}
            </div>
            <p className="hint">
              Organization-scoped verification, observed-status, assignment and
              task-status audit events for the selected incident.
            </p>

            {isTimelineLoading && (
              <p className="muted">Loading audit timeline…</p>
            )}
            {timelineError && !isTimelineLoading && (
              <div className="error-box">
                <strong>Timeline unavailable</strong>
                <p>{timelineError}</p>
                <button type="button" onClick={onRetryTimeline}>
                  Retry
                </button>
              </div>
            )}
            {!isTimelineLoading && !timelineError && timeline.length === 0 && (
              <p className="muted">
                No audit events are recorded for this incident yet.
              </p>
            )}

            <ol className="timeline-list">
              {timeline.map((event) => {
                const detailLines = eventDetailLines(event);
                return (
                  <li className="timeline-event" key={event.id}>
                    <span
                      className={
                        "timeline-dot " +
                        (event.entity_type === "incident"
                          ? "incident"
                          : "rescue-task")
                      }
                    />
                    <div className="timeline-body">
                      <div className="timeline-heading">
                        <strong>{describeEvent(event.action)}</strong>
                        <time dateTime={event.occurred_at}>
                          {formatTimestamp(event.occurred_at)}
                        </time>
                      </div>
                      <span className="timeline-subject">
                        {event.entity_type === "incident"
                          ? "Incident record"
                          : event.task_title ?? "Rescue task"}
                        {event.task_status && (
                          <em> · {displayLabel(event.task_status)}</em>
                        )}
                      </span>
                      <p>{event.reason}</p>
                      {detailLines.length > 0 && (
                        <div className="timeline-details">
                          {detailLines.map((line) => (
                            <span key={line}>{line}</span>
                          ))}
                        </div>
                      )}
                      <span className="timeline-actor">
                        Actor{" "}
                        <code title={event.actor_user_id ?? "system"}>
                          {event.actor_user_id
                            ? shortId(event.actor_user_id)
                            : "system"}
                        </code>
                      </span>
                    </div>
                  </li>
                );
              })}
            </ol>
          </article>

          {authFeedback && (
            <article className="surface ops-note">
              <p className="hint">{authFeedback}</p>
            </article>
          )}
        </aside>
      </div>
    </section>
  );
}
