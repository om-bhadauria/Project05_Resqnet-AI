/**
 * Pure helpers for the official disaster-event feed.
 *
 * Official events are provider-reported observations or alerts. Nothing here
 * verifies an event, creates an operational incident, or turns a missing
 * severity into a number. All ordering is a deterministic triage aid.
 */

import { projectMercator, unprojectMercator } from "./rescueState.ts";
import type { DisasterEvent, EventSource } from "./types";

export type SeverityBand = "critical" | "high" | "moderate" | "low" | "unknown";

export const SEVERITY_BANDS: { id: SeverityBand; label: string }[] = [
  { id: "critical", label: "Critical" },
  { id: "high", label: "High" },
  { id: "moderate", label: "Moderate" },
  { id: "low", label: "Low" },
  { id: "unknown", label: "Not available" },
];

const SEVERITY_RANK: Record<SeverityBand, number> = {
  unknown: 0,
  low: 1,
  moderate: 2,
  high: 3,
  critical: 4,
};

export interface EventSeverity {
  band: SeverityBand;
  label: string;
  value: number | null;
  unit: string | null;
  basis: string;
}

export interface EventFilters {
  provider: string;
  hazard: string;
  severity: string;
  from: string;
  to: string;
  query: string;
}

export const EMPTY_FILTERS: EventFilters = {
  provider: "all",
  hazard: "all",
  severity: "all",
  from: "",
  to: "",
  query: "",
};

export function hasActiveFilters(filters: EventFilters): boolean {
  return (
    filters.provider !== "all" ||
    filters.hazard !== "all" ||
    filters.severity !== "all" ||
    filters.from !== "" ||
    filters.to !== "" ||
    filters.query.trim() !== ""
  );
}

export function primarySource(event: DisasterEvent): EventSource | null {
  return (
    event.sources.find((source) => source.is_primary) ??
    event.sources[0] ??
    null
  );
}

export function primaryProviderId(event: DisasterEvent): string {
  return primarySource(event)?.provider_id ?? "unknown";
}

export function primaryProviderName(event: DisasterEvent): string {
  return primarySource(event)?.provider_name ?? "Provider not listed";
}

export function formatProviderName(providerIdOrName: string): string {
  const normalized = (providerIdOrName || "").trim().toLowerCase();
  if (normalized === "eonet" || normalized.includes("eonet")) {
    return "NASA EONET";
  }
  if (normalized === "usgs" || normalized.includes("usgs")) {
    return "USGS";
  }
  if (normalized === "gdacs" || normalized.includes("gdacs")) {
    return "GDACS";
  }
  return providerIdOrName || "Provider not listed";
}

export function eventTime(event: DisasterEvent): string | null {
  const candidates = [
    event.occurrence_at,
    event.first_detected_at,
    event.created_at,
    event.updated_at,
  ];
  for (const value of candidates) {
    if (value && !Number.isNaN(Date.parse(value))) return value;
  }
  return null;
}

export function eventTimeMs(event: DisasterEvent): number | null {
  const value = eventTime(event);
  if (!value) return null;
  const parsed = Date.parse(value);
  return Number.isNaN(parsed) ? null : parsed;
}

