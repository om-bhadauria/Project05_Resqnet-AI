import {
  MISSING_PRODUCTION_API_MESSAGE,
  parseLoginData,
  readError,
  resolveRescueApiBaseUrl,
} from "./rescueState";
import type {
  AdvisoryMatchData,
  AlertCreatePayload,
  AlertDeliveriesData,
  BBox,
  DataSource,
  DisasterEvent,
  Envelope,
  EventListEnvelope,
  GeoAlertItem,
  Incident,
  IncidentSatelliteContext,
  LoginData,
  MedicalFacility,
  RefreshStatus,
  RescueTask,
  RescueTaskAssignmentRecord,
  RescueTaskOutcome,
  RescueTaskPriority,
  RescueTeamCreatePayload,
  RoadClosureItem,
  RouteAssessmentSummaryItem,
  RouteCalculationData,
  RoutePreference,
  RoutingProviderStatus,
  SatelliteExtentFeature,
  ShelterRecord,
  ResourceCatalogItem,
  StorageLocation,
  InventoryLot,
  ResourceRequestRecord,
  ResourceAllocationRecord,
  ResourceDispatchRecord,
  StockMovementRecord,
  ResourceMonitoring,
  Team,
  TeamAvailability,
  TimelineEvent,
  TravelMode,
} from "./types";

export const apiBaseUrl = resolveRescueApiBaseUrl(
  import.meta.env,
  import.meta.env.DEV,
);

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function requestJson<T>(
  path: string,
  init?: RequestInit,
  token?: string,
): Promise<T> {
  if (!apiBaseUrl) {
    throw new ApiError(MISSING_PRODUCTION_API_MESSAGE, 0);
  }
  const headers = new Headers(init?.headers);
  if (token) {
    headers.set("Authorization", "Bearer " + token);
  }
  if (init?.body) {
    headers.set("Content-Type", "application/json");
  }
  let response: Response;
  try {
    response = await fetch(apiBaseUrl + path, { ...init, headers });
  } catch {
    throw new ApiError(
      import.meta.env.DEV
        ? "The local API is unreachable. Confirm the FastAPI service is running on port 8000."
        : "The API is unreachable. Check your network connection and try again.",
      0,
    );
  }
  if (!response.ok) {
    throw new ApiError(
      await readError(response, { isProd: import.meta.env.PROD }),
      response.status,
    );
  }
  return (await response.json()) as T;
}

export async function createDemoSession(): Promise<LoginData> {
  const payload = await requestJson<Envelope<unknown>>("/auth/demo-session", {
    method: "POST",
  });
  return parseLoginData(payload.data);
}

export async function login(
  email: string,
  password: string,
): Promise<LoginData> {
  const payload = await requestJson<Envelope<unknown>>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  return parseLoginData(payload.data);
}

export async function loadQueue(token: string): Promise<Incident[]> {
  const payload = await requestJson<Envelope<Incident[]>>(
    "/incidents/review-queue",
    undefined,
    token,
  );
  return payload.data;
}

export async function loadTimeline(
  token: string,
  incidentId: string,
): Promise<TimelineEvent[]> {
  const payload = await requestJson<Envelope<TimelineEvent[]>>(
    "/incidents/" + incidentId + "/timeline",
    undefined,
    token,
  );
  return payload.data;
}

export async function loadTeams(token: string): Promise<Team[]> {
  const payload = await requestJson<Envelope<Team[]>>(
    "/rescue-teams",
    undefined,
    token,
  );
  return payload.data;
}

export async function loadTasks(token: string): Promise<RescueTask[]> {
  const payload = await requestJson<Envelope<RescueTask[]>>(
    "/rescue-tasks",
    undefined,
    token,
  );
  return payload.data;
}

export async function transitionVerification(
  token: string,
  incidentId: string,
  status: string,
  reason: string,
): Promise<Incident> {
  const payload = await requestJson<Envelope<Incident>>(
    "/incidents/" + incidentId + "/verification",
    {
      method: "POST",
      body: JSON.stringify({ status, reason }),
    },
    token,
  );
  return payload.data;
}

