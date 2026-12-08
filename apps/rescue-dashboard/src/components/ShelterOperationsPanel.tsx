import { useMemo, useState } from "react";
import { Icon } from "./Icon";
import { calculateSafeRoute } from "../api";
import { formatTimestamp } from "../format";
import {
  formatShelterCapacityValue,
  incidentCoordinates,
  rankSheltersForIncident,
} from "../rescueState";
import type {
  Incident,
  RescueTask,
  RouteCalculationData,
  ShelterLocationKind,
  ShelterRecord,
  TravelMode,
} from "../types";

interface ShelterOperationsPanelProps {
  token: string | null;
  shelters: ShelterRecord[];
  sheltersLoaded: boolean;
  selectedIncident: Incident | null;
  activeTask: RescueTask | null;
  isOperator: boolean;
  isMutating: boolean;
  onAssociateTaskShelter: (
    taskId: string,
    destinationShelterId: string | null,
    reason: string,
    expectedVersion?: number,
  ) => Promise<boolean>;
}

export function ShelterOperationsPanel({
  token,
  shelters,
  sheltersLoaded,
  selectedIncident,
  activeTask,
  isOperator,
  isMutating,
  onAssociateTaskShelter,
}: ShelterOperationsPanelProps) {
  const [search, setSearch] = useState("");
  const [locationKind, setLocationKind] = useState<"" | ShelterLocationKind>("");
  const [serviceFilter, setServiceFilter] = useState("");
  const [accessibilityOnly, setAccessibilityOnly] = useState(false);
  const [travelMode, setTravelMode] = useState<TravelMode>("heavy_rescue");
  const [routeResult, setRouteResult] = useState<RouteCalculationData | null>(null);
  const [routingError, setRoutingError] = useState<string | null>(null);
  const [isRouting, setIsRouting] = useState(false);
  const [associationReason, setAssociationReason] = useState(
    "Advisory shelter or safe-zone destination identified by rescue operator.",
  );

  const ranked = useMemo(
    () =>
      rankSheltersForIncident(
        shelters,
        selectedIncident,
        locationKind || undefined,
      ),
    [shelters, selectedIncident, locationKind],
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return ranked.filter((item) => {
      if (
        serviceFilter &&
        item.essential_capabilities[serviceFilter] !== "available"
      ) {
        return false;
      }
      if (
        accessibilityOnly &&
        item.essential_capabilities.wheelchair_accessibility !== "available" &&
        item.essential_capabilities.disability_accessibility !== "available"
      ) {
        return false;
      }
      if (q) {
        const hay = [item.name, item.city, item.facility_type, item.location_kind]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [ranked, search, serviceFilter, accessibilityOnly]);

  async function assessRouteToShelter(shelter: ShelterRecord) {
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
            latitude: shelter.latitude + 0.015,
            longitude: shelter.longitude + 0.015,
            label: "Staging Reference Point",
          };
    try {
      const result = await calculateSafeRoute(token, {
        origin,
        destination_shelter_id: shelter.id,
        destination_type: shelter.location_kind === "safe_zone" ? "safe_zone" : "shelter",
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
    <article className="ops-panel-card" id="ops-shelters">
      <div className="ops-panel-header">
        <div>
          <span className="ops-panel-eyebrow">SHELTERS &amp; SAFE ZONES (PHASE 6)</span>
          <h3 className="ops-panel-title">
            Nearby Shelters, Safe Zones &amp; Advisory Destination Linking
          </h3>
        </div>
        <span className="state-chip neutral">
          {sheltersLoaded ? `${filtered.length} matching` : "Not loaded"}
        </span>
      </div>

      <p className="ops-panel-note">
        Proximity shows straight-line km (never road distance). Shelters and
        designated safe zones remain separate, low modelled flood risk never
        proves structural safety, missing capacity remains Unknown, and task
        linking is strictly advisory without alerting external shelters or
        altering task status.
      </p>

      <div className="coord-form-row" style={{ marginBottom: 12 }}>
        <label className="coord-field">
          <span>Search location</span>
          <input
            placeholder="Name, city, facility type…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>
        <label className="coord-field">
          <span>Classification</span>
          <select
            value={locationKind}
            onChange={(e) => setLocationKind(e.target.value as "" | ShelterLocationKind)}
          >
            <option value="">Shelters &amp; Safe Zones</option>
            <option value="shelter">Emergency Shelters</option>
            <option value="safe_zone">Designated Safe Zones</option>
          </select>
        </label>
        <label className="coord-field">
          <span>Essential service</span>
          <select
            value={serviceFilter}
            onChange={(e) => setServiceFilter(e.target.value)}
          >
            <option value="">Any service state</option>
            <option value="drinking_water">Drinking water</option>
            <option value="toilets">Toilets</option>
            <option value="electricity">Electricity</option>
            <option value="food_availability">Food availability</option>
            <option value="medical_support">Medical support</option>
            <option value="first_aid">First aid</option>
            <option value="wheelchair_accessibility">Wheelchair accessibility</option>
          </select>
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

      <label
        style={{
          display: "inline-flex",
          gap: 8,
          alignItems: "center",
          fontSize: "0.84rem",
          marginBottom: 12,
        }}
      >
        <input
          type="checkbox"
          checked={accessibilityOnly}
          onChange={(e) => setAccessibilityOnly(e.target.checked)}
        />
        Require wheelchair or disability accessibility confirmed available
      </label>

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
            <strong>Linked Shelter / Safe Zone:</strong>{" "}
            {activeTask.destination_shelter_id
              ? shelters.find((s) => s.id === activeTask.destination_shelter_id)
                  ?.name ?? activeTask.destination_shelter_id
              : "None"}
          </div>
          {isOperator && (
            <div style={{ display: "flex", gap: 8, marginTop: 6, alignItems: "flex-end" }}>
              <label className="coord-field" style={{ flex: 1 }}>
                <span>Advisory link reason</span>
                <input
                  placeholder="Audit reason for linking/unlinking shelter or safe zone…"
                  value={associationReason}
                  onChange={(e) => setAssociationReason(e.target.value)}
                />
              </label>
              {activeTask.destination_shelter_id && (
                <button
                  type="button"
                  className="secondary-btn"
                  disabled={isMutating}
                  onClick={() =>
                    void onAssociateTaskShelter(
                      activeTask.id,
                      null,
                      associationReason.trim() || "Cleared shelter link",
                      activeTask.version,
                    )
                  }
                >
                  Clear Shelter Link
                </button>
              )}
            </div>
          )}
        </div>
      )}

      {!sheltersLoaded ? (
        <p className="ops-empty">Shelter and safe-zone registry has not finished loading.</p>
      ) : filtered.length === 0 ? (
        <p className="ops-empty">No shelters or safe zones match the current filter.</p>
      ) : (
        <div style={{ display: "grid", gap: 10 }}>
          {filtered.slice(0, 8).map((shelter) => {
            const availSpots = formatShelterCapacityValue(
              shelter.capacity.available_capacity,
            );
            const totalSpots = formatShelterCapacityValue(
              shelter.capacity.total_capacity,
            );
            const isLinked = activeTask?.destination_shelter_id === shelter.id;
            const confirmedServices = Object.entries(shelter.essential_capabilities)
              .filter(([, state]) => state === "available")
              .map(([key]) => key.replaceAll("_", " "));

            return (
              <div
                key={shelter.id}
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
                    <strong>{shelter.name}</strong>{" "}
                    <span className="mini-badge">
                      {shelter.location_kind === "safe_zone"
                        ? "SAFE ZONE"
                        : "SHELTER"}
                    </span>{" "}
                    {shelter.is_demo && <span className="mini-badge demo">DEMO</span>}
                    {isLinked && (
                      <span className="mini-badge operational">LINKED TO TASK</span>
                    )}
                  </div>
                  <span className="state-chip neutral">
                    {shelter.straightLineKm !== null
                      ? `${shelter.straightLineKm} km straight-line`
                      : shelter.facility_type.replaceAll("_", " ")}
                  </span>
                </div>

                <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 6 }}>
                  <span className="mini-badge">
                    Verification: {shelter.verification_status}
                  </span>
                  <span className="mini-badge">
                    Ops: {shelter.operational_status}
                  </span>
                  <span className="mini-badge">
                    Physical Safety:{" "}
                    {shelter.physical_safety_assessed ? "assessed" : "NOT assessed"}
                  </span>
                  <span className="mini-badge">
                    Cap Verif: {shelter.capacity.capacity_verification_status} (
                    {shelter.capacity.freshness})
                  </span>
                  <span className="mini-badge">
                    Flood Risk: {shelter.flood_risk_context.risk_level ?? "unassessed"} (
                    {shelter.flood_risk_context.freshness})
                  </span>
                </div>

                <p style={{ margin: "6px 0", fontSize: "0.84rem" }}>
                  Capacity (Avail / Total): <strong>{availSpots} / {totalSpots}</strong> ·{" "}
                  Confirmed Services:{" "}
                  {confirmedServices.length > 0
                    ? confirmedServices.slice(0, 5).join(", ")
                    : "None verified"}
                </p>

                <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className="secondary-btn"
                    disabled={isRouting || !token}
                    onClick={() => void assessRouteToShelter(shelter)}
                  >
                    <Icon name="route" size={14} />{" "}
                    {isRouting
                      ? "Assessing…"
                      : shelter.location_kind === "safe_zone"
                        ? "Assess Route to Safe Zone"
                        : "Assess Route to Shelter"}
                  </button>
                  {isOperator && activeTask && !isLinked && (
                    <button
                      type="button"
                      className="secondary-btn"
                      disabled={isMutating}
                      onClick={() =>
                        void onAssociateTaskShelter(
                          activeTask.id,
                          shelter.id,
                          associationReason.trim() ||
                            "Advisory shelter or safe-zone destination linked.",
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
