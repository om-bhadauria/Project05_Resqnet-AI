import { useEffect, useMemo, useRef, useState } from "react";

import "../styles/intelligence.css";
import "../styles/analytics.css";
import { useAppData } from "../data/AppDataContext";
import { displayLabel, formatCoordinate, formatTimestamp } from "../lib/format";
import { focusBounds } from "../lib/mapSearch";
import {
  RISK_NOT_ML_NOTE,
  RISK_OBSERVED_VS_ESTIMATED,
  RISK_SAFETY_NOTE,
  RISK_SCOPE_NOTE,
  explainRiskFactors,
  manualRiskTarget,
  observedFacts,
  riskLevelText,
  riskTargetContextLabel,
  riskTargetFromEvent,
  riskTone,
  usedInputsNote,
  type RiskTarget,
} from "../lib/riskAnalysis";
import { describeConnection } from "../lib/showcase";
import type { DisasterEvent, EventFreshness } from "../lib/types";
import type { MarkerModel } from "../lib/viewModel";
import {
  classifyPointRiskOutcome,
  formatAssessmentTime,
  loadPointRiskAssessment,
  pointRiskScoreText,
  pointRiskUrl,
  pointRiskWeatherExclusionNote,
  totalPointRiskContribution,
  type PointRiskAssessment,
} from "../pointRiskState";
import ConnectionPanel from "../components/ConnectionPanel";
import { SharedMap } from "@resqnet/web-geospatial";
import Icon from "../components/Icon";
import StatePanel from "../components/StatePanel";

const EMPTY_NEARBY = new Map<string, number>();
const NOOP = () => {};

type AssessmentState = "idle" | "loading" | "ready" | "empty" | "error";

interface MapFocus {
  bounds: ReturnType<typeof focusBounds>;
  token: number;
}

function markerFreshness(value: string | null): EventFreshness {
  return value === "current" || value === "stale" ? value : "unknown";
}

