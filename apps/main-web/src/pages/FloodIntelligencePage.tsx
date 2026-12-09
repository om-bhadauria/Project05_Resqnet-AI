import { useCallback, useMemo, useState, type FormEvent } from "react";

import "../styles/intelligence.css";
import { SharedMap } from "@resqnet/web-geospatial";
import ConnectionPanel from "../components/ConnectionPanel";
import Icon from "../components/Icon";
import StatePanel from "../components/StatePanel";
import { useAppData } from "../data/AppDataContext";
import { useOperatorSession } from "../data/OperatorSessionContext";
import { useFloodIntelligence } from "../data/useFloodIntelligence";
import {
  FLOOD_ALERT_GATE_NOTICE,
  FLOOD_EXTENT_UNAVAILABLE_NOTICE,
  FLOOD_RISK_LABELS,
  FLOOD_RISK_TONES,
  FLOOD_SEPARATION_NOTICE,
  canEvaluateFloodAlerts,
  canPersistFloodAssessment,
  computeFloodRiskDistribution,
  eligibleFloodSupportingIncidents,
  extractFloodWeatherUnavailable,
  floodConfidenceText,
  floodRiskLabel,
  floodRiskScoreText,
  formatRainMm,
  mapFloodIncidentsToMarkers,
  mapFloodZonesToPolygons,
  parseManualCoordinates,
  type FloodRiskLevel,
} from "../lib/floodIntelligence";
import { displayLabel, formatCoordinate, formatTimestamp } from "../lib/format";
import { formatRetryDuration } from "../lib/weather";
import { focusBounds } from "../lib/mapSearch";
import { REGIONS, bboxParam, regionById, type GeoBounds } from "../lib/regions";
import { buildMarkers } from "../lib/viewModel";

const EMPTY_NEARBY = new Map<string, number>();
const NOOP = () => {};

interface MapFocus {
  bounds: GeoBounds;
  token: number;
}

function pointFocus(latitude: number, longitude: number): MapFocus {
  return {
    bounds: focusBounds({
      west: longitude,
      south: latitude,
      east: longitude,
      north: latitude,
    }),
    token: Date.now(),
  };
}

function sourceStatusTone(
  status: string,
): "is-good" | "is-warn" | "is-bad" | "" {
  if (status === "available") {
    return "is-good";
  }
  if (status === "degraded") {
    return "is-warn";
  }
  if (status === "unavailable") {
    return "is-bad";
  }
  return "";
}

