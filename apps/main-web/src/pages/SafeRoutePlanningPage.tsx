import { useEffect, useMemo, useRef, useState } from "react";
import "../styles/intelligence.css";
import { SharedMap, buildRouteBounds, type BasemapId, type GeospatialMapApi } from "@resqnet/web-geospatial";
import { useAppData } from "../data/AppDataContext";
import { useSafeRouting } from "../data/useSafeRouting";
import { formatTimestamp } from "../lib/format";
import {
  classificationLabel,
  classificationTone,
  mapRouteResultToOverlays,
  segmentCategoryLabel,
  validateWgs84CoordinatePair,
  type RoutePreference,
  type TravelMode,
} from "../lib/safeRouting";
import StatePanel from "../components/StatePanel";

const EMPTY_NEARBY = new Map<string, number>();

export default function SafeRoutePlanningPage({
  query,
}: {
  query?: URLSearchParams;
}) {
  const app = useAppData();
  const routing = useSafeRouting();
  const mapApiRef = useRef<GeospatialMapApi | null>(null);

  const initialFacilityId = query?.get("facilityId")?.trim() || undefined;
  const initialShelterId = query?.get("shelterId")?.trim() || undefined;
  const initialShelterKind: "shelter" | "safe_zone" =
    query?.get("shelterKind")?.trim() === "safe_zone" ? "safe_zone" : "shelter";
  const initialDestLat = query?.get("destLat")?.trim() || "12.9716";
  const initialDestLon = query?.get("destLon")?.trim() || "77.5946";
  const initialDestLabel =
    query?.get("destLabel")?.trim() || "Riverside Ward 4";

  const [originLat, setOriginLat] = useState("12.9782");
  const [originLon, setOriginLon] = useState("77.6071");
  const [originLabel, setOriginLabel] = useState("Central Underpass Staging");
  const [destLat, setDestLat] = useState(initialDestLat);
  const [destLon, setDestLon] = useState(initialDestLon);
  const [destLabel, setDestLabel] = useState(initialDestLabel);
  const [destinationFacilityId, setDestinationFacilityId] = useState<string | undefined>(
    initialFacilityId,
  );
  const [destinationShelterId, setDestinationShelterId] = useState<string | undefined>(
    initialShelterId,
  );
  const [destinationLocationKind, setDestinationLocationKind] = useState<"shelter" | "safe_zone">(
    initialShelterKind,
  );

  useEffect(() => {
    if (initialFacilityId) {
      setDestinationFacilityId(initialFacilityId);
      setDestinationShelterId(undefined);
      if (query?.get("destLat")?.trim()) setDestLat(query.get("destLat")!.trim());
      if (query?.get("destLon")?.trim()) setDestLon(query.get("destLon")!.trim());
      if (query?.get("destLabel")?.trim()) {
        setDestLabel(query.get("destLabel")!.trim());
      }
    } else if (initialShelterId) {
      setDestinationShelterId(initialShelterId);
      setDestinationFacilityId(undefined);
      setDestinationLocationKind(initialShelterKind);
      if (query?.get("destLat")?.trim()) setDestLat(query.get("destLat")!.trim());
      if (query?.get("destLon")?.trim()) setDestLon(query.get("destLon")!.trim());
      if (query?.get("destLabel")?.trim()) {
        setDestLabel(query.get("destLabel")!.trim());
      }
    }
  }, [initialFacilityId, initialShelterId, initialShelterKind, query]);
  const [travelMode, setTravelMode] = useState<TravelMode>("driving");
  const [preference, setPreference] = useState<RoutePreference>("safest_feasible");
  const [avoidClosures, setAvoidClosures] = useState(true);
  const [includePredictedFlood, setIncludePredictedFlood] = useState(true);
  const [pickTarget, setPickTarget] = useState<"none" | "origin" | "destination">("none");

  const [basemap, setBasemap] = useState<BasemapId>("default");
  const [selectedRouteIndex, setSelectedRouteIndex] = useState(0);
  const [selectedSegmentId, setSelectedSegmentId] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [mapFocus, setMapFocus] = useState<{
    bounds: { west: number; south: number; east: number; north: number };
    token: number;
  } | null>(null);

  const overlays = useMemo(
    () =>
      mapRouteResultToOverlays(
        routing.routeResult,
        selectedRouteIndex,
        routing.closures,
      ),
    [routing.routeResult, selectedRouteIndex, routing.closures],
  );

  const selectedSegment = useMemo(() => {
    if (!overlays.selectedRoute) return null;
    return (
      overlays.selectedRoute.segments.find(
        (seg) => seg.segment_id === selectedSegmentId,
      ) ?? overlays.selectedRoute.segments[0] ?? null
    );
  }, [overlays.selectedRoute, selectedSegmentId]);

  if (app.mode === "showcase") {
    return (
      <div className="rq-page">
        <header className="rq-page-head">
          <div>
            <p className="rq-eyebrow">RESPONSE &amp; COORDINATION</p>
            <h1>Safe Route Planning</h1>
          </div>
        </header>
        <StatePanel
          kind="info"
          title="Safe Route Planning requires a live backend"
          message="Offline showcase mode never sends routing queries or invents mock road paths."
        />
      </div>
    );
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setFormError(null);
    const originCheck = validateWgs84CoordinatePair(originLat, originLon);
    if (!originCheck.valid) {
      setFormError(`Origin: ${originCheck.error}`);
      return;
    }
    const destCheck = validateWgs84CoordinatePair(destLat, destLon);
    if (!destCheck.valid) {
      setFormError(`Destination: ${destCheck.error}`);
      return;
    }
    const result = await routing.calculateRoute({
      originLat: originCheck.latitude,
      originLon: originCheck.longitude,
      originLabel: originLabel.trim() || "Origin",
      destLat: destCheck.latitude,
      destLon: destCheck.longitude,
      destLabel: destLabel.trim() || "Destination",
      destinationFacilityId,
      destinationShelterId,
      destinationLocationKind,
      travelMode,
      preference,
      avoidVerifiedClosures: avoidClosures,
      includePredictedFloodZones: includePredictedFlood,
    });
    if (result) {
      const nextIdx = result.recommended_route_index ?? 0;
      setSelectedRouteIndex(nextIdx);
      const chosen = result.routes.find((r) => r.route_index === nextIdx) ?? result.routes[0];
      setSelectedSegmentId(chosen?.segments[0]?.segment_id ?? null);
      if (chosen) {
        const bounds = buildRouteBounds(chosen.geometry.coordinates);
        if (bounds) {
          setMapFocus((prev) => ({ bounds, token: (prev?.token ?? 0) + 1 }));
        }
      }
    }
  }

  return (
    <div className="rq-page rq-page--flood">
      <header className="rq-page-head">
        <div>
          <p className="rq-eyebrow">RESPONSE &amp; COORDINATION</p>
          <h1>Safe Route Planning</h1>
          <p className="rq-lede">
            Evaluate road routes segment-by-segment against verified closures,
            corroborated incidents, satellite flood extents, and Flood Intelligence
            predictions. Classifications reflect hazard exposure — never an absolute guarantee of road safety.
          </p>
        </div>
      </header>

      {/* Provider Status Banner */}
      <section className="rq-card" style={{ marginBottom: 16 }}>
        <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 12 }}>
          <div>
            <strong>Routing Provider:</strong>{" "}
            {routing.providerStatus
              ? `${routing.providerStatus.provider} (${routing.providerStatus.status})`
              : routing.isLoadingStatus
                ? "Checking…"
                : "Unavailable"}
            {routing.providerStatus?.attribution && (
              <p className="rq-muted" style={{ margin: "4px 0 0" }}>
                {routing.providerStatus.attribution}
              </p>
            )}
            {routing.providerStatus && (
              <p className="rq-muted" style={{ margin: "4px 0 0" }}>
                {routing.providerStatus.note}
              </p>
            )}
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <span className="rq-badge rq-badge--neutral">
              Closures loaded: {routing.closures.length}
            </span>
            {!routing.providerStatus ? null : !routing.providerStatus.configured ||
              routing.providerStatus.status !== "ready" ? (
              <span className="rq-badge rq-badge--bad">
                Provider unconfigured — routing unavailable
              </span>
            ) : routing.providerStatus.supports_avoidance ? (
              <span className="rq-badge rq-badge--ok">Polygon avoidance supported</span>
            ) : (
              <span className="rq-badge rq-badge--warn">Post-route closure flagging only</span>
            )}
          </div>
        </div>
      </section>

      {routing.providerStatus &&
        (!routing.providerStatus.configured ||
          routing.providerStatus.status !== "ready") && (
          <section style={{ marginBottom: 16 }}>
            <StatePanel
              kind="info"
              compact
              title="Live routing provider unavailable"
              message="Route assessment cannot currently be completed because server routing is disabled/unconfigured."
              detail={`${routing.providerStatus.note} Server provider configuration (OSRM or OpenRouteService) is required. RESQNET never substitutes straight-line paths or synthetic route geometry, and existing route-risk limitations (corridor hazard coverage gaps and non-safety guarantees) remain applicable.`}
            />
          </section>
        )}

      <div className="rq-split-grid rq-split-grid--controls">
        {/* Controls Column */}
        <section className="rq-card">
          <h2>Plan &amp; Assess Route</h2>
          <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
              <button
                type="button"
                className={`rq-button ${pickTarget === "origin" ? "" : "rq-button--ghost"}`}
                onClick={() => setPickTarget(pickTarget === "origin" ? "none" : "origin")}
              >
                {pickTarget === "origin" ? "Click Map for Origin…" : "Pick Origin on Map"}
              </button>
              <button
                type="button"
                className={`rq-button ${pickTarget === "destination" ? "" : "rq-button--ghost"}`}
                onClick={() => setPickTarget(pickTarget === "destination" ? "none" : "destination")}
              >
                {pickTarget === "destination" ? "Click Map for Dest…" : "Pick Dest on Map"}
              </button>
            </div>

            <label className="rq-field">
              <span className="rq-field-label">Origin Label</span>
              <input value={originLabel} onChange={(e) => setOriginLabel(e.target.value)} />
            </label>
            <div className="rq-form-grid-2">
              <label className="rq-field">
                <span className="rq-field-label">Origin Lat</span>
                <input value={originLat} onChange={(e) => setOriginLat(e.target.value)} />
              </label>
              <label className="rq-field">
                <span className="rq-field-label">Origin Lon</span>
                <input value={originLon} onChange={(e) => setOriginLon(e.target.value)} />
              </label>
            </div>

            <label className="rq-field">
              <span className="rq-field-label">Destination Label</span>
              <input value={destLabel} onChange={(e) => setDestLabel(e.target.value)} />
            </label>
            {destinationFacilityId && (
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 8,
                  padding: "6px 8px",
                  border: "1px solid var(--rq-accent-line)",
                  borderRadius: 6,
                  fontSize: "0.78rem",
                }}
              >
                <span>Hospital target linked (server-resolved destination)</span>
                <button
                  type="button"
                  className="rq-button rq-button--ghost"
                  onClick={() => setDestinationFacilityId(undefined)}
                >
                  Clear Facility Link
                </button>
              </div>
            )}
            {destinationShelterId && (
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 8,
                  padding: "6px 8px",
                  border: "1px solid var(--rq-accent-line)",
                  borderRadius: 6,
                  fontSize: "0.78rem",
                }}
              >
                <span>
                  {destinationLocationKind === "safe_zone"
                    ? "Safe zone target linked (server-resolved destination)"
                    : "Shelter target linked (server-resolved destination)"}
                </span>
                <button
                  type="button"
                  className="rq-button rq-button--ghost"
                  onClick={() => setDestinationShelterId(undefined)}
                >
                  Clear Shelter Link
                </button>
              </div>
            )}
            <div className="rq-form-grid-2">
              <label className="rq-field">
                <span className="rq-field-label">Destination Lat</span>
                <input
                  value={destLat}
                  onChange={(e) => {
                    setDestLat(e.target.value);
                    setDestinationFacilityId(undefined);
                    setDestinationShelterId(undefined);
                  }}
                />
              </label>
              <label className="rq-field">
                <span className="rq-field-label">Destination Lon</span>
                <input
                  value={destLon}
                  onChange={(e) => {
                    setDestLon(e.target.value);
                    setDestinationFacilityId(undefined);
                    setDestinationShelterId(undefined);
                  }}
                />
              </label>
            </div>

            <div className="rq-form-grid-2">
              <label className="rq-field">
                <span className="rq-field-label">Travel Mode</span>
                <select value={travelMode} onChange={(e) => setTravelMode(e.target.value as TravelMode)}>
                  <option value="driving">Standard Vehicle</option>
                  <option value="heavy_rescue">Heavy Rescue Vehicle</option>
                  <option value="walking">On Foot</option>
                  <option value="cycling">Bicycle / Light</option>
                </select>
              </label>
              <label className="rq-field">
                <span className="rq-field-label">Comparison Priority</span>
                <select value={preference} onChange={(e) => setPreference(e.target.value as RoutePreference)}>
                  <option value="safest_feasible">Lowest Assessed Risk</option>
                  <option value="balanced">Balanced Risk &amp; Distance</option>
                  <option value="fastest_avoiding_closures">Fastest Unblocked</option>
                </select>
              </label>
            </div>

            <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: "0.85rem" }}>
              <input
                type="checkbox"
                checked={avoidClosures}
                onChange={(e) => setAvoidClosures(e.target.checked)}
              />
              Avoid verified closures (when supported)
            </label>
            <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: "0.85rem" }}>
              <input
                type="checkbox"
                checked={includePredictedFlood}
                onChange={(e) => setIncludePredictedFlood(e.target.checked)}
              />
              Overlay predicted flood-risk exposure
            </label>

            {formError && (
              <StatePanel kind="error" compact title="Coordinate validation" message={formError} />
            )}
            {routing.error && (
              <StatePanel
                kind={routing.errorInfo?.kind === "network" ? "offline" : "error"}
                compact
                title={
                  routing.providerUnavailableResponse
                    ? "Routing service unavailable (HTTP 503)"
                    : routing.errorInfo?.title ?? "Route calculation failed"
                }
                message={routing.error}
                detail={
                  routing.providerUnavailableResponse
                    ? "Configure RESQNET_ROUTING_PROVIDER on the backend to enable road-network routing. No straight-line path or synthetic route was returned."
                    : undefined
                }
              />
            )}

            <button
              type="submit"
              className="rq-button"
              disabled={
                routing.isCalculating ||
                Boolean(
                  routing.providerStatus &&
                    (!routing.providerStatus.configured ||
                      routing.providerStatus.status !== "ready"),
                )
              }
            >
              {routing.isCalculating
                ? "Evaluating Routes…"
                : routing.providerStatus &&
                    (!routing.providerStatus.configured ||
                      routing.providerStatus.status !== "ready")
                  ? "Routing Provider Unconfigured"
                  : "Calculate & Assess Routes"}
            </button>
          </form>

          {routing.routeResult && (
            <div style={{ marginTop: 16 }}>
              <h3>Alternatives ({routing.routeResult.alternative_count})</h3>
              <p className="rq-muted">{routing.routeResult.alternatives_note}</p>
              {routing.routeResult.avoidance_notice && (
                <p className="rq-muted"><strong>Avoidance:</strong> {routing.routeResult.avoidance_notice}</p>
              )}
              <div style={{ display: "flex", flexDirection: "column", gap: 8, marginTop: 8 }}>
                {routing.routeResult.routes.map((opt) => (
                  <button
                    key={opt.route_id}
                    type="button"
                    onClick={() => {
                      setSelectedRouteIndex(opt.route_index);
                      setSelectedSegmentId(opt.segments[0]?.segment_id ?? null);
                    }}
                    className="rq-card"
                    style={{
                      textAlign: "left",
                      cursor: "pointer",
                      borderColor:
                        opt.route_index === selectedRouteIndex ? "#38bdf8" : undefined,
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <strong>
                        Route #{opt.route_index + 1} {opt.is_recommended ? "(Lowest Assessed)" : ""}
                      </strong>
                      <span className={`rq-badge rq-badge--${classificationTone(opt.classification)}`}>
                        {classificationLabel(opt.classification)}
                      </span>
                    </div>
                    <p className="rq-muted" style={{ margin: "4px 0" }}>
                      {opt.distance_km} km · {opt.duration_minutes !== null ? `${opt.duration_minutes} min` : "ETA N/A"} · Risk {opt.overall_risk_score} · Confidence {opt.confidence_level}
                    </p>
                    <p className="rq-muted" style={{ margin: 0 }}>{opt.recommendation_reason}</p>
                  </button>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* Map & Segment Evidence Column */}
        <section style={{ display: "flex", flexDirection: "column", gap: 16, minWidth: 0 }}>
          <div className="rq-card" style={{ padding: 0, overflow: "hidden" }}>
            <div className="rq-map-panel-head">
              <strong>Interactive Corridor Map</strong>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                {(["default", "satellite", "terrain"] as BasemapId[]).map((b) => (
                  <button
                    key={b}
                    type="button"
                    className={`rq-button ${basemap === b ? "" : "rq-button--ghost"}`}
                    onClick={() => setBasemap(b)}
                  >
                    {b}
                  </button>
                ))}
              </div>
            </div>
            <div style={{ height: 460 }}>
              <SharedMap
                basemap={basemap}
                markers={[]}
                selectedId={null}
                nearby={EMPTY_NEARBY}
                contextMarker={null}
                focus={mapFocus}
                resetToken={0}
                aoi={null}
                aoiCommand={null}
                initialCenter={[77.5946, 12.9716]}
                initialZoom={11}
                apiRef={mapApiRef}
                routeAlternatives={overlays.alternatives}
                routeSegments={overlays.segments}
                selectedRouteSegmentId={selectedSegment?.segment_id ?? null}
                routePoints={overlays.points}
                roadClosures={overlays.closureOverlays}
                onSelect={() => {}}
                onSelectRouteSegment={(segmentId) => setSelectedSegmentId(segmentId)}
                onSelectRouteAlternative={(idx) => setSelectedRouteIndex(idx)}
                onMapClick={(pos) => {
                  if (pickTarget === "origin") {
                    setOriginLat(pos.latitude.toFixed(6));
                    setOriginLon(pos.longitude.toFixed(6));
                    setPickTarget("none");
                  } else if (pickTarget === "destination") {
                    setDestLat(pos.latitude.toFixed(6));
                    setDestLon(pos.longitude.toFixed(6));
                    setDestinationFacilityId(undefined);
                    setDestinationShelterId(undefined);
                    setPickTarget("none");
                  }
                }}
                onViewport={() => {}}
                onCursor={() => {}}
                onAoiChange={() => {}}
                onAoiError={() => {}}
                onAoiModeChange={() => {}}
                onBasemapError={() => {}}
                ariaLabel="Safe route planning corridor map"
              />
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 12, padding: "8px 14px", fontSize: "0.78rem", borderTop: "1px solid rgba(148,163,184,0.2)" }}>
              <span><strong style={{ color: "#dc2626" }}>■</strong> Verified Closure / Impact</span>
              <span><strong style={{ color: "#f97316" }}>■</strong> Reported Obstruction</span>
              <span><strong style={{ color: "#eab308" }}>■</strong> Predicted Flood Exposure</span>
              <span><strong style={{ color: "#64748b" }}>■</strong> Insufficient Data</span>
              <span><strong style={{ color: "#0ea5e9" }}>■</strong> No Reported Hazard in Coverage</span>
            </div>
          </div>

          {selectedSegment && (
            <div className="rq-card">
              <h3>
                Segment Inspector: {selectedSegment.segment_id}{" "}
                {selectedSegment.road_name ? `(${selectedSegment.road_name})` : ""}
              </h3>
              <p className="rq-muted">
                <strong>Category:</strong> {segmentCategoryLabel(selectedSegment.category)} ·{" "}
                <strong>Length:</strong> {selectedSegment.length_km} km ·{" "}
                <strong>Freshness:</strong> {selectedSegment.freshness} ·{" "}
                <strong>Confidence:</strong> {selectedSegment.confidence}
              </p>
              {selectedSegment.hazard_hits.length === 0 ? (
                <p className="rq-muted">
                  No matching hazard records intersected this segment. {selectedSegment.limitations.join(" ")}
                </p>
              ) : (
                <ul>
                  {selectedSegment.hazard_hits.map((hit) => (
                    <li key={`${hit.hazard_id}-${hit.category}`}>
                      <strong>{hit.title}</strong> ({hit.verification_status} · {hit.source} · freshness: {hit.freshness}
                      {hit.observation_at ? ` · observed ${formatTimestamp(hit.observation_at)}` : ""}) — {hit.confidence_note}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {routing.routeResult && (
            <div className="rq-card">
              <h3>Source Freshness &amp; Methodology ({routing.routeResult.method_version})</h3>
              <p className="rq-muted">{routing.routeResult.safety_disclaimer}</p>
              <ul>
                {routing.routeResult.source_freshness.map((src) => (
                  <li key={src.source_id}>
                    <strong>{src.source_name}:</strong> {src.record_count} record(s) · freshness{" "}
                    <strong>{src.freshness}</strong> — {src.provenance_note}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
