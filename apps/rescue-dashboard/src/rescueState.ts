/**
 * Pure rescue-console helpers.
 *
 * These functions are deliberately free of React and browser state so they can
 * be exercised with Node's built-in test runner. They do not change the
 * dashboard's authorization or eligibility rules; the backend remains
 * authoritative.
 */

import type {
  DisasterEvent,
  Incident,
  IncidentFilters,
  IncidentSortOption,
  LayerDefinition,
  LoginData,
  MedicalFacility,
  RescueTask,
  RescueTaskStatus,
  ResourceRequestRecord,
  RiskLevel,
  ShelterLocationKind,
  ShelterRecord,
  Team,
  TimelineEvent,
  VerificationAction,
  VerificationStatus,
} from "./types";

export const DEFAULT_LOCAL_API_BASE_URL = "http://localhost:8000/api/v1";
export const MISSING_PRODUCTION_API_MESSAGE =
  "This dashboard build is missing its production API endpoint.";
export const SESSION_EXPIRY_SKEW_MS = 5_000;

/**
 * Resolve the API base URL once. Production builds fail closed with an empty
 * string when `VITE_API_BASE_URL` is unset instead of pointing at localhost.
 */
export function resolveRescueApiBaseUrl(env: unknown, isDev: boolean): string {
  const raw =
    env && typeof env === "object"
      ? (env as Record<string, unknown>).VITE_API_BASE_URL
      : undefined;
  if (typeof raw === "string") {
    const normalized = raw.trim().replace(/\/+$/, "");
    if (normalized) {
      return normalized;
    }
  }
  return isDev ? DEFAULT_LOCAL_API_BASE_URL : "";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function nonEmptyString(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value : null;
}

/**
 * Validate the backend login envelope payload without inventing defaults.
 * Malformed payloads fail closed so an incomplete session is never kept.
 */
export function parseLoginData(payload: unknown): LoginData {
  if (!isRecord(payload)) {
    throw new Error("The login service returned an unexpected response.");
  }
  const token = nonEmptyString(payload.access_token);
  const tokenType = nonEmptyString(payload.token_type);
  const expiresIn = payload.expires_in;
  const user = payload.user;
  if (
    !token ||
    !tokenType ||
    tokenType.toLowerCase() !== "bearer" ||
    typeof expiresIn !== "number" ||
    !Number.isFinite(expiresIn) ||
    expiresIn <= 0 ||
    !isRecord(user)
  ) {
    throw new Error("The login service returned an unexpected response.");
  }
  const id = nonEmptyString(user.id);
  const organizationId = nonEmptyString(user.organization_id);
  const email = nonEmptyString(user.email);
  const role = nonEmptyString(user.role);
  if (!id || !organizationId || !email || !role) {
    throw new Error("The login service returned an unexpected account record.");
  }
  return {
    access_token: token,
    token_type: tokenType,
    expires_in: expiresIn,
    user: { id, organization_id: organizationId, email, role },
    ...(typeof payload.demo_session === "boolean"
      ? { demo_session: payload.demo_session }
      : {}),
  };
}

export function computeSessionExpiresAt(
  expiresInSeconds: number,
  nowMs: number = Date.now(),
): number {
  return nowMs + expiresInSeconds * 1000;
}

export function isRescueSessionExpired(
  expiresAtMs: number | null,
  nowMs: number = Date.now(),
): boolean {
  if (expiresAtMs === null) {
    return false;
  }
  return nowMs >= expiresAtMs - SESSION_EXPIRY_SKEW_MS;
}

export function displayLabel(value: string): string {
  return value.replaceAll("_", " ");
}

/**
 * Only reviewed incidents may become a rescue task. The backend enforces the
 * same rule; this guard prevents a request that would be rejected anyway.
 */
export function isRescueEligible(status: string): boolean {
  return status === "corroborated" || status === "verified";
}

export function shortId(value: string): string {
  return value.length > 12
    ? value.slice(0, 8) + "…" + value.slice(-4)
    : value;
}

export async function readError(
  response: Response,
  options: { isProd?: boolean } = {},
): Promise<string> {
  const isProd = options.isProd === true;
  const apiLabel = isProd ? "API" : "local API";
  const signInHint = isProd
    ? " Sign in with an authorized verifier or rescue operator account."
    : " Sign in with a seeded verifier or rescue operator account.";
  try {
    const body = (await response.json()) as {
      error?: { message?: string };
    };
    if (response.status === 401) {
      return (body.error?.message ?? "Authentication is required.") + signInHint;
    }
    if (response.status === 403) {
      return (
        (body.error?.message ?? "Insufficient role permission.") +
        " This action is not available to the current role."
      );
    }
    return body.error?.message ?? `The ${apiLabel} rejected the request.`;
  } catch {
    return `The ${apiLabel} rejected the request.`;
  }
}

export const REVIEW_ROLES = ["verifier", "rescue_operator", "coordinator", "administrator"];
export const COORDINATION_ROLES = ["rescue_operator", "coordinator", "administrator"];

export function isCoordinationRole(role: string | null | undefined): boolean {
  return Boolean(role && COORDINATION_ROLES.includes(role));
}

export interface RescueCollectionNotice {
  kind: "organization" | "permission" | "error" | "loading" | "empty_records" | "empty_filtered";
  message: string;
}

export function resolveRescueCollectionNotice(options: {
  entityPlural: "rescue teams" | "coordination tasks";
  organizationId: string | null | undefined;
  isOperator: boolean;
  loaded: boolean;
  totalCount: number;
  visibleCount: number;
  error: string | null;
}): RescueCollectionNotice | null {
  if (!options.organizationId || !options.organizationId.trim()) {
    return {
      kind: "organization",
      message: `Missing organization context: this session cannot query organization-scoped ${options.entityPlural}.`,
    };
  }
  if (!options.isOperator) {
    return {
      kind: "permission",
      message: `Viewing ${options.entityPlural} requires rescue_operator, coordinator, or administrator permissions.`,
    };
  }
  if (options.error && !options.loaded) {
    return {
      kind: "error",
      message: options.error,
    };
  }
  if (!options.loaded) {
    return {
      kind: "loading",
      message: `Loading ${options.entityPlural} from backend…`,
    };
  }
  if (options.totalCount === 0) {
    return {
      kind: "empty_records",
      message:
        options.entityPlural === "rescue teams"
          ? "No rescue teams are registered in this organization yet. Other organizations' units stay isolated."
          : "No coordination tasks are recorded in this organization yet.",
    };
  }
  if (options.visibleCount === 0) {
    return {
      kind: "empty_filtered",
      message: `No ${options.entityPlural} match the active search or filter criteria.`,
    };
  }
  return null;
}

export const VERIFICATION_TRANSITIONS: Record<
  VerificationStatus,
  VerificationAction[]
> = {
  unverified: [
    { status: "under_review", label: "Under Review", tone: "review" },
  ],
  under_review: [
    { status: "corroborated", label: "Corroborate", tone: "corroborate" },
    { status: "verified", label: "Verify", tone: "verify" },
    { status: "rejected", label: "Reject", tone: "reject" },
  ],
  corroborated: [
    { status: "verified", label: "Verify", tone: "verify" },
    { status: "rejected", label: "Reject", tone: "reject" },
  ],
  verified: [],
  rejected: [],
};

const RISK_RANK: Record<RiskLevel, number> = {
  high: 0,
  elevated: 1,
  lower: 2,
  unknown: 3,
};

const OBSERVED_RANK: Record<string, number> = {
  active: 0,
  triaged: 1,
  reported: 2,
  resolved: 3,
};

const VERIFICATION_RANK: Record<string, number> = {
  verified: 0,
  corroborated: 1,
  under_review: 2,
  unverified: 3,
  rejected: 4,
};

export function riskRank(risk: RiskLevel): number {
  return RISK_RANK[risk] ?? 3;
}

/**
 * Client-side triage ordering for the command-center list. Higher is more
 * urgent. This is a deterministic ordering aid, not a validated prediction,
 * severity model, or safety statement.
 */
export function priorityScore(incident: Incident): number {
  const risk = { high: 40, elevated: 26, lower: 10, unknown: 5 }[
    incident.estimated_risk
  ] ?? 5;
  const observed = { active: 30, triaged: 18, reported: 10, resolved: 0 }[
    incident.observed_status
  ] ?? 0;
  const verification = {
    verified: 18,
    corroborated: 12,
    under_review: 6,
    unverified: 3,
    rejected: 0,
  }[incident.verification_status] ?? 0;
  return risk + observed + verification;
}

export function prioritizeIncidents(incidents: Incident[]): Incident[] {
  return [...incidents].sort((a, b) => {
    const score = priorityScore(b) - priorityScore(a);
    if (score !== 0) return score;
    return Date.parse(b.observed_at) - Date.parse(a.observed_at);
  });
}

export const EMPTY_INCIDENT_FILTERS: IncidentFilters = {
  search: "",
  verificationStatus: "all",
  observedStatus: "all",
  estimatedRisk: "all",
  recordMode: "all",
};

export function filterIncidents(
  incidents: Incident[],
  filters: IncidentFilters,
): Incident[] {
  const query = filters.search.trim().toLowerCase();
  return incidents.filter((item) => {
    if (
      filters.verificationStatus !== "all" &&
      item.verification_status !== filters.verificationStatus
    ) {
      return false;
    }
    if (
      filters.observedStatus !== "all" &&
      item.observed_status !== filters.observedStatus
    ) {
      return false;
    }
    if (
      filters.estimatedRisk !== "all" &&
      item.estimated_risk !== filters.estimatedRisk
    ) {
      return false;
    }
    if (filters.recordMode === "demo" && !item.is_demo) {
      return false;
    }
    if (filters.recordMode === "operational" && item.is_demo) {
      return false;
    }
    if (query) {
      const label = (item.location?.label ?? "").toLowerCase();
      const desc = (item.description ?? "").toLowerCase();
      const cat = (item.category ?? "").toLowerCase();
      const id = (item.id ?? "").toLowerCase();
      if (
        !label.includes(query) &&
        !desc.includes(query) &&
        !cat.includes(query) &&
        !id.includes(query)
      ) {
        return false;
      }
    }
    return true;
  });
}

export function sortIncidents(
  incidents: Incident[],
  sortBy: IncidentSortOption = "priority",
): Incident[] {
  const list = [...incidents];
  switch (sortBy) {
    case "priority":
      return list.sort((a, b) => {
        const score = priorityScore(b) - priorityScore(a);
        if (score !== 0) return score;
        return Date.parse(b.observed_at) - Date.parse(a.observed_at);
      });
    case "newest":
      return list.sort(
        (a, b) => Date.parse(b.observed_at) - Date.parse(a.observed_at),
      );
    case "risk":
      return list.sort((a, b) => {
        const diff = riskRank(a.estimated_risk) - riskRank(b.estimated_risk);
        if (diff !== 0) return diff;
        return Date.parse(b.observed_at) - Date.parse(a.observed_at);
      });
    case "status": {
      const order: Record<string, number> = {
        unverified: 0,
        under_review: 1,
        corroborated: 2,
        verified: 3,
        rejected: 4,
      };
      return list.sort((a, b) => {
        const diff =
          (order[a.verification_status] ?? 5) -
          (order[b.verification_status] ?? 5);
        if (diff !== 0) return diff;
        return Date.parse(b.observed_at) - Date.parse(a.observed_at);
      });
    }
    default:
      return list;
  }
}

export interface IncidentSummaryStats {
  total: number;
  unverified: number;
  underReview: number;
  actionable: number;
  highRisk: number;
  activeTasks: number;
  availableTeams: number;
}

export function computeIncidentSummary(
  incidents: Incident[],
  tasks: RescueTask[] = [],
  teams: Team[] = [],
): IncidentSummaryStats {
  let unverified = 0;
  let underReview = 0;
  let actionable = 0;
  let highRisk = 0;
  for (const item of incidents) {
    if (item.verification_status === "unverified") unverified += 1;
    if (item.verification_status === "under_review") underReview += 1;
    if (
      item.verification_status === "corroborated" ||
      item.verification_status === "verified"
    ) {
      actionable += 1;
    }
    if (item.estimated_risk === "high") highRisk += 1;
  }
  const activeTasks = tasks.filter(
    (t) =>
      t.status === "assigned" ||
      t.status === "accepted" ||
      t.status === "en_route" ||
      t.status === "on_scene" ||
      t.status === "in_progress",
  ).length;
  const availableTeams = teams.filter(
    (t) => t.availability === "available",
  ).length;
  return {
    total: incidents.length,
    unverified,
    underReview,
    actionable,
    highRisk,
    activeTasks,
    availableTeams,
  };
}

export function filterTimelineEvents(
  timeline: TimelineEvent[],
  filterType: "all" | "incident" | "task" = "all",
): TimelineEvent[] {
  if (filterType === "incident") {
    return timeline.filter((e) => e.entity_type === "incident");
  }
  if (filterType === "task") {
    return timeline.filter(
      (e) =>
        e.entity_type === "rescue_task" ||
        e.entity_type === "rescue-task" ||
        e.entity_type === "task" ||
        e.entity_type === "rescue_team",
    );
  }
  return timeline;
}

export interface KpiCard {
  id: string;
  label: string;
  value: string;
  detail: string;
  source: string;
  tone: "critical" | "warning" | "ok" | "neutral" | "unavailable";
  available: boolean;
}

export interface KpiInput {
  incidents: Incident[];
  teams: Team[];
  tasks: RescueTask[];
  teamsLoaded: boolean;
  tasksLoaded: boolean;
  hospitals?: MedicalFacility[];
  hospitalsLoaded?: boolean;
  shelters?: ShelterRecord[];
  sheltersLoaded?: boolean;
}

/**
 * Every value is either derived from a loaded API response or explicitly
 * marked unavailable. Hospitals and shelters have no endpoint or dataset in
 * this build, so they are never shown as zero (which would imply "none").
 */
export function buildKpis(input: KpiInput): KpiCard[] {
  const active = input.incidents.filter(
    (incident) =>
      incident.observed_status === "active" &&
      incident.verification_status !== "rejected",
  ).length;
  const highRisk = input.incidents.filter(
    (incident) =>
      incident.estimated_risk === "high" &&
      incident.verification_status !== "rejected",
  ).length;
  const availableTeams = input.teams.filter(
    (team) => team.availability === "available",
  ).length;
  const activeTasks = input.tasks.filter(
    (task) =>
      task.assigned_team_id !== null &&
      (task.status === "assigned" || task.status === "in_progress"),
  ).length;
  const demoRecords = input.incidents.filter((incident) => incident.is_demo).length;

  const cards: KpiCard[] = [
    {
      id: "active-incidents",
      label: "Active incidents",
      value: String(active),
      detail: active === 0 ? "No active records in this organization" : "Observed status active",
      source: "Authenticated review queue",
      tone: active > 0 ? "critical" : "neutral",
      available: true,
    },
    {
      id: "high-risk",
      label: "High-risk incidents",
      value: String(highRisk),
      detail: highRisk === 0 ? "No high estimated-risk records" : "Estimated risk: high",
      source: "Authenticated review queue",
      tone: highRisk > 0 ? "warning" : "neutral",
      available: true,
    },
    {
      id: "available-teams",
      label: "Available rescue teams",
      value: input.teamsLoaded ? String(availableTeams) : "—",
      detail: input.teamsLoaded
        ? "Availability in the organization roster"
        : "Rescue operator roster not loaded",
      source: "GET /rescue-teams",
      tone: availableTeams > 0 ? "ok" : "neutral",
      available: input.teamsLoaded,
    },
    {
      id: "assigned-tasks",
      label: "Assigned rescue tasks",
      value: input.tasksLoaded ? String(activeTasks) : "—",
      detail: input.tasksLoaded
        ? "Assigned or in-progress coordination tasks"
        : "Task records not loaded",
      source: "GET /rescue-tasks",
      tone: activeTasks > 0 ? "ok" : "neutral",
      available: input.tasksLoaded,
    },
    {
      id: "hospitals",
      label: "Verified medical facilities",
      value: input.hospitalsLoaded
        ? String(
            (input.hospitals ?? []).filter(
              (item) => item.verification_status === "verified",
            ).length,
          )
        : "—",
      detail: input.hospitalsLoaded
        ? `${(input.hospitals ?? []).length} scoped facilities (${(input.hospitals ?? []).filter((item) => item.operational_status === "operational").length} operational)`
        : "Medical facility registry not loaded",
      source: input.hospitalsLoaded ? "GET /hospitals" : "Not loaded",
      tone:
        input.hospitalsLoaded &&
        (input.hospitals ?? []).some(
          (item) => item.verification_status === "verified",
        )
          ? "ok"
          : input.hospitalsLoaded
            ? "neutral"
            : "unavailable",
      available: Boolean(input.hospitalsLoaded),
    },
    {
      id: "shelters",
      label: "Verified shelters & safe zones",
      value: input.sheltersLoaded
        ? String(
            (input.shelters ?? []).filter(
              (item) => item.verification_status === "verified",
            ).length,
          )
        : "—",
      detail: input.sheltersLoaded
        ? `${(input.shelters ?? []).length} scoped (${(input.shelters ?? []).filter((item) => item.operational_status === "operational" || item.operational_status === "limited_capacity").length} active)`
        : "Shelter and safe-zone registry not loaded",
      source: input.sheltersLoaded ? "GET /shelters" : "Not loaded",
      tone:
        input.sheltersLoaded &&
        (input.shelters ?? []).some(
          (item) => item.verification_status === "verified",
        )
          ? "ok"
          : input.sheltersLoaded
            ? "neutral"
            : "unavailable",
      available: Boolean(input.sheltersLoaded),
    },
  ];

  return cards.map((card) => ({
    ...card,
    detail:
      input.incidents.length > 0 && card.id === "active-incidents"
        ? card.detail + " · " + demoRecords + " demo fixture(s)"
        : card.detail,
  }));
}

const EARTH_RADIUS_KM = 6371.0088;

export function straightLineDistanceKm(
  latA: number,
  lonA: number,
  latB: number,
  lonB: number,
): number {
  const radLatA = (latA * Math.PI) / 180;
  const radLatB = (latB * Math.PI) / 180;
  const deltaLat = radLatB - radLatA;
  const deltaLon = ((lonB - lonA) * Math.PI) / 180;
  const hav =
    Math.sin(deltaLat / 2) ** 2 +
    Math.cos(radLatA) * Math.cos(radLatB) * Math.sin(deltaLon / 2) ** 2;
  return (
    Math.round(
      2 * EARTH_RADIUS_KM * Math.asin(Math.min(1, Math.sqrt(hav))) * 100,
    ) / 100
  );
}

export function formatFacilityBedValue(value: number | null): string {
  return value === null || value === undefined ? "Unknown" : String(value);
}

export function formatShelterCapacityValue(value: number | null | undefined): string {
  return value === null || value === undefined ? "Unknown" : String(value);
}

export function rankSheltersForIncident(
  shelters: ShelterRecord[],
  incident: Incident | null,
  locationKind?: ShelterLocationKind,
): Array<ShelterRecord & { straightLineKm: number | null }> {
  const incCoords = incident ? incidentCoordinates(incident) : null;
  const scoped = shelters.filter((item) => {
    if (item.verification_status === "rejected") return false;
    if (locationKind && item.location_kind !== locationKind) return false;
    return true;
  });
  const mapped = scoped.map((shelter) => {
    const distance =
      shelter.straight_line_km !== null &&
      shelter.straight_line_km !== undefined
        ? shelter.straight_line_km
        : incCoords
          ? straightLineDistanceKm(
              incCoords.latitude,
              incCoords.longitude,
              shelter.latitude,
              shelter.longitude,
            )
          : null;
    return { ...shelter, straightLineKm: distance };
  });
  return mapped.sort((a, b) => {
    if (a.straightLineKm !== null && b.straightLineKm !== null) {
      if (a.straightLineKm !== b.straightLineKm) {
        return a.straightLineKm - b.straightLineKm;
      }
    }
    return a.name.localeCompare(b.name);
  });
}

export function rankHospitalsForIncident(
  facilities: MedicalFacility[],
  incident: Incident | null,
): Array<MedicalFacility & { straightLineKm: number | null }> {
  const incCoords = incident ? incidentCoordinates(incident) : null;
  const nonRejected = facilities.filter(
    (item) => item.verification_status !== "rejected",
  );
  const mapped = nonRejected.map((facility) => {
    const distance =
      facility.straight_line_km !== null &&
      facility.straight_line_km !== undefined
        ? facility.straight_line_km
        : incCoords
          ? straightLineDistanceKm(
              incCoords.latitude,
              incCoords.longitude,
              facility.latitude,
              facility.longitude,
            )
          : null;
    return { ...facility, straightLineKm: distance };
  });
  return mapped.sort((a, b) => {
    if (a.straightLineKm !== null && b.straightLineKm !== null) {
      if (a.straightLineKm !== b.straightLineKm) {
        return a.straightLineKm - b.straightLineKm;
      }
    }
    return a.name.localeCompare(b.name);
  });
}

export function activeTaskForIncident(
  tasks: RescueTask[],
  incidentId: string,
): RescueTask | null {
  return (
    tasks.find(
      (task) =>
        task.incident_id === incidentId &&
        !["completed", "cancelled", "rejected"].includes(task.status),
    ) ?? null
  );
}

export interface TaskFilters {
  search: string;
  status: string;
  priority: string;
  onlySelectedIncident: boolean;
}

export const EMPTY_TASK_FILTERS: TaskFilters = {
  search: "",
  status: "all",
  priority: "all",
  onlySelectedIncident: false,
};

const TASK_PRIORITY_RANK: Record<string, number> = {
  critical: 0,
  high: 1,
  medium: 2,
  low: 3,
};

export function filterTasks(
  tasks: RescueTask[],
  filters: TaskFilters,
  selectedIncidentId: string | null = null,
): RescueTask[] {
  const query = filters.search.trim().toLowerCase();
  return tasks.filter((task) => {
    if (filters.status === "active") {
      if (["completed", "cancelled", "rejected"].includes(task.status)) return false;
    } else if (filters.status !== "all" && task.status !== filters.status) {
      return false;
    }
    if (filters.priority !== "all" && task.priority !== filters.priority) {
      return false;
    }
    if (filters.onlySelectedIncident && selectedIncidentId && task.incident_id !== selectedIncidentId) {
      return false;
    }
    if (query) {
      const hay = [
        task.title,
        task.description ?? "",
        task.priority,
        task.status,
        task.id,
      ]
        .join(" ")
        .toLowerCase();
      if (!hay.includes(query)) return false;
    }
    return true;
  });
}

export function sortTasks(tasks: RescueTask[]): RescueTask[] {
  return [...tasks].sort((a, b) => {
    const aClosed = ["completed", "cancelled", "rejected"].includes(a.status) ? 1 : 0;
    const bClosed = ["completed", "cancelled", "rejected"].includes(b.status) ? 1 : 0;
    if (aClosed !== bClosed) return aClosed - bClosed;
    const rankDiff = (TASK_PRIORITY_RANK[a.priority] ?? 9) - (TASK_PRIORITY_RANK[b.priority] ?? 9);
    if (rankDiff !== 0) return rankDiff;
    return Date.parse(b.updated_at) - Date.parse(a.updated_at);
  });
}

export interface TaskLifecycleAction {
  status: RescueTaskStatus;
  label: string;
  tone: "start" | "complete" | "cancel" | "neutral" | "warn";
  defaultReason: string;
  requiresNotes?: boolean;
}

export function allowedTaskActions(status: RescueTaskStatus): TaskLifecycleAction[] {
  switch (status) {
    case "draft":
      return [
        { status: "pending", label: "Queue", tone: "neutral", defaultReason: "Moved task into active dispatch queue." },
        { status: "cancelled", label: "Cancel", tone: "cancel", defaultReason: "Operator cancelled draft task." },
      ];
    case "pending":
      return [
        { status: "cancelled", label: "Cancel", tone: "cancel", defaultReason: "Operator cancelled queued task." },
      ];
    case "assigned":
      return [
        { status: "accepted", label: "Accept", tone: "neutral", defaultReason: "Assigned team acknowledged task." },
        { status: "en_route", label: "En Route", tone: "start", defaultReason: "Assigned team is en route." },
        { status: "in_progress", label: "Start", tone: "start", defaultReason: "Operator initiated task execution." },
        { status: "rejected", label: "Reject", tone: "warn", defaultReason: "Task rejected by assigned unit; awaiting reassignment." },
        { status: "cancelled", label: "Cancel", tone: "cancel", defaultReason: "Operator cancelled task." },
      ];
    case "accepted":
      return [
        { status: "en_route", label: "En Route", tone: "start", defaultReason: "Assigned team departed for incident." },
        { status: "on_scene", label: "On Scene", tone: "start", defaultReason: "Assigned team arrived on scene." },
        { status: "in_progress", label: "Start", tone: "start", defaultReason: "Rescue work initiated on scene." },
        { status: "rejected", label: "Reject", tone: "warn", defaultReason: "Team unable to proceed; rejected for reassignment." },
        { status: "cancelled", label: "Cancel", tone: "cancel", defaultReason: "Operator cancelled task." },
      ];
    case "en_route":
      return [
        { status: "on_scene", label: "On Scene", tone: "start", defaultReason: "Assigned team arrived on scene." },
        { status: "in_progress", label: "Start", tone: "start", defaultReason: "Operations underway." },
        { status: "rejected", label: "Reject", tone: "warn", defaultReason: "Unit diverted before arrival." },
        { status: "cancelled", label: "Cancel", tone: "cancel", defaultReason: "Operator cancelled task." },
      ];
    case "on_scene":
      return [
        { status: "in_progress", label: "Start", tone: "start", defaultReason: "Active field operations started." },
        { status: "completed", label: "Complete", tone: "complete", defaultReason: "Field operation completed.", requiresNotes: true },
        { status: "cancelled", label: "Cancel", tone: "cancel", defaultReason: "Operator cancelled task." },
      ];
    case "in_progress":
      return [
        { status: "completed", label: "Complete", tone: "complete", defaultReason: "Operator confirmed task completion.", requiresNotes: true },
        { status: "cancelled", label: "Cancel", tone: "cancel", defaultReason: "Operator cancelled task." },
      ];
    case "rejected":
      return [
        { status: "pending", label: "Re-queue", tone: "neutral", defaultReason: "Re-queued rejected task for reassignment." },
        { status: "cancelled", label: "Cancel", tone: "cancel", defaultReason: "Operator closed rejected task." },
      ];
    default:
      return [];
  }
}

export function teamName(teams: Team[], teamId: string | null): string {
  if (!teamId) return "Unassigned";
  return teams.find((team) => team.id === teamId)?.name ?? shortId(teamId);
}

export interface Coordinates {
  latitude: number;
  longitude: number;
}

export function incidentCoordinates(incident: Incident): Coordinates | null {
  const { latitude, longitude } = incident.location;
  if (latitude === null || longitude === null) return null;
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return null;
  if (Math.abs(latitude) > 90 || Math.abs(longitude) > 180) return null;
  return { latitude, longitude };
}

export function eventCoordinates(event: DisasterEvent): Coordinates | null {
  const { latitude, longitude } = event.location;
  if (latitude !== null && longitude !== null) {
    if (
      Number.isFinite(latitude) &&
      Number.isFinite(longitude) &&
      Math.abs(latitude) <= 90 &&
      Math.abs(longitude) <= 180
    ) {
      return { latitude, longitude };
    }
  }
  const geometry = event.geometry as
    | { type?: string; coordinates?: unknown }
    | null;
  if (
    geometry?.type === "Point" &&
    Array.isArray(geometry.coordinates) &&
    geometry.coordinates.length >= 2
  ) {
    const [lon, lat] = geometry.coordinates;
    if (
      typeof lon === "number" &&
      typeof lat === "number" &&
      Number.isFinite(lon) &&
      Number.isFinite(lat) &&
      Math.abs(lat) <= 90 &&
      Math.abs(lon) <= 180
    ) {
      return { latitude: lat, longitude: lon };
    }
  }
  return null;
}

/** World pixel coordinates for Web Mercator at integer zoom (256 px tiles). */
export function projectMercator(
  latitude: number,
  longitude: number,
  zoom: number,
): { x: number; y: number } {
  const clampedLat = Math.max(-85.05112878, Math.min(85.05112878, latitude));
  const size = 256 * 2 ** zoom;
  const x = ((longitude + 180) / 360) * size;
  const sin = Math.sin((clampedLat * Math.PI) / 180);
  const y =
    (0.5 -
      Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI)) *
    size;
  return { x, y };
}

