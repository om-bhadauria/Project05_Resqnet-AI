/**
 * Public incident feed for unauthenticated visitors.
 *
 * The backend's `GET /incidents` projection is deliberately privacy-reduced:
 * it exposes no description, source, reporter, organization, or exact stored
 * coordinate. These helpers only shape and filter what that endpoint already
 * returns; they never synthesize a field the API withholds.
 */

import {
  OBSERVED_LABELS,
  RISK_LABELS,
  VERIFICATION_LABELS,
  categoryLabel,
  riskTone,
  verificationTone,
  type IncidentObservedStatus,
  type IncidentRisk,
  type IncidentVerificationStatus,
  type RecordMode,
  type VerificationTone,
} from "./incidentConsole";
import { formatCoordinate, formatTimestamp } from "./format";

export type PublicLocationPrecision = "coarse" | "approximate" | "unavailable";

export type PublicVerificationStatus = Exclude<
  IncidentVerificationStatus,
  "rejected"
>;

export interface PublicIncidentLocation {
  label: string;
  latitude: number | null;
  longitude: number | null;
  precision: PublicLocationPrecision;
  precision_meters: number | null;
}

export interface PublicIncident {
  id: string;
  category: string;
  summary: string;
  location: PublicIncidentLocation;
  observed_at: string;
  reported_at: string;
  observed_status: IncidentObservedStatus;
  estimated_risk: IncidentRisk;
  verification_status: PublicVerificationStatus;
  is_demo: boolean;
  data_classification: RecordMode;
}

export interface PublicIncidentFilters {
  search: string;
  verification: PublicVerificationStatus | "all";
  observed: IncidentObservedStatus | "all";
  risk: IncidentRisk | "all";
  mode: RecordMode | "all";
}

export const EMPTY_PUBLIC_FILTERS: PublicIncidentFilters = {
  search: "",
  verification: "all",
  observed: "all",
  risk: "all",
  mode: "all",
};

export const PUBLIC_VERIFICATION_STATUSES: PublicVerificationStatus[] = [
  "unverified",
  "under_review",
  "corroborated",
  "verified",
];

export const PUBLIC_PROJECTION_NOTE =
  "Public view uses the privacy-reduced projection. Coordinates are approximate, and description, source, reporter identity and evidence are not part of the public API.";

export const PUBLIC_SAFETY_NOTE =
  "An empty filtered list is not a safety signal. Estimated risk is a separate rule-based indicator and a lower estimate is not a guarantee.";

export function recordModeOf(record: PublicIncident): RecordMode {
  return record.data_classification;
}

export function recordModeLabel(record: PublicIncident): string {
  return record.data_classification === "demo" ? "Demo fixture" : "Operational";
}

export function publicVerificationLabel(
  status: PublicVerificationStatus,
): string {
  return VERIFICATION_LABELS[status];
}

export function publicVerificationTone(
  status: PublicVerificationStatus,
): VerificationTone {
  return verificationTone(status);
}

export function publicRiskTone(risk: IncidentRisk): VerificationTone {
  return riskTone(risk);
}

export function isAwaitingReview(record: PublicIncident): boolean {
  return (
    record.verification_status === "unverified" ||
    record.verification_status === "under_review"
  );
}

function searchableText(record: PublicIncident): string {
  return [
    record.summary,
    record.location.label,
    categoryLabel(record.category),
    record.category,
    record.id,
    OBSERVED_LABELS[record.observed_status],
    VERIFICATION_LABELS[record.verification_status],
  ]
    .join(" ")
    .toLowerCase();
}

/**
 * Client-side filtering over the loaded public snapshot. The endpoint only
 * supports a bounding box today, so search and state filters never claim to
 * be server-side.
 */
export function filterPublicIncidents(
  records: PublicIncident[],
  filters: PublicIncidentFilters,
): PublicIncident[] {
  const needle = filters.search.trim().toLowerCase();
  return records.filter((record) => {
    if (needle && !searchableText(record).includes(needle)) {
      return false;
    }
    if (
      filters.verification !== "all" &&
      record.verification_status !== filters.verification
    ) {
      return false;
    }
    if (
      filters.observed !== "all" &&
      record.observed_status !== filters.observed
    ) {
      return false;
    }
    if (filters.risk !== "all" && record.estimated_risk !== filters.risk) {
      return false;
    }
    if (filters.mode !== "all" && recordModeOf(record) !== filters.mode) {
      return false;
    }
    return true;
  });
}

export interface PublicIncidentSummary {
  total: number;
  operational: number;
  demo: number;
  awaitingReview: number;
  active: number;
}

