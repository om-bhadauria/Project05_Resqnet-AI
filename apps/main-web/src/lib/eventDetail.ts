/**
 * Pure helpers for the enhanced disaster detail experience.
 *
 * Everything here derives from fields the backend actually stores: provider
 * attributes, source records, and timestamps. Nothing infers casualties, damage,
 * first-report times, or official URLs that the provider did not supply.
 */

import {
  VERIFICATION_LABELS,
  FRESHNESS_LABELS,
  formatCoordinatesPrecise,
  formatTimestamp,
  parseTimestamp,
} from "./format";
import type {
  DisasterEvent,
  EventSourceRecord,
  ProviderAttributeValue,
} from "./types";

export const EVENT_QUERY_KEY = "event";
/** Event ids are UUIDs today; the pattern also accepts documented fixture ids. */
export const EVENT_ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$/;

const GOOGLE_SEARCH_BASE = "https://www.google.com/search";
const GOOGLE_NEWS_BASE = "https://news.google.com/search";
const REPORT_PATH = "/events";
const MAX_QUERY_LENGTH = 300;

export function eventIdFromQuery(
  query: URLSearchParams | null | undefined,
): string | null {
  const raw = query?.get(EVENT_QUERY_KEY)?.trim() ?? "";
  return raw && EVENT_ID_PATTERN.test(raw) ? raw : null;
}

/** Copy the current query and add/remove the event selection parameter. */
export function withEventQuery(
  query: URLSearchParams,
  eventId: string | null,
): URLSearchParams {
  const next = new URLSearchParams(query);
  if (eventId && EVENT_ID_PATTERN.test(eventId)) {
    next.set(EVENT_QUERY_KEY, eventId);
  } else {
    next.delete(EVENT_QUERY_KEY);
  }
  return next;
}

/** Canonical in-app route for one event, independent of the current filters. */
export function eventRoutePath(eventId: string): string {
  return `${REPORT_PATH}?${EVENT_QUERY_KEY}=${encodeURIComponent(eventId)}`;
}

/**
 * Absolute report URL when the browser origin is available, otherwise the
 * hash route. The report always opens on Disaster Events so the record is
 * reachable without relying on local map state.
 */
export function eventReportUrl(
  eventId: string,
  location?: { origin?: string; pathname?: string } | null,
): string {
  const hash = `#${eventRoutePath(eventId)}`;
  const origin = location?.origin;
  if (!origin || origin === "null") {
    return hash;
  }
  return `${origin}${location?.pathname ?? "/"}${hash}`;
}

function cleanPart(value: string | null | undefined): string {
  return value?.trim() ?? "";
}

/** Event-specific query built only from available fields. */
export function eventQuery(event: DisasterEvent): string {
  const title = cleanPart(event.title);
  const hazard = cleanPart(event.hazard_label);
  const location = cleanPart(event.location.label);
  const date = cleanPart(event.occurrence_at).slice(0, 10);
  const parts: string[] = [];
  const seen = new Set<string>();

  const titleLower = title.toLowerCase();
  for (const part of [title, hazard, location, date]) {
    if (!part) {
      continue;
    }
    const key = part.toLowerCase();
    if (seen.has(key)) {
      continue;
    }
    if (parts.length > 0 && titleLower.includes(key) && part !== date) {
      // The title already names the hazard or place; do not repeat it.
      continue;
    }
    seen.add(key);
    parts.push(part);
  }

  const query = parts.join(" ").trim();
  return (query || event.id).slice(0, MAX_QUERY_LENGTH);
}

export function buildGoogleSearchUrl(event: DisasterEvent): string {
  const url = new URL(GOOGLE_SEARCH_BASE);
  url.searchParams.set("q", eventQuery(event));
  return url.toString();
}

export function buildGoogleNewsUrl(event: DisasterEvent): string {
  const url = new URL(GOOGLE_NEWS_BASE);
  url.searchParams.set("q", eventQuery(event));
  url.searchParams.set("hl", "en-US");
  url.searchParams.set("gl", "US");
  url.searchParams.set("ceid", "US:en");
  return url.toString();
}

/**
 * Only HTTPS destinations without embedded credentials are offered as source
 * links. The backend accepts historical http URLs, so a stored value is not
 * proof that it is safe to render.
 */
