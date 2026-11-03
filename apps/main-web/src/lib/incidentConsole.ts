/**
 * Pure state and labels for the operator incident console.
 *
 * The backend is authoritative for transitions and filtering. These helpers
 * only decide what the UI offers, how records are labelled, and which query
 * parameters are safe to send.
 */

export type IncidentVerificationStatus =
  | "unverified"
  | "under_review"
  | "corroborated"
  | "verified"
  | "rejected";

export type IncidentObservedStatus =
  | "reported"
  | "triaged"
  | "active"
  | "resolved";

export type IncidentRisk = "high" | "elevated" | "lower" | "unknown";

export type RecordMode = "operational" | "demo";
export type HistoryState = "active" | "historical";

export interface OperatorIncident {
  id: string;
  category: string;
  description: string;
  location: {
    label: string;
    latitude: number | null;
    longitude: number | null;
  };
  observed_at: string;
  reported_at: string;
  observed_status: IncidentObservedStatus;
  estimated_risk: IncidentRisk;
  verification_status: IncidentVerificationStatus;
  source: string;
  is_demo: boolean;
}

export interface OperatorLoginUser {
  id: string;
  organization_id: string;
  email: string;
  role: string;
}

export interface OperatorSession {
  accessToken: string;
  expiresIn: number;
  user: OperatorLoginUser;
}

export interface IncidentTimelineEvent {
  id: string;
  occurred_at: string;
  entity_type: "incident" | "rescue_task";
  entity_id: string;
  action: string;
  actor_user_id: string | null;
  reason: string;
  details: Record<string, string>;
  task_title?: string | null;
  task_status?: string | null;
  team_name?: string | null;
  previous_team_name?: string | null;
}

export interface IncidentFilters {
  search: string;
  verification: IncidentVerificationStatus | "all";
  observed: IncidentObservedStatus | "all";
  risk: IncidentRisk | "all";
  mode: RecordMode | "all";
  history: HistoryState | "all";
}

export const EMPTY_FILTERS: IncidentFilters = {
  search: "",
  verification: "all",
  observed: "all",
  risk: "all",
  mode: "all",
  history: "all",
};

export const VERIFICATION_LABELS: Record<IncidentVerificationStatus, string> = {
  unverified: "Unverified",
  under_review: "Under review",
  corroborated: "Corroborated",
  verified: "Verified",
  rejected: "Rejected",
};

export const OBSERVED_LABELS: Record<IncidentObservedStatus, string> = {
  reported: "Reported",
  triaged: "Triaged",
  active: "Active",
  resolved: "Resolved",
};

export const RISK_LABELS: Record<IncidentRisk, string> = {
  high: "High",
  elevated: "Elevated",
  lower: "Lower",
  unknown: "Unknown",
};

export const CATEGORY_LABELS: Record<string, string> = {
  flood: "Flood",
  urban_waterlogging: "Urban waterlogging",
};

export type VerificationTone = "good" | "warn" | "bad" | "neutral";

const VERIFICATION_TONES: Record<IncidentVerificationStatus, VerificationTone> = {
  unverified: "neutral",
  under_review: "warn",
  corroborated: "good",
  verified: "good",
  rejected: "bad",
};

const RISK_TONES: Record<IncidentRisk, VerificationTone> = {
  high: "bad",
  elevated: "warn",
  lower: "neutral",
  unknown: "neutral",
};

export interface VerificationAction {
  status: Exclude<IncidentVerificationStatus, "unverified">;
  label: string;
  tone: VerificationTone;
  consequence: string;
}

const CORROBORATE: VerificationAction = {
  status: "corroborated",
  label: "Corroborate",
  tone: "good",
  consequence: "Records that independent evidence supports the report.",
};

const VERIFY: VerificationAction = {
  status: "verified",
  label: "Verify",
  tone: "good",
  consequence: "Accepts the report as reviewed evidence.",
};

const REJECT: VerificationAction = {
  status: "rejected",
  label: "Reject",
  tone: "bad",
  consequence: "Closes the report as not accepted. This is terminal.",
};

const BEGIN_REVIEW: VerificationAction = {
  status: "under_review",
  label: "Begin review",
  tone: "warn",
  consequence: "Opens the report for evidence review.",
};

