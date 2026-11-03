/**
 * Presentation helpers for the rule-based point-risk workspace.
 *
 * The assessment comes from the existing `GET /risk/assessments/point`
 * endpoint (`flood-rules-v0.1`). Nothing here scores, predicts, or fills a
 * missing input. The helpers only label provider facts, separate them from the
 * estimated risk, and explain the factor arithmetic the server returned.
 */

import { primarySource } from "./eventDetail";
import { displayLabel, formatCoordinate, formatTimestamp } from "./format";
import {
  pointRiskFactorContributionText,
  pointRiskFactorExclusionReason,
  pointRiskFactorLabel,
  pointRiskFactorNormalizedText,
  pointRiskFactorRawText,
  pointRiskFactorWeightText,
  pointRiskLevelLabel,
  type PointRiskAssessment,
  type PointRiskFactor,
  type PointRiskLevel,
} from "../pointRiskState";
import type { DisasterEvent } from "./types";

export const RISK_SCOPE_NOTE =
  "This workspace exposes the flood-rules-v0.1 point heuristic only. Selecting a non-flood official event uses its published coordinates as a target; RESQNET does not run a hazard-specific risk model for that event.";

export const RISK_NOT_ML_NOTE =
  "This is not machine learning, a trained model, a validated early-warning system, or a future prediction. It is a fixed rule set applied to the inputs shown on this page.";

export const RISK_SAFETY_NOTE =
  "An unknown result, an unavailable input, or a lower assessed risk never means an area is safe. This page never dispatches responders and is not a substitute for official warnings.";

export const RISK_OBSERVED_VS_ESTIMATED =
  "Observed facts are the provider event fields and the retrieved weather/incident inputs. The risk level, normalized values, weights, contributions, and score are estimates computed by the rule set. Missing inputs are excluded, not estimated.";

export interface RiskTarget {
  latitude: number;
  longitude: number;
  label: string;
  eventId: string | null;
  hazard: string | null;
  hazardLabel: string | null;
  provider: string | null;
  sourceSeverity: string | null;
  sourceStatus: string | null;
  eventFreshness: string | null;
  verification: string | null;
  occurredAt: string | null;
}

function usableCoordinate(value: number | null | undefined): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

export function riskTargetFromEvent(event: DisasterEvent): RiskTarget | null {
  const { latitude, longitude } = event.location;
  if (!usableCoordinate(latitude) || !usableCoordinate(longitude)) {
    return null;
  }
  const primary = primarySource(event);
  return {
    latitude,
    longitude,
    label:
      event.location.label?.trim() ||
      event.title ||
      `Event ${event.id.slice(0, 8)}`,
    eventId: event.id,
    hazard: event.hazard,
    hazardLabel: event.hazard_label || displayLabel(event.hazard),
    provider: primary?.provider_name ?? null,
    sourceSeverity:
      event.source_severity ?? primary?.source_severity ?? null,
    sourceStatus: event.source_status ?? primary?.source_status ?? null,
    eventFreshness: event.freshness,
    verification: event.verification_status,
    occurredAt: event.occurrence_at,
  };
}

export type ManualTargetResult =
  | { kind: "ok"; target: RiskTarget }
  | { kind: "error"; message: string };

/** Validate manually entered WGS84 coordinates without guessing a target. */
export function manualRiskTarget(
  latitudeText: string,
  longitudeText: string,
): ManualTargetResult {
  const latitudeTrimmed = latitudeText.trim();
  const longitudeTrimmed = longitudeText.trim();
  if (!latitudeTrimmed || !longitudeTrimmed) {
    return {
      kind: "error",
      message: "Enter both a latitude and a longitude.",
    };
  }
  const latitude = Number(latitudeTrimmed);
  const longitude = Number(longitudeTrimmed);
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) {
    return {
      kind: "error",
      message: "Latitude and longitude must be finite numbers.",
    };
  }
  if (latitude < -90 || latitude > 90) {
    return {
      kind: "error",
      message: "Latitude must be between -90 and 90 degrees.",
    };
  }
  if (longitude < -180 || longitude > 180) {
    return {
      kind: "error",
      message: "Longitude must be between -180 and 180 degrees.",
    };
  }
  return {
    kind: "ok",
    target: {
      latitude,
      longitude,
      label: formatCoordinate(latitude, longitude),
      eventId: null,
      hazard: null,
      hazardLabel: null,
      provider: null,
      sourceSeverity: null,
      sourceStatus: null,
      eventFreshness: null,
      verification: null,
      occurredAt: null,
    },
  };
}

