/**
 * Stage 0 typed contract for the renderer-only globe module.
 *
 * The module renders public data only. It never calls the backend and never
 * receives credentials: the Flutter host owns authentication, fetching, and
 * submission. Every message is validated here before it is sent or accepted,
 * and unknown types, unknown fields, credential-like fields, out-of-range
 * coordinates, and oversized snapshots are rejected.
 *
 * Message direction:
 * - module -> host: globe_ready, request_public_events, select_event,
 *   select_incident, select_location, globe_error
 * - host -> module: public_events_snapshot
 */

export const GLOBE_PROTOCOL_VERSION = 1 as const;

export const MAX_GLOBE_EVENTS = 500;
export const MAX_GLOBE_INCIDENTS = 500;
export const MAX_ID_LENGTH = 64;
export const MAX_SHORT_TEXT_LENGTH = 120;
export const MAX_TITLE_LENGTH = 300;
export const MAX_SUMMARY_LENGTH = 500;
export const MAX_ERROR_MESSAGE_LENGTH = 300;

const ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._:-]*$/;

export type EventFreshness = "current" | "stale" | "unknown";

export type VerificationStatus =
  | "unverified"
  | "under_review"
  | "corroborated"
  | "verified"
  | "rejected"
  | "unknown";

export type GlobeErrorCode =
  | "webgl_unavailable"
  | "renderer_failure"
  | "invalid_message"
  | "invalid_snapshot"
  | "assets_unavailable";

export interface GlobeEvent {
  eventId: string;
  hazard: string;
  hazardLabel: string;
  title: string;
  latitude: number;
  longitude: number;
  freshness: EventFreshness;
  severity: string | null;
  providerId: string;
}

export interface GlobeIncident {
  incidentId: string;
  category: string;
  summary: string;
  latitude: number;
  longitude: number;
  verificationStatus: VerificationStatus;
  estimatedRisk: string | null;
  isDemo: boolean;
}

export interface GlobeReadyPayload {
  mapLibreVersion: string;
  webgl: true;
}

export interface RequestPublicEventsPayload {
  reason: "ready" | "refresh";
}

export interface SelectEventPayload {
  eventId: string;
}

export interface SelectIncidentPayload {
  incidentId: string;
}

export interface SelectLocationPayload {
  latitude: number;
  longitude: number;
}

export interface GlobeErrorPayload {
  code: GlobeErrorCode;
  message: string;
}

export interface PublicEventsSnapshotPayload {
  revision: number;
  events: GlobeEvent[];
  incidents: GlobeIncident[];
}

export interface GlobeReadyMessage {
  type: "globe_ready";
  protocolVersion: typeof GLOBE_PROTOCOL_VERSION;
  payload: GlobeReadyPayload;
}

export interface RequestPublicEventsMessage {
  type: "request_public_events";
  protocolVersion: typeof GLOBE_PROTOCOL_VERSION;
  payload: RequestPublicEventsPayload;
}

export interface SelectEventMessage {
  type: "select_event";
  protocolVersion: typeof GLOBE_PROTOCOL_VERSION;
  payload: SelectEventPayload;
}

export interface SelectIncidentMessage {
  type: "select_incident";
  protocolVersion: typeof GLOBE_PROTOCOL_VERSION;
  payload: SelectIncidentPayload;
}

export interface SelectLocationMessage {
  type: "select_location";
  protocolVersion: typeof GLOBE_PROTOCOL_VERSION;
  payload: SelectLocationPayload;
}

export interface GlobeErrorMessage {
  type: "globe_error";
  protocolVersion: typeof GLOBE_PROTOCOL_VERSION;
  payload: GlobeErrorPayload;
}

export interface PublicEventsSnapshotMessage {
  type: "public_events_snapshot";
  protocolVersion: typeof GLOBE_PROTOCOL_VERSION;
  payload: PublicEventsSnapshotPayload;
}

export type ModuleToHostMessage =
  | GlobeReadyMessage
  | RequestPublicEventsMessage
  | SelectEventMessage
  | SelectIncidentMessage
  | SelectLocationMessage
  | GlobeErrorMessage;