export async function createTask(
  token: string,
  incidentId: string,
  title: string,
  priority: string,
  reason: string,
  options?: {
    description?: string | null;
    initial_status?: "draft" | "pending";
    team_id?: string | null;
    idempotency_key?: string;
  },
): Promise<RescueTask> {
  const headers: Record<string, string> = {};
  if (options?.idempotency_key) {
    headers["Idempotency-Key"] = options.idempotency_key;
  }
  const payload = await requestJson<Envelope<RescueTask>>(
    "/rescue-tasks",
    {
      method: "POST",
      headers,
      body: JSON.stringify({
        incident_id: incidentId,
        title,
        priority,
        reason,
        ...(options?.description ? { description: options.description } : {}),
        ...(options?.initial_status ? { initial_status: options.initial_status } : {}),
        ...(options?.team_id ? { team_id: options.team_id } : {}),
      }),
    },
    token,
  );
  return payload.data;
}

export async function assignTask(
  token: string,
  taskId: string,
  teamId: string,
  reason: string,
  expectedVersion?: number,
): Promise<RescueTask> {
  const payload = await requestJson<Envelope<RescueTask>>(
    "/rescue-tasks/" + taskId + "/assignments",
    {
      method: "POST",
      body: JSON.stringify({
        team_id: teamId,
        reason,
        ...(expectedVersion !== undefined ? { expected_version: expectedVersion } : {}),
      }),
    },
    token,
  );
  return payload.data;
}

export async function changeTaskStatus(
  token: string,
  taskId: string,
  status: string,
  reason: string,
  options?: {
    completion_notes?: string;
    outcome?: RescueTaskOutcome;
    expected_version?: number;
  },
): Promise<RescueTask> {
  const payload = await requestJson<Envelope<RescueTask>>(
    "/rescue-tasks/" + taskId + "/status",
    {
      method: "PATCH",
      body: JSON.stringify({
        status,
        reason,
        ...(options?.completion_notes ? { completion_notes: options.completion_notes } : {}),
        ...(options?.outcome ? { outcome: options.outcome } : {}),
        ...(options?.expected_version !== undefined
          ? { expected_version: options.expected_version }
          : {}),
      }),
    },
    token,
  );
  return payload.data;
}

export async function overrideTaskPriority(
  token: string,
  taskId: string,
  priority: RescueTaskPriority,
  reason: string,
  expectedVersion?: number,
): Promise<RescueTask> {
  const payload = await requestJson<Envelope<RescueTask>>(
    "/rescue-tasks/" + encodeURIComponent(taskId) + "/priority",
    {
      method: "PATCH",
      body: JSON.stringify({
        priority,
        reason,
        ...(expectedVersion !== undefined ? { expected_version: expectedVersion } : {}),
      }),
    },
    token,
  );
  return payload.data;
}

export async function createTeam(
  token: string,
  teamPayload: RescueTeamCreatePayload,
): Promise<Team> {
  const payload = await requestJson<Envelope<Team>>(
    "/rescue-teams",
    {
      method: "POST",
      body: JSON.stringify(teamPayload),
    },
    token,
  );
  return payload.data;
}

export async function updateTeam(
  token: string,
  teamId: string,
  teamPayload: Partial<RescueTeamCreatePayload> & { reason: string },
): Promise<Team> {
  const payload = await requestJson<Envelope<Team>>(
    "/rescue-teams/" + encodeURIComponent(teamId),
    {
      method: "PATCH",
      body: JSON.stringify(teamPayload),
    },
    token,
  );
  return payload.data;
}

export async function changeTeamAvailability(
  token: string,
  teamId: string,
  availability: TeamAvailability,
  reason: string,
): Promise<Team> {
  const payload = await requestJson<Envelope<Team>>(
    "/rescue-teams/" + encodeURIComponent(teamId) + "/availability",
    {
      method: "PATCH",
      body: JSON.stringify({ availability, reason }),
    },
    token,
  );
  return payload.data;
}

export async function loadAdvisoryMatches(
  token: string,
  incidentId: string,
): Promise<AdvisoryMatchData> {
  const payload = await requestJson<Envelope<AdvisoryMatchData>>(
    "/rescue-tasks/advisory-matches?incident_id=" + encodeURIComponent(incidentId),
    undefined,
    token,
  );
  return payload.data;
}

export async function loadTaskAssignments(
  token: string,
  taskId: string,
): Promise<RescueTaskAssignmentRecord[]> {
  const payload = await requestJson<Envelope<RescueTaskAssignmentRecord[]>>(
    "/rescue-tasks/" + encodeURIComponent(taskId) + "/assignments",
    undefined,
    token,
  );
  return payload.data;
}