export function unprojectMercator(
  x: number,
  y: number,
  zoom: number,
): Coordinates {
  const size = 256 * 2 ** zoom;
  const longitude = (x / size) * 360 - 180;
  const n = Math.PI - (2 * Math.PI * y) / size;
  const latitude = (180 / Math.PI) * Math.atan(Math.sinh(n));
  return { latitude, longitude };
}

export function lonToTileX(longitude: number, zoom: number): number {
  return ((longitude + 180) / 360) * 2 ** zoom;
}

export function latToTileY(latitude: number, zoom: number): number {
  const clamped = Math.max(-85.05112878, Math.min(85.05112878, latitude));
  const rad = (clamped * Math.PI) / 180;
  return (
    ((1 - Math.log(Math.tan(rad) + 1 / Math.cos(rad)) / Math.PI) / 2) *
    2 ** zoom
  );
}

export function tileXToLon(tileX: number, zoom: number): number {
  return (tileX / 2 ** zoom) * 360 - 180;
}

export function tileYToLat(tileY: number, zoom: number): number {
  const n = Math.PI - (2 * Math.PI * tileY) / 2 ** zoom;
  return (180 / Math.PI) * Math.atan(Math.sinh(n));
}

export interface Bounds {
  minLat: number;
  minLon: number;
  maxLat: number;
  maxLon: number;
}