export default function RiskAnalysisPage() {
  const data = useAppData();
  const offline = data.connection === "offline";
  const showcase = data.mode === "showcase";

  const [target, setTarget] = useState<RiskTarget | null>(null);
  const [linkedEvent, setLinkedEvent] = useState<DisasterEvent | null>(null);
  const [targetSource, setTargetSource] = useState<string | null>(null);
  const [latitudeInput, setLatitudeInput] = useState("");
  const [longitudeInput, setLongitudeInput] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [focus, setFocus] = useState<MapFocus | null>(null);

  const [assessment, setAssessment] = useState<PointRiskAssessment | null>(null);
  const [assessmentState, setAssessmentState] =
    useState<AssessmentState>("idle");
  const [assessmentError, setAssessmentError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const requestId = useRef(0);
  const focusToken = useRef(0);

  const eventOptions = useMemo(
    () =>
      data.events.filter(
        (event) =>
          typeof event.location.latitude === "number" &&
          typeof event.location.longitude === "number",
      ),
    [data.events],
  );

  const latitude = target?.latitude ?? null;
  const longitude = target?.longitude ?? null;

  useEffect(() => {
    if (offline || showcase || latitude === null || longitude === null) {
      return;
    }
    requestId.current += 1;
    const id = requestId.current;
    const controller = new AbortController();
    setAssessment(null);
    setAssessmentState("loading");
    setAssessmentError(null);

    void (async () => {
      const outcome = await loadPointRiskAssessment(
        pointRiskUrl(data.client.baseUrl, latitude, longitude),
        (input, init) => fetch(input, init),
        controller.signal,
      );
      const decision = classifyPointRiskOutcome(
        outcome,
        id,
        requestId.current,
      );
      switch (decision.kind) {
        case "ignore":
          return;
        case "apply":
          setAssessment(decision.assessment);
          setAssessmentState("ready");
          return;
        case "empty":
          setAssessmentState("empty");
          return;
        case "error":
          setAssessmentState("error");
          setAssessmentError(decision.message);
          return;
      }
    })();

    return () => controller.abort();
  }, [
    attempt,
    data.client.baseUrl,
    latitude,
    longitude,
    offline,
    showcase,
  ]);

  function applyTarget(
    next: RiskTarget,
    source: string,
    event: DisasterEvent | null,
  ) {
    setTarget(next);
    setLinkedEvent(event);
    setTargetSource(source);
    setFormError(null);
    setLatitudeInput(next.latitude.toFixed(4));
    setLongitudeInput(next.longitude.toFixed(4));
    focusToken.current += 1;
    setFocus({
      bounds: focusBounds({
        west: next.longitude,
        south: next.latitude,
        east: next.longitude,
        north: next.latitude,
      }),
      token: focusToken.current,
    });
  }

  function handleEventChoice(eventId: string) {
    const event = data.events.find((entry) => entry.id === eventId);
    if (!event) {
      return;
    }
    const next = riskTargetFromEvent(event);
    if (!next) {
      setFormError(
        "This event has no published coordinates, so it cannot be used as an assessment target.",
      );
      return;
    }
    applyTarget(next, `Loaded event · ${event.title}`, event);
  }

  function handleApplyManual() {
    const result = manualRiskTarget(latitudeInput, longitudeInput);
    if (result.kind === "error") {
      setFormError(result.message);
      return;
    }
    applyTarget(result.target, "Manual coordinates", null);
  }

  function handleMapPick(position: { latitude: number; longitude: number }) {
    const result = manualRiskTarget(
      String(position.latitude),
      String(position.longitude),
    );
    if (result.kind === "error") {
      setFormError(result.message);
      return;
    }
    applyTarget(result.target, "Map point selected", null);
  }

  const targetMarker = useMemo<MarkerModel | null>(() => {
    if (!target) {
      return null;
    }
    return {
      eventId: target.eventId ?? "__risk_manual_target__",
      hazard: target.hazard ?? "other",
      hazardLabel: target.hazardLabel ?? "Manual target",
      title: target.label,
      latitude: target.latitude,
      longitude: target.longitude,
      freshness: markerFreshness(target.eventFreshness),
      severity: target.sourceSeverity,
      providerId: "risk_target",
    };
  }, [target]);

  const facts = target ? observedFacts(linkedEvent, target) : [];
  const factors = assessment ? explainRiskFactors(assessment) : [];
  const exclusionNote = assessment
    ? pointRiskWeatherExclusionNote(assessment)
    : null;

  if (offline || showcase) {
    const connection = describeConnection(
      showcase ? "offline" : data.connection,
      data.connectionDetail,
    );
    return (
      <div className="rq-page rq-page--risk">
        <header className="rq-page-head">
          <div>
            <p className="rq-eyebrow">MONITORING &amp; INTELLIGENCE</p>
            <h1>AI risk analysis</h1>
            <p className="rq-lede">
              The rule-based point assessment requires the backend. No risk
              level, score, factor, or environmental value is substituted
              offline.
            </p>
          </div>
        </header>
        <ConnectionPanel
          mode={data.mode}
          connection={data.connection}
          detail={data.connectionDetail}
          onRetry={data.refresh}
        />
        <StatePanel
          kind="offline"
          title="Risk analysis is not calculated offline"
          message="This page does not run a client-side model or fabricate an assessment. Start the backend to use the existing point-risk endpoint."
          detail={connection.label}
        />
      </div>
    );
  }

  return (
    <div className="rq-page rq-page--risk">
      <header className="rq-page-head">
        <div>
          <p className="rq-eyebrow">MONITORING &amp; INTELLIGENCE</p>
          <h1>AI risk analysis</h1>
          <p className="rq-lede">
            An explainable, rule-based point assessment from the existing
            backend endpoint. The page separates provider facts from the
            estimated risk and shows every factor, weight, and exclusion the
            server returned.
          </p>
        </div>
        <div className="rq-page-scope">
          <Icon name="ai" size={15} />
          <span>{target ? riskTargetContextLabel(target) : "No target selected"}</span>
        </div>
      </header>

      <section className="rq-intel-scope" aria-label="Risk method scope">
        <Icon name="info" size={16} />
        <div>
          <p>{RISK_SCOPE_NOTE}</p>
          <p className="rq-intel-scope-note">
            The level is a fixed rule set over the inputs shown below. It is not
            machine learning, a trained model, a validated early-warning
            system, or a future prediction.
          </p>
        </div>
      </section>

      <section className="rq-risk-target" aria-label="Risk assessment target">
        <div className="rq-panel rq-risk-target-form">
          <div className="rq-panel-head">
            <div>
              <h2>Choose a target point</h2>
              <p className="rq-panel-sub">
                Select a loaded official event, click the map, or enter WGS84
                coordinates. The assessment applies to one point, not an area.
              </p>
            </div>
            {targetSource ? (
              <span className="rq-count-pill">{targetSource}</span>
            ) : null}
          </div>

          <label className="rq-field">
            <span className="rq-field-label">Loaded official event</span>
            <select
              value={target?.eventId ?? ""}
              onChange={(event) => handleEventChoice(event.target.value)}
            >
              <option value="">Choose an event with coordinates</option>
              {eventOptions.map((event) => (
                <option key={event.id} value={event.id}>
                  {event.title} ·{" "}
                  {formatCoordinate(
                    event.location.latitude,
                    event.location.longitude,
                  )}
                </option>
              ))}
            </select>
          </label>

          <div className="rq-risk-coordinate-form">
            <label className="rq-field">
              <span className="rq-field-label">Latitude</span>
              <input
                type="number"
                inputMode="decimal"
                step="0.0001"
                min="-90"
                max="90"
                value={latitudeInput}
                onChange={(event) => setLatitudeInput(event.target.value)}
                placeholder="e.g. 15.1000"
              />
            </label>
            <label className="rq-field">
              <span className="rq-field-label">Longitude</span>
              <input
                type="number"
                inputMode="decimal"
                step="0.0001"
                min="-180"
                max="180"
                value={longitudeInput}
                onChange={(event) => setLongitudeInput(event.target.value)}
                placeholder="e.g. 80.5000"
              />
            </label>
            <button
              type="button"
              className="rq-button"
              onClick={handleApplyManual}
            >
              Assess this point
            </button>
          </div>
          {formError ? (
            <p className="rq-intel-inline-error" role="alert">
              {formError}
            </p>
          ) : null}
          {data.eventsState === "loading" && data.events.length === 0 ? (
            <p className="rq-muted-note" role="status">
              The official event list is still loading. Manual coordinates work
              without it.
            </p>
          ) : null}

          <div className="rq-risk-map">
            <SharedMap
              basemap="default"
              markers={targetMarker ? [targetMarker] : []}
              selectedId={targetMarker?.eventId ?? null}
              nearby={EMPTY_NEARBY}
              contextMarker={null}
              focus={focus}
              resetToken={0}
              aoi={null}
              aoiCommand={null}
              projection="mercator"
              initialCenter={
                target
                  ? ([target.longitude, target.latitude] as [number, number])
                  : [18, 8]
              }
              initialZoom={target ? 4.5 : 1.6}
              markerMinZoom={1}
              showBuiltinControls={true}
              incidents={[]}
              selectedIncidentId={null}
              riskZones={[]}
              onSelect={NOOP}
              onSelectIncident={NOOP}
              onLocationPick={handleMapPick}
              onReady={NOOP}
              onFailure={NOOP}
              onViewport={NOOP}
              onCursor={NOOP}
              onAoiChange={NOOP}
              onAoiError={NOOP}
              onAoiModeChange={NOOP}
              onBasemapError={NOOP}
              ariaLabel="Point risk assessment target map"
            />
          </div>
          <p className="rq-map-attribution">
            Basemap ©{" "}
            <a
              href="https://www.openstreetmap.org/copyright"
              target="_blank"
              rel="noopener noreferrer"
            >
              OpenStreetMap contributors
            </a>
            . Right-click (or long-press) to choose a point. The marker is the
            assessment cell centre, not a hazard footprint.
          </p>
        </div>

        <div className="rq-panel rq-risk-observed">
          <div className="rq-panel-head">
            <div>
              <h2>Observed facts</h2>
              <p className="rq-panel-sub">
                Provider event fields and the selected target only. These are
                not the rule-set estimate.
              </p>
            </div>
          </div>
          {!target ? (
            <StatePanel
              kind="empty"
              compact
              title="No target selected"
              message="Choose an official event or enter coordinates. The page does not use a hidden default point."
            />
          ) : (
            <dl className="rq-kv">
              {facts.map((fact) => (
                <div key={fact.key}>
                  <dt>{fact.label}</dt>
                  <dd>
                    {fact.value}
                    {fact.note ? (
                      <span className="rq-kv-sub">{fact.note}</span>
                    ) : null}
                  </dd>
                </div>
              ))}
            </dl>
          )}
        </div>
      </section>

      <section className="rq-panel rq-risk-estimate" aria-label="Estimated risk">
        <div className="rq-panel-head">
          <div>
            <p className="rq-eyebrow">RULE-SET ESTIMATE</p>
            <h2>Estimated point risk</h2>
            <p className="rq-panel-sub">
              {target
                ? `Target ${formatCoordinate(target.latitude, target.longitude)}.`
                : "Select a target to request an assessment."}
            </p>
          </div>
          {assessment ? (
            <div className="rq-badge-row">
              {assessment.is_demo ? (
                <span
                  className="rq-badge rq-badge--warn"
                  title="The assessment cell is synthetic and display-only. This label describes the assessment, not the weather or incident inputs, which are listed separately."
                >
                  Demo assessment
                </span>
              ) : null}
              <span
                className={`rq-badge rq-badge--${riskTone(
                  assessment.risk_level,
                )}`}
              >
                {riskLevelText(assessment.risk_level)}
              </span>
            </div>
          ) : null}
        </div>

        {!target ? (
          <StatePanel
            kind="empty"
            title="No assessment requested"
            message="The rule set is not run against an arbitrary location. Select a point first."
          />
        ) : assessmentState === "loading" ? (
          <StatePanel
            kind="loading"
            compact
            title="Requesting the rule-based assessment"
            message="The backend is applying the existing flood-rules-v0.1 point heuristic."
          />
        ) : assessmentState === "error" ? (
          <StatePanel
            kind="error"
            title="Risk assessment failed"
            message={
              assessmentError ?? "The point-risk request did not complete."
            }
            detail="No assessment, score, or factor is substituted when the request fails."
            action={
              <button
                type="button"
                className="rq-button"
                onClick={() => setAttempt((current) => current + 1)}
              >
                Retry assessment
              </button>
            }
          />
        ) : assessmentState === "empty" ? (
          <StatePanel
            kind="info"
            title="No assessment returned"
            message="The API returned no point-risk assessment for this location. The page does not generate one client-side."
          />
        ) : assessment ? (
          <>
            <section className="rq-risk-summary" aria-label="Assessment summary">
              <div className="rq-risk-summary-main">
                <span className="rq-risk-label">Risk level</span>
                <strong
                  className={`rq-risk-level rq-tone-${riskTone(
                    assessment.risk_level,
                  )}`}
                >
                  {riskLevelText(assessment.risk_level)}
                </strong>
                <span className="rq-risk-score">
                  Score {pointRiskScoreText(assessment)}
                </span>
              </div>
              <dl className="rq-risk-meta">
                <div>
                  <dt>Confidence</dt>
                  <dd>{displayLabel(assessment.confidence)}</dd>
                </div>
                <div>
                  <dt>Input freshness</dt>
                  <dd>{displayLabel(assessment.freshness)}</dd>
                </div>
                <div>
                  <dt>Method version</dt>
                  <dd>
                    <code>{assessment.method_version}</code>
                  </dd>
                </div>
                <div>
                  <dt>Assessed at</dt>
                  <dd>{formatAssessmentTime(assessment.assessed_at)}</dd>
                </div>
              </dl>
            </section>

            {assessment.uncertainty_note ? (
              <p className="rq-risk-note">{assessment.uncertainty_note}</p>
            ) : null}
            {exclusionNote ? (
              <p className="rq-risk-note rq-risk-note--warn">{exclusionNote}</p>
            ) : null}
            <p className="rq-risk-note">{usedInputsNote(assessment)}</p>

            <section className="rq-risk-factors" aria-label="Risk factors">
              <div className="rq-section-heading">
                <div>
                  <h3>Contributing factors</h3>
                  <p>
                    Contribution = normalized value × effective weight. Weights
                    are re-normalized by the backend over the usable inputs, so
                    an unavailable factor does not silently contribute zero.
                  </p>
                </div>
                <span className="rq-count-pill">
                  Contribution total{" "}
                  {totalPointRiskContribution(assessment.factors).toFixed(3)}
                </span>
              </div>
              {factors.length === 0 ? (
                <p className="rq-muted-note">
                  The assessment returned no factor breakdown.
                </p>
              ) : (
                <ul className="rq-risk-factor-list">
                  {factors.map((factor) => (
                    <li
                      key={factor.name}
                      className={factor.available ? undefined : "is-missing"}
                    >
                      <div className="rq-risk-factor-head">
                        <div>
                          <strong>{factor.label}</strong>
                          <span className="rq-risk-factor-source">
                            {factor.source} · freshness {factor.freshness}
                          </span>
                        </div>
                        <span className="rq-risk-factor-contribution">
                          {factor.contributionText}
                        </span>
                      </div>
                      <div className="rq-risk-factor-track" aria-hidden="true">
                        <span
                          style={{
                            width: `${
                              factor.available
                                ? Math.max(factor.barShare * 100, 2)
                                : 0
                            }%`,
                          }}
                        />
                      </div>
                      <dl className="rq-risk-factor-values">
                        <div>
                          <dt>Raw</dt>
                          <dd>{factor.rawText}</dd>
                        </div>
                        <div>
                          <dt>Normalized</dt>
                          <dd>{factor.normalizedText}</dd>
                        </div>
                        <div>
                          <dt>Effective weight</dt>
                          <dd>{factor.weightText}</dd>
                        </div>
                        <div>
                          <dt>Contribution</dt>
                          <dd>{factor.contributionText}</dd>
                        </div>
                      </dl>
                      {factor.exclusionReason ? (
                        <p className="rq-risk-exclusion">
                          {factor.exclusionReason}
                        </p>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="rq-risk-inputs" aria-label="Assessment inputs">
              <h3>Inputs returned by the backend</h3>
              {assessment.inputs ? (
                <dl className="rq-kv">
                  <div>
                    <dt>Weather input</dt>
                    <dd>
                      {assessment.inputs.weather_status}
                      <span className="rq-kv-sub">
                        Provider {assessment.inputs.weather_provider} · freshness{" "}
                        {assessment.inputs.weather_freshness}
                      </span>
                    </dd>
                  </div>
                  <div>
                    <dt>Weather retrieved</dt>
                    <dd>
                      {assessment.inputs.weather_retrieved_at
                        ? formatTimestamp(
                            assessment.inputs.weather_retrieved_at,
                          )
                        : "Not supplied"}
                    </dd>
                  </div>
                  <div>
                    <dt>Eligible incidents</dt>
                    <dd>
                      {assessment.inputs.incident_count}
                      <span className="rq-kv-sub">
                        {assessment.inputs.unverified_incident_count} unverified
                      </span>
                    </dd>
                  </div>
                  <div>
                    <dt>Incident search</dt>
                    <dd>
                      {assessment.inputs.incident_radius_km} km radius ·{" "}
                      {assessment.inputs.incident_lookback_minutes} minute
                      lookback
                    </dd>
                  </div>
                  <div>
                    <dt>Demo inputs</dt>
                    <dd>{assessment.inputs.demo_inputs ? "Yes" : "No"}</dd>
                  </div>
                </dl>
              ) : (
                <p className="rq-muted-note">
                  The response did not include an input summary.
                </p>
              )}
              {assessment.provenance ? (
                <p className="rq-muted-note">
                  Provenance: {assessment.provenance}
                </p>
              ) : null}
            </section>

            <section className="rq-risk-notes" aria-label="Method limitations">
              <h3>How to read this result</h3>
              <p>{RISK_OBSERVED_VS_ESTIMATED}</p>
              <p>{RISK_NOT_ML_NOTE}</p>
              <p>{RISK_SAFETY_NOTE}</p>
            </section>
          </>
        ) : (
          <StatePanel
            kind="info"
            title="No assessment available"
            message="Select a target and request an assessment."
          />
        )}
      </section>

      <p className="rq-page-footnote">
        The point assessment is a rule-based estimate over the inputs shown. It
        does not confirm an incident, verify a hazard, dispatch responders,
        trigger alerts, or guarantee that an area is safe. A missing or unknown
        result is not a low-risk result.
      </p>
    </div>
  );
}
