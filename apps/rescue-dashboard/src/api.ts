import {
  MISSING_PRODUCTION_API_MESSAGE,
  parseLoginData,
  readError,
  resolveRescueApiBaseUrl,
} from "./rescueState";
import type {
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
  RefreshStatus,
  RescueTask,
  SatelliteExtentFeature,
  Team,
  TimelineEvent,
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
): Promise<RescueTask> {
  const payload = await requestJson<Envelope<RescueTask>>(
    "/rescue-tasks",
    {
      method: "POST",
      body: JSON.stringify({
        incident_id: incidentId,
        title,
        priority,
        reason,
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
): Promise<RescueTask> {
  const payload = await requestJson<Envelope<RescueTask>>(
    "/rescue-tasks/" + taskId + "/assignments",
    {
      method: "POST",
      body: JSON.stringify({ team_id: teamId, reason }),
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
): Promise<RescueTask> {
  const payload = await requestJson<Envelope<RescueTask>>(
    "/rescue-tasks/" + taskId + "/status",
    {
      method: "PATCH",
      body: JSON.stringify({ status, reason }),
    },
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
