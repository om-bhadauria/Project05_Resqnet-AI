/**
 * Pure helpers for the read-only point flood-risk assessment
 * (`GET /risk/assessments/point`).
 *
 * This module is intentionally separate from the synthetic polygon layer: the
 * point assessment is a single rule-based cell for one target and must never be
 * merged into the `riskZones` collection, its loader, legend, or toggle.
 *
 * Parsing deliberately drops the feature `id`, `title`, and `geometry`. The
 * server encodes the target coordinates in the point id and returns a synthetic
 * cell, and neither should be rendered in the public card.
 */

export type PointRiskLevel = "high" | "elevated" | "lower" | "unknown";
export type PointRiskFreshness = "current" | "stale" | "unavailable";
export type PointRiskConfidence = "low" | "medium" | "high";

export interface PointRiskFactor {
  name: string;
  available: boolean;
  raw_value: number | null;
  unit: string | null;
  normalized_value: number;
  /** Effective weight after re-normalizing over usable components. */
  weight: number;
  contribution: number;
  source: string;
  freshness: PointRiskFreshness;
}

export interface PointRiskInputs {
  weather_status: "available" | "unavailable";
  weather_freshness: PointRiskFreshness;
  weather_provider: string;
  weather_retrieved_at: string | null;
  incident_count: number;
  unverified_incident_count: number;
  incident_radius_km: number;
  incident_lookback_minutes: number;
  demo_inputs: boolean;
  satellite_status?: "available" | "unavailable";
  satellite_flood_detected?: boolean;
  satellite_sensor?: string | null;
  satellite_observed_at?: string | null;
}

export interface PointRiskAssessment {
  risk_level: PointRiskLevel;
  score: number;
  confidence: PointRiskConfidence;
  freshness: PointRiskFreshness;
  assessed_at: string | null;
  method_version: string;
  uncertainty_note: string;
  is_demo: boolean;
  provenance: string;
  factors: PointRiskFactor[];
  inputs: PointRiskInputs | null;
}

export type PointRiskOutcome =
  | { kind: "ok"; assessment: PointRiskAssessment }
  | { kind: "empty" }
  | { kind: "error"; message: string }
  | { kind: "aborted" };

/** What the component should do with a finished request. */
export type PointRiskApply =
  | { kind: "apply"; assessment: PointRiskAssessment }
  | { kind: "empty" }
  | { kind: "error"; message: string }
  | { kind: "ignore" };

export const POINT_RISK_UNAVAILABLE_MESSAGE =
  "Point risk assessment is unavailable.";
export const POINT_RISK_INCOMPLETE_MESSAGE =
  "Point risk assessment response was incomplete.";
export const POINT_RISK_EMPTY_MESSAGE =
  "The API returned no point risk assessment for this location.";

export const POINT_RISK_DISCLAIMER =
  "Demo/exploratory rule-based heuristic. Not a validated AI prediction. Not a safety guarantee.";
export const POINT_RISK_CONFIDENCE_NOTE =
  "Confidence reflects input completeness, not prediction accuracy.";
export const POINT_RISK_UNKNOWN_NOTE =
  "Unknown risk means the inputs were insufficient. Unknown does not mean low risk or safe.";
export const POINT_RISK_LOWER_NOTE =
  "Lower assessed risk is not a safety guarantee.";

export const pointRiskLevelLabels: Record<PointRiskLevel, string> = {
  high: "High estimated risk",
  elevated: "Elevated risk",
  lower: "Lower assessed risk",
  unknown: "Unknown risk",
};

const RISK_LEVELS: ReadonlySet<string> = new Set([
  "high",
  "elevated",
  "lower",
  "unknown",
]);
const FRESHNESS_VALUES: ReadonlySet<string> = new Set([
  "current",
  "stale",
  "unavailable",
]);
const CONFIDENCE_VALUES: ReadonlySet<string> = new Set([
  "low",
  "medium",
  "high",
]);