export function boundsOf(points: Coordinates[]): Bounds | null {
  if (points.length === 0) return null;
  let minLat = 90;
  let minLon = 180;
  let maxLat = -90;
  let maxLon = -180;
  for (const point of points) {
    minLat = Math.min(minLat, point.latitude);
    maxLat = Math.max(maxLat, point.latitude);
    minLon = Math.min(minLon, point.longitude);
    maxLon = Math.max(maxLon, point.longitude);
  }
  return { minLat, minLon, maxLat, maxLon };
}

/**
 * Choose a center and integer zoom that fits the bounds in a viewport. A
 * single point gets a street-level default rather than an infinite zoom.
 */
export function fitView(
  bounds: Bounds | null,
  width: number,
  height: number,
  padding = 56,
): { latitude: number; longitude: number; zoom: number } {
  if (!bounds) {
    return { latitude: 12.9716, longitude: 77.5946, zoom: 11 };
  }
  const center = {
    latitude: (bounds.minLat + bounds.maxLat) / 2,
    longitude: (bounds.minLon + bounds.maxLon) / 2,
  };
  const usableWidth = Math.max(80, width - padding * 2);
  const usableHeight = Math.max(80, height - padding * 2);
  const lonSpan = Math.max(0.002, bounds.maxLon - bounds.minLon);
  const latSpan = Math.max(0.002, bounds.maxLat - bounds.minLat);
  const zoomLon = Math.log2((360 * usableWidth) / (lonSpan * 256));
  const zoomLat = Math.log2(
    (360 * usableHeight * Math.cos((center.latitude * Math.PI) / 180)) /
      (latSpan * 256),
  );
  const zoom = Math.max(
    2,
    Math.min(17, Math.floor(Math.min(zoomLon, zoomLat))),
  );
  return { ...center, zoom };
}

