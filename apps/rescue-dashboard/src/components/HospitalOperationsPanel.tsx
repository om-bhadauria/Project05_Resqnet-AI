import { useMemo, useState } from "react";
import { Icon } from "./Icon";
import { calculateSafeRoute } from "../api";
import { formatTimestamp } from "../format";
import {
  formatFacilityBedValue,
  incidentCoordinates,
  rankHospitalsForIncident,
} from "../rescueState";
import type {
  Incident,
  MedicalFacility,
  RescueTask,
  RouteCalculationData,
  TravelMode,
} from "../types";

interface HospitalOperationsPanelProps {
  token: string | null;
  hospitals: MedicalFacility[];
  hospitalsLoaded: boolean;
  selectedIncident: Incident | null;
  activeTask: RescueTask | null;
  isOperator: boolean;
  isMutating: boolean;
  onAssociateTaskFacility: (
    taskId: string,
    destinationFacilityId: string | null,
    reason: string,
    expectedVersion?: number,
  ) => Promise<boolean>;
}

export function HospitalOperationsPanel({
  token,
  hospitals,
  hospitalsLoaded,
  selectedIncident,
  activeTask,
  isOperator,
  isMutating,
  onAssociateTaskFacility,
}: HospitalOperationsPanelProps) {
  const [search, setSearch] = useState("");
  const [facilityType, setFacilityType] = useState("");
  const [capability, setCapability] = useState("");
  const [travelMode, setTravelMode] = useState<TravelMode>("heavy_rescue");
  const [routeResult, setRouteResult] = useState<RouteCalculationData | null>(null);
  const [routingError, setRoutingError] = useState<string | null>(null);
  const [isRouting, setIsRouting] = useState(false);
  const [associationReason, setAssociationReason] = useState(
    "Advisory medical receiving destination identified by rescue operator.",
  );

  const ranked = useMemo(
    () => rankHospitalsForIncident(hospitals, selectedIncident),
    [hospitals, selectedIncident],
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const cap = capability.trim().toLowerCase();
    return ranked.filter((item) => {
      if (facilityType && item.facility_type !== facilityType) return false;
      if (
        cap &&
        !item.services_capabilities.some((c) => c.toLowerCase().includes(cap))
      ) {
        return false;
      }
      if (q) {
        const hay = [item.name, item.city, ...item.services_capabilities]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [ranked, search, facilityType, capability]);

  async function assessRouteToFacility(facility: MedicalFacility) {
    if (!token) return;
    setIsRouting(true);
    setRoutingError(null);
    setRouteResult(null);
    const incCoords = selectedIncident ? incidentCoordinates(selectedIncident) : null;
    const origin =
      selectedIncident && incCoords
        ? {
            latitude: incCoords.latitude,
            longitude: incCoords.longitude,
            label: selectedIncident.location.label,
          }
        : {
            latitude: facility.latitude + 0.015,
            longitude: facility.longitude + 0.015,
            label: "Staging Reference Point",
          };
    try {
      const result = await calculateSafeRoute(token, {
        origin,
        destination_facility_id: facility.id,
        destination_type: "hospital",
        rescue_task_id: activeTask?.id,
        travel_mode: travelMode,
        preference: "safest_feasible",
        avoid_verified_closures: true,
        include_predicted_flood_zones: true,
      });
      setRouteResult(result);
    } catch (err) {
      setRoutingError(
        err instanceof Error
          ? err.message
          : "Safe route assessment could not be completed.",
      );
    } finally {
      setIsRouting(false);
    }
  }

  return (
    <article className="ops-panel-card" id="ops-hospitals">
      <div className="ops-panel-header">
        <div>
          <span className="ops-panel-eyebrow">MEDICAL INFRASTRUCTURE (PHASE 5)</span>
          <h3 className="ops-panel-title">
            Nearby Hospitals &amp; Advisory Destination Linking
          </h3>
        </div>
        <span className="state-chip neutral">
          {hospitalsLoaded ? `${filtered.length} matching` : "Not loaded"}
        </span>
      </div>

      <p className="ops-panel-note">
        Facility proximity shows straight-line km (never road distance). Linking a
        facility or assessing a route is strictly advisory: it never reserves beds,
        contacts hospitals, dispatches ambulances, or alters task status.
      </p>

      <div className="coord-form-row" style={{ marginBottom: 12 }}>
        <label className="coord-field">
          <span>Search facility</span>
          <input
            placeholder="Name, city, capability…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>
        <label className="coord-field">
          <span>Facility type</span>
          <select
            value={facilityType}
            onChange={(e) => setFacilityType(e.target.value)}
          >
            <option value="">All facility types</option>
            <option value="hospital">Hospital</option>
            <option value="trauma_center">Trauma Center</option>
            <option value="clinic">Clinic</option>
            <option value="field_hospital">Field Hospital</option>
            <option value="medical_supply_hub">Medical Supply Hub</option>
          </select>
        </label>
        <label className="coord-field">
          <span>Specialty / capability</span>
          <input
            placeholder="e.g. trauma, icu"
            value={capability}
            onChange={(e) => setCapability(e.target.value)}
          />
        </label>
        <label className="coord-field">
          <span>Route travel mode</span>
          <select
            value={travelMode}
            onChange={(e) => setTravelMode(e.target.value as TravelMode)}
          >
            <option value="heavy_rescue">Heavy Rescue Mode</option>
            <option value="driving">Driving Mode</option>
          </select>
        </label>
      </div>

      {activeTask && (
        <div
          style={{
            marginBottom: 12,
            padding: "8px 10px",
            border: "1px solid var(--line, #2a3a4a)",
            borderRadius: 6,
            fontSize: "0.85rem",
          }}
        >
          <div>
            <strong>Active Task:</strong> {activeTask.title} ({activeTask.status})
            {" · "}
            <strong>Linked Facility:</strong>{" "}
            {activeTask.destination_facility_id
              ? hospitals.find((h) => h.id === activeTask.destination_facility_id)
                  ?.name ?? activeTask.destination_facility_id
              : "None"}
          </div>
          {isOperator && (
            <div style={{ display: "flex", gap: 8, marginTop: 6, alignItems: "flex-end" }}>
              <label className="coord-field" style={{ flex: 1 }}>
                <span>Advisory link reason</span>
                <input
                  placeholder="Audit reason for linking/unlinking destination…"
                  value={associationReason}
                  onChange={(e) => setAssociationReason(e.target.value)}
                />
              </label>
              {activeTask.destination_facility_id && (
                <button
                  type="button"
                  className="secondary-btn"
                  disabled={isMutating}
                  onClick={() =>
                    void onAssociateTaskFacility(
                      activeTask.id,
                      null,
                      associationReason.trim() || "Cleared facility link",
                      activeTask.version,
                    )
                  }
                >
                  Clear Link
                </button>
              )}
            </div>
          )}
        </div>
      )}

      {!hospitalsLoaded ? (
        <p className="ops-empty">Facility registry has not finished loading.</p>
      ) : filtered.length === 0 ? (
        <p className="ops-empty">No facilities match the current filter.</p>
      ) : (
        <div style={{ display: "grid", gap: 10 }}>
          {filtered.slice(0, 8).map((facility) => {
            const availBeds = formatFacilityBedValue(facility.capacity.available_beds);
            const totalBeds = formatFacilityBedValue(facility.capacity.total_beds);
            const availIcu = formatFacilityBedValue(facility.capacity.available_icu_beds);
            const totalIcu = formatFacilityBedValue(facility.capacity.icu_beds);
            const isLinked = activeTask?.destination_facility_id === facility.id;

            return (
              <div
                key={facility.id}
                style={{
                  border: "1px solid var(--line, #2a3a4a)",
                  borderRadius: 6,
                  padding: "10px 12px",
                }}
              >
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    gap: 8,
                    flexWrap: "wrap",
                  }}
                >
                  <div>
                    <strong>{facility.name}</strong>{" "}
                    {facility.is_demo && <span className="mini-badge demo">DEMO</span>}
                    {isLinked && (
                      <span className="mini-badge operational">LINKED TO TASK</span>
                    )}
                  </div>
                  <span className="state-chip neutral">
                    {facility.straightLineKm !== null
                      ? `${facility.straightLineKm} km straight-line`
                      : facility.facility_type}
                  </span>
                </div>

                <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 6 }}>
                  <span className="mini-badge">
                    Facility: {facility.verification_status}
                  </span>
                  <span className="mini-badge">
                    Ops: {facility.operational_status}
                  </span>
                  <span className="mini-badge">
                    ED: {facility.emergency_department_status}
                  </span>
                  <span className="mini-badge">
                    Cap Verif: {facility.capacity.capacity_verification_status} (
                    {facility.capacity.freshness})
                  </span>
                </div>

                <p style={{ margin: "6px 0", fontSize: "0.84rem" }}>
                  Beds (Avail/Total): <strong>{availBeds} / {totalBeds}</strong> · ICU:{" "}
                  <strong>{availIcu} / {totalIcu}</strong> · Specialties:{" "}
                  {facility.services_capabilities.length > 0
                    ? facility.services_capabilities.join(", ")
                    : "Unspecified"}
                </p>

                <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className="secondary-btn"
                    disabled={isRouting || !token}
                    onClick={() => void assessRouteToFacility(facility)}
                  >
                    <Icon name="route" size={14} />{" "}
                    {isRouting ? "Assessing…" : "Assess Route to Hospital"}
                  </button>
                  {isOperator && activeTask && !isLinked && (
                    <button
                      type="button"
                      className="secondary-btn"
                      disabled={isMutating}
                      onClick={() =>
                        void onAssociateTaskFacility(
                          activeTask.id,
                          facility.id,
                          associationReason.trim() ||
                            "Advisory medical destination linked.",
                          activeTask.version,
                        )
                      }
                    >
                      Associate with Active Task (Advisory)
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {routingError && (
        <p style={{ color: "#f87171", marginTop: 10 }}>
          Safe Routing assessment unavailable: {routingError}
        </p>
      )}
      {routeResult && (
        <div
          style={{
            marginTop: 10,
            padding: 10,
            border: "1px solid var(--line, #2a3a4a)",
            borderRadius: 6,
            fontSize: "0.84rem",
          }}
        >
          <strong>Route Assessment ({routeResult.overall_classification}):</strong>{" "}
          Provider {routeResult.provider} ({routeResult.provider_status}) ·{" "}
          {formatTimestamp(routeResult.calculated_at)}
          <p style={{ margin: "4px 0 0" }}>{routeResult.advisory_only_notice}</p>
        </div>
      )}
    </article>
  );
}