function numericAttribute(
  source: EventSource | null,
  key: string,
): number | null {
  const value = source?.attributes?.[key];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function textAttribute(source: EventSource | null, key: string): string | null {
  const value = source?.attributes?.[key];
  return typeof value === "string" && value.trim() !== "" ? value : null;
}

function bandFromThresholds(
  value: number,
  critical: number,
  high: number,
  moderate: number,
): SeverityBand {
  if (value >= critical) return "critical";
  if (value >= high) return "high";
  if (value >= moderate) return "moderate";
  return "low";
}

function genericSeverity(raw: string | null): SeverityBand {
  if (!raw) return "unknown";
  const value = raw.trim().toLowerCase();
  if (!value) return "unknown";
  if (/(red|extreme|critical|severe|catastroph)/.test(value)) return "critical";
  if (/(orange|high|major)/.test(value)) return "high";
  if (/(yellow|green|moderate|medium)/.test(value)) return "moderate";
  if (/(low|minor|small)/.test(value)) return "low";
  return "unknown";
}

/**
 * Derive a display severity from the provider's own scale. Derived bands are
 * disclosed as derived; a provider value that has no comparable scale stays
 * "not available" instead of being mapped to a made-up intensity.
 */
export function severityFor(event: DisasterEvent): EventSeverity {
  const source = primarySource(event);
  const provider = source?.provider_id ?? "";

  if (provider === "usgs") {
    const magnitude = numericAttribute(source, "magnitude");
    if (magnitude === null) {
      return {
        band: "unknown",
        label: "Magnitude not provided",
        value: null,
        unit: null,
        basis: "USGS magnitude is missing",
      };
    }
    return {
      band: bandFromThresholds(magnitude, 7, 6, 4.5),
      label: "M " + magnitude.toFixed(1),
      value: magnitude,
      unit: "magnitude",
      basis: "Derived from USGS magnitude (≥7 critical, ≥6 high, ≥4.5 moderate)",
    };
  }

  if (provider === "gdacs") {
    const alertLevel = textAttribute(source, "alert_level");
    if (!alertLevel) {
      return {
        band: "unknown",
        label: "Alert level not provided",
        value: null,
        unit: null,
        basis: "GDACS alert level is missing",
      };
    }
    const normalized = alertLevel.toLowerCase();
    const band: SeverityBand =
      normalized === "red"
        ? "critical"
        : normalized === "orange"
          ? "high"
          : normalized === "green"
            ? "moderate"
            : genericSeverity(alertLevel);
    return {
      band,
      label: alertLevel + " alert",
      value: band === "unknown" ? null : SEVERITY_RANK[band],
      unit: null,
      basis: "GDACS alert level (Red critical, Orange high, Green moderate)",
    };
  }

  if (provider === "eonet") {
    const magnitude = numericAttribute(source, "magnitude_value");
    const unit = textAttribute(source, "magnitude_unit");
    if (magnitude === null || !unit) {
      return {
        band: "unknown",
        label: "Severity not provided",
        value: null,
        unit: null,
        basis: "NASA EONET magnitude is missing",
      };
    }
    const normalizedUnit = unit.trim().toLowerCase();
    if (normalizedUnit === "kts") {
      return {
        band: bandFromThresholds(magnitude, 96, 64, 34),
        label: magnitude + " kts",
        value: magnitude,
        unit,
        basis: "Derived from EONET wind speed (≥96 critical, ≥64 high, ≥34 moderate)",
      };
    }
    if (normalizedUnit === "km/h") {
      return {
        band: bandFromThresholds(magnitude, 178, 119, 63),
        label: magnitude + " km/h",
        value: magnitude,
        unit,
        basis: "Derived from EONET wind speed (≥178 critical, ≥119 high, ≥63 moderate)",
      };
    }
    if (normalizedUnit === "m/s") {
      return {
        band: bandFromThresholds(magnitude, 50, 33, 18),
        label: magnitude + " m/s",
        value: magnitude,
        unit,
        basis: "Derived from EONET wind speed (≥50 critical, ≥33 high, ≥18 moderate)",
      };
    }
    return {
      band: "unknown",
      label: magnitude + " " + unit,
      value: magnitude,
      unit,
      basis:
        "Provider reports " +
        unit +
        ", which is not a comparable severity scale. No band is inferred.",
    };
  }

  const fallback = event.source_severity ?? source?.source_severity ?? null;
  if (fallback) {
    return {
      band: genericSeverity(fallback),
      label: fallback,
      value: null,
      unit: null,
      basis: "Mapped from the provider severity label",
    };
  }
  return {
    band: "unknown",
    label: "Severity not provided",
    value: null,
    unit: null,
    basis: "No provider severity field",
  };
}

export function severityRank(band: SeverityBand): number {
  return SEVERITY_RANK[band];
}

export function highestSeverity(events: DisasterEvent[]): SeverityBand {
  let highest: SeverityBand = "unknown";
  for (const event of events) {
    const band = severityFor(event).band;
    if (SEVERITY_RANK[band] > SEVERITY_RANK[highest]) {
      highest = band;
    }
  }
  return highest;
}

function searchableText(event: DisasterEvent): string {
  const source = primarySource(event);
  const attributes = source?.attributes ?? {};
  const parts: (string | null | undefined)[] = [
    event.title,
    event.description,
    event.hazard,
    event.hazard_label,
    event.location.label,
    event.source_status,
    event.source_severity,
    source?.provider_id,
    source?.provider_name,
    source?.external_event_id,
    source?.source_severity,
    source?.source_status,
    source?.attribution,
    typeof attributes.place === "string" ? attributes.place : null,
    typeof attributes.country === "string" ? attributes.country : null,
    typeof attributes.iso3 === "string" ? attributes.iso3 : null,
    typeof attributes.alert_level === "string" ? attributes.alert_level : null,
    typeof attributes.severity_text === "string"
      ? attributes.severity_text
      : null,
    typeof attributes.category_title === "string"
      ? attributes.category_title
      : null,
    typeof attributes.primary_source_id === "string"
      ? attributes.primary_source_id
      : null,
  ];
  return parts.filter(Boolean).join(" ").toLowerCase();
}

export interface FilterOptions {
  providers: { id: string; name: string; count: number }[];
  hazards: { id: string; label: string; count: number }[];
}

export function buildFilterOptions(events: DisasterEvent[]): FilterOptions {
  const providers = new Map<string, { id: string; name: string; count: number }>();
  const hazards = new Map<string, { id: string; label: string; count: number }>();
  for (const event of events) {
    const source = primarySource(event);
    if (source) {
      const existing = providers.get(source.provider_id);
      if (existing) {
        existing.count += 1;
      } else {
        providers.set(source.provider_id, {
          id: source.provider_id,
          name: source.provider_name,
          count: 1,
        });
      }
    }
    const hazard = hazards.get(event.hazard);
    if (hazard) {
      hazard.count += 1;
    } else {
      hazards.set(event.hazard, {
        id: event.hazard,
        label: event.hazard_label || event.hazard,
        count: 1,
      });
    }
  }
  return {
    providers: [...providers.values()].sort(
      (a, b) => b.count - a.count || a.name.localeCompare(b.name),
    ),
    hazards: [...hazards.values()].sort(
      (a, b) => b.count - a.count || a.label.localeCompare(b.label),
    ),
  };
}

function parseDay(value: string, endOfDay: boolean): number | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const time = endOfDay ? "T23:59:59.999Z" : "T00:00:00.000Z";
  const parsed = Date.parse(value + time);
  return Number.isNaN(parsed) ? null : parsed;
}