export function safeHttpsUrl(value: string | null | undefined): string | null {
  const raw = value?.trim();
  if (!raw || raw.length > 1000) {
    return null;
  }
  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    return null;
  }
  if (parsed.protocol !== "https:") {
    return null;
  }
  if (parsed.username || parsed.password) {
    return null;
  }
  if (!parsed.hostname) {
    return null;
  }
  return parsed.toString();
}

export interface OfficialSourceLink {
  key: string;
  label: string;
  url: string;
}

export interface OfficialSourceResult {
  links: OfficialSourceLink[];
  /** A stored URL existed but was not a valid HTTPS destination. */
  rejected: boolean;
}

export function officialSourceLinks(
  source: EventSourceRecord,
): OfficialSourceResult {
  const attributes = source.attributes ?? {};
  const candidates: Array<{ key: string; label: string; value: unknown }> = [
    {
      key: "record",
      label: "Open official source record",
      value: source.source_url,
    },
    {
      key: "detail",
      label: "Open provider detail page",
      value: attributes.detail_url,
    },
    {
      key: "eonet",
      label: "Open EONET event page",
      value: attributes.eonet_link,
    },
    {
      key: "reference",
      label: "Open provider reference",
      value: source.raw_reference,
    },
  ];

  const links: OfficialSourceLink[] = [];
  const seen = new Set<string>();
  let rejected = false;
  for (const candidate of candidates) {
    if (typeof candidate.value !== "string" || !candidate.value.trim()) {
      continue;
    }
    const url = safeHttpsUrl(candidate.value);
    if (!url) {
      rejected = true;
      continue;
    }
    if (seen.has(url)) {
      continue;
    }
    seen.add(url);
    links.push({ key: candidate.key, label: candidate.label, url });
  }
  return { links, rejected };
}

export function mergedAttributes(
  event: DisasterEvent,
): Record<string, ProviderAttributeValue> {
  const merged: Record<string, ProviderAttributeValue> = {};
  for (const source of event.sources) {
    for (const [key, value] of Object.entries(source.attributes ?? {})) {
      if (
        value !== null &&
        value !== undefined &&
        merged[key] === undefined
      ) {
        merged[key] = value;
      }
    }
  }
  return merged;
}

export function primarySource(event: DisasterEvent): EventSourceRecord | null {
  return event.sources.find((source) => source.is_primary) ?? event.sources[0] ?? null;
}

/** Newest provider-supplied update timestamp, never retrieval time. */
export function providerLastUpdatedAt(event: DisasterEvent): string | null {
  let newest: number | null = null;
  let newestIso: string | null = null;
  for (const source of event.sources) {
    const parsed = parseTimestamp(source.source_updated_at);
    if (!parsed) {
      continue;
    }
    if (newest === null || parsed.getTime() > newest) {
      newest = parsed.getTime();
      newestIso = source.source_updated_at;
    }
  }
  return newestIso;
}

/** Latest RESQNET ingestion timestamp across provenance records. */
export function resqnetLastIngestedAt(event: DisasterEvent): string | null {
  let newest: number | null = null;
  let newestIso: string | null = null;
  for (const source of event.sources) {
    const parsed = parseTimestamp(source.ingested_at);
    if (!parsed) {
      continue;
    }
    if (newest === null || parsed.getTime() > newest) {
      newest = parsed.getTime();
      newestIso = source.ingested_at;
    }
  }
  return newestIso;
}

interface ImpactField {
  key: string;
  label: string;
  unit?: string;
  unitKey?: string;
  boolean?: boolean;
  timestamp?: boolean;
  note?: string;
}

const EARTHQUAKE_IMPACT_FIELDS: ImpactField[] = [
  { key: "magnitude", label: "Magnitude (provider)" },
  { key: "magnitude_type", label: "Magnitude type" },
  { key: "depth_km", label: "Depth", unit: "km" },
  { key: "pager_alert", label: "PAGER alert" },
  { key: "tsunami", label: "Tsunami flag", boolean: true },
  { key: "felt", label: "Felt reports (provider count)" },
  { key: "mmi", label: "Maximum intensity (MMI)" },
  { key: "cdi", label: "Community intensity (CDI)" },
  { key: "significance", label: "USGS significance" },
  { key: "nst", label: "Seismic stations" },
];