const FACTOR_LABELS: Record<string, string> = {
  current_rainfall: "Current rainfall",
  forecast_rainfall: "Forecast rainfall",
  incident_evidence: "Incident evidence",
  satellite_flood_observation: "Satellite flood observation",
};

const RAINFALL_FACTORS: ReadonlySet<string> = new Set([
  "current_rainfall",
  "forecast_rainfall",
]);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function finiteNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function clamped(value: number): number {
  return Math.min(1, Math.max(0, value));
}

function readString(value: unknown, fallback: string): string {
  return typeof value === "string" ? value : fallback;
}

function readNullableString(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null;
}

function readCount(value: unknown): number {
  const numeric = finiteNumber(value);
  return numeric !== null && numeric >= 0 ? Math.round(numeric) : 0;
}

function readFreshness(value: unknown): PointRiskFreshness {
  return typeof value === "string" && FRESHNESS_VALUES.has(value)
    ? (value as PointRiskFreshness)
    : "unavailable";
}

function parseFactor(value: unknown, index: number): PointRiskFactor | null {
  if (!isRecord(value)) {
    return null;
  }
  const normalized = finiteNumber(value.normalized_value);
  const weight = finiteNumber(value.weight);
  const contribution = finiteNumber(value.contribution);
  return {
    name: readString(value.name, `factor_${index + 1}`),
    available: value.available === true,
    raw_value: finiteNumber(value.raw_value),
    unit: readNullableString(value.unit),
    normalized_value: clamped(normalized ?? 0),
    weight: clamped(weight ?? 0),
    contribution: clamped(contribution ?? 0),
    source: readString(value.source, "unknown_source"),
    freshness: readFreshness(value.freshness),
  };
}

function parseInputs(value: unknown): PointRiskInputs | null {
  if (!isRecord(value)) {
    return null;
  }
  return {
    weather_status: value.weather_status === "available" ? "available" : "unavailable",
    weather_freshness: readFreshness(value.weather_freshness),
    weather_provider: readString(value.weather_provider, "unknown"),
    weather_retrieved_at: readNullableString(value.weather_retrieved_at),
    incident_count: readCount(value.incident_count),
    unverified_incident_count: readCount(value.unverified_incident_count),
    incident_radius_km: Math.max(0, finiteNumber(value.incident_radius_km) ?? 0),
    incident_lookback_minutes: Math.max(
      0,
      finiteNumber(value.incident_lookback_minutes) ?? 0,
    ),
    demo_inputs: value.demo_inputs === true,
    satellite_status: value.satellite_status === "available" ? "available" : "unavailable",
    satellite_flood_detected: value.satellite_flood_detected === true,
    satellite_sensor: readNullableString(value.satellite_sensor),
    satellite_observed_at: readNullableString(value.satellite_observed_at),
  };
}

/**
 * Parse a point-assessment envelope defensively.
 *
 * Empty or missing feature collections are reported as `empty`; a feature that
 * lacks assessment properties is an error. Missing individual fields fall back
 * to safe values so a partial payload cannot crash the card.
 */
export function parsePointRiskResponse(payload: unknown): PointRiskOutcome {
  if (!isRecord(payload) || !isRecord(payload.data)) {
    return { kind: "error", message: POINT_RISK_INCOMPLETE_MESSAGE };
  }
  const features = payload.data.features;
  if (!Array.isArray(features)) {
    return { kind: "error", message: POINT_RISK_INCOMPLETE_MESSAGE };
  }
  if (features.length === 0) {
    return { kind: "empty" };
  }
  const feature = features[0];
  if (!isRecord(feature) || !isRecord(feature.properties)) {
    return { kind: "error", message: POINT_RISK_INCOMPLETE_MESSAGE };
  }
  const properties = feature.properties;

  const riskLevel =
    typeof properties.risk_level === "string" &&
    RISK_LEVELS.has(properties.risk_level)
      ? (properties.risk_level as PointRiskLevel)
      : "unknown";
  const confidence =
    typeof properties.confidence === "string" &&
    CONFIDENCE_VALUES.has(properties.confidence)
      ? (properties.confidence as PointRiskConfidence)
      : "low";
  const score = finiteNumber(properties.score);

  const factors = Array.isArray(properties.factors)
    ? properties.factors
        .map((factor, index) => parseFactor(factor, index))
        .filter((factor): factor is PointRiskFactor => factor !== null)
    : [];

  return {
    kind: "ok",
    assessment: {
      risk_level: riskLevel,
      score: clamped(score ?? 0),
      confidence,
      freshness: readFreshness(properties.freshness),
      assessed_at: readNullableString(properties.assessed_at),
      method_version: readString(properties.method_version, "unknown"),
      uncertainty_note: readString(properties.uncertainty_note, ""),
      is_demo: properties.is_demo === true,
      provenance: readString(properties.provenance, ""),
      factors,
      inputs: parseInputs(properties.inputs),
    },
  };
}

