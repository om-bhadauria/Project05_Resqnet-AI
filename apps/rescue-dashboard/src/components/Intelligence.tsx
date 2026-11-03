import { Icon } from "./Icon";
import { displayLabel, prioritizeIncidents, riskRank } from "../rescueState";
import { formatTime } from "../format";
import type { Incident, Team } from "../types";

interface IntelligenceProps {
  incidents: Incident[];
  selectedIncident: Incident | null;
  teams: Team[];
  teamsLoaded: boolean;
  operationsError: string | null;
  isOperator: boolean;
  onSelectIncident: (id: string) => void;
  onOpenOperations: () => void;
}

interface UnavailableSectionProps {
  id: string;
  title: string;
  icon: string;
  requirement: string;
  explanation: string;
}

function UnavailableSection({
  id,
  title,
  icon,
  requirement,
  explanation,
}: UnavailableSectionProps) {
  return (
    <article className="intel-card intel-unavailable" id={id}>
      <div className="intel-heading">
        <span className="intel-icon">
          <Icon name={icon} size={16} />
        </span>
        <h3>{title}</h3>
        <span className="state-chip unavailable">UNAVAILABLE</span>
      </div>
      <p>{explanation}</p>
      <span className="intel-requirement">{requirement}</span>
    </article>
  );
}

export function Intelligence({
  incidents,
  selectedIncident,
  teams,
  teamsLoaded,
  operationsError,
  isOperator,
  onSelectIncident,
  onOpenOperations,
}: IntelligenceProps) {
  const prioritized = prioritizeIncidents(incidents);

  return (
    <aside className="intel-panel" aria-label="Rescue intelligence">
      <div className="intel-panel-heading">
        <div>
          <p className="eyebrow">RESCUE INTELLIGENCE</p>
          <h2>Actionable context</h2>
        </div>
        <span className="intel-count">{incidents.length} records</span>
      </div>

      {selectedIncident ? (
        <article className="intel-card selected-intel">
          <div className="intel-heading">
            <span className="intel-icon">
              <Icon name="location" size={16} />
            </span>
            <h3>{selectedIncident.location.label}</h3>
            {selectedIncident.is_demo ? (
              <span className="record-chip demo">DEMO</span>
            ) : (
              <span className="record-chip operational">OPERATIONAL</span>
            )}
          </div>
          <p>{selectedIncident.description}</p>
          <div className="selected-tags">
            <span className={"risk-chip " + selectedIncident.estimated_risk}>
              {displayLabel(selectedIncident.estimated_risk)} risk
            </span>
            <span className={"state-chip " + selectedIncident.verification_status}>
              {displayLabel(selectedIncident.verification_status)}
            </span>
            <span className="state-chip neutral">
              {displayLabel(selectedIncident.observed_status)}
            </span>
          </div>
          <div className="selected-meta">
            <span>Observed {formatTime(selectedIncident.observed_at)}</span>
            <span>Category: {displayLabel(selectedIncident.category)}</span>
          </div>
          <button type="button" className="intel-action" onClick={onOpenOperations}>
            <Icon name="shield" size={15} /> Open in incident operations
          </button>
        </article>
      ) : (
        <article className="intel-card selected-intel empty">
          <div className="intel-heading">
            <span className="intel-icon">
              <Icon name="location" size={16} />
            </span>
            <h3>No incident selected</h3>
          </div>
          <p>
            Select a map marker or a prioritized record to inspect its stored
            details and open the review workflow.
          </p>
        </article>
      )}

      <UnavailableSection
        id="intel-hospitals"
        title="Nearest hospitals"
        icon="hospital"
        requirement="Requires facility coordinates, capacity and availability feeds."
        explanation="The current API contract has no hospital registry, capacity feed or facility coordinates. No distance, travel time, bed count or ranking is calculated or shown."
      />

      <UnavailableSection
        id="intel-safe-zones"
        title="Safe zones"
        icon="shield"
        requirement="Requires verified hazard-clearance geometry and freshness."
        explanation="No verified safe-zone geometry exists. An area is never labelled safe because risk is low or data is missing."
      />

      <UnavailableSection
        id="intel-shelters"
        title="Emergency shelters"
        icon="shelter"
        requirement="Requires a shelter registry with occupancy and status."
        explanation="No shelter registry, capacity feed or operational status source is connected. No shelter count is shown as zero, because zero would imply none exist."
      />

      <UnavailableSection
        id="intel-routes"
        title="Evacuation routes"
        icon="route"
        requirement="Requires a routing engine plus verified road and hazard conditions."
        explanation="No routing engine is connected, so no calculated route is displayed. Even a calculated route would be labelled separately from a verified safe evacuation route. Nothing here is labelled safe."
      />

      <article className="intel-card" id="intel-teams">
        <div className="intel-heading">
          <span className="intel-icon">
            <Icon name="team" size={16} />
          </span>
          <h3>Rescue team availability</h3>
          <span className="state-chip live">
            {teamsLoaded ? "API ROSTER" : "NOT LOADED"}
          </span>
        </div>

        {!isOperator ? (
          <p>
            Team rosters are restricted to the rescue-operator role. Sign in with
            a seeded rescue operator account to load organization teams.
          </p>
        ) : operationsError && !teamsLoaded ? (
          <p className="intel-error">{operationsError}</p>
        ) : !teamsLoaded ? (
          <p>Loading the organization team roster…</p>
        ) : teams.length === 0 ? (
          <p>No rescue teams are registered for this organization.</p>
        ) : (
          <ul className="team-intel-list">
            {teams.map((team) => (
              <li key={team.id}>
                <div>
                  <strong>{team.name}</strong>
                  <span>{team.capability}</span>
                </div>
                <div className="team-intel-tags">
                  {team.is_demo && <span className="record-chip demo">DEMO</span>}
                  <span className={"state-chip " + team.availability}>
                    {displayLabel(team.availability)}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        )}
        <span className="intel-requirement">
          Team records carry name, capability and availability only. No location,
          live tracking or dispatch status exists, so teams are not plotted on the
          map.
        </span>
      </article>

      <article className="intel-card" id="intel-prioritization">
        <div className="intel-heading">
          <span className="intel-icon">
            <Icon name="pulse" size={16} />
          </span>
          <h3>Incident prioritization</h3>
          <span className="state-chip neutral">TRIAGE AID</span>
        </div>

        {prioritized.length === 0 ? (
          <p>
            No organization incidents are loaded. The priority list will populate
            from the authenticated review queue.
          </p>
        ) : (
          <ol className="priority-list">
            {prioritized.map((incident, index) => (
              <li key={incident.id}>
                <button
                  type="button"
                  className={
                    "priority-row" +
                    (incident.id === selectedIncident?.id ? " selected" : "")
                  }
                  onClick={() => onSelectIncident(incident.id)}
                >
                  <span className="priority-rank">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <span className="priority-body">
                    <strong>{incident.location.label}</strong>
                    <span>
                      {displayLabel(incident.category)} ·{" "}
                      {displayLabel(incident.observed_status)} ·{" "}
                      {displayLabel(incident.verification_status)}
                    </span>
                  </span>
                  <span
                    className={"priority-risk risk-" + riskRank(incident.estimated_risk)}
                  >
                    {displayLabel(incident.estimated_risk)}
                  </span>
                </button>
              </li>
            ))}
          </ol>
        )}
        <span className="intel-requirement">
          Deterministic client-side ordering by estimated risk, observed status and
          verification state. It is a triage aid, not a prediction, validated
          severity model or safety statement.
        </span>
      </article>
    </aside>
  );
}