export type HostToModuleMessage = PublicEventsSnapshotMessage;

export const MODULE_TO_HOST_TYPES: readonly ModuleToHostMessage["type"][] = [
  "globe_ready",
  "request_public_events",
  "select_event",
  "select_incident",
  "select_location",
  "globe_error",
];

export const HOST_TO_MODULE_TYPES: readonly HostToModuleMessage["type"][] = [
  "public_events_snapshot",
];

const ERROR_CODES: readonly GlobeErrorCode[] = [
  "webgl_unavailable",
  "renderer_failure",
  "invalid_message",
  "invalid_snapshot",
  "assets_unavailable",
];

const CREDENTIAL_KEY_NAMES = new Set([
  "token",
  "accesstoken",
  "refreshtoken",
  "idtoken",
  "authtoken",
  "bearertoken",
  "authorization",
  "authheader",
  "password",
  "passwd",
  "secret",
  "clientsecret",
  "apikey",
  "bearer",
  "session",
  "sessionid",
  "sessiontoken",
  "cookie",
  "credential",
  "credentials",
  "jwt",
  "privatekey",
]);

export type ContractIssueCode =
  | "not_an_object"
  | "missing_type"
  | "unknown_type"
  | "unsupported_protocol"
  | "unexpected_field"
  | "invalid_payload"
  | "invalid_coordinates"
  | "invalid_id"
  | "limit_exceeded"
  | "duplicate_id"
  | "credential_field";

export interface ContractIssue {
  code: ContractIssueCode;
  path: string;
  message: string;
}

export type ContractResult<T> =
  | { ok: true; value: T }
  | { ok: false; issue: ContractIssue };

function issue(
  code: ContractIssueCode,
  path: string,
  message: string,
): ContractResult<never> {
  return { ok: false, issue: { code, path, message } };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function normalizeKey(key: string): string {
  return key.toLowerCase().replace(/[^a-z0-9]/g, "");
}

/**
 * Rejects credential-like fields anywhere in an incoming message. This is a
 * defence-in-depth check: the schemas below already whitelist fields, but a
 * token must never be able to ride along inside a payload.
 */
export function findCredentialField(
  value: unknown,
  path = "$",
  depth = 0,
  visited = { nodes: 0 },
): string | null {
  if (depth > 8 || visited.nodes > 20000) {
    return null;
  }
  visited.nodes += 1;
  if (Array.isArray(value)) {
    for (let index = 0; index < value.length; index += 1) {
      const found = findCredentialField(
        value[index],
        `${path}[${index}]`,
        depth + 1,
        visited,
      );
      if (found) {
        return found;
      }
    }
    return null;
  }
  if (!isRecord(value)) {
    return null;
  }
  for (const [key, child] of Object.entries(value)) {
    if (CREDENTIAL_KEY_NAMES.has(normalizeKey(key))) {
      return `${path}.${key}`;
    }
    const found = findCredentialField(child, `${path}.${key}`, depth + 1, visited);
    if (found) {
      return found;
    }
  }
  return null;
}

function readRequiredKeys(
  record: Record<string, unknown>,
  allowed: readonly string[],
  path: string,
): ContractResult<Record<string, unknown>> {
  for (const key of Object.keys(record)) {
    if (!allowed.includes(key)) {
      return issue(
        "unexpected_field",
        `${path}.${key}`,
        `Field "${key}" is not part of the globe contract.`,
      );
    }
  }
  return { ok: true, value: record };
}

function readId(
  value: unknown,
  path: string,
): ContractResult<string> {
  if (
    typeof value !== "string" ||
    value.length === 0 ||
    value.length > MAX_ID_LENGTH ||
    !ID_PATTERN.test(value)
  ) {
    return issue(
      "invalid_id",
      path,
      `Expected 1-${MAX_ID_LENGTH} characters of [A-Za-z0-9._:-].`,
    );
  }
  return { ok: true, value };
}

function readText(
  value: unknown,
  path: string,
  maxLength: number,
): ContractResult<string> {
  if (typeof value !== "string") {
    return issue("invalid_payload", path, "Expected a string.");
  }
  const trimmed = value.trim();
  if (trimmed.length === 0 || trimmed.length > maxLength) {
    return issue(
      "invalid_payload",
      path,
      `Expected 1-${maxLength} non-blank characters.`,
    );
  }
  return { ok: true, value: trimmed };
}

function readNullableText(
  value: unknown,
  path: string,
  maxLength: number,
): ContractResult<string | null> {
  if (value === null) {
    return { ok: true, value: null };
  }
  return readText(value, path, maxLength);
}

function readFiniteNumber(
  value: unknown,
  path: string,
  min: number,
  max: number,
): ContractResult<number> {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    return issue("invalid_coordinates", path, "Expected a finite number.");
  }
  if (value < min || value > max) {
    return issue(
      "invalid_coordinates",
      path,
      `Expected a value between ${min} and ${max}.`,
    );
  }
  return { ok: true, value };
}