const ACTIONS: Record<IncidentVerificationStatus, VerificationAction[]> = {
  unverified: [BEGIN_REVIEW],
  under_review: [CORROBORATE, VERIFY, REJECT],
  corroborated: [VERIFY, REJECT],
  verified: [],
  rejected: [],
};

export function verificationActions(
  status: IncidentVerificationStatus,
): VerificationAction[] {
  return ACTIONS[status] ?? [];
}

export function verificationTone(
  status: IncidentVerificationStatus,
): VerificationTone {
  return VERIFICATION_TONES[status] ?? "neutral";
}

export function riskTone(risk: IncidentRisk): VerificationTone {
  return RISK_TONES[risk] ?? "neutral";
}

export function categoryLabel(category: string): string {
  return CATEGORY_LABELS[category] ?? category.replaceAll("_", " ");
}

/** Rejected and resolved records are historical, never "current". */
export function isHistorical(record: OperatorIncident): boolean {
  return (
    record.observed_status === "resolved" ||
    record.verification_status === "rejected"
  );
}

export function recordMode(record: OperatorIncident): RecordMode {
  return record.is_demo ? "demo" : "operational";
}

export function recordModeLabel(record: OperatorIncident): string {
  return record.is_demo ? "Demo fixture" : "Operational record";
}

export function historyLabel(record: OperatorIncident): string {
  return isHistorical(record) ? "Historical" : "Active";
}

/**
 * A rescue task may only be created from a reviewed incident. The backend
 * enforces the same rule; this helper prevents a pointless request.
 */
export function isRescueEligible(status: IncidentVerificationStatus): boolean {
  return status === "corroborated" || status === "verified";
}

export function reviewReasonError(reason: string): string | null {
  const trimmed = reason.trim();
  if (trimmed.length < 3) {
    return "Enter a review note of at least 3 characters.";
  }
  if (trimmed.length > 500) {
    return "Keep the review note to 500 characters or fewer.";
  }
  return null;
}

/** Only non-default filters are sent, keeping URLs and logs readable. */
export function buildQueueQuery(
  filters: IncidentFilters,
): Record<string, string> {
  const query: Record<string, string> = {};
  const search = filters.search.trim();
  if (search) {
    query.q = search;
  }
  if (filters.verification !== "all") {
    query.verification_status = filters.verification;
  }
  if (filters.observed !== "all") {
    query.observed_status = filters.observed;
  }
  if (filters.risk !== "all") {
    query.estimated_risk = filters.risk;
  }
  if (filters.mode !== "all") {
    query.record_mode = filters.mode;
  }
  if (filters.history !== "all") {
    query.history = filters.history;
  }
  return query;
}

export interface QueueSummary {
  total: number;
  operational: number;
  demo: number;
  historical: number;
  awaitingReview: number;
}

export function summarizeQueue(records: OperatorIncident[]): QueueSummary {
  return records.reduce<QueueSummary>(
    (summary, record) => {
      summary.total += 1;
      if (record.is_demo) {
        summary.demo += 1;
      } else {
        summary.operational += 1;
      }
      if (isHistorical(record)) {
        summary.historical += 1;
      }
      if (
        record.verification_status === "unverified" ||
        record.verification_status === "under_review"
      ) {
        summary.awaitingReview += 1;
      }
      return summary;
    },
    {
      total: 0,
      operational: 0,
      demo: 0,
      historical: 0,
      awaitingReview: 0,
    },
  );
}

const ACTION_LABELS: Record<string, string> = {
  "incident.created": "Incident submitted",
  "incident.verification_changed": "Verification changed",
  "incident.observed_status_changed": "Observed status changed",
  "rescue_task.created": "Rescue task created",
  "rescue_task.assigned": "Team assigned",
  "rescue_task.status_changed": "Task status changed",
};

export function timelineActionLabel(action: string): string {
  return ACTION_LABELS[action] ?? action.replaceAll("_", " ").replaceAll(".", " · ");
}

export function actorLabel(actorUserId: string | null): string {
  return actorUserId ? `Actor ${actorUserId.slice(0, 8)}` : "System";
}

export const EVIDENCE_LIMITATION =
  "No evidence attachments are stored for this incident. Evidence upload and review are not implemented in this phase; the description and audit history are the only recorded review material.";
