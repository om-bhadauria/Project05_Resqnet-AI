import {
  POINT_RISK_CONFIDENCE_NOTE,
  POINT_RISK_DISCLAIMER,
  POINT_RISK_EMPTY_MESSAGE,
  POINT_RISK_LOWER_NOTE,
  POINT_RISK_UNKNOWN_NOTE,
  formatAssessmentTime,
  humanize,
  pointRiskFactorContributionText,
  pointRiskFactorExclusionReason,
  pointRiskFactorLabel,
  pointRiskFactorNormalizedText,
  pointRiskFactorRawText,
  pointRiskFactorWeightText,
  pointRiskLevelLabel,
  pointRiskScoreText,
  pointRiskWeatherExclusionNote,
  totalPointRiskContribution,
} from "./pointRiskState";
import type { PointRiskAssessment } from "./pointRiskState";

/**
 * Read-only point flood-risk card.
 *
 * The assessment target is the same approximate incident location or demo
 * center used by the weather card. The card never renders assessment ids,
 * geometry, incident identities, stored location labels, or coordinates, and it
 * never draws on the map.
 */
export default function PointRiskCard({
  assessment,
  isLoading,
  error,
  isEmpty,
  targetLabel,
  onRetry,
}: {
  assessment: PointRiskAssessment | null;
  isLoading: boolean;
  error: string | null;
  isEmpty: boolean;
  targetLabel: string;
  onRetry: () => void;
}) {
  const levelTone = error
    ? "unknown"
    : assessment
      ? assessment.risk_level
      : isLoading
        ? "loading"
        : "neutral";
  const stateLabel = error
    ? "UNAVAILABLE"
    : assessment
      ? assessment.risk_level.toUpperCase()
      : isEmpty
        ? "NO DATA"
        : isLoading
          ? "LOADING"
          : "NOT LOADED";

  return (
    <section
      className="glass point-risk-card"
      aria-label="Point flood risk assessment"
    >
      <div className="point-risk-header">
        <div>
          <p className="eyebrow">POINT FLOOD RISK · RULE-BASED DEMO HEURISTIC</p>
          <h3>Point flood risk</h3>
        </div>
        <div className="point-risk-actions">
          <span className={"point-risk-state " + levelTone}>{stateLabel}</span>
          <button
            type="button"
            className="point-risk-retry"
            onClick={onRetry}
            disabled={isLoading}
          >
            {isLoading ? "Loading…" : "Refresh"}
          </button>
        </div>
      </div>

      <p className="point-risk-target">
        Assessment target: <strong>{targetLabel}</strong>. This is a read-only
        point estimate; it is not drawn as a map overlay or map-click feature.
      </p>

      {isLoading && !assessment && (
        <p className="state-message">Loading point risk assessment…</p>
      )}

      {error && (
        <div className="point-risk-alert error" role="status">
          <strong>Point risk assessment unavailable</strong>
          <p>
            {error} Weather context, incident pins, and simulated risk polygons
            remain available.
          </p>
          <button type="button" onClick={onRetry}>
            Retry point assessment
          </button>
        </div>
      )}

      {!error && isEmpty && (
        <div className="point-risk-alert notice" role="status">
          <strong>No point assessment returned</strong>
          <p>
            {POINT_RISK_EMPTY_MESSAGE} Incident pins and simulated risk polygons
            remain available.
          </p>
          <button type="button" onClick={onRetry}>
            Retry point assessment
          </button>
        </div>
      )}

      {assessment && (
        <>
          <div className="point-risk-metrics">
            <div>
              <span>Risk level</span>
              <strong
                className={"point-risk-level " + assessment.risk_level}
              >
                {pointRiskLevelLabel(assessment.risk_level)}
              </strong>
              <small>
                {assessment.risk_level === "unknown"
                  ? "No usable inputs; this result is unscored."
                  : "Rule threshold result, not a calibrated probability."}
              </small>
            </div>
            <div>
              <span>Heuristic score</span>
              <strong>{pointRiskScoreText(assessment)}</strong>
              <small>
                {assessment.risk_level === "unknown"
                  ? "Not scored. A 0.0 value is not a low-risk result."
                  : "0–1 scale from the demo rule set."}
              </small>
            </div>
            <div>
              <span>Freshness</span>
              <strong>{assessment.freshness.toUpperCase()}</strong>
              <small>
                {assessment.freshness === "stale"
                  ? "At least one input was stale or incident-only."
                  : assessment.freshness === "unavailable"
                    ? "No input was recent enough to score."
                    : "Inputs are within the rule-set freshness window."}
              </small>
            </div>
            <div>
              <span>Confidence</span>
              <strong>{assessment.confidence.toUpperCase()}</strong>
              <small>{POINT_RISK_CONFIDENCE_NOTE}</small>
            </div>
            <div>
              <span>Assessed</span>
              <strong>{formatAssessmentTime(assessment.assessed_at)}</strong>
              <small>Server-side assessment time (UTC).</small>
            </div>
            <div>
              <span>Method version</span>
              <strong>{assessment.method_version}</strong>
              <small>Exploratory rule set; no depth model or machine learning.</small>
            </div>
          </div>

          {assessment.risk_level === "unknown" && (
            <div className="point-risk-alert unknown" role="status">
              <strong>Unknown risk — Not scored</strong>
              <p>{POINT_RISK_UNKNOWN_NOTE}</p>
            </div>
          )}

          {assessment.risk_level === "lower" && (
            <p className="point-risk-note">{POINT_RISK_LOWER_NOTE}</p>
          )}

          {pointRiskWeatherExclusionNote(assessment) && (
            <p className="point-risk-note">
              {pointRiskWeatherExclusionNote(assessment)}
            </p>
          )}

          <div className="point-risk-inputs">
            <div>
              <span>Weather inputs</span>
              <strong>
                {assessment.inputs
                  ? `${humanize(assessment.inputs.weather_status)} · ${assessment.inputs.weather_freshness} · ${humanize(assessment.inputs.weather_provider)}`
                  : "Not reported by the API"}
              </strong>
            </div>
            <div>
              <span>Eligible incident evidence</span>
              <strong>
                {assessment.inputs
                  ? `${assessment.inputs.incident_count} eligible · ${assessment.inputs.unverified_incident_count} unverified excluded`
                  : "Not reported by the API"}
              </strong>
              {assessment.inputs &&
                assessment.inputs.incident_radius_km > 0 &&
                assessment.inputs.incident_lookback_minutes > 0 && (
                  <small>
                    Public reports within {assessment.inputs.incident_radius_km}{" "}
                    km in the last {assessment.inputs.incident_lookback_minutes}{" "}
                    minutes. Report identities are not included.
                  </small>
                )}
            </div>
            <div>
              <span>Demo inputs</span>
              <strong>
                {assessment.inputs?.demo_inputs ? "Yes" : "No"}
              </strong>
            </div>
            <div>
              <span>Satellite observation</span>
              <strong>
                {assessment.inputs?.satellite_status === "available"
                  ? assessment.inputs.satellite_flood_detected
                    ? `Inundation detected (${assessment.inputs.satellite_sensor ?? "Copernicus"})`
                    : "No water extent detected"
                  : "Unavailable"}
              </strong>
            </div>
          </div>

          <div className="point-risk-factors">
            <div className="point-risk-factors-heading">
              <strong>Contributing factors</strong>
              <span>
                Raw value · normalized · effective weight · contribution
              </span>
            </div>

            {assessment.factors.length === 0 && (
              <p className="point-risk-note">
                No factor breakdown was returned, so this score cannot be
                explained from the response.
              </p>
            )}

            {assessment.factors.map((factor, index) => {
              const exclusionReason = pointRiskFactorExclusionReason(
                factor,
                assessment.inputs,
              );
              return (
                <div className="point-factor" key={`${factor.name}-${index}`}>
                  <div className="point-factor-title">
                    <strong>{pointRiskFactorLabel(factor.name)}</strong>
                    <span
                      className={
                        "point-factor-tag " +
                        (factor.available ? "used" : "excluded")
                      }
                    >
                      {factor.available ? "USED" : "EXCLUDED"}
                    </span>
                  </div>
                  <div className="point-factor-grid">
                    <div>
                      <span>Raw value</span>
                      <strong>{pointRiskFactorRawText(factor)}</strong>
                    </div>
                    <div>
                      <span>Normalized</span>
                      <strong>{pointRiskFactorNormalizedText(factor)}</strong>
                    </div>
                    <div>
                      <span>Effective weight</span>
                      <strong>{pointRiskFactorWeightText(factor)}</strong>
                    </div>
                    <div>
                      <span>Contribution</span>
                      <strong>
                        {pointRiskFactorContributionText(factor)}
                      </strong>
                    </div>
                  </div>
                  {exclusionReason && (
                    <p className="point-factor-reason">{exclusionReason}</p>
                  )}
                  <p className="point-factor-meta">
                    Source: {humanize(factor.source)} · Freshness:{" "}
                    {factor.freshness}
                  </p>
                </div>
              );
            })}

            {assessment.factors.length > 0 && (
              <p className="point-factor-total">
                Contributions total:{" "}
                <strong>
                  {assessment.risk_level === "unknown"
                    ? "Not scored"
                    : totalPointRiskContribution(
                        assessment.factors,
                      ).toFixed(3)}
                </strong>
                . Excluded factors contribute 0 and their weight is
                redistributed over usable inputs.
              </p>
            )}
          </div>

          {assessment.uncertainty_note && (
            <p className="point-risk-uncertainty">
              {assessment.uncertainty_note}
            </p>
          )}

          <div className="point-risk-caveat">
            <strong>DEMO / EXPLORATORY HEURISTIC — NOT VALIDATED AI</strong>
            <p>{POINT_RISK_DISCLAIMER}</p>
            <p>
              Lower assessed risk, an unknown result, or missing data does not
              mean an area is safe. This card never dispatches responders.
            </p>
          </div>
        </>
      )}
    </section>
  );
}
