import { useCallback, useEffect, useState } from "react";
import { Icon } from "./Icon";
import {
  calculateSafeRoute,
  loadRoadClosures,
  loadRoutingProvider,
  loadTaskRouteAssessments,
  reportRoadClosure,
  verifyRoadClosure,
} from "../api";
import { displayLabel } from "../rescueState";
import { formatTimestamp } from "../format";
import type {
  Incident,
  RescueTask,
  RoadClosureItem,
  RouteAssessmentSummaryItem,
  RouteCalculationData,
  RoutePreference,
  RoutingProviderStatus,
  Team,
  TravelMode,
} from "../types";

interface SafeRoutingPanelProps {
  token: string | null;
  selectedIncident: Incident | null;
  activeTask: RescueTask | null;
  teams: Team[];
  isOperator: boolean;
  isVerifier: boolean;
}

export function SafeRoutingPanel({
  token,
  selectedIncident,
  activeTask,
  teams,
  isOperator,
  isVerifier,
}: SafeRoutingPanelProps) {
  const [providerStatus, setProviderStatus] = useState<RoutingProviderStatus | null>(null);
  const [closures, setClosures] = useState<RoadClosureItem[]>([]);
  const [history, setHistory] = useState<RouteAssessmentSummaryItem[]>([]);
  const [routeResult, setRouteResult] = useState<RouteCalculationData | null>(null);
  const [selectedRouteIdx, setSelectedRouteIdx] = useState(0);
  const [selectedSegmentId, setSelectedSegmentId] = useState<string | null>(null);
  const [originLat, setOriginLat] = useState("12.9782");
  const [originLon, setOriginLon] = useState("77.6071");
  const [travelMode, setTravelMode] = useState<TravelMode>("heavy_rescue");
  const [preference, setPreference] = useState<RoutePreference>("safest_feasible");
  const [avoidClosures, setAvoidClosures] = useState(true);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [showClosureForm, setShowClosureForm] = useState(false);
  const [closureTitle, setClosureTitle] = useState("");
  const [closureLat, setClosureLat] = useState("12.9740");
  const [closureLon, setClosureLon] = useState("77.5990");
  const [closureReason, setClosureReason] = useState("Reported road obstruction by field unit.");

  const refreshData = useCallback(async () => {
    if (!token) return;
    try {
      const [prov, cls] = await Promise.all([
        loadRoutingProvider(token),
        loadRoadClosures(token),
      ]);
      setProviderStatus(prov);
      setClosures(cls);
      if (activeTask && isOperator) {
        const hist = await loadTaskRouteAssessments(token, activeTask.id);
        setHistory(hist);
      } else {
        setHistory([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load routing metadata.");
    }
  }, [token, activeTask, isOperator]);

  useEffect(() => {
    void refreshData();
  }, [refreshData]);

  useEffect(() => {
    if (!activeTask?.assigned_team_id) return;
    const assignedTeam = teams.find((t) => t.id === activeTask.assigned_team_id);
    if (
      assignedTeam &&
      typeof assignedTeam.latitude === "number" &&
      typeof assignedTeam.longitude === "number"
    ) {
      setOriginLat(String(assignedTeam.latitude));
      setOriginLon(String(assignedTeam.longitude));
    }
  }, [activeTask, teams]);

  async function handlePlanRoute(e: React.FormEvent) {
    e.preventDefault();
    if (!token || !selectedIncident) return;
    if (
      selectedIncident.location.latitude === null ||
      selectedIncident.location.longitude === null
    ) {
      setError("Selected incident has no WGS84 coordinates for destination routing.");
      return;
    }
    const lat = Number(originLat);
    const lon = Number(originLon);
    if (!Number.isFinite(lat) || !Number.isFinite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) {
      setError("Origin coordinates must be valid WGS84 decimal values.");
      return;
    }
    setIsLoading(true);
    setError(null);
    try {
      const result = await calculateSafeRoute(token, {
        origin: { latitude: lat, longitude: lon, label: "Staging / Team Origin" },
        destination: activeTask
          ? undefined
          : {
              latitude: selectedIncident.location.latitude,
              longitude: selectedIncident.location.longitude,
              label: selectedIncident.location.label,
            },
        rescue_task_id: activeTask?.id,
        incident_id: activeTask ? undefined : selectedIncident.id,
        destination_type: "incident",
        travel_mode: travelMode,
        preference,
        avoid_verified_closures: avoidClosures,
        include_predicted_flood_zones: true,
      });
      setRouteResult(result);
      const recIdx = result.recommended_route_index ?? 0;
      setSelectedRouteIdx(recIdx);
      const firstSeg = result.routes[recIdx]?.segments[0]?.segment_id ?? null;
      setSelectedSegmentId(firstSeg);
      if (activeTask && isOperator) {
        const hist = await loadTaskRouteAssessments(token, activeTask.id);
        setHistory(hist);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Route assessment failed.");
    } finally {
      setIsLoading(false);
    }
  }

  async function submitClosureReport(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    const lat = Number(closureLat);
    const lon = Number(closureLon);
    if (!Number.isFinite(lat) || !Number.isFinite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) {
      setError("Closure coordinates must be valid WGS84 decimal values.");
      return;
    }
    setIsLoading(true);
    setError(null);
    try {
      await reportRoadClosure(token, {
        title: closureTitle.trim(),
        closure_type: "flood_inundation",
        severity: "high",
        latitude: lat,
        longitude: lon,
        radius_meters: 120,
        reason: closureReason.trim(),
        is_demo: selectedIncident?.is_demo ?? true,
      });
      setClosureTitle("");
      setShowClosureForm(false);
      await refreshData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not record closure report.");
    } finally {
      setIsLoading(false);
    }
  }

  const chosenRoute =
    routeResult?.routes.find((r) => r.route_index === selectedRouteIdx) ??
    routeResult?.routes[0] ??
    null;
  const chosenSegment =
    chosenRoute?.segments.find((s) => s.segment_id === selectedSegmentId) ??
    chosenRoute?.segments[0] ??
    null;

  return (
    <article className="ops-panel-card">
      <div className="ops-panel-header">
        <div>
          <span className="ops-panel-eyebrow">SAFE ROUTING (ADVISORY ONLY)</span>
          <h3 className="ops-panel-title">Emergency Route Assessment</h3>
        </div>
        <button type="button" className="secondary-btn" onClick={() => void refreshData()}>
          Refresh
        </button>
      </div>

      <div className="eligibility-notice neutral">
        <Icon name="shield" size={14} />
        <span>
          Provider:{" "}
          <strong>
            {providerStatus
              ? `${providerStatus.provider} (${providerStatus.status})`
              : "Checking…"}
          </strong>
          . Route assessments never auto-dispatch teams or guarantee road safety.
        </span>
      </div>

      {isOperator && selectedIncident && (
        <form className="coord-form" onSubmit={handlePlanRoute}>
          <div className="coord-form-row">
            <label className="coord-field">
              <span>Origin Lat (WGS84)</span>
              <input value={originLat} onChange={(e) => setOriginLat(e.target.value)} />
            </label>
            <label className="coord-field">
              <span>Origin Lon (WGS84)</span>
              <input value={originLon} onChange={(e) => setOriginLon(e.target.value)} />
            </label>
          </div>
          <div className="coord-form-row">
            <label className="coord-field">
              <span>Vehicle Mode</span>
              <select
                value={travelMode}
                onChange={(e) => setTravelMode(e.target.value as TravelMode)}
              >
                <option value="heavy_rescue">Heavy Rescue</option>
                <option value="driving">Response Vehicle</option>
                <option value="walking">On Foot</option>
              </select>
            </label>
            <label className="coord-field">
              <span>Priority</span>
              <select
                value={preference}
                onChange={(e) => setPreference(e.target.value as RoutePreference)}
              >
                <option value="safest_feasible">Lowest Risk</option>
                <option value="balanced">Balanced</option>
                <option value="fastest_avoiding_closures">Fastest Unblocked</option>
              </select>
            </label>
          </div>
          <label className="coord-checkbox-label">
            <input
              type="checkbox"
              checked={avoidClosures}
              onChange={(e) => setAvoidClosures(e.target.checked)}
            />
            <span>Avoid verified closures when supported by provider</span>
          </label>
          <button type="submit" className="team-assign-btn" disabled={isLoading}>
            {isLoading
              ? "Assessing Route…"
              : activeTask
                ? `Assess Route for Task`
                : `Assess Route to Incident`}
          </button>
        </form>
      )}

      {error && (
        <div className="ops-feedback-banner error" role="alert">
          <Icon name="alert" size={13} />
          <span>{error}</span>
        </div>
      )}

      {routeResult && (
        <div className="coord-subsection">
          <div className="roster-header">
            <h4>Evaluated Routes ({routeResult.alternative_count})</h4>
            <span className="roster-count">{displayLabel(routeResult.overall_classification)}</span>
          </div>
          <p className="advisory-disclaimer">{routeResult.safety_disclaimer}</p>
          {routeResult.avoidance_notice && (
            <p className="advisory-disclaimer">Avoidance: {routeResult.avoidance_notice}</p>
          )}
          <div className="advisory-match-list">
            {routeResult.routes.map((opt) => (
              <div key={opt.route_id} className="advisory-match-item">
                <div className="team-header-row">
                  <strong>
                    Route #{opt.route_index + 1} {opt.is_recommended ? "(Recommended Advisory)" : ""}
                  </strong>
                  <span className="availability-pill">{displayLabel(opt.classification)}</span>
                </div>
                <p className="advisory-reasons">
                  {opt.distance_km} km ·{" "}
                  {opt.duration_minutes !== null ? `${opt.duration_minutes} min` : "ETA N/A"} · Risk{" "}
                  {opt.overall_risk_score} · Confidence {opt.confidence_level}
                </p>
                <button
                  type="button"
                  className="secondary-btn"
                  onClick={() => {
                    setSelectedRouteIdx(opt.route_index);
                    setSelectedSegmentId(opt.segments[0]?.segment_id ?? null);
                  }}
                >
                  {selectedRouteIdx === opt.route_index ? "Inspecting Segments" : "Inspect Segments"}
                </button>
              </div>
            ))}
          </div>

          {chosenRoute && (
            <div className="history-block">
              <span className="muted-text">
                Segments ({chosenRoute.segments.length}): click to inspect evidence
              </span>
              <div className="task-actions-row">
                {chosenRoute.segments.slice(0, 6).map((seg) => (
                  <button
                    key={seg.segment_id}
                    type="button"
                    className={`task-action-btn ${seg.segment_id === chosenSegment?.segment_id ? "start" : "neutral"}`}
                    onClick={() => setSelectedSegmentId(seg.segment_id)}
                  >
                    {seg.segment_id} ({displayLabel(seg.category)})
                  </button>
                ))}
              </div>
              {chosenSegment && (
                <div className="audit-drawer">
                  <strong>
                    {chosenSegment.segment_id}{" "}
                    {chosenSegment.road_name ? `— ${chosenSegment.road_name}` : ""}
                  </strong>
                  <p className="advisory-reasons">
                    Category: {displayLabel(chosenSegment.category)} · Freshness:{" "}
                    {chosenSegment.freshness} · Confidence: {chosenSegment.confidence}
                  </p>
                  {chosenSegment.hazard_hits.map((h) => (
                    <div key={`${h.hazard_id}-${h.category}`} className="history-line">
                      • {h.title} ({h.verification_status} · {h.source}) — {h.confidence_note}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Road Closures & Verifier Separation */}
      <div className="coord-subsection">
        <div className="roster-header">
          <h4>Corridor Road Closures ({closures.length})</h4>
          <button
            type="button"
            className="secondary-btn"
            onClick={() => setShowClosureForm((p) => !p)}
          >
            {showClosureForm ? "Close" : "+ Report Closure"}
          </button>
        </div>

        {showClosureForm && (
          <form className="coord-form" onSubmit={submitClosureReport}>
            <label className="coord-field">
              <span>Closure title</span>
              <input
                required
                minLength={4}
                value={closureTitle}
                onChange={(e) => setClosureTitle(e.target.value)}
                placeholder="Flooded bridge approach on Service Rd"
              />
            </label>
            <div className="coord-form-row">
              <label className="coord-field">
                <span>Lat</span>
                <input value={closureLat} onChange={(e) => setClosureLat(e.target.value)} />
              </label>
              <label className="coord-field">
                <span>Lon</span>
                <input value={closureLon} onChange={(e) => setClosureLon(e.target.value)} />
              </label>
            </div>
            <label className="coord-field">
              <span>Observation reason</span>
              <input
                required
                minLength={3}
                value={closureReason}
                onChange={(e) => setClosureReason(e.target.value)}
              />
            </label>
            <button type="submit" className="team-assign-btn" disabled={isLoading}>
              Submit Closure Report
            </button>
          </form>
        )}

        {closures.map((c) => (
          <div key={c.id} className="history-line">
            <strong>{c.title}</strong> ({displayLabel(c.verification_status)} ·{" "}
            {displayLabel(c.closure_type)} · freshness: {c.freshness} ·{" "}
            {formatTimestamp(c.observed_at)})
            {isVerifier && c.verification_status === "unverified" && (
              <div className="task-actions-row">
                <button
                  type="button"
                  className="task-action-btn complete"
                  onClick={() =>
                    void verifyRoadClosure(
                      token!,
                      c.id,
                      "verified",
                      "Verifier confirmed road closure.",
                    ).then(() => refreshData())
                  }
                >
                  Verify Closure
                </button>
              </div>
            )}
          </div>
        ))}
      </div>

      {history.length > 0 && (
        <div className="history-block">
          <span className="muted-text">Saved Task Route Assessments ({history.length}):</span>
          {history.slice(0, 3).map((item) => (
            <div key={item.id} className="history-line">
              {displayLabel(item.overall_classification)} · {item.provider} ·{" "}
              {formatTimestamp(item.calculated_at)}
            </div>
          ))}
        </div>
      )}
    </article>
  );
}