function readBoolean(value: unknown, path: string): ContractResult<boolean> {
  if (typeof value !== "boolean") {
    return issue("invalid_payload", path, "Expected a boolean.");
  }
  return { ok: true, value };
}

function readOneOf<T extends string>(
  value: unknown,
  allowed: readonly T[],
  path: string,
): ContractResult<T> {
  if (typeof value !== "string" || !allowed.includes(value as T)) {
    return issue(
      "invalid_payload",
      path,
      `Expected one of: ${allowed.join(", ")}.`,
    );
  }
  return { ok: true, value: value as T };
}

export function readCoordinates(
  latitude: unknown,
  longitude: unknown,
  path = "$.payload",
): ContractResult<{ latitude: number; longitude: number }> {
  const lat = readFiniteNumber(latitude, `${path}.latitude`, -90, 90);
  if (!lat.ok) {
    return lat;
  }
  const lon = readFiniteNumber(longitude, `${path}.longitude`, -180, 180);
  if (!lon.ok) {
    return lon;
  }
  return { ok: true, value: { latitude: lat.value, longitude: lon.value } };
}

function parseGlobeEvent(
  value: unknown,
  path: string,
): ContractResult<GlobeEvent> {
  if (!isRecord(value)) {
    return issue("not_an_object", path, "Expected an event object.");
  }
  const keys = readRequiredKeys(
    value,
    [
      "eventId",
      "hazard",
      "hazardLabel",
      "title",
      "latitude",
      "longitude",
      "freshness",
      "severity",
      "providerId",
    ],
    path,
  );
  if (!keys.ok) {
    return keys;
  }
  const eventId = readId(value.eventId, `${path}.eventId`);
  if (!eventId.ok) {
    return eventId;
  }
  const hazard = readText(value.hazard, `${path}.hazard`, MAX_SHORT_TEXT_LENGTH);
  if (!hazard.ok) {
    return hazard;
  }
  const hazardLabel = readText(
    value.hazardLabel,
    `${path}.hazardLabel`,
    MAX_SHORT_TEXT_LENGTH,
  );
  if (!hazardLabel.ok) {
    return hazardLabel;
  }
  const title = readText(value.title, `${path}.title`, MAX_TITLE_LENGTH);
  if (!title.ok) {
    return title;
  }
  const coordinates = readCoordinates(
    value.latitude,
    value.longitude,
    path,
  );
  if (!coordinates.ok) {
    return coordinates;
  }
  const freshness = readOneOf(
    value.freshness,
    ["current", "stale", "unknown"] as const,
    `${path}.freshness`,
  );
  if (!freshness.ok) {
    return freshness;
  }
  const severity = readNullableText(
    value.severity,
    `${path}.severity`,
    MAX_SHORT_TEXT_LENGTH,
  );
  if (!severity.ok) {
    return severity;
  }
  const providerId = readText(
    value.providerId,
    `${path}.providerId`,
    MAX_SHORT_TEXT_LENGTH,
  );
  if (!providerId.ok) {
    return providerId;
  }
  return {
    ok: true,
    value: {
      eventId: eventId.value,
      hazard: hazard.value,
      hazardLabel: hazardLabel.value,
      title: title.value,
      latitude: coordinates.value.latitude,
      longitude: coordinates.value.longitude,
      freshness: freshness.value,
      severity: severity.value,
      providerId: providerId.value,
    },
  };
}