export async function loadTaskAudit(
  token: string,
  taskId: string,
): Promise<Array<{
  id: string;
  action: string;
  entity_type: string;
  entity_id: string;
  actor_user_id: string | null;
  reason: string;
  details: Record<string, string>;
  created_at: string;
}>> {
  const payload = await requestJson<Envelope<Array<{
    id: string;
    action: string;
    entity_type: string;
    entity_id: string;
    actor_user_id: string | null;
    reason: string;
    details: Record<string, string>;
    created_at: string;
  }>>>(
    "/rescue-tasks/" + encodeURIComponent(taskId) + "/audit",
    undefined,
    token,
  );
  return payload.data;
}

export function bboxParam(bbox: BBox): string {
  return bbox.map((value) => value.toFixed(5)).join(",");
}

export async function loadEvents(
  bbox: BBox | null,
  limit = 200,
): Promise<{ events: DisasterEvent[]; total: number }> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (bbox) {
    params.set("bbox", bboxParam(bbox));
  }
  const payload = await requestJson<EventListEnvelope>(
    "/events?" + params.toString(),
  );
  return { events: payload.data, total: payload.meta.total };
}

const EVENT_PAGE_SIZE = 200;
const MAX_EVENT_PAGES = 25;

export interface EventFeedResult {
  events: DisasterEvent[];
  total: number;
  requestedPages: number;
  loadedPages: number;
  failedPages: number;
  truncated: boolean;
}

/**
 * Bounded retrieval of every official event in the existing `/events`
 * contract. The API caps limit at 200, so this pages through it and keeps the
 * server-reported total. No coordinates, providers, or severities are
 * synthesized.
 */
export async function loadAllEvents(): Promise<EventFeedResult> {
  const first = await requestJson<EventListEnvelope>(
    "/events?limit=" + EVENT_PAGE_SIZE + "&offset=0",
  );
  const total = first.meta.total;
  const requestedPages = Math.min(
    MAX_EVENT_PAGES,
    Math.max(1, Math.ceil(total / EVENT_PAGE_SIZE)),
  );

  const offsets: number[] = [];
  for (let page = 1; page < requestedPages; page += 1) {
    offsets.push(page * EVENT_PAGE_SIZE);
  }

  const results = await Promise.allSettled(
    offsets.map((offset) =>
      requestJson<EventListEnvelope>(
        "/events?limit=" + EVENT_PAGE_SIZE + "&offset=" + offset,
      ),
    ),
  );

  const seen = new Set<string>();
  const events: DisasterEvent[] = [];
  for (const event of first.data) {
    if (seen.has(event.id)) continue;
    seen.add(event.id);
    events.push(event);
  }
  let loadedPages = 1;
  let failedPages = 0;
  for (const result of results) {
    if (result.status === "rejected") {
      failedPages += 1;
      continue;
    }
    loadedPages += 1;
    for (const event of result.value.data) {
      if (seen.has(event.id)) continue;
      seen.add(event.id);
      events.push(event);
    }
  }

  return {
    events,
    total,
    requestedPages,
    loadedPages,
    failedPages,
    truncated: total > requestedPages * EVENT_PAGE_SIZE,
  };
}

export async function loadSources(): Promise<DataSource[]> {
  const payload = await requestJson<Envelope<DataSource[]>>("/sources?limit=20");
  return payload.data;
}

export async function loadRefreshStatus(): Promise<RefreshStatus> {
  const payload = await requestJson<Envelope<RefreshStatus>>(
    "/ingestion/refresh/status",
  );
  return payload.data;
}

export async function loadSatelliteExtents(bbox?: string): Promise<SatelliteExtentFeature[]> {
  const query = bbox ? `?bbox=${encodeURIComponent(bbox)}` : "";
  const response = await requestJson<Envelope<{ type: "FeatureCollection"; features: SatelliteExtentFeature[] }>>(
    `/risk/assessments${query}`
  );
  return response.data.features;
}

export async function loadIncidentSatelliteEvidence(
  token: string,
  incidentId: string,
): Promise<IncidentSatelliteContext> {
  const response = await requestJson<Envelope<IncidentSatelliteContext>>(
    `/incidents/${incidentId}/satellite-evidence`,
    undefined,
    token,
  );
  return response.data;
}