export function filterEvents(
  events: DisasterEvent[],
  filters: EventFilters,
): DisasterEvent[] {
  const query = filters.query.trim().toLowerCase();
  const tokens = query ? query.split(/\s+/).filter(Boolean) : [];
  const from = parseDay(filters.from, false);
  const to = parseDay(filters.to, true);
  const dateFilterActive = from !== null || to !== null;

  return events.filter((event) => {
    if (
      filters.provider !== "all" &&
      !event.sources.some((source) => source.provider_id === filters.provider)
    ) {
      return false;
    }
    if (filters.hazard !== "all" && event.hazard !== filters.hazard) {
      return false;
    }
    if (
      filters.severity !== "all" &&
      severityFor(event).band !== filters.severity
    ) {
      return false;
    }
    if (dateFilterActive) {
      const time = eventTimeMs(event);
      if (time === null) return false;
      if (from !== null && time < from) return false;
      if (to !== null && time > to) return false;
    }
    if (tokens.length > 0) {
      const text = searchableText(event);
      if (!tokens.every((token) => text.includes(token))) return false;
    }
    return true;
  });
}

export interface ProviderSummary {
  providerId: string;
  providerName: string;
  count: number;
  current: number;
  stale: number;
  missingCoordinates: number;
}

export function providerSummaries(events: DisasterEvent[]): ProviderSummary[] {
  const summaries = new Map<string, ProviderSummary>();
  for (const event of events) {
    const source = primarySource(event);
    const id = source?.provider_id ?? "unknown";
    const summary = summaries.get(id) ?? {
      providerId: id,
      providerName: source?.provider_name ?? "Provider not listed",
      count: 0,
      current: 0,
      stale: 0,
      missingCoordinates: 0,
    };
    summary.count += 1;
    if (event.freshness === "current") summary.current += 1;
    if (event.freshness === "stale") summary.stale += 1;
    if (event.location.latitude === null || event.location.longitude === null) {
      summary.missingCoordinates += 1;
    }
    summaries.set(id, summary);
  }
  return [...summaries.values()].sort(
    (a, b) => b.count - a.count || a.providerId.localeCompare(b.providerId),
  );
}

export interface FreshnessSummary {
  current: number;
  stale: number;
  unknown: number;
  latestSourceUpdateAt: string | null;
}

