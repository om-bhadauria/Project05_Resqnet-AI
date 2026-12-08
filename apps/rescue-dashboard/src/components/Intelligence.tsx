import { Icon } from "./Icon";
import {
  displayLabel,
  formatFacilityBedValue,
  formatShelterCapacityValue,
  prioritizeIncidents,
  rankHospitalsForIncident,
  rankSheltersForIncident,
  riskRank,
} from "../rescueState";
import { formatTime } from "../format";
import type { Incident, MedicalFacility, ShelterRecord, Team } from "../types";

interface IntelligenceProps {
  incidents: Incident[];
  selectedIncident: Incident | null;
  teams: Team[];
  teamsLoaded: boolean;
  hospitals?: MedicalFacility[];
  hospitalsLoaded?: boolean;
  shelters?: ShelterRecord[];
  sheltersLoaded?: boolean;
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
  hospitals = [],
  hospitalsLoaded = false,
  shelters = [],
  sheltersLoaded = false,
  operationsError,
  isOperator,
  onSelectIncident,
  onOpenOperations,
}: IntelligenceProps) {
  const prioritized = prioritizeIncidents(incidents);
  const nearestHospitals = rankHospitalsForIncident(
    hospitals,
    selectedIncident,
  ).slice(0, 3);
  const nearestShelters = rankSheltersForIncident(
    shelters,
    selectedIncident,
    "shelter",
  ).slice(0, 3);
  const nearestSafeZones = rankSheltersForIncident(
    shelters,
    selectedIncident,
    "safe_zone",
  ).slice(0, 3);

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

      <article className="intel-card" id="intel-hospitals">
        <div className="intel-heading">
          <span className="intel-icon">
            <Icon name="hospital" size={16} />
          </span>
          <h3>Nearest medical facilities</h3>
          <span className={hospitalsLoaded ? "state-chip live" : "state-chip unavailable"}>
            {hospitalsLoaded ? "API REGISTRY" : "NOT LOADED"}
          </span>
        </div>

        {!hospitalsLoaded ? (
          <p>Waiting for GET /hospitals medical facility registry.</p>
        ) : nearestHospitals.length === 0 ? (
          <p>No scoped medical facilities registered in the active organization.</p>
        ) : (
          <div className="intel-list">
            {nearestHospitals.map((facility) => (
              <div key={facility.id} className="intel-item">
                <div>
                  <strong>{facility.name}</strong>
                  <span>
                    {facility.verification_status} · {facility.operational_status} · ED{" "}
                    {facility.emergency_department_status}
                    {facility.is_demo ? " · DEMO" : ""}
                  </span>
                  <span>
                    Beds:{" "}
                    {formatFacilityBedValue(facility.capacity.available_beds)} /{" "}
                    {formatFacilityBedValue(facility.capacity.total_beds)} (
                    {facility.capacity.capacity_verification_status} ·{" "}
                    {facility.capacity.freshness})
                  </span>
                </div>
                <span className="state-chip neutral">
                  {facility.straightLineKm !== null
                    ? `${facility.straightLineKm} km`
                    : facility.facility_type}
                </span>
              </div>
            ))}
          </div>
        )}
        <span className="intel-requirement">
          Straight-line distance only; open Operations for Safe Route checks and task linking.
        </span>
      </article>

      <article className="intel-card" id="intel-safe-zones">
        <div className="intel-heading">
          <span className="intel-icon">
            <Icon name="shield" size={16} />
          </span>
          <h3>Designated safe zones</h3>
          <span className={sheltersLoaded ? "state-chip live" : "state-chip unavailable"}>
            {sheltersLoaded ? "API REGISTRY" : "NOT LOADED"}
          </span>
        </div>

        {!sheltersLoaded ? (
          <p>Waiting for GET /shelters safe-zone registry.</p>
        ) : nearestSafeZones.length === 0 ? (
          <p>No designated safe zones registered in the active organization.</p>
        ) : (
          <div className="intel-list">
            {nearestSafeZones.map((zone) => (
              <div key={zone.id} className="intel-item">
                <div>
                  <strong>{zone.name}</strong>
                  <span>
                    {zone.verification_status} · {zone.operational_status} · Flood:{" "}
                    {zone.flood_risk_context.risk_level ?? "unassessed"}
                    {zone.is_demo ? " · DEMO" : ""}
                  </span>
                  <span>
                    Capacity:{" "}
                    {formatShelterCapacityValue(zone.capacity.available_capacity)} /{" "}
                    {formatShelterCapacityValue(zone.capacity.total_capacity)} (
                    {zone.capacity.capacity_verification_status} · {zone.capacity.freshness})
                  </span>
                </div>
                <span className="state-chip neutral">
                  {zone.straightLineKm !== null
                    ? `${zone.straightLineKm} km`
                    : zone.facility_type}
                </span>
              </div>
            ))}
          </div>
        )}
        <span className="intel-requirement">
          Low modelled flood risk never verifies physical structural safety; check Operations before routing.
        </span>
      </article>

      <article className="intel-card" id="intel-shelters">
        <div className="intel-heading">
          <span className="intel-icon">
            <Icon name="shelter" size={16} />
          </span>
          <h3>Emergency shelters</h3>
          <span className={sheltersLoaded ? "state-chip live" : "state-chip unavailable"}>
            {sheltersLoaded ? "API REGISTRY" : "NOT LOADED"}
          </span>
        </div>

        {!sheltersLoaded ? (
          <p>Waiting for GET /shelters emergency shelter registry.</p>
        ) : nearestShelters.length === 0 ? (
          <p>No emergency shelters registered in the active organization.</p>
        ) : (
          <div className="intel-list">
            {nearestShelters.map((shelter) => (
              <div key={shelter.id} className="intel-item">
                <div>
                  <strong>{shelter.name}</strong>
                  <span>
                    {shelter.verification_status} · {shelter.operational_status} ·{" "}
                    {shelter.physical_safety_assessed ? "Safety assessed" : "Safety NOT assessed"}
                    {shelter.is_demo ? " · DEMO" : ""}
                  </span>
                  <span>
                    Spots:{" "}
                    {formatShelterCapacityValue(shelter.capacity.available_capacity)} /{" "}
                    {formatShelterCapacityValue(shelter.capacity.total_capacity)} (
                    {shelter.capacity.capacity_verification_status} · {shelter.capacity.freshness})
                  </span>
                </div>
                <span className="state-chip neutral">
                  {shelter.straightLineKm !== null
                    ? `${shelter.straightLineKm} km`
                    : shelter.facility_type}
                </span>
              </div>
            ))}
          </div>
        )}
        <span className="intel-requirement">
          Missing capacity remains Unknown (distinct from 0). Straight-line distance only.
        </span>
      </article>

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
            Team rosters are restricted to rescue operator, coordinator, or
            administrator accounts. Sign in with an authorized coordination
            account to load organization teams.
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