export async function loadAlerts(token?: string): Promise<GeoAlertItem[]> {
  const payload = await requestJson<Envelope<GeoAlertItem[]>>(
    "/alerts?limit=50",
    undefined,
    token,
  );
  return payload.data;
}

export async function createAlertDraft(
  payload: AlertCreatePayload,
  token: string,
): Promise<GeoAlertItem> {
  const response = await requestJson<Envelope<GeoAlertItem>>(
    "/alerts",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    token,
  );
  return response.data;
}

export async function approveAlert(
  alertId: string,
  reason: string,
  token: string,
): Promise<GeoAlertItem> {
  const response = await requestJson<Envelope<GeoAlertItem>>(
    `/alerts/${alertId}/approve`,
    {
      method: "POST",
      body: JSON.stringify({ reason }),
    },
    token,
  );
  return response.data;
}

export async function dispatchAlert(
  alertId: string,
  reason: string,
  token: string,
): Promise<AlertDeliveriesData> {
  const response = await requestJson<Envelope<AlertDeliveriesData>>(
    `/alerts/${alertId}/dispatch`,
    {
      method: "POST",
      body: JSON.stringify({ reason }),
    },
    token,
  );
  return response.data;
}

export async function loadAlertDeliveries(
  alertId: string,
  token: string,
): Promise<AlertDeliveriesData> {
  const response = await requestJson<Envelope<AlertDeliveriesData>>(
    `/alerts/${alertId}/deliveries`,
    undefined,
    token,
  );
  return response.data;
}

export async function retryAlertDeliveries(
  token: string,
  alertId: string,
  reason: string,
): Promise<AlertDeliveriesData> {
  const response = await requestJson<Envelope<AlertDeliveriesData>>(
    `/alerts/${encodeURIComponent(alertId)}/retry`,
    {
      method: "POST",
      body: JSON.stringify({ reason }),
    },
    token,
  );
  return response.data;
}

export async function loadRoutingProvider(
  token: string,
): Promise<RoutingProviderStatus> {
  const response = await requestJson<Envelope<RoutingProviderStatus>>(
    "/routing/provider",
    undefined,
    token,
  );
  return response.data;
}

export async function loadRoadClosures(
  token: string,
): Promise<RoadClosureItem[]> {
  const response = await requestJson<Envelope<RoadClosureItem[]>>(
    "/routing/closures?limit=100",
    undefined,
    token,
  );
  return response.data;
}

export async function reportRoadClosure(
  token: string,
  payload: {
    title: string;
    closure_type: string;
    severity: string;
    latitude: number;
    longitude: number;
    radius_meters?: number;
    reason: string;
    is_demo?: boolean;
  },
): Promise<RoadClosureItem> {
  const response = await requestJson<Envelope<RoadClosureItem>>(
    "/routing/closures",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    token,
  );
  return response.data;
}

export async function verifyRoadClosure(
  token: string,
  closureId: string,
  verificationStatus: "verified" | "corroborated" | "resolved",
  reason: string,
): Promise<RoadClosureItem> {
  const response = await requestJson<Envelope<RoadClosureItem>>(
    `/routing/closures/${encodeURIComponent(closureId)}/verification`,
    {
      method: "PATCH",
      body: JSON.stringify({ verification_status: verificationStatus, reason }),
    },
    token,
  );
  return response.data;
}

export async function calculateSafeRoute(
  token: string,
  payload: {
    origin?: { latitude: number; longitude: number; label?: string };
    destination?: { latitude: number; longitude: number; label?: string };
    rescue_task_id?: string;
    incident_id?: string;
    origin_team_id?: string;
    destination_facility_id?: string;
    destination_shelter_id?: string;
    destination_type?: string;
    travel_mode: TravelMode;
    preference: RoutePreference;
    avoid_verified_closures: boolean;
    include_predicted_flood_zones: boolean;
  },
): Promise<RouteCalculationData> {
  const response = await requestJson<Envelope<RouteCalculationData>>(
    "/routing/calculate",
    {
      method: "POST",
      body: JSON.stringify({ ...payload, alternatives: true, persist_assessment: true }),
    },
    token,
  );
  return response.data;
}