/** Build the read-only point-assessment URL with a fixed coordinate precision. */
export function pointRiskUrl(
  baseUrl: string,
  latitude: number,
  longitude: number,
): string {
  const base = baseUrl.replace(/\/+$/, "");
  return `${base}/risk/assessments/point?latitude=${latitude.toFixed(6)}&longitude=${longitude.toFixed(6)}`;
}

/**
 * Load one point assessment. Aborts are a normal outcome of a superseded
 * request and are surfaced separately so the caller never shows an error for
 * a target the user already left.
 */
export async function loadPointRiskAssessment(
  url: string,
  fetcher: (input: string, init?: RequestInit) => Promise<Response> = fetch,
  signal?: AbortSignal,
): Promise<PointRiskOutcome> {
  try {
    const response = await fetcher(url, signal ? { signal } : undefined);
    if (!response.ok) {
      const body = (await response.json().catch(() => null)) as unknown;
      const serverMessage =
        isRecord(body) &&
        isRecord(body.error) &&
        typeof body.error.message === "string"
          ? body.error.message
          : null;
      return {
        kind: "error",
        message: serverMessage ?? POINT_RISK_UNAVAILABLE_MESSAGE,
      };
    }
    const payload = (await response.json().catch(() => null)) as unknown;
    return parsePointRiskResponse(payload);
  } catch (caughtError) {
    if (
      caughtError instanceof Error &&
      caughtError.name === "AbortError"
    ) {
      return { kind: "aborted" };
    }
    return { kind: "error", message: POINT_RISK_UNAVAILABLE_MESSAGE };
  }
}

/**
 * Decision table for a finished request. The sequence check is what stops a
 * slow response for an old target from overwriting the current target.
 */
export function classifyPointRiskOutcome(
  outcome: PointRiskOutcome,
  requestId: number,
  currentRequestId: number,
): PointRiskApply {
  if (requestId !== currentRequestId || outcome.kind === "aborted") {
    return { kind: "ignore" };
  }
  switch (outcome.kind) {
    case "ok":
      return { kind: "apply", assessment: outcome.assessment };
    case "empty":
      return { kind: "empty" };
    case "error":
      return { kind: "error", message: outcome.message };
  }
}

/** Human-readable risk label. `lower` is never phrased as safe. */
export function pointRiskLevelLabel(level: PointRiskLevel): string {
  return pointRiskLevelLabels[level];
}

/** Unknown assessments are unscored; 0.0 from the API is not a low result. */
export function pointRiskScoreText(
  assessment: Pick<PointRiskAssessment, "risk_level" | "score">,
): string {
  return assessment.risk_level === "unknown"
    ? "Not scored"
    : assessment.score.toFixed(2);
}

export function pointRiskFactorLabel(name: string): string {
  return FACTOR_LABELS[name] ?? humanize(name);
}

export function humanize(value: string): string {
  return value.replaceAll("_", " ");
}

/** UTC assessment time; malformed or missing values degrade to a label. */
export function formatAssessmentTime(value: string | null): string {
  if (!value) {
    return "Unknown time";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "Unknown time";
  }
  return new Intl.DateTimeFormat(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    month: "short",
    day: "numeric",
    timeZone: "UTC",
    timeZoneName: "short",
  }).format(date);
}