export function isManualTarget(target: RiskTarget): boolean {
  return target.eventId === null;
}

export interface ObservedFact {
  key: string;
  label: string;
  value: string;
  note?: string;
}

/** Provider/event fields, never the rule-set estimate. */
export function observedFacts(
  event: DisasterEvent | null,
  target: RiskTarget,
): ObservedFact[] {
  const facts: ObservedFact[] = [
    {
      key: "target",
      label: "Assessment target",
      value: target.label,
      note: formatCoordinate(target.latitude, target.longitude),
    },
  ];
  if (!event) {
    facts.push({
      key: "hazard",
      label: "Hazard context",
      value: "No official event linked",
      note: "Coordinates were entered manually on this page.",
    });
    return facts;
  }
  const primary = primarySource(event);
  const severity = event.source_severity ?? primary?.source_severity ?? null;
  const status = event.source_status ?? primary?.source_status ?? null;
  facts.push(
    {
      key: "hazard",
      label: "Hazard context",
      value: event.hazard_label || displayLabel(event.hazard),
      note: "Provider event category; not the rule set's flood score.",
    },
    {
      key: "provider",
      label: "Provider",
      value: primary?.provider_name ?? "Not supplied",
    },
    {
      key: "severity",
      label: "Provider severity",
      value: severity ?? "Not reported by provider",
      note: "Provider label only; not a RESQNET risk score.",
    },
    {
      key: "status",
      label: "Provider status",
      value: status ?? "Not reported by provider",
    },
    {
      key: "occurrence",
      label: "Event time",
      value: event.occurrence_at
        ? formatTimestamp(event.occurrence_at)
        : "Not reported by provider",
    },
    {
      key: "freshness",
      label: "Event freshness",
      value: event.freshness,
      note: "Backend freshness of the provider record.",
    },
    {
      key: "verification",
      label: "RESQNET review state",
      value: event.verification_status,
      note: "Source-reported existence is not verification.",
    },
  );
  return facts;
}

export interface RiskFactorExplanation {
  name: string;
  label: string;
  available: boolean;
  rawText: string;
  normalizedText: string;
  weightText: string;
  contributionText: string;
  source: string;
  freshness: string;
  exclusionReason: string | null;
  /** Contribution as a fraction of the largest returned contribution. */
  barShare: number;
}

export function explainRiskFactors(
  assessment: PointRiskAssessment,
): RiskFactorExplanation[] {
  const maxContribution = Math.max(
    0,
    ...assessment.factors.map((factor) =>
      factor.available ? factor.contribution : 0,
    ),
  );
  return assessment.factors.map((factor: PointRiskFactor) => ({
    name: factor.name,
    label: pointRiskFactorLabel(factor.name),
    available: factor.available,
    rawText: pointRiskFactorRawText(factor),
    normalizedText: pointRiskFactorNormalizedText(factor),
    weightText: pointRiskFactorWeightText(factor),
    contributionText: pointRiskFactorContributionText(factor),
    source: factor.source,
    freshness: factor.freshness,
    exclusionReason: pointRiskFactorExclusionReason(
      factor,
      assessment.inputs,
    ),
    barShare:
      factor.available && maxContribution > 0
        ? factor.contribution / maxContribution
        : 0,
  }));
}

export function riskLevelText(level: PointRiskLevel): string {
  return pointRiskLevelLabel(level);
}

export type RiskTone = "bad" | "warn" | "neutral";

/** Lower risk is neutral, never green: the page must not imply safety. */
export function riskTone(level: PointRiskLevel): RiskTone {
  if (level === "high") return "bad";
  if (level === "elevated") return "warn";
  return "neutral";
}

export function riskTargetContextLabel(target: RiskTarget): string {
  if (target.hazardLabel) {
    return `${target.hazardLabel} event target`;
  }
  return "Manual coordinate target";
}

/** A short note that names which inputs the rule set actually used. */
export function usedInputsNote(assessment: PointRiskAssessment): string {
  const used = assessment.factors
    .filter((factor) => factor.available)
    .map((factor) => pointRiskFactorLabel(factor.name));
  if (used.length === 0) {
    return "No input was usable, so the rule set returned an unknown, unscored result.";
  }
  return `Rule-set inputs used: ${used.join(", ")}.`;
}