export async function loadTaskRouteAssessments(
  token: string,
  rescueTaskId: string,
): Promise<RouteAssessmentSummaryItem[]> {
  const response = await requestJson<Envelope<RouteAssessmentSummaryItem[]>>(
    `/routing/assessments?rescue_task_id=${encodeURIComponent(rescueTaskId)}&limit=10`,
    undefined,
    token,
  );
  return response.data;
}

export async function loadHospitals(
  token: string,
  params?: {
    lat?: number;
    lon?: number;
    radius_km?: number;
    capability?: string;
    facility_type?: string;
  },
): Promise<MedicalFacility[]> {
  const search = new URLSearchParams({ limit: "100" });
  if (params?.lat !== undefined && params?.lon !== undefined) {
    search.set("lat", String(params.lat));
    search.set("lon", String(params.lon));
  }
  if (params?.radius_km !== undefined) {
    search.set("radius_km", String(params.radius_km));
  }
  if (params?.capability) {
    search.set("capability", params.capability);
  }
  if (params?.facility_type) {
    search.set("facility_type", params.facility_type);
  }
  const response = await requestJson<Envelope<MedicalFacility[]>>(
    `/hospitals?${search.toString()}`,
    undefined,
    token,
  );
  return response.data;
}

export async function associateTaskFacility(
  token: string,
  taskId: string,
  payload: {
    destination_facility_id: string | null;
    reason: string;
    expected_version?: number;
  },
): Promise<RescueTask> {
  const response = await requestJson<Envelope<RescueTask>>(
    `/rescue-tasks/${encodeURIComponent(taskId)}/facility`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
    token,
  );
  return response.data;
}

export async function loadShelters(
  token: string,
  params?: {
    lat?: number;
    lon?: number;
    radius_km?: number;
    location_kind?: string;
    service?: string;
  },
): Promise<ShelterRecord[]> {
  const search = new URLSearchParams({ limit: "100" });
  if (params?.lat !== undefined && params?.lon !== undefined) {
    search.set("lat", String(params.lat));
    search.set("lon", String(params.lon));
  }
  if (params?.radius_km !== undefined) {
    search.set("radius_km", String(params.radius_km));
  }
  if (params?.location_kind) {
    search.set("location_kind", params.location_kind);
  }
  if (params?.service) {
    search.set("service", params.service);
  }
  const response = await requestJson<Envelope<ShelterRecord[]>>(
    `/shelters?${search.toString()}`,
    undefined,
    token,
  );
  return response.data;
}

export async function associateTaskShelter(
  token: string,
  taskId: string,
  payload: {
    destination_shelter_id: string | null;
    reason: string;
    expected_version?: number;
  },
): Promise<RescueTask> {
  const response = await requestJson<Envelope<RescueTask>>(
    `/rescue-tasks/${encodeURIComponent(taskId)}/shelter`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
    token,
  );
  return response.data;
}

export async function loadResources(
  token: string,
  params?: { category?: string; criticality?: string; q?: string },
): Promise<ResourceCatalogItem[]> {
  const search = new URLSearchParams({ limit: "200" });
  if (params?.category) search.set("category", params.category);
  if (params?.criticality) search.set("criticality", params.criticality);
  if (params?.q) search.set("q", params.q);
  const response = await requestJson<Envelope<ResourceCatalogItem[]>>(
    `/resources?${search.toString()}`,
    undefined,
    token,
  );
  return response.data;
}

export async function loadStorageLocations(
  token: string,
): Promise<StorageLocation[]> {
  const response = await requestJson<Envelope<StorageLocation[]>>(
    "/resources/storage-locations?limit=200",
    undefined,
    token,
  );
  return response.data;
}

export async function loadInventory(
  token: string,
  params?: { category?: string; verification_status?: string },
): Promise<InventoryLot[]> {
  const search = new URLSearchParams({ limit: "200" });
  if (params?.category) search.set("category", params.category);
  if (params?.verification_status) {
    search.set("verification_status", params.verification_status);
  }
  const response = await requestJson<Envelope<InventoryLot[]>>(
    `/resources/inventory?${search.toString()}`,
    undefined,
    token,
  );
  return response.data;
}

export async function loadResourceMonitoring(
  token: string,
): Promise<ResourceMonitoring> {
  const response = await requestJson<Envelope<ResourceMonitoring>>(
    "/resources/monitoring",
    undefined,
    token,
  );
  return response.data;
}