export function summarizePublicIncidents(
  records: PublicIncident[],
): PublicIncidentSummary {
  return records.reduce<PublicIncidentSummary>(
    (summary, record) => {
      summary.total += 1;
      if (recordModeOf(record) === "demo") {
        summary.demo += 1;
      } else {
        summary.operational += 1;
      }
      if (isAwaitingReview(record)) {
        summary.awaitingReview += 1;
      }
      if (record.observed_status === "active") {
        summary.active += 1;
      }
      return summary;
    },
    { total: 0, operational: 0, demo: 0, awaitingReview: 0, active: 0 },
  );
}

export function formatPrecisionMeters(meters: number | null): string | null {
  if (meters === null || !Number.isFinite(meters) || meters <= 0) {
    return null;
  }
  if (meters >= 1000) {
    const kilometres = meters / 1000;
    return `±${kilometres >= 10 ? kilometres.toFixed(0) : kilometres.toFixed(1)} km`;
  }
  return `±${Math.round(meters)} m`;
}

/** Honest description of the published location, never the stored point. */
export function locationPrecisionLabel(record: PublicIncident): string {
  const tolerance = formatPrecisionMeters(record.location.precision_meters);
  switch (record.location.precision) {
    case "coarse":
      return tolerance ? `Coarse area · ${tolerance}` : "Coarse area";
    case "approximate":
      return tolerance ? `Approximate area · ${tolerance}` : "Approximate area";
    case "unavailable":
      return "Location precision unavailable";
  }
}

export function publicCoordinateLabel(record: PublicIncident): string {
  if (!hasPublishedCoordinates(record)) {
    return "Not published";
  }
  return formatCoordinate(record.location.latitude, record.location.longitude);
}

export function hasPublishedCoordinates(record: PublicIncident): boolean {
  return (
    record.location.latitude !== null &&
    record.location.longitude !== null &&
    Number.isFinite(record.location.latitude) &&
    Number.isFinite(record.location.longitude)
  );
}

export function publicReportedLabel(record: PublicIncident): string {
  return formatTimestamp(record.reported_at);
}

export function publicObservedLabel(record: PublicIncident): string {
  return formatTimestamp(record.observed_at);
}

export function publicObservedStatusLabel(record: PublicIncident): string {
  return OBSERVED_LABELS[record.observed_status];
}

export function publicRiskLabel(record: PublicIncident): string {
  return RISK_LABELS[record.estimated_risk];
}

export function publicCategoryLabel(record: PublicIncident): string {
  return categoryLabel(record.category);
}

/** A short, readable identifier for list rows; the full UUID stays in detail. */
export function shortIncidentId(id: string): string {
  return id.length > 8 ? id.slice(0, 8) : id;
}

export interface PublicRescueSummary {
  total_tasks: number;
  active_tasks: number;
  completed_tasks: number;
  cancelled_tasks: number;
  rejected_tasks: number;
  tasks_by_status: Record<string, number>;
  tasks_by_priority: Record<string, number>;
  teams_total: number;
  teams_available: number;
  teams_assigned: number;
  teams_unavailable: number;
  active_incident_count: number;
  demo_tasks: number;
  operational_tasks: number;
  computed_at: string;
  disclaimer: string;
}

function finiteMetric(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) && value >= 0
    ? value
    : null;
}

export function formatRescueSummaryMetrics(summary: PublicRescueSummary | null): {
  activeTasks: string;
  completedTasks: string;
  unitsStatus: string;
  coordinatedIncidents: string;
  classificationNote: string;
  computedAtLabel: string;
} {
  if (!summary || typeof summary !== "object" || Array.isArray(summary)) {
    return {
      activeTasks: "Unavailable",
      completedTasks: "Unavailable",
      unitsStatus: "Unavailable",
      coordinatedIncidents: "Unavailable",
      classificationNote: "Read-only summary unavailable",
      computedAtLabel: "Not loaded",
    };
  }
  const active = finiteMetric(summary.active_tasks);
  const completed = finiteMetric(summary.completed_tasks);
  const avail = finiteMetric(summary.teams_available);
  const assigned = finiteMetric(summary.teams_assigned);
  const teamsTotal = finiteMetric(summary.teams_total);
  const coordinated = finiteMetric(summary.active_incident_count);
  const opTasks = finiteMetric(summary.operational_tasks);
  const demoTasks = finiteMetric(summary.demo_tasks);

  return {
    activeTasks: active !== null ? String(active) : "Unavailable",
    completedTasks: completed !== null ? String(completed) : "Unavailable",
    unitsStatus:
      avail !== null && assigned !== null && teamsTotal !== null
        ? `${avail} available / ${assigned} assigned (${teamsTotal} total)`
        : "Unavailable",
    coordinatedIncidents:
      coordinated !== null ? String(coordinated) : "Unavailable",
    classificationNote:
      opTasks !== null && demoTasks !== null
        ? `${opTasks} operational · ${demoTasks} demo`
        : "Task breakdown unavailable",
    computedAtLabel:
      typeof summary.computed_at === "string"
        ? formatTimestamp(summary.computed_at)
        : "Unavailable",
  };
}