function parseGlobeIncident(
  value: unknown,
  path: string,
): ContractResult<GlobeIncident> {
  if (!isRecord(value)) {
    return issue("not_an_object", path, "Expected an incident object.");
  }
  const keys = readRequiredKeys(
    value,
    [
      "incidentId",
      "category",
      "summary",
      "latitude",
      "longitude",
      "verificationStatus",
      "estimatedRisk",
      "isDemo",
    ],
    path,
  );
  if (!keys.ok) {
    return keys;
  }
  const incidentId = readId(value.incidentId, `${path}.incidentId`);
  if (!incidentId.ok) {
    return incidentId;
  }
  const category = readText(
    value.category,
    `${path}.category`,
    MAX_SHORT_TEXT_LENGTH,
  );
  if (!category.ok) {
    return category;
  }
  const summary = readText(
    value.summary,
    `${path}.summary`,
    MAX_SUMMARY_LENGTH,
  );
  if (!summary.ok) {
    return summary;
  }
  const coordinates = readCoordinates(value.latitude, value.longitude, path);
  if (!coordinates.ok) {
    return coordinates;
  }
  const verificationStatus = readOneOf(
    value.verificationStatus,
    [
      "unverified",
      "under_review",
      "corroborated",
      "verified",
      "rejected",
      "unknown",
    ] as const,
    `${path}.verificationStatus`,
  );
  if (!verificationStatus.ok) {
    return verificationStatus;
  }
  const estimatedRisk = readNullableText(
    value.estimatedRisk,
    `${path}.estimatedRisk`,
    MAX_SHORT_TEXT_LENGTH,
  );
  if (!estimatedRisk.ok) {
    return estimatedRisk;
  }
  const isDemo = readBoolean(value.isDemo, `${path}.isDemo`);
  if (!isDemo.ok) {
    return isDemo;
  }
  return {
    ok: true,
    value: {
      incidentId: incidentId.value,
      category: category.value,
      summary: summary.value,
      latitude: coordinates.value.latitude,
      longitude: coordinates.value.longitude,
      verificationStatus: verificationStatus.value,
      estimatedRisk: estimatedRisk.value,
      isDemo: isDemo.value,
    },
  };
}

export function parsePublicEventsSnapshot(
  raw: unknown,
): ContractResult<PublicEventsSnapshotMessage> {
  if (!isRecord(raw)) {
    return issue("not_an_object", "$", "Expected a message object.");
  }
  const payload = raw.payload;
  if (!isRecord(payload)) {
    return issue("invalid_payload", "$.payload", "Expected a payload object.");
  }
  const keys = readRequiredKeys(
    payload,
    ["revision", "events", "incidents"],
    "$.payload",
  );
  if (!keys.ok) {
    return keys;
  }
  if (
    typeof payload.revision !== "number" ||
    !Number.isInteger(payload.revision) ||
    payload.revision < 1 ||
    payload.revision > 1_000_000_000
  ) {
    return issue(
      "invalid_payload",
      "$.payload.revision",
      "Expected a positive integer revision.",
    );
  }
  if (!Array.isArray(payload.events)) {
    return issue("invalid_payload", "$.payload.events", "Expected an array.");
  }
  if (!Array.isArray(payload.incidents)) {
    return issue(
      "invalid_payload",
      "$.payload.incidents",
      "Expected an array.",
    );
  }
  if (payload.events.length > MAX_GLOBE_EVENTS) {
    return issue(
      "limit_exceeded",
      "$.payload.events",
      `At most ${MAX_GLOBE_EVENTS} events are accepted.`,
    );
  }
  if (payload.incidents.length > MAX_GLOBE_INCIDENTS) {
    return issue(
      "limit_exceeded",
      "$.payload.incidents",
      `At most ${MAX_GLOBE_INCIDENTS} incidents are accepted.`,
    );
  }

  const events: GlobeEvent[] = [];
  const eventIds = new Set<string>();
  for (let index = 0; index < payload.events.length; index += 1) {
    const parsed = parseGlobeEvent(
      payload.events[index],
      `$.payload.events[${index}]`,
    );
    if (!parsed.ok) {
      return parsed;
    }
    if (eventIds.has(parsed.value.eventId)) {
      return issue(
        "duplicate_id",
        `$.payload.events[${index}].eventId`,
        "Duplicate event id.",
      );
    }
    eventIds.add(parsed.value.eventId);
    events.push(parsed.value);
  }

  const incidents: GlobeIncident[] = [];
  const incidentIds = new Set<string>();
  for (let index = 0; index < payload.incidents.length; index += 1) {
    const parsed = parseGlobeIncident(
      payload.incidents[index],
      `$.payload.incidents[${index}]`,
    );
    if (!parsed.ok) {
      return parsed;
    }
    if (incidentIds.has(parsed.value.incidentId)) {
      return issue(
        "duplicate_id",
        `$.payload.incidents[${index}].incidentId`,
        "Duplicate incident id.",
      );
    }
    incidentIds.add(parsed.value.incidentId);
    incidents.push(parsed.value);
  }

  return {
    ok: true,
    value: {
      type: "public_events_snapshot",
      protocolVersion: GLOBE_PROTOCOL_VERSION,
      payload: {
        revision: payload.revision,
        events,
        incidents,
      },
    },
  };
}