export async function loadResourceRequests(
  token: string,
  params?: { rescue_task_id?: string; status?: string },
): Promise<ResourceRequestRecord[]> {
  const search = new URLSearchParams({ limit: "100" });
  if (params?.rescue_task_id) search.set("rescue_task_id", params.rescue_task_id);
  if (params?.status) search.set("status", params.status);
  const response = await requestJson<Envelope<ResourceRequestRecord[]>>(
    `/resources/requests?${search.toString()}`,
    undefined,
    token,
  );
  return response.data;
}

export async function loadResourceMovements(
  token: string,
  limit: number = 30,
): Promise<StockMovementRecord[]> {
  const response = await requestJson<Envelope<StockMovementRecord[]>>(
    `/resources/movements?limit=${limit}`,
    undefined,
    token,
  );
  return response.data;
}

export async function createResourceRequest(
  token: string,
  payload: {
    origin_type: string;
    rescue_task_id?: string | null;
    facility_id?: string | null;
    shelter_id?: string | null;
    rescue_team_id?: string | null;
    priority: string;
    justification: string;
    submit_immediately?: boolean;
    items: Array<{ resource_id: string; requested_quantity: number; notes?: string | null }>;
  },
  idempotencyKey?: string,
): Promise<ResourceRequestRecord> {
  const response = await requestJson<Envelope<ResourceRequestRecord>>(
    "/resources/requests",
    {
      method: "POST",
      headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
      body: JSON.stringify(payload),
    },
    token,
  );
  return response.data;
}

export async function linkResourceRequestToTask(
  token: string,
  requestId: string,
  payload: {
    rescue_task_id: string | null;
    reason: string;
    expected_version?: number;
  },
): Promise<ResourceRequestRecord> {
  const response = await requestJson<Envelope<ResourceRequestRecord>>(
    `/resources/requests/${encodeURIComponent(requestId)}/task`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
    token,
  );
  return response.data;
}

export async function reviewResourceRequest(
  token: string,
  requestId: string,
  payload: {
    decision: string;
    reason: string;
    expected_version?: number;
    item_decisions?: Array<{ request_item_id: string; approved_quantity: number }>;
  },
): Promise<ResourceRequestRecord> {
  const response = await requestJson<Envelope<ResourceRequestRecord>>(
    `/resources/requests/${encodeURIComponent(requestId)}/review`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    token,
  );
  return response.data;
}

export async function allocateResourceStock(
  token: string,
  requestId: string,
  payload: {
    request_item_id: string;
    inventory_item_id: string;
    quantity: number;
    expected_inventory_version?: number;
    reason: string;
  },
  idempotencyKey?: string,
): Promise<ResourceAllocationRecord> {
  const response = await requestJson<Envelope<ResourceAllocationRecord>>(
    `/resources/requests/${encodeURIComponent(requestId)}/allocations`,
    {
      method: "POST",
      headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
      body: JSON.stringify(payload),
    },
    token,
  );
  return response.data;
}

export async function dispatchAllocation(
  token: string,
  allocationId: string,
  payload: {
    quantity: number;
    destination_kind: string;
    destination_facility_id?: string | null;
    destination_shelter_id?: string | null;
    destination_task_id?: string | null;
    destination_label: string;
    transport_reference?: string | null;
    reason: string;
  },
): Promise<ResourceDispatchRecord> {
  const response = await requestJson<Envelope<ResourceDispatchRecord>>(
    `/resources/allocations/${encodeURIComponent(allocationId)}/dispatch`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    token,
  );
  return response.data;
}

export async function confirmDispatchDelivery(
  token: string,
  dispatchId: string,
  payload: {
    delivered_quantity: number;
    damaged_in_transit_quantity?: number;
    delivery_notes?: string | null;
    reason: string;
  },
): Promise<ResourceDispatchRecord> {
  const response = await requestJson<Envelope<ResourceDispatchRecord>>(
    `/resources/dispatches/${encodeURIComponent(dispatchId)}/deliver`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
    token,
  );
  return response.data;
}

export async function verifyDispatchDelivery(
  token: string,
  dispatchId: string,
  payload: {
    verification_notes?: string | null;
    reason: string;
  },
): Promise<ResourceDispatchRecord> {
  const response = await requestJson<Envelope<ResourceDispatchRecord>>(
    `/resources/dispatches/${encodeURIComponent(dispatchId)}/verify-delivery`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
    token,
  );
  return response.data;
}