export function freshnessSummary(events: DisasterEvent[]): FreshnessSummary {
  const summary: FreshnessSummary = {
    current: 0,
    stale: 0,
    unknown: 0,
    latestSourceUpdateAt: null,
  };
  let latest = Number.NEGATIVE_INFINITY;
  for (const event of events) {
    if (event.freshness === "current") summary.current += 1;
    else if (event.freshness === "stale") summary.stale += 1;
    else summary.unknown += 1;
    for (const source of event.sources) {
      const stamp = source.retrieved_at ?? source.ingested_at;
      if (!stamp) continue;
      const parsed = Date.parse(stamp);
      if (!Number.isNaN(parsed) && parsed > latest) {
        latest = parsed;
        summary.latestSourceUpdateAt = stamp;
      }
    }
  }
  return summary;
}

const HAZARD_WEIGHTS: Record<string, number> = {
  tsunami: 14,
  cyclone: 12,
  flood: 10,
  volcanic_activity: 10,
  wildfire: 8,
  severe_storm: 8,
  extreme_weather: 8,
  landslide: 7,
  earthquake: 6,
  drought: 4,
};

/**
 * Client-side triage ordering for official events. Provider data is not a
 * validated severity model, so the score is disclosed as a deterministic aid.
 */
export function eventPriorityScore(
  event: DisasterEvent,
  now = Date.now(),
): number {
  const bandScore = { critical: 60, high: 45, moderate: 25, low: 10, unknown: 5 }[
    severityFor(event).band
  ];
  const hazardScore = HAZARD_WEIGHTS[event.hazard] ?? 1;
  const freshnessScore = event.freshness === "current" ? 12 : 0;
  const time = eventTimeMs(event);
  const recencyScore =
    time === null
      ? 0
      : now - time <= 86_400_000
        ? 10
        : now - time <= 259_200_000
          ? 6
          : now - time <= 604_800_000
            ? 3
            : 0;
  const coordinatePenalty =
    event.location.latitude === null || event.location.longitude === null ? 5 : 0;
  const duplicatePenalty =
    event.duplicate?.status === "suspected"
      ? 6
      : event.duplicate?.status === "confirmed"
        ? 20
        : 0;
  return (
    bandScore +
    hazardScore +
    freshnessScore +
    recencyScore -
    coordinatePenalty -
    duplicatePenalty
  );
}

export function prioritizeOfficialEvents(
  events: DisasterEvent[],
  now = Date.now(),
): DisasterEvent[] {
  return [...events].sort((a, b) => {
    const score =
      eventPriorityScore(b, now) - eventPriorityScore(a, now);
    if (score !== 0) return score;
    const time = (eventTimeMs(b) ?? 0) - (eventTimeMs(a) ?? 0);
    if (time !== 0) return time;
    return a.id.localeCompare(b.id);
  });
}

export interface Clusterable {
  id: string;
  latitude: number;
  longitude: number;
}

export interface PointCluster<T extends Clusterable> {
  key: string;
  latitude: number;
  longitude: number;
  items: T[];
}

/**
 * Grid clustering in screen pixels for the current Web Mercator zoom. The
 * cluster position is the unprojected mean of member pixel coordinates, so no
 * marker receives a fabricated location.
 */
export function clusterPoints<T extends Clusterable>(
  points: T[],
  zoom: number,
  cellPx = 56,
): PointCluster<T>[] {
  const cells = new Map<
    string,
    { x: number; y: number; items: T[] }
  >();
  for (const point of points) {
    const projected = projectMercator(
      point.latitude,
      point.longitude,
      zoom,
    );
    const gx = Math.floor(projected.x / cellPx);
    const gy = Math.floor(projected.y / cellPx);
    const key = gx + ":" + gy;
    const cell = cells.get(key) ?? { x: 0, y: 0, items: [] };
    cell.x += projected.x;
    cell.y += projected.y;
    cell.items.push(point);
    cells.set(key, cell);
  }
  return [...cells.entries()]
    .map(([key, cell]) => {
      const center = unprojectMercator(
        cell.x / cell.items.length,
        cell.y / cell.items.length,
        zoom,
      );
      return {
        key: zoom + "/" + key,
        latitude: center.latitude,
        longitude: center.longitude,
        items: cell.items,
      };
    })
    .sort((a, b) => b.items.length - a.items.length || a.key.localeCompare(b.key));
}

export function eventProviders(event: DisasterEvent): string[] {
  return [...new Set(event.sources.map((source) => source.provider_id))];
}
