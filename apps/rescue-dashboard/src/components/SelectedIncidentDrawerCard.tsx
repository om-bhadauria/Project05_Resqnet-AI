import { useEffect, useState } from "react";
import { Icon } from "./Icon";
import { displayLabel, shortId } from "../rescueState";
import { formatCoordinates, formatTime } from "../format";
import { loadIncidentSatelliteEvidence } from "../api";
import type { Incident, IncidentSatelliteContext } from "../types";

interface SelectedIncidentDrawerCardProps {
  incident: Incident;
  token?: string | null;
  onOpenOperations: () => void;
  onDeselect: () => void;
}

export function SelectedIncidentDrawerCard({
  incident,
  token,
  onOpenOperations,
  onDeselect,
}: SelectedIncidentDrawerCardProps) {
  const [satContext, setSatContext] = useState<IncidentSatelliteContext | null>(null);
  const [isLoadingSat, setIsLoadingSat] = useState(false);

  useEffect(() => {
    let active = true;
    if (!token || !incident.id) {
      setSatContext(null);
      return;
    }
    setIsLoadingSat(true);
    loadIncidentSatelliteEvidence(token, incident.id)
      .then((data) => {
        if (active) setSatContext(data);
      })
      .catch(() => {
        if (active) setSatContext(null);
      })
      .finally(() => {
        if (active) setIsLoadingSat(false);
      });
    return () => {
      active = false;
    };
  }, [incident.id, token]);
  return (
    <article className="selected-incident-drawer-card" aria-label="Selected incident details">
      <div className="incident-drawer-header">
        <div className="incident-drawer-title-group">
          <div className="incident-id-row">
            <span className="incident-id-badge">
              <Icon name="target" size={13} /> {shortId(incident.id)}
            </span>
            {incident.is_demo ? (
              <span className="record-chip demo">DEMO FIXTURE</span>
            ) : (
              <span className="record-chip operational">OPERATIONAL RECORD</span>
            )}
          </div>
          <h3 className="incident-drawer-title">{incident.location.label}</h3>
        </div>

        <button
          type="button"
          className="drawer-dismiss-btn"
          onClick={onDeselect}
          aria-label="Clear incident selection"
          title="Deselect incident"
        >
          <Icon name="close" size={15} />
        </button>
      </div>

      <div className="incident-status-chips">
        <span className={"risk-chip " + incident.estimated_risk} title="Estimated algorithmic hazard risk">
          <Icon name="warning" size={12} />
          {displayLabel(incident.estimated_risk).toUpperCase()} RISK
        </span>
        <span className={"state-chip " + incident.verification_status} title="Operational verification review status">
          <Icon name="shield" size={12} />
          {displayLabel(incident.verification_status).toUpperCase()}
        </span>
        <span className="state-chip neutral" title="Observed operational state">
          {displayLabel(incident.observed_status).toUpperCase()}
        </span>
      </div>

      <div className="incident-drawer-meta-grid">
        <div className="meta-cell">
          <span className="meta-label">Category</span>
          <strong className="meta-value">{displayLabel(incident.category)}</strong>
        </div>
        <div className="meta-cell">
          <span className="meta-label">Reported</span>
          <strong className="meta-value">{formatTime(incident.observed_at)}</strong>
        </div>
        <div className="meta-cell full-width">
          <span className="meta-label">WGS84 Coordinates</span>
          <strong className="meta-value mono">{formatCoordinates(incident.location)}</strong>
        </div>
      </div>

      <div className="incident-drawer-description">
        <span className="meta-label">Reported Situation</span>
        <p>{incident.description}</p>
      </div>

      <div className="incident-drawer-satellite-card" style={{ background: "rgba(255,255,255,0.03)", border: "1px solid rgba(255,255,255,0.08)", borderRadius: 6, padding: "10px 12px", margin: "10px 0" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
          <span style={{ fontSize: 11, fontWeight: 700, letterSpacing: "0.5px", color: "#8f9eb0", textTransform: "uppercase" }}>
            Satellite Context
          </span>
          {satContext?.water_detected ? (
            <span
              style={{
                fontSize: 10,
                fontWeight: 700,
                padding: "2px 6px",
                borderRadius: 4,
                background: satContext.evidence_category === "potential_flood_change" ? "rgba(224, 122, 95, 0.2)" : "rgba(79, 168, 209, 0.2)",
                color: satContext.evidence_category === "potential_flood_change" ? "#e07a5f" : "#4fa8d1",
                border: `1px solid ${satContext.evidence_category === "potential_flood_change" ? "#e07a5f" : "#4fa8d1"}`,
              }}
            >
              {satContext.evidence_category === "potential_flood_change" ? "FLOOD CHANGE DETECTED" : "SURFACE WATER OBSERVED"}
            </span>
          ) : (
            <span style={{ fontSize: 10, color: "#718096" }}>{isLoadingSat ? "Checking satellite…" : "No Extent Detected"}</span>
          )}
        </div>

        {satContext?.water_detected ? (
          <div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "4px 8px", fontSize: 11, margin: "6px 0" }}>
              <div>
                <span style={{ color: "#718096" }}>Sensor: </span>
                <strong style={{ color: "#cbd5e0" }}>{satContext.sensor ?? "Sentinel"} ({satContext.mission ?? "ESA"})</strong>
              </div>
              <div>
                <span style={{ color: "#718096" }}>Baseline: </span>
                <strong style={{ color: "#cbd5e0" }}>{satContext.baseline_status ?? "unavailable"}</strong>
              </div>
              <div>
                <span style={{ color: "#718096" }}>Extent Area: </span>
                <strong style={{ color: "#cbd5e0" }}>{satContext.area_km2 ? `${satContext.area_km2.toFixed(1)} km²` : "N/A"}</strong>
              </div>
              <div>
                <span style={{ color: "#718096" }}>Cloud Mask: </span>
                <strong style={{ color: "#cbd5e0" }}>{satContext.scl_status ?? "N/A"}</strong>
              </div>
            </div>
            <div style={{ fontSize: 10, color: "#a0aec0", fontStyle: "italic", marginTop: 4, borderTop: "1px solid rgba(255,255,255,0.05)", paddingTop: 4 }}>
              {satContext.disclaimer}
            </div>
          </div>
        ) : (
          <div style={{ fontSize: 11, color: "#718096" }}>
            No overlapping satellite flood extent currently covers this point. Citizen reports start unverified regardless of satellite telemetry.
          </div>
        )}
      </div>

      <div className="incident-drawer-actions">
        <button
          type="button"
          className="primary-button incident-ops-action"
          onClick={onOpenOperations}
          title="Review verification transitions and assign rescue teams in Operations View"
        >
          <Icon name="shield" size={15} />
          <span>Open Incident Operations</span>
          <Icon name="chevron" size={14} />
        </button>
      </div>

      <div className="incident-drawer-disclosure">
        <Icon name="shield" size={13} />
        <span>
          A citizen report starts unverified. Verification actions and team assignments require authorized review and
          are logged in the immutable audit timeline.
        </span>
      </div>
    </article>
  );
}