function readEnvelope(
  raw: unknown,
): ContractResult<{
  type: string;
  payload: Record<string, unknown>;
}> {
  const credentialPath = findCredentialField(raw);
  if (credentialPath) {
    return issue(
      "credential_field",
      credentialPath,
      "Credential-like fields are not allowed in globe messages.",
    );
  }
  if (!isRecord(raw)) {
    return issue("not_an_object", "$", "Expected a message object.");
  }
  const envelope = readRequiredKeys(
    raw,
    ["type", "protocolVersion", "payload"],
    "$",
  );
  if (!envelope.ok) {
    return envelope;
  }
  if (typeof raw.type !== "string" || raw.type.length === 0) {
    return issue("missing_type", "$.type", "Expected a message type.");
  }
  if (raw.protocolVersion !== GLOBE_PROTOCOL_VERSION) {
    return issue(
      "unsupported_protocol",
      "$.protocolVersion",
      `Only protocol version ${GLOBE_PROTOCOL_VERSION} is supported.`,
    );
  }
  if (!isRecord(raw.payload)) {
    return issue("invalid_payload", "$.payload", "Expected a payload object.");
  }
  return { ok: true, value: { type: raw.type, payload: raw.payload } };
}

export function parseModuleMessage(
  raw: unknown,
): ContractResult<ModuleToHostMessage> {
  const envelope = readEnvelope(raw);
  if (!envelope.ok) {
    return envelope;
  }
  const { type, payload } = envelope.value;

  if (type === "globe_ready") {
    const keys = readRequiredKeys(
      payload,
      ["mapLibreVersion", "webgl"],
      "$.payload",
    );
    if (!keys.ok) {
      return keys;
    }
    const version = readText(
      payload.mapLibreVersion,
      "$.payload.mapLibreVersion",
      40,
    );
    if (!version.ok) {
      return version;
    }
    const webgl = readBoolean(payload.webgl, "$.payload.webgl");
    if (!webgl.ok) {
      return webgl;
    }
    if (!webgl.value) {
      return issue(
        "invalid_payload",
        "$.payload.webgl",
        "A ready message must confirm WebGL support.",
      );
    }
    return {
      ok: true,
      value: {
        type,
        protocolVersion: GLOBE_PROTOCOL_VERSION,
        payload: { mapLibreVersion: version.value, webgl: true },
      },
    };
  }

  if (type === "request_public_events") {
    const keys = readRequiredKeys(payload, ["reason"], "$.payload");
    if (!keys.ok) {
      return keys;
    }
    const reason = readOneOf(
      payload.reason,
      ["ready", "refresh"] as const,
      "$.payload.reason",
    );
    if (!reason.ok) {
      return reason;
    }
    return {
      ok: true,
      value: {
        type,
        protocolVersion: GLOBE_PROTOCOL_VERSION,
        payload: { reason: reason.value },
      },
    };
  }

  if (type === "select_event") {
    const keys = readRequiredKeys(payload, ["eventId"], "$.payload");
    if (!keys.ok) {
      return keys;
    }
    const eventId = readId(payload.eventId, "$.payload.eventId");
    if (!eventId.ok) {
      return eventId;
    }
    return {
      ok: true,
      value: {
        type,
        protocolVersion: GLOBE_PROTOCOL_VERSION,
        payload: { eventId: eventId.value },
      },
    };
  }

  if (type === "select_incident") {
    const keys = readRequiredKeys(payload, ["incidentId"], "$.payload");
    if (!keys.ok) {
      return keys;
    }
    const incidentId = readId(payload.incidentId, "$.payload.incidentId");
    if (!incidentId.ok) {
      return incidentId;
    }
    return {
      ok: true,
      value: {
        type,
        protocolVersion: GLOBE_PROTOCOL_VERSION,
        payload: { incidentId: incidentId.value },
      },
    };
  }

  if (type === "select_location") {
    const keys = readRequiredKeys(
      payload,
      ["latitude", "longitude"],
      "$.payload",
    );
    if (!keys.ok) {
      return keys;
    }
    const coordinates = readCoordinates(
      payload.latitude,
      payload.longitude,
      "$.payload",
    );
    if (!coordinates.ok) {
      return coordinates;
    }
    return {
      ok: true,
      value: {
        type,
        protocolVersion: GLOBE_PROTOCOL_VERSION,
        payload: coordinates.value,
      },
    };
  }

  if (type === "globe_error") {
    const keys = readRequiredKeys(payload, ["code", "message"], "$.payload");
    if (!keys.ok) {
      return keys;
    }
    const code = readOneOf(payload.code, ERROR_CODES, "$.payload.code");
    if (!code.ok) {
      return code;
    }
    const message = readText(
      payload.message,
      "$.payload.message",
      MAX_ERROR_MESSAGE_LENGTH,
    );
    if (!message.ok) {
      return message;
    }
    return {
      ok: true,
      value: {
        type,
        protocolVersion: GLOBE_PROTOCOL_VERSION,
        payload: { code: code.value, message: message.value },
      },
    };
  }

  return issue(
    "unknown_type",
    "$.type",
    "The module does not send this message type.",
  );
}