export default function FloodIntelligencePage() {
  const data = useAppData();
  const operator = useOperatorSession();
  const operatorToken = operator.getToken();
  const operatorRole = operator.user?.role ?? null;
  const offline = data.connection === "offline";
  const showcase = data.mode === "showcase";
  const enabled = !offline && !showcase;

  const [regionId, setRegionId] = useState("global");
  const [riskFilter, setRiskFilter] = useState<FloodRiskLevel | "all">("all");
  const [showEventsLayer, setShowEventsLayer] = useState(true);
  const [showIncidentsLayer, setShowIncidentsLayer] = useState(true);
  const [showZonesLayer, setShowZonesLayer] = useState(true);

  const [selectedEventId, setSelectedEventId] = useState<string | null>(null);
  const [selectedIncidentId, setSelectedIncidentId] = useState<string | null>(
    null,
  );
  const [selectedZoneId, setSelectedZoneId] = useState<string | null>(null);
  const [focus, setFocus] = useState<MapFocus | null>(null);

  const [latInput, setLatInput] = useState("");
  const [lonInput, setLonInput] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [evalReason, setEvalReason] = useState(
    "Operator review of heuristic flood risk inputs and corroboration.",
  );
  const [createDraft, setCreateDraft] = useState(false);
  const [supportingIncidentId, setSupportingIncidentId] = useState("");

  const region = useMemo(() => regionById(regionId), [regionId]);
  const regionBbox = useMemo(
    () => (region.bbox ? bboxParam(region.bbox) : null),
    [region],
  );

  const flood = useFloodIntelligence({
    bbox: regionBbox,
    riskFilter,
    enabled,
  });

  const overview = flood.overview;
  const observedEvents = overview?.observed_flood_events ?? [];
  const observedIncidents = overview?.observed_flood_incidents ?? [];

  const eventMarkers = useMemo(
    () => (showEventsLayer ? buildMarkers(observedEvents, 250) : []),
    [observedEvents, showEventsLayer],
  );

  const incidentMarkers = useMemo(
    () =>
      showIncidentsLayer ? mapFloodIncidentsToMarkers(observedIncidents) : [],
    [observedIncidents, showIncidentsLayer],
  );

  const riskPolygons = useMemo(
    () => (showZonesLayer ? mapFloodZonesToPolygons(flood.zones) : []),
    [flood.zones, showZonesLayer],
  );

  const inspectCoordinates = useCallback(
    (latitude: number, longitude: number, label?: string | null) => {
      setLatInput(latitude.toFixed(4));
      setLonInput(longitude.toFixed(4));
      setFormError(null);
      setFocus(pointFocus(latitude, longitude));
      flood.assessArea(latitude, longitude, label);
    },
    [flood],
  );

  const handleSelectRegion = useCallback((nextId: string) => {
    setRegionId(nextId);
    const chosen = regionById(nextId);
    if (chosen.bbox) {
      setFocus({ bounds: chosen.bbox, token: Date.now() });
    }
  }, []);

  const handleSelectEvent = useCallback(
    (eventId: string) => {
      setSelectedEventId(eventId);
      setSelectedIncidentId(null);
      setSelectedZoneId(null);
      const evt = observedEvents.find((item) => item.id === eventId);
      if (
        evt &&
        typeof evt.location.latitude === "number" &&
        typeof evt.location.longitude === "number"
      ) {
        inspectCoordinates(
          evt.location.latitude,
          evt.location.longitude,
          evt.location.label || evt.title,
        );
      }
    },
    [inspectCoordinates, observedEvents],
  );

  const handleSelectIncident = useCallback(
    (incidentId: string) => {
      setSelectedIncidentId(incidentId);
      setSelectedEventId(null);
      setSelectedZoneId(null);
      const inc = observedIncidents.find((item) => item.id === incidentId);
      if (
        inc &&
        typeof inc.location.latitude === "number" &&
        typeof inc.location.longitude === "number"
      ) {
        inspectCoordinates(
          inc.location.latitude,
          inc.location.longitude,
          inc.location.label || inc.summary,
        );
      }
    },
    [inspectCoordinates, observedIncidents],
  );

  const handleSelectZone = useCallback(
    (zoneId: string) => {
      setSelectedZoneId(zoneId);
      setSelectedEventId(null);
      setSelectedIncidentId(null);
      const zone = flood.zones.find((item) => item.id === zoneId);
      if (zone) {
        inspectCoordinates(zone.latitude, zone.longitude, zone.area_name);
      }
    },
    [flood.zones, inspectCoordinates],
  );

  const handleSubmitManual = useCallback(
    (event: FormEvent) => {
      event.preventDefault();
      const parsed = parseManualCoordinates(latInput, lonInput);
      if (!parsed.ok) {
        setFormError(parsed.message);
        return;
      }
      setSelectedEventId(null);
      setSelectedIncidentId(null);
      setSelectedZoneId(null);
      inspectCoordinates(parsed.latitude, parsed.longitude);
    },
    [inspectCoordinates, latInput, lonInput],
  );

  const assessment = flood.assessment;
  const extentAvailable = overview?.satellite_extent_available ?? false;
  const riskDistribution = useMemo(
    () => computeFloodRiskDistribution(flood.zones),
    [flood.zones],
  );
  const eligibleIncidents = useMemo(
    () => eligibleFloodSupportingIncidents(observedIncidents),
    [observedIncidents],
  );
  const canPersist = canPersistFloodAssessment(operatorRole);
  const canEvaluateAlerts = canEvaluateFloodAlerts(operatorRole);

  return (
    <div className="rq-page">
      <div className="rq-page-header">
        <div>
          <p className="rq-eyebrow">Monitoring &amp; Intelligence</p>
          <h1>Flood Intelligence</h1>
          <p className="rq-page-lede">
            Combines trailing 24h model rainfall, forecast accumulation, official
            flood disaster records, and verified citizen reports with explicit
            confidence, provenance, and missing-input disclosure.
          </p>
        </div>
        <div className="rq-page-actions">
          <button
            type="button"
            className="rq-button rq-button--ghost"
            onClick={flood.reload}
            disabled={!enabled || flood.listState === "loading"}
          >
            <Icon name="refresh" size={14} />
            Reload flood data
          </button>
        </div>
      </div>

      <div className="rq-intel-scope" role="note">
        <Icon name="info" size={16} />
        <div>
          <p>{FLOOD_SEPARATION_NOTICE}</p>
          <p className="rq-intel-scope-note">{FLOOD_ALERT_GATE_NOTICE}</p>
        </div>
      </div>

      {showcase || offline ? (
        <ConnectionPanel
          mode={data.mode}
          connection={data.connection}
          detail={data.connectionDetail}
          onRetry={data.refresh}
        />
      ) : null}

      {flood.listError ? (
        <StatePanel
          kind="error"
          compact
          title="Flood overview request failed"
          message={flood.listError}
          action={
            <button type="button" className="rq-button" onClick={flood.reload}>
              Retry
            </button>
          }
        />
      ) : null}

      <section className="rq-intel-stats" aria-label="Flood overview summary">
        <div className="rq-intel-stat">
          <span className="rq-intel-stat-label">Observed flood events</span>
          <strong>
            {overview
              ? overview.official_flood_events_total.toLocaleString()
              : "—"}
          </strong>
          <span className="rq-intel-stat-note">
            {overview
              ? `${overview.official_related_storm_events_total} cyclone/storm events in registry`
              : "GDACS · NASA EONET · USGS"}
          </span>
        </div>

        <div className="rq-intel-stat">
          <span className="rq-intel-stat-label">Public flood reports</span>
          <strong>
            {overview
              ? overview.public_flood_incidents_total.toLocaleString()
              : "—"}
          </strong>
          <span className="rq-intel-stat-note">
            {overview
              ? `${overview.verified_flood_incidents_total} verified/corroborated · ${overview.unverified_flood_incidents_total} unverified excluded from risk score`
              : "Verification status kept separate"}
          </span>
        </div>

        <div className="rq-intel-stat">
          <span className="rq-intel-stat-label">
            High &amp; critical risk cells
          </span>
          <strong>
            {overview
              ? (
                  overview.high_risk_areas_count + overview.critical_areas_count
                ).toLocaleString()
              : "—"}
          </strong>
          <span className="rq-intel-stat-note">
            {overview
              ? `${overview.critical_areas_count} critical · ${overview.insufficient_data_areas_count} insufficient data`
              : "Persisted heuristic assessments"}
          </span>
        </div>

        <div className="rq-intel-stat">
          <span className="rq-intel-stat-label">Satellite flood extents</span>
          <strong>
            {overview ? overview.satellite_extents_total.toLocaleString() : "—"}
          </strong>
          <span className="rq-intel-stat-note">
            {extentAvailable
              ? "Processed raster boundaries available"
              : "No live raster extent boundaries stored"}
          </span>
        </div>
      </section>

      <div className="rq-weather-target">
        <section className="rq-panel rq-intel-map-panel">
          <div className="rq-panel-header">
            <div>
              <h2>Interactive Flood Map</h2>
              <p className="rq-panel-meta">
                Click any flood event, report, monitoring cell, or anywhere on
                the map to inspect inputs and run a live heuristic assessment.
              </p>
            </div>
            <div className="rq-flood-filters">
              <label className="rq-flood-select">
                <span>Region</span>
                <select
                  aria-label="Filter flood map by region"
                  value={regionId}
                  onChange={(e) => handleSelectRegion(e.target.value)}
                >
                  {REGIONS.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="rq-flood-select">
                <span>Risk filter</span>
                <select
                  aria-label="Filter monitoring areas by risk classification"
                  value={riskFilter}
                  onChange={(e) =>
                    setRiskFilter(e.target.value as FloodRiskLevel | "all")
                  }
                >
                  <option value="all">All levels</option>
                  <option value="critical">Critical</option>
                  <option value="high">High</option>
                  <option value="moderate">Moderate</option>
                  <option value="low">Low</option>
                  <option value="insufficient_data">Insufficient data</option>
                </select>
              </label>
            </div>
          </div>

          <div
            className="rq-intel-toggles"
            role="group"
            aria-label="Flood map layers"
          >
            <label className="rq-flood-toggle">
              <input
                type="checkbox"
                checked={showEventsLayer}
                onChange={(e) => setShowEventsLayer(e.target.checked)}
              />
              <span>
                Observed official flood events ({eventMarkers.length})
              </span>
            </label>
            <label className="rq-flood-toggle">
              <input
                type="checkbox"
                checked={showIncidentsLayer}
                onChange={(e) => setShowIncidentsLayer(e.target.checked)}
              />
              <span>
                Observed public flood reports ({incidentMarkers.length})
              </span>
            </label>
            <label className="rq-flood-toggle">
              <input
                type="checkbox"
                checked={showZonesLayer}
                onChange={(e) => setShowZonesLayer(e.target.checked)}
              />
              <span>
                Predicted risk cells / extents ({riskPolygons.length})
              </span>
            </label>
          </div>

          {!extentAvailable ? (
            <p className="rq-intel-inline-note">
              {FLOOD_EXTENT_UNAVAILABLE_NOTICE}
            </p>
          ) : null}

          <div className="rq-intel-map">
            <SharedMap
              basemap="default"
              markers={eventMarkers}
              incidents={incidentMarkers}
              riskZones={riskPolygons}
              selectedId={selectedEventId}
              selectedIncidentId={selectedIncidentId}
              nearby={EMPTY_NEARBY}
              contextMarker={null}
              focus={focus}
              resetToken={0}
              aoi={null}
              aoiCommand={null}
              initialCenter={[77.59, 12.97]}
              initialZoom={3}
              onSelect={handleSelectEvent}
              onSelectIncident={handleSelectIncident}
              onSelectRiskZone={handleSelectZone}
              onMapClick={(pos) => inspectCoordinates(pos.latitude, pos.longitude)}
              onLocationPick={(pos) =>
                inspectCoordinates(pos.latitude, pos.longitude)
              }
              onViewport={NOOP}
              onCursor={NOOP}
              onAoiChange={NOOP}
              onAoiError={NOOP}
              onAoiModeChange={NOOP}
              onBasemapError={NOOP}
              ariaLabel="Interactive Flood Intelligence Map"
            />
          </div>

          <div className="rq-intel-legend" aria-label="Flood risk map legend">
            <span className="rq-legend-item">
              <span className="rq-swatch rq-swatch--critical" /> Critical (≥0.75)
            </span>
            <span className="rq-legend-item">
              <span className="rq-swatch rq-swatch--high" /> High (0.50–0.74)
            </span>
            <span className="rq-legend-item">
              <span className="rq-swatch rq-swatch--moderate" /> Moderate
              (0.25–0.49)
            </span>
            <span className="rq-legend-item">
              <span className="rq-swatch rq-swatch--low" /> Low (&lt;0.25, not
              safe)
            </span>
            <span className="rq-legend-item">
              <span className="rq-swatch rq-swatch--insufficient" />{" "}
              Insufficient data
            </span>
          </div>

          <form
            className="rq-weather-coordinate-form"
            onSubmit={handleSubmitManual}
          >
            <label>
              <span>Latitude</span>
              <input
                type="text"
                inputMode="decimal"
                placeholder="e.g. 12.9716"
                value={latInput}
                onChange={(e) => setLatInput(e.target.value)}
              />
            </label>
            <label>
              <span>Longitude</span>
              <input
                type="text"
                inputMode="decimal"
                placeholder="e.g. 77.5946"
                value={lonInput}
                onChange={(e) => setLonInput(e.target.value)}
              />
            </label>
            <button
              type="submit"
              className="rq-button"
              disabled={!enabled || flood.cooldownSeconds > 0}
            >
              {flood.cooldownSeconds > 0
                ? `Retry in ${formatRetryDuration(flood.cooldownSeconds)}`
                : "Assess Area"}
            </button>
          </form>
          {formError ? (
            <p className="rq-intel-inline-error" role="alert">
              {formError}
            </p>
          ) : null}
        </section>

        <section className="rq-panel" aria-label="Selected area flood details">
          <div className="rq-panel-header">
            <div>
              <h2>Area Flood Assessment Details</h2>
              <p className="rq-panel-meta">
                {assessment
                  ? `${assessment.area_name} · ${formatCoordinate(assessment.latitude, assessment.longitude)}`
                  : "Select a flood event, monitoring cell, or click on the map"}
              </p>
            </div>
            {assessment ? (
              <span
                className={`rq-intel-state ${
                  FLOOD_RISK_TONES[assessment.risk_level] === "bad"
                    ? "is-bad"
                    : FLOOD_RISK_TONES[assessment.risk_level] === "warn"
                      ? "is-warn"
                      : ""
                }`}
              >
                {floodRiskLabel(assessment.risk_level)}
              </span>
            ) : null}
          </div>

          {flood.assessState === "loading" ? (
            <StatePanel
              kind="loading"
              compact
              title="Evaluating flood risk inputs"
              message="Fetching rainfall context, nearby flood events, verified reports, and satellite extent checks."
            />
          ) : flood.assessError ? (
            <StatePanel
              kind="error"
              compact
              title="Area assessment failed"
              message={flood.assessError}
            />
          ) : !assessment ? (
            <StatePanel
              kind="empty"
              compact
              title="No area selected"
              message="Choose a monitoring area below, click an event or incident marker on the map, or enter coordinates to run an explainable flood risk evaluation."
            />
          ) : (
            <div className="rq-flood-detail-stack">
              {(() => {
                const weatherNotice = extractFloodWeatherUnavailable(
                  assessment,
                  flood.cooldownSeconds,
                );
                if (!weatherNotice) return null;
                return (
                  <StatePanel
                    kind={weatherNotice.isRateLimited ? "error" : "info"}
                    compact
                    title={weatherNotice.title}
                    message={weatherNotice.message}
                    detail={
                      weatherNotice.retryDurationLabel
                        ? `${weatherNotice.detail} Retry window: ${weatherNotice.retryDurationLabel}.`
                        : weatherNotice.detail
                    }
                  />
                );
              })()}
              <dl className="rq-intel-metrics">
                <div className="rq-intel-metric">
                  <dt>Heuristic score</dt>
                  <dd>
                    {floodRiskScoreText(
                      assessment.risk_level,
                      assessment.risk_score,
                    )}
                  </dd>
                  <dd className="rq-intel-metric-note">
                    {assessment.method_version}
                  </dd>
                </div>
                <div className="rq-intel-metric">
                  <dt>Independent confidence</dt>
                  <dd>
                    {floodConfidenceText(
                      assessment.confidence_level,
                      assessment.confidence_score,
                    )}
                  </dd>
                  <dd className="rq-intel-metric-note">
                    Reflects input completeness, not model calibration
                  </dd>
                </div>
                <div className="rq-intel-metric">
                  <dt>Trailing 24h rainfall</dt>
                  <dd>
                    {formatRainMm(
                      assessment.weather_inputs.recent_24h_precipitation_mm,
                    )}
                  </dd>
                  <dd className="rq-intel-metric-note">
                    {assessment.weather_inputs.provider} ·{" "}
                    {displayLabel(assessment.weather_inputs.freshness)}
                  </dd>
                </div>
                <div className="rq-intel-metric">
                  <dt>Peak rate / 12h forecast</dt>
                  <dd>
                    {formatRainMm(
                      assessment.weather_inputs.peak_hourly_intensity_mmh,
                      "mm/h",
                    )}{" "}
                    ·{" "}
                    {formatRainMm(
                      assessment.weather_inputs.forecast_12h_precipitation_mm,
                    )}
                  </dd>
                  <dd className="rq-intel-metric-note">
                    Forecast kept distinct from observed rainfall
                  </dd>
                </div>
                <div className="rq-intel-metric">
                  <dt>Observed ground records</dt>
                  <dd>
                    {assessment.observed_evidence.official_events_count}{" "}
                    official ·{" "}
                    {assessment.observed_evidence.verified_incidents_count +
                      assessment.observed_evidence.corroborated_incidents_count}{" "}
                    verified
                  </dd>
                  <dd className="rq-intel-metric-note">
                    {assessment.observed_evidence.unverified_incidents_count}{" "}
                    unverified report(s) excluded from score
                  </dd>
                </div>
                <div className="rq-intel-metric">
                  <dt>Observation / calculated UTC</dt>
                  <dd>
                    {assessment.observation_at
                      ? formatTimestamp(assessment.observation_at)
                      : "None available"}
                  </dd>
                  <dd className="rq-intel-metric-note">
                    Calc: {formatTimestamp(assessment.calculated_at)}
                  </dd>
                </div>
              </dl>

              <p className="rq-page-lede">{assessment.explanation}</p>

              <div>
                <h3>Contributing factors</h3>
                <ul className="rq-intel-list">
                  {assessment.contributing_factors.map((factor) => (
                    <li key={factor.name} className="rq-intel-list-item">
                      <div>
                        <strong>{factor.label}</strong>
                        <p className="rq-intel-inline-note">
                          {factor.reason} · Source: {factor.source} (
                          {displayLabel(factor.freshness)})
                        </p>
                      </div>
                      <span className="rq-intel-inline-note">
                        {factor.available && factor.raw_value !== null
                          ? `${factor.raw_value} ${factor.unit ?? ""} → +${factor.contribution.toFixed(2)} (w=${factor.effective_weight.toFixed(2)})`
                          : "Excluded"}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>

              <div>
                <h3>Missing inputs &amp; limitations</h3>
                <ul className="rq-intel-bullets">
                  {assessment.missing_inputs.map((item) => (
                    <li key={item}>Missing input: {item}</li>
                  ))}
                  {assessment.limitations.map((lim) => (
                    <li key={lim}>{lim}</li>
                  ))}
                </ul>
              </div>

              <div>
                <h3>Area assessment history</h3>
                {flood.historyState === "loading" ? (
                  <p className="rq-intel-inline-note">Loading persisted history…</p>
                ) : flood.historyError ? (
                  <p className="rq-intel-inline-error" role="alert">
                    {flood.historyError}
                  </p>
                ) : flood.history.length === 0 ? (
                  <p className="rq-intel-inline-note">
                    No persisted snapshots recorded for {assessment.area_key}.
                  </p>
                ) : (
                  <ul className="rq-intel-list">
                    {flood.history.slice(0, 6).map((snap) => (
                      <li key={snap.id} className="rq-intel-list-item">
                        <div>
                          <strong>{floodRiskLabel(snap.risk_level)}</strong>
                          <p className="rq-intel-inline-note">
                            {floodRiskScoreText(snap.risk_level, snap.risk_score)} ·{" "}
                            {floodConfidenceText(snap.confidence_level, snap.confidence_score)} ·{" "}
                            {snap.method_version}
                          </p>
                        </div>
                        <span className="rq-intel-inline-note">
                          {formatTimestamp(snap.calculated_at)}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div>
                <h3>Snapshot persistence &amp; advisory threshold check</h3>
                {!operatorToken ? (
                  <p className="rq-intel-inline-note">
                    Sign in via Operator Access (#/operator) to record persistent
                    snapshots or evaluate advisory alert thresholds. Human
                    verification and approval remain mandatory.
                  </p>
                ) : (
                  <div className="rq-flood-detail-stack">
                    <div className="rq-flood-row-actions">
                      <button
                        type="button"
                        className="rq-button"
                        disabled={!canPersist || flood.actionPending}
                        onClick={() => void flood.persistAssessment(operatorToken)}
                      >
                        Persist Snapshot
                      </button>
                      {!canPersist && (
                        <span className="rq-intel-inline-note">
                          Requires verifier or operational role ({operatorRole}).
                        </span>
                      )}
                    </div>

                    {canEvaluateAlerts ? (
                      <form
                        className="rq-weather-coordinate-form"
                        onSubmit={(e) => {
                          e.preventDefault();
                          void flood.evaluateAlertThreshold(operatorToken, {
                            createDraft,
                            supportingIncidentId:
                              createDraft && supportingIncidentId
                                ? supportingIncidentId
                                : null,
                            reason: evalReason,
                          });
                        }}
                      >
                        <label>
                          <span>Evaluation reason</span>
                          <input
                            type="text"
                            value={evalReason}
                            onChange={(e) => setEvalReason(e.target.value)}
                          />
                        </label>
                        <label>
                          <span>Verified flood incident (required for draft)</span>
                          <select
                            value={supportingIncidentId}
                            onChange={(e) => setSupportingIncidentId(e.target.value)}
                          >
                            <option value="">None (advisory threshold check only)</option>
                            {eligibleIncidents.map((inc) => (
                              <option key={inc.id} value={inc.id}>
                                [{inc.verification_status}] {inc.location.label || inc.summary}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label className="rq-flood-toggle">
                          <input
                            type="checkbox"
                            checked={createDraft}
                            onChange={(e) => setCreateDraft(e.target.checked)}
                          />
                          <span>Create advisory draft alert (never auto-dispatched)</span>
                        </label>
                        <button
                          type="submit"
                          className="rq-button rq-button--ghost"
                          disabled={flood.actionPending || evalReason.trim().length < 5}
                        >
                          Evaluate Alert Threshold
                        </button>
                      </form>
                    ) : (
                      <p className="rq-intel-inline-note">
                        Threshold evaluation requires rescue_operator, coordinator, or administrator role.
                      </p>
                    )}

                    {flood.actionError && (
                      <p className="rq-intel-inline-error" role="alert">
                        {flood.actionError}
                      </p>
                    )}
                    {flood.actionNotice && (
                      <p className="rq-intel-inline-note">{flood.actionNotice}</p>
                    )}
                    {flood.alertEval && (
                      <p className="rq-intel-inline-note">
                        {flood.alertEval.explanation} (auto_dispatched:{" "}
                        {String(flood.alertEval.auto_dispatched)})
                      </p>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}
        </section>
      </div>

      <section className="rq-panel" aria-label="Monitored flood areas list">
        <div className="rq-panel-header">
          <div>
            <h2>Monitored Flood Reference Areas ({flood.zones.length})</h2>
            <p className="rq-panel-meta">
              Risk distribution across loaded cells: {riskDistribution.critical} critical ·{" "}
              {riskDistribution.high} high · {riskDistribution.moderate} moderate ·{" "}
              {riskDistribution.low} low (not safe) · {riskDistribution.insufficient_data}{" "}
              insufficient data. Select any item to run a live rainfall and corroboration check.
            </p>
          </div>
        </div>
        {flood.listState === "loading" && flood.zones.length === 0 ? (
          <StatePanel
            kind="loading"
            compact
            title="Loading monitored flood areas"
            message="Querying official flood events, stored assessments, and satellite extents."
          />
        ) : flood.zones.length === 0 ? (
          <StatePanel
            kind="empty"
            compact
            title="No matching flood monitoring areas"
            message="No stored flood assessments, satellite extents, or official flood events matched the selected region and risk filter."
          />
        ) : (
          <ul className="rq-intel-list">
            {flood.zones.slice(0, 20).map((zone) => (
              <li key={zone.id} className="rq-intel-list-item">
                <div>
                  <strong>{zone.area_name}</strong>
                  <p className="rq-intel-inline-note">
                    {formatCoordinate(zone.latitude, zone.longitude)} ·{" "}
                    {zone.is_extent_polygon
                      ? "Satellite surface-water extent"
                      : "Reference monitoring cell (not inundation boundary)"}{" "}
                    · Freshness: {displayLabel(zone.freshness)}
                  </p>
                </div>
                <div className="rq-flood-row-actions">
                  <span className="rq-badge rq-badge--subtle">
                    {FLOOD_RISK_LABELS[zone.risk_level]}
                  </span>
                  <button
                    type="button"
                    className="rq-button rq-button--ghost"
                    aria-pressed={selectedZoneId === zone.id}
                    onClick={() => handleSelectZone(zone.id)}
                  >
                    Inspect
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="rq-panel" aria-label="Flood intelligence data sources">
        <div className="rq-panel-header">
          <div>
            <h2>Flood Data Quality &amp; Source Readiness</h2>
            <p className="rq-panel-meta">
              Live status of rainfall providers, ingested flood feeds,
              satellite raster processing, and missing geophysical datasets.
            </p>
          </div>
        </div>
        {flood.sources.length === 0 ? (
          <StatePanel
            kind="empty"
            compact
            title="No flood source telemetry loaded"
            message="Connect to the live API to inspect weather, satellite, and flood ingestion source status."
          />
        ) : (
          <ul className="rq-intel-list">
            {flood.sources.map((src) => (
              <li key={src.source_id} className="rq-intel-list-item">
                <div>
                  <strong>{src.name}</strong>
                  <p className="rq-intel-inline-note">
                    {src.role} — {src.detail}
                  </p>
                </div>
                <span className={`rq-intel-state ${sourceStatusTone(src.status)}`}>
                  {displayLabel(src.status)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