const COMMON_IMPACT_FIELDS: ImpactField[] = [
  {
    key: "population_value",
    label: "Affected population (provider value)",
    unitKey: "population_unit",
    note: "Provider-supplied exposure value; not independently verified by RESQNET.",
  },
  { key: "alert_level", label: "Provider alert level" },
  { key: "alert_score", label: "Provider alert score" },
  { key: "episode_alert_level", label: "Episode alert level" },
  { key: "episode_alert_score", label: "Episode alert score" },
  { key: "severity_value", label: "Provider severity value", unitKey: "severity_unit" },
  { key: "severity_text", label: "Provider severity text" },
  { key: "magnitude_value", label: "Magnitude (provider)", unitKey: "magnitude_unit" },
  { key: "occurs_to", label: "Provider event end", timestamp: true },
  { key: "country", label: "Country (provider)" },
  { key: "iso3", label: "ISO3 code (provider)" },
  { key: "provider_event_type", label: "Provider event type" },
];

export interface EventImpactRow {
  key: string;
  label: string;
  value: string;
  note?: string;
}

function stringifyAttribute(
  value: ProviderAttributeValue,
  field: ImpactField,
  attributes: Record<string, ProviderAttributeValue>,
): string | null {
  if (value === null || value === undefined) {
    return null;
  }
  if (field.timestamp && typeof value === "string") {
    return parseTimestamp(value) ? formatTimestamp(value) : null;
  }
  if (typeof value === "boolean") {
    return value ? "Yes" : "No";
  }
  if (typeof value === "number") {
    if (!Number.isFinite(value)) {
      return null;
    }
    const formatted = new Intl.NumberFormat("en-US", {
      maximumFractionDigits: 4,
    }).format(value);
    const attributeUnit = field.unitKey
      ? attributes[field.unitKey]
      : undefined;
    const unit =
      typeof attributeUnit === "string" && attributeUnit.trim()
        ? attributeUnit
        : field.unit;
    return unit ? `${formatted} ${unit.trim()}` : formatted;
  }
  const text = String(value).trim();
  return text || null;
}

/**
 * Only provider-supplied impact values, ordered for the hazard. Missing values
 * are omitted rather than shown as zero; the caller states when none exist.
 */
export function impactRows(event: DisasterEvent): EventImpactRow[] {
  const attributes = mergedAttributes(event);
  const fields =
    event.hazard === "earthquake"
      ? [...EARTHQUAKE_IMPACT_FIELDS, ...COMMON_IMPACT_FIELDS]
      : COMMON_IMPACT_FIELDS;
  const seen = new Set<string>();
  const rows: EventImpactRow[] = [];
  for (const field of fields) {
    if (seen.has(field.key)) {
      continue;
    }
    seen.add(field.key);
    const raw = attributes[field.key];
    if (raw === null || raw === undefined) {
      continue;
    }
    if (typeof raw === "string" && !raw.trim()) {
      continue;
    }
    const value = stringifyAttribute(raw, field, attributes);
    if (!value) {
      continue;
    }
    rows.push({
      key: field.key,
      label: field.label,
      value,
      note: field.note,
    });
  }
  return rows;
}

export interface EventTimelineEntry {
  key: string;
  label: string;
  /** ISO timestamp when the value exists; null when RESQNET has no value. */
  at: string | null;
  detail?: string;
}

export function buildEventTimeline(event: DisasterEvent): EventTimelineEntry[] {
  const providerUpdated = providerLastUpdatedAt(event);
  const lastIngested = resqnetLastIngestedAt(event);
  const entries: EventTimelineEntry[] = [
    {
      key: "occurrence",
      label: "Occurred (provider-reported)",
      at: event.occurrence_at,
    },
    {
      key: "provider_first",
      label: "First reported by provider",
      at: null,
      detail:
        "RESQNET stores the latest provider update, not the provider's first publication time.",
    },
    {
      key: "provider_updated",
      label: "Provider last updated",
      at: providerUpdated,
      detail: providerUpdated
        ? undefined
        : "The provider supplied no usable update timestamp.",
    },
    {
      key: "resqnet_first",
      label: "RESQNET first ingested",
      at: event.created_at,
    },
    {
      key: "resqnet_last",
      label: "RESQNET last ingested",
      at: lastIngested,
      detail: lastIngested
        ? undefined
        : "No provenance ingestion timestamp is available.",
    },
  ];

  const available = entries
    .filter((entry) => parseTimestamp(entry.at))
    .sort((left, right) => {
      const leftTime = parseTimestamp(left.at)!.getTime();
      const rightTime = parseTimestamp(right.at)!.getTime();
      return leftTime - rightTime;
    });
  const missing = entries.filter((entry) => !parseTimestamp(entry.at));
  return [...available, ...missing];
}