/** Bounding box for the visible map, used to request official events. */
export function viewportBBox(
  latitude: number,
  longitude: number,
  zoom: number,
  width: number,
  height: number,
): [number, number, number, number] {
  const center = projectMercator(latitude, longitude, zoom);
  const northWest = unprojectMercator(
    center.x - width / 2,
    center.y - height / 2,
    zoom,
  );
  const southEast = unprojectMercator(
    center.x + width / 2,
    center.y + height / 2,
    zoom,
  );
  return [
    Math.max(-180, northWest.longitude),
    Math.max(-85.05112878, southEast.latitude),
    Math.min(180, southEast.longitude),
    Math.min(85.05112878, northWest.latitude),
  ];
}

export const MAP_LAYERS: LayerDefinition[] = [
  {
    id: "incidents",
    label: "Organization incidents",
    available: true,
    note: "Authenticated review-queue records with stored WGS84 coordinates.",
  },
  {
    id: "events",
    label: "Official disaster events",
    available: true,
    note: "All provider-attributed public events loaded across the event API, not limited to the current map view. Not citizen reports.",
  },
  {
    id: "satellite",
    label: "Satellite flood & water extents",
    available: true,
    note: "Evidence-backed satellite observations (SAR / Multispectral) and derived flood extents. Permanent water distinguished from potential flood change.",
  },
  {
    id: "teams",
    label: "Rescue team locations",
    available: false,
    note: "The rescue-team contract has name, capability and availability, but no location or live tracking field.",
  },
  {
    id: "hospitals",
    label: "Emergency hospitals",
    available: false,
    note: "No hospital/facility endpoint, capacity feed or coordinates exist in this build.",
  },
  {
    id: "shelters",
    label: "Relief shelters",
    available: false,
    note: "No shelter registry or status feed exists in this build.",
  },
  {
    id: "safe-zones",
    label: "Safe zones",
    available: false,
    note: "No verified safe-zone geometry exists. An area is never labelled safe from missing data.",
  },
  {
    id: "routes",
    label: "Evacuation routes",
    available: false,
    note: "No routing engine or verified road-condition feed is connected. No route is labelled safe.",
  },
  {
    id: "blocked-roads",
    label: "Blocked roads",
    available: false,
    note: "No verified road-closure source is connected.",
  },
];

export function formatResourceStockValue(
  value: number | null | undefined,
  unit?: string,
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "Unknown";
  }
  return unit ? `${value} ${unit}` : String(value);
}

export function canApproveResourceRequests(role: string | null | undefined): boolean {
  return role === "coordinator" || role === "administrator";
}

export function filterResourceRequestsForTask(
  requests: ResourceRequestRecord[],
  activeTaskId: string | null | undefined,
): ResourceRequestRecord[] {
  if (!activeTaskId) return requests;
  return [...requests].sort((a, b) => {
    const aMatch = a.rescue_task_id === activeTaskId ? 0 : 1;
    const bMatch = b.rescue_task_id === activeTaskId ? 0 : 1;
    if (aMatch !== bMatch) return aMatch - bMatch;
    return b.created_at.localeCompare(a.created_at);
  });
}