export function pointRiskFactorRawText(factor: PointRiskFactor): string {
  if (factor.raw_value === null || !Number.isFinite(factor.raw_value)) {
    return "Not available";
  }
  if (factor.name === "satellite_flood_observation") {
    return factor.raw_value >= 0.5 ? "Inundation detected in SAR/optical observation" : "No surface water detected";
  }
  if (factor.unit === "eligible_reports") {
    const count = Math.round(factor.raw_value);
    return `${count} eligible report${count === 1 ? "" : "s"}`;
  }
  const unit = factor.unit ? ` ${factor.unit}` : "";
  return `${factor.raw_value.toFixed(2)}${unit}`;
}

export function pointRiskFactorNormalizedText(factor: PointRiskFactor): string {
  return `${Math.round(clamped(factor.normalized_value) * 100)}%`;
}

export function pointRiskFactorWeightText(factor: PointRiskFactor): string {
  return `${Math.round(clamped(factor.weight) * 100)}%`;
}

export function pointRiskFactorContributionText(factor: PointRiskFactor): string {
  return factor.contribution.toFixed(3);
}

/**
 * Why a factor did not contribute. The API exposes availability, freshness, and
 * input counts rather than a dedicated reason field, so the reason is derived
 * only from those values.
 */
export function pointRiskFactorExclusionReason(
  factor: PointRiskFactor,
  inputs: PointRiskInputs | null,
): string | null {
  if (factor.available) {
    return null;
  }
  if (RAINFALL_FACTORS.has(factor.name)) {
    if (inputs?.weather_status === "unavailable") {
      return "Excluded: weather context was unavailable for this assessment.";
    }
    if (inputs?.weather_freshness === "stale") {
      return "Excluded: weather context was stale and was not used.";
    }
    if (factor.freshness === "stale") {
      return "Excluded: weather data was stale.";
    }
    return factor.name === "current_rainfall"
      ? "Excluded: no current rainfall value was available."
      : "Excluded: no forecast window was available.";
  }
  if (factor.name === "incident_evidence") {
    const radius =
      inputs && inputs.incident_radius_km > 0
        ? ` within ${inputs.incident_radius_km} km`
        : "";
    const lookback =
      inputs && inputs.incident_lookback_minutes > 0
        ? ` in the last ${inputs.incident_lookback_minutes} minutes`
        : "";
    return `Excluded: no eligible verified, corroborated, or under-review incident reports${radius}${lookback}.`;
  }
  if (factor.name === "satellite_flood_observation") {
    return "Excluded: no intersecting Sentinel-1 SAR or Sentinel-2 optical flood observation was available.";
  }
  return "Excluded: this input was not usable for the assessment.";
}

/**
 * Headline note when rainfall was excluded. Incident-only results are preserved
 * and named explicitly.
 */
export function pointRiskWeatherExclusionNote(
  assessment: Pick<PointRiskAssessment, "inputs" | "factors" | "risk_level">,
): string | null {
  const weatherExcluded = assessment.factors.some(
    (factor) => RAINFALL_FACTORS.has(factor.name) && !factor.available,
  );
  if (!weatherExcluded) {
    return null;
  }
  const incidentUsed = assessment.factors.some(
    (factor) => factor.name === "incident_evidence" && factor.available,
  );
  if (incidentUsed) {
    return "Rainfall factors were excluded; the score relies on eligible incident evidence only.";
  }
  if (assessment.risk_level === "unknown") {
    return "No usable weather or incident inputs were available; risk is unknown, not low.";
  }
  return "Rainfall factors were excluded from this assessment.";
}

/** Sum of available factor contributions, rounded to the score's precision. */
export function totalPointRiskContribution(
  factors: readonly PointRiskFactor[],
): number {
  const total = factors.reduce(
    (sum, factor) => sum + (factor.available ? factor.contribution : 0),
    0,
  );
  return Math.round(total * 1000) / 1000;
}