export function eventReportText(
  event: DisasterEvent,
  reportUrl: string,
): string {
  const primary = primarySource(event);
  const status = event.source_status ?? primary?.source_status ?? null;
  const severity =
    event.source_severity ?? primary?.source_severity ?? null;
  const lines: string[] = [
    "RESQNET-AI disaster record",
    event.title,
    `Hazard: ${event.hazard_label || event.hazard}`,
    `Event ID: ${event.id}`,
  ];
  if (event.description?.trim()) {
    lines.push("", event.description.trim());
  }
  lines.push(
    "",
    `Provider: ${primary?.provider_name ?? "Not supplied"}`,
    `External ID: ${primary?.external_event_id ?? "Not supplied"}`,
    `Provider status: ${status ?? "Not reported by provider"}`,
    `Provider severity: ${severity ?? "Not reported by provider"}`,
    `RESQNET review state: ${VERIFICATION_LABELS[event.verification_status]}`,
    `Freshness: ${FRESHNESS_LABELS[event.freshness]}`,
    `Location: ${event.location.label ?? "Not supplied by provider"}`,
    `Coordinates: ${formatCoordinatesPrecise(
      event.location.latitude,
      event.location.longitude,
    )}`,
  );

  const impact = impactRows(event);
  if (impact.length > 0) {
    lines.push("", "Provider-reported impact:");
    for (const row of impact) {
      lines.push(`${row.label}: ${row.value}`);
    }
  }

  lines.push("", "Timeline (UTC):");
  for (const entry of buildEventTimeline(event)) {
    lines.push(
      entry.at
        ? `${entry.label}: ${formatTimestamp(entry.at)}`
        : `${entry.label}: Not available`,
    );
  }

  const sourceLines: string[] = [];
  for (const source of event.sources) {
    const links = officialSourceLinks(source);
    const link = links.links[0]?.url;
    sourceLines.push(
      `${source.provider_name} (${source.external_event_id})${link ? `: ${link}` : ""}`,
    );
  }
  if (sourceLines.length > 0) {
    lines.push("", "Source records:", ...sourceLines);
  }

  lines.push(
    "",
    `Report link: ${reportUrl}`,
    "",
    "Provider-supplied data. Not a RESQNET verification, risk score, or safety guarantee.",
  );
  return lines.join("\n");
}

export interface EventSharePayload {
  title: string;
  text: string;
  url: string;
}

export interface ShareDependencies {
  share?: (payload: EventSharePayload) => Promise<void>;
  copy: (text: string) => Promise<boolean>;
}

export type ShareOutcome = "shared" | "copied" | "cancelled" | "failed";

function wasCancelled(error: unknown): boolean {
  return (
    typeof error === "object" &&
    error !== null &&
    "name" in error &&
    (error as { name?: unknown }).name === "AbortError"
  );
}

/**
 * Web Share when available; otherwise copy the report text and URL. A user
 * cancelling the native share sheet is not an error and must not overwrite the
 * clipboard without their action.
 */
export async function shareEventRecord(
  payload: EventSharePayload,
  dependencies: ShareDependencies,
): Promise<ShareOutcome> {
  if (dependencies.share) {
    try {
      await dependencies.share(payload);
      return "shared";
    } catch (error) {
      if (wasCancelled(error)) {
        return "cancelled";
      }
    }
  }
  try {
    const copyText = payload.text.includes(payload.url)
      ? payload.text
      : `${payload.text}\n\n${payload.url}`;
    const copied = await dependencies.copy(copyText);
    return copied ? "copied" : "failed";
  } catch {
    return "failed";
  }
}

export async function copyTextToClipboard(text: string): Promise<boolean> {
  if (
    typeof navigator !== "undefined" &&
    navigator.clipboard &&
    typeof navigator.clipboard.writeText === "function"
  ) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fall through to the legacy selection path.
    }
  }
  if (typeof document === "undefined") {
    return false;
  }
  try {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.top = "0";
    area.style.left = "0";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    const copied =
      typeof document.execCommand === "function" &&
      document.execCommand("copy");
    document.body.removeChild(area);
    return copied;
  } catch {
    return false;
  }
}