export function parseHostMessage(
  raw: unknown,
): ContractResult<HostToModuleMessage> {
  const credentialPath = findCredentialField(raw);
  if (credentialPath) {
    return issue(
      "credential_field",
      credentialPath,
      "Credential-like fields are not allowed in globe messages.",
    );
  }
  if (!isRecord(raw)) {
    return issue("not_an_object", "$", "Expected a message object.");
  }
  if (raw.type !== "public_events_snapshot") {
    return issue(
      "unknown_type",
      "$.type",
      "The host may only send public_events_snapshot.",
    );
  }
  if (raw.protocolVersion !== GLOBE_PROTOCOL_VERSION) {
    return issue(
      "unsupported_protocol",
      "$.protocolVersion",
      `Only protocol version ${GLOBE_PROTOCOL_VERSION} is supported.`,
    );
  }
  const allowedTopLevel = ["type", "protocolVersion", "payload"];
  for (const key of Object.keys(raw)) {
    if (!allowedTopLevel.includes(key)) {
      return issue(
        "unexpected_field",
        `$.${key}`,
        `Field "${key}" is not part of the globe contract.`,
      );
    }
  }
  return parsePublicEventsSnapshot(raw);
}

/** True when the issue means the peer sent something malformed on purpose. */
export function isSecurityIssue(contractIssue: ContractIssue): boolean {
  return (
    contractIssue.code === "credential_field" ||
    contractIssue.code === "unknown_type" ||
    contractIssue.code === "unexpected_field"
  );
}
