/**
 * Pure derivations for the Analytics & Insights workspace.
 *
 * Every value here is computed from records the page actually loaded from the
 * existing events and public-incident endpoints. Nothing is extrapolated,
 * back-filled, or replaced with a sample. Empty buckets inside an observed
 * window are real zero counts; a missing field is reported as missing, never
 * converted to zero or a default category.
 */

import { displayLabel } from "./format";
import { primarySource } from "./eventDetail";
import {
  OBSERVED_LABELS,
  RISK_LABELS,
  VERIFICATION_LABELS,
  categoryLabel,
  type IncidentObservedStatus,
  type IncidentRisk,
  type IncidentVerificationStatus,
  type RecordMode,
} from "./incidentConsole";
import type { PublicIncident } from "./publicIncidents";
import type { DisasterEvent } from "./types";

export type AnalyticsRangePreset =
  | "all"
  | "24h"
  | "7d"
  | "30d"
  | "90d"
  | "365d"
  | "custom";

const HOUR_MS = 60 * 60 * 1000;
const DAY_MS = 24 * HOUR_MS;

const PRESET_SPANS: Record<
  Exclude<AnalyticsRangePreset, "all" | "custom">,
  number
> = {
  "24h": DAY_MS,
  "7d": 7 * DAY_MS,
  "30d": 30 * DAY_MS,
  "90d": 90 * DAY_MS,
  "365d": 365 * DAY_MS,
};

const PRESET_LABELS: Record<
  Exclude<AnalyticsRangePreset, "all" | "custom">,
  string
> = {
  "24h": "Last 24 hours",
  "7d": "Last 7 days",
  "30d": "Last 30 days",
  "90d": "Last 90 days",
  "365d": "Last 365 days",
};

const MONTHS_SHORT = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

export interface TimeWindow {
  preset: AnalyticsRangePreset;
  /** Inclusive lower bound in epoch milliseconds; `null` means unbounded. */
  fromMs: number | null;
  /** Inclusive upper bound in epoch milliseconds; `null` means unbounded. */
  toMs: number | null;
  label: string;
  /** True when a custom range is reversed or unparseable. */
  invalid: boolean;
}

export function utcDateLabel(ms: number): string {
  const date = new Date(ms);
  return `${date.getUTCDate()} ${MONTHS_SHORT[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
}

function parseDateStart(value: string): number | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value.trim());
  if (!match) {
    return null;
  }
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (month < 1 || month > 12 || day < 1 || day > 31) {
    return null;
  }
  const ms = Date.UTC(year, month - 1, day);
  const check = new Date(ms);
  if (
    check.getUTCFullYear() !== year ||
    check.getUTCMonth() !== month - 1 ||
    check.getUTCDate() !== day
  ) {
    return null;
  }
  return ms;
}

function parseDateEnd(value: string): number | null {
  const start = parseDateStart(value);
  return start === null ? null : start + DAY_MS - 1;
}

/** Resolve a preset or custom date range against a caller-supplied clock. */
export function resolveTimeWindow(
  preset: AnalyticsRangePreset,
  customFrom: string,
  customTo: string,
  nowMs: number,
): TimeWindow {
  if (preset === "all") {
    return {
      preset,
      fromMs: null,
      toMs: null,
      label: "All loaded records",
      invalid: false,
    };
  }
  if (preset !== "custom") {
    return {
      preset,
      fromMs: nowMs - PRESET_SPANS[preset],
      toMs: nowMs,
      label: PRESET_LABELS[preset],
      invalid: false,
    };
  }

  const fromMs = parseDateStart(customFrom);
  const toMs = parseDateEnd(customTo);
  if (fromMs === null && toMs === null) {
    return {
      preset: "all",
      fromMs: null,
      toMs: null,
      label: "All loaded records",
      invalid: false,
    };
  }
  if (fromMs !== null && toMs !== null && fromMs > toMs) {
    return {
      preset,
      fromMs,
      toMs,
      label: "Invalid date range",
      invalid: true,
    };
  }

  let label: string;
  if (fromMs !== null && toMs !== null) {
    label = `${utcDateLabel(fromMs)} – ${utcDateLabel(toMs)}`;
  } else if (fromMs !== null) {
    label = `From ${utcDateLabel(fromMs)}`;
  } else {
    label = `Up to ${utcDateLabel(toMs as number)}`;
  }
  return { preset, fromMs, toMs, label, invalid: false };
}

/** True when a timestamp falls inside the inclusive window. */
export function isInTimeWindow(ms: number | null, window: TimeWindow): boolean {
  if (window.invalid || ms === null || !Number.isFinite(ms)) {
    return false;
  }
  if (window.fromMs !== null && ms < window.fromMs) {
    return false;
  }
  if (window.toMs !== null && ms > window.toMs) {
    return false;
  }
  return true;
}

/**
 * Event time used by analytics: provider occurrence time when supplied,
 * otherwise RESQNET's first-detection time. The source is labelled in the page
 * definitions so the chart is never mistaken for occurrence-only data.
 */
export function eventTimeMs(event: DisasterEvent): number | null {
  const value = event.occurrence_at ?? event.first_detected_at;
  if (!value) {
    return null;
  }
  const ms = Date.parse(value);
  return Number.isFinite(ms) ? ms : null;
}

/** Public incident time used by analytics and reports: observed time. */
export function incidentTimeMs(incident: PublicIncident): number | null {
  const ms = Date.parse(incident.observed_at);
  return Number.isFinite(ms) ? ms : null;
}

export const NO_PROVIDER_KEY = "__none__";

export interface EventProviderRef {
  id: string;
  label: string;
}

export function eventProviders(event: DisasterEvent): EventProviderRef[] {
  const seen = new Set<string>();
  const providers: EventProviderRef[] = [];
  for (const source of event.sources) {
    if (!source.provider_id || seen.has(source.provider_id)) {
      continue;
    }
    seen.add(source.provider_id);
    providers.push({
      id: source.provider_id,
      label: source.provider_name || source.provider_id,
    });
  }
  return providers;
}

export interface AnalyticsEventFilters {
  window: TimeWindow;
  /** Hazard taxonomy id, or `"all"`. */
  hazard: string;
  /** Provider id, `"all"`, or `NO_PROVIDER_KEY`. */
  provider: string;
}

/** Official events only. Public incidents are never mixed into this list. */
export function filterAnalyticsEvents(
  events: DisasterEvent[],
  filters: AnalyticsEventFilters,
): DisasterEvent[] {
  return events.filter((event) => {
    if (!isInTimeWindow(eventTimeMs(event), filters.window)) {
      return false;
    }
    if (filters.hazard !== "all" && event.hazard !== filters.hazard) {
      return false;
    }
    if (filters.provider !== "all") {
      const providers = eventProviders(event);
      if (filters.provider === NO_PROVIDER_KEY) {
        if (providers.length > 0) {
          return false;
        }
      } else if (!providers.some((provider) => provider.id === filters.provider)) {
        return false;
      }
    }
    return true;
  });
}

/** Public incidents only, filtered by observed time. */
export function filterAnalyticsIncidents(
  incidents: PublicIncident[],
  window: TimeWindow,
): PublicIncident[] {
  return incidents.filter((incident) =>
    isInTimeWindow(incidentTimeMs(incident), window),
  );
}

export interface DistributionEntry {
  key: string;
  label: string;
  count: number;
  /** `count / denominator`; 0 when the denominator is 0. */
  share: number;
}

interface CounterEntry {
  label: string;
  count: number;
}

function counterToDistribution(
  counter: Map<string, CounterEntry>,
  denominator: number,
): DistributionEntry[] {
  return [...counter.entries()]
    .map(([key, entry]) => ({
      key,
      label: entry.label,
      count: entry.count,
      share: denominator > 0 ? entry.count / denominator : 0,
    }))
    .sort((left, right) => {
      if (left.count !== right.count) {
        return right.count - left.count;
      }
      return left.label.localeCompare(right.label);
    });
}

function bumpCounter(
  counter: Map<string, CounterEntry>,
  key: string,
  label: string,
): void {
  const existing = counter.get(key);
  if (existing) {
    existing.count += 1;
  } else {
    counter.set(key, { label, count: 1 });
  }
}

export function sumDistribution(entries: DistributionEntry[]): number {
  return entries.reduce((total, entry) => total + entry.count, 0);
}

/** Sum of `share` values, rounded only for display comparisons. */
export function sumShares(entries: DistributionEntry[]): number {
  return Math.round(entries.reduce((total, entry) => total + entry.share, 0) * 1e6) / 1e6;
}

export function hazardDistribution(
  events: DisasterEvent[],
): DistributionEntry[] {
  const counter = new Map<string, CounterEntry>();
  for (const event of events) {
    bumpCounter(
      counter,
      event.hazard,
      event.hazard_label || displayLabel(event.hazard),
    );
  }
  return counterToDistribution(counter, events.length);
}

/**
 * One count per event per distinct provider. An event carried by two providers
 * counts once in each row, so row counts can exceed the number of events; the
 * page states this definition next to the chart.
 */
export function providerDistribution(
  events: DisasterEvent[],
): DistributionEntry[] {
  const counter = new Map<string, CounterEntry>();
  for (const event of events) {
    const providers = eventProviders(event);
    if (providers.length === 0) {
      bumpCounter(counter, NO_PROVIDER_KEY, "Provider not supplied");
      continue;
    }
    for (const provider of providers) {
      bumpCounter(counter, provider.id, provider.label);
    }
  }
  return counterToDistribution(counter, events.length);
}

const NOT_REPORTED_KEY = "not_reported";

/**
 * Provider severity values. Matching is case-insensitive so `Red` and `red`
 * collapse into one row while the first supplied spelling is shown.
 */
export function severityDistribution(
  events: DisasterEvent[],
): DistributionEntry[] {
  const counter = new Map<string, CounterEntry>();
  for (const event of events) {
    const raw =
      event.source_severity ?? primarySource(event)?.source_severity ?? null;
    const trimmed = raw?.trim();
    if (!trimmed) {
      bumpCounter(counter, NOT_REPORTED_KEY, "Not reported");
      continue;
    }
    bumpCounter(counter, trimmed.toLowerCase(), trimmed);
  }
  return counterToDistribution(counter, events.length);
}

export type CoordinateQuadrant = "NE" | "NW" | "SE" | "SW";

export const QUADRANT_LABELS: Record<CoordinateQuadrant, string> = {
  NE: "NE quadrant",
  NW: "NW quadrant",
  SE: "SE quadrant",
  SW: "SW quadrant",
};

export function coordinateQuadrant(
  event: DisasterEvent,
): CoordinateQuadrant | null {
  const latitude = event.location.latitude;
  const longitude = event.location.longitude;
  if (
    typeof latitude !== "number" ||
    typeof longitude !== "number" ||
    !Number.isFinite(latitude) ||
    !Number.isFinite(longitude)
  ) {
    return null;
  }
  const north = latitude >= 0;
  const east = longitude >= 0;
  if (north && east) return "NE";
  if (north && !east) return "NW";
  if (!north && east) return "SE";
  return "SW";
}

/**
 * Coarse quadrants split at the equator and prime meridian. They are a
 * coordinate-derived grouping, not geographic regions or hazard footprints.
 */
export function quadrantDistribution(
  events: DisasterEvent[],
): DistributionEntry[] {
  const counter = new Map<string, CounterEntry>();
  for (const event of events) {
    const quadrant = coordinateQuadrant(event);
    if (quadrant) {
      bumpCounter(counter, quadrant, QUADRANT_LABELS[quadrant]);
    } else {
      bumpCounter(counter, NOT_REPORTED_KEY, "Coordinates not reported");
    }
  }
  return counterToDistribution(counter, events.length);
}

export function freshnessDistribution(
  events: DisasterEvent[],
): DistributionEntry[] {
  const counter = new Map<string, CounterEntry>();
  const labels: Record<string, string> = {
    current: "Current",
    stale: "Stale",
    unknown: "Unknown",
  };
  for (const key of ["current", "stale", "unknown"]) {
    counter.set(key, { label: labels[key], count: 0 });
  }
  for (const event of events) {
    const key = event.freshness in labels ? event.freshness : "unknown";
    bumpCounter(counter, key, labels[key]);
  }
  return counterToDistribution(counter, events.length);
}

const EVENT_VERIFICATION_ORDER = [
  "verified",
  "corroborated",
  "under_review",
  "unverified",
  "rejected",
  "unknown",
] as const;

const EVENT_VERIFICATION_LABELS: Record<string, string> = {
  verified: "Verified",
  corroborated: "Corroborated",
  under_review: "Under review",
  unverified: "Unverified",
  rejected: "Rejected",
  unknown: "Unknown",
};

export function eventVerificationDistribution(
  events: DisasterEvent[],
): DistributionEntry[] {
  const counter = new Map<string, CounterEntry>();
  for (const key of EVENT_VERIFICATION_ORDER) {
    counter.set(key, { label: EVENT_VERIFICATION_LABELS[key], count: 0 });
  }
  for (const event of events) {
    const key = EVENT_VERIFICATION_ORDER.includes(
      event.verification_status as (typeof EVENT_VERIFICATION_ORDER)[number],
    )
      ? event.verification_status
      : "unknown";
    bumpCounter(counter, key, EVENT_VERIFICATION_LABELS[key]);
  }
  return counterToDistribution(counter, events.length);
}

/* ------------------------------------------------------------------ */
/* Operational incidents (public projection only)                      */
/* ------------------------------------------------------------------ */

export function incidentCategoryDistribution(
  incidents: PublicIncident[],
): DistributionEntry[] {
  const counter = new Map<string, CounterEntry>();
  for (const incident of incidents) {
    bumpCounter(
      counter,
      incident.category,
      categoryLabel(incident.category),
    );
  }
  return counterToDistribution(counter, incidents.length);
}

const PUBLIC_VERIFICATION_ORDER = [
  "unverified",
  "under_review",
  "corroborated",
  "verified",
] as const;

export function incidentVerificationDistribution(
  incidents: PublicIncident[],
): DistributionEntry[] {
  const counter = new Map<string, CounterEntry>();
  for (const key of PUBLIC_VERIFICATION_ORDER) {
    counter.set(key, { label: VERIFICATION_LABELS[key], count: 0 });
  }
  for (const incident of incidents) {
    const key = incident.verification_status;
    if (PUBLIC_VERIFICATION_ORDER.includes(key)) {
      bumpCounter(counter, key, VERIFICATION_LABELS[key]);
    }
  }
  return counterToDistribution(counter, incidents.length);
}

const RISK_ORDER: readonly IncidentRisk[] = [
  "high",
  "elevated",
  "lower",
  "unknown",
];

export function incidentRiskDistribution(
  incidents: PublicIncident[],
): DistributionEntry[] {
  const counter = new Map<string, CounterEntry>();
  for (const key of RISK_ORDER) {
    counter.set(key, { label: RISK_LABELS[key], count: 0 });
  }
  for (const incident of incidents) {
    const key = RISK_ORDER.includes(incident.estimated_risk)
      ? incident.estimated_risk
      : "unknown";
    bumpCounter(counter, key, RISK_LABELS[key]);
  }
  return counterToDistribution(counter, incidents.length);
}

const OBSERVED_ORDER: readonly IncidentObservedStatus[] = [
  "reported",
  "triaged",
  "active",
  "resolved",
];

export function incidentObservedDistribution(
  incidents: PublicIncident[],
): DistributionEntry[] {
  const counter = new Map<string, CounterEntry>();
  for (const key of OBSERVED_ORDER) {
    counter.set(key, { label: OBSERVED_LABELS[key], count: 0 });
  }
  for (const incident of incidents) {
    const key = OBSERVED_ORDER.includes(incident.observed_status)
      ? incident.observed_status
      : "reported";
    bumpCounter(counter, key, OBSERVED_LABELS[key]);
  }
  return counterToDistribution(counter, incidents.length);
}

const MODE_LABELS: Record<RecordMode, string> = {
  operational: "Operational",
  demo: "Demo fixture",
};

export function incidentModeDistribution(
  incidents: PublicIncident[],
): DistributionEntry[] {
  const counter = new Map<string, CounterEntry>();
  for (const key of ["operational", "demo"] as const) {
    counter.set(key, { label: MODE_LABELS[key], count: 0 });
  }
  for (const incident of incidents) {
    const key: RecordMode =
      incident.data_classification === "demo" ? "demo" : "operational";
    bumpCounter(counter, key, MODE_LABELS[key]);
  }
  return counterToDistribution(counter, incidents.length);
}

/* ------------------------------------------------------------------ */
/* Time trend                                                          */
/* ------------------------------------------------------------------ */

export type TrendGranularity = "day" | "week" | "month" | "year";

export interface TrendBucket {
  key: string;
  label: string;
  startMs: number;
  count: number;
}

export interface TrendResult {
  granularity: TrendGranularity;
  buckets: TrendBucket[];
  /** Events with no parseable time; never bucketed into an arbitrary point. */
  undated: number;
  fromMs: number | null;
  toMs: number | null;
}

function startOfUtcDay(ms: number): number {
  const date = new Date(ms);
  return Date.UTC(
    date.getUTCFullYear(),
    date.getUTCMonth(),
    date.getUTCDate(),
  );
}

function startOfUtcWeek(ms: number): number {
  const dayStart = startOfUtcDay(ms);
  const weekday = new Date(dayStart).getUTCDay();
  const offset = (weekday + 6) % 7;
  return dayStart - offset * DAY_MS;
}

function startOfUtcMonth(ms: number): number {
  const date = new Date(ms);
  return Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), 1);
}

function startOfUtcYear(ms: number): number {
  return Date.UTC(new Date(ms).getUTCFullYear(), 0, 1);
}

function bucketStart(ms: number, granularity: TrendGranularity): number {
  switch (granularity) {
    case "day":
      return startOfUtcDay(ms);
    case "week":
      return startOfUtcWeek(ms);
    case "month":
      return startOfUtcMonth(ms);
    case "year":
      return startOfUtcYear(ms);
  }
}

function bucketKey(ms: number, granularity: TrendGranularity): string {
  if (granularity === "year") {
    return String(new Date(ms).getUTCFullYear());
  }
  if (granularity === "month") {
    const date = new Date(ms);
    return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, "0")}`;
  }
  return new Date(bucketStart(ms, granularity)).toISOString().slice(0, 10);
}

function bucketLabel(ms: number, granularity: TrendGranularity): string {
  if (granularity === "year") {
    return String(new Date(ms).getUTCFullYear());
  }
  if (granularity === "month") {
    const date = new Date(ms);
    return `${MONTHS_SHORT[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
  }
  return utcDateLabel(ms);
}

function nextBucket(ms: number, granularity: TrendGranularity): number {
  switch (granularity) {
    case "day":
      return ms + DAY_MS;
    case "week":
      return ms + 7 * DAY_MS;
    case "month": {
      const date = new Date(ms);
      return Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 1);
    }
    case "year": {
      const date = new Date(ms);
      return Date.UTC(date.getUTCFullYear() + 1, 0, 1);
    }
  }
}

export function chooseTrendGranularity(spanMs: number): TrendGranularity {
  if (spanMs <= 62 * DAY_MS) {
    return "day";
  }
  if (spanMs <= 800 * DAY_MS) {
    return "week";
  }
  if (spanMs <= 7300 * DAY_MS) {
    return "month";
  }
  return "year";
}

/**
 * Bucket official events by event time. When the window is unbounded the
 * observed span is the minimum/maximum event time, so no bucket precedes the
 * first loaded record or follows the last. Zero-count buckets inside that span
 * are real: no loaded record has an event time in them.
 */
export function buildEventTrend(
  events: DisasterEvent[],
  window: TimeWindow,
): TrendResult {
  const timed: number[] = [];
  let undated = 0;
  for (const event of events) {
    const ms = eventTimeMs(event);
    if (ms === null) {
      undated += 1;
    } else if (isInTimeWindow(ms, window)) {
      timed.push(ms);
    }
  }
  if (timed.length === 0) {
    return {
      granularity: "month",
      buckets: [],
      undated,
      fromMs: null,
      toMs: null,
    };
  }
  const fromMs = window.fromMs ?? Math.min(...timed);
  const toMs = window.toMs ?? Math.max(...timed);
  const granularity = chooseTrendGranularity(toMs - fromMs);
  const buckets: TrendBucket[] = [];
  const indexByKey = new Map<string, number>();
  let cursor = bucketStart(fromMs, granularity);
  // The span-based granularity keeps this loop bounded. The guard prevents a
  // malformed range from producing an unbounded series.
  while (cursor <= toMs && buckets.length < 400) {
    const key = bucketKey(cursor, granularity);
    indexByKey.set(key, buckets.length);
    buckets.push({
      key,
      label: bucketLabel(cursor, granularity),
      startMs: cursor,
      count: 0,
    });
    cursor = nextBucket(cursor, granularity);
  }
  for (const ms of timed) {
    const index = indexByKey.get(bucketKey(ms, granularity));
    if (index !== undefined) {
      buckets[index].count += 1;
    }
  }
  return { granularity, buckets, undated, fromMs, toMs };
}

/* ------------------------------------------------------------------ */
/* Coverage summaries and definitions                                  */
/* ------------------------------------------------------------------ */

export interface EventAnalyticsSummary {
  total: number;
  withCoordinates: number;
  withoutCoordinates: number;
  providerCount: number;
  hazardCount: number;
  current: number;
  stale: number;
  unknown: number;
}

export function summarizeAnalyticsEvents(
  events: DisasterEvent[],
): EventAnalyticsSummary {
  const providers = new Set<string>();
  const hazards = new Set<string>();
  let withCoordinates = 0;
  let current = 0;
  let stale = 0;
  let unknown = 0;
  for (const event of events) {
    for (const provider of eventProviders(event)) {
      providers.add(provider.id);
    }
    hazards.add(event.hazard);
    if (coordinateQuadrant(event) !== null) {
      withCoordinates += 1;
    }
    if (event.freshness === "current") {
      current += 1;
    } else if (event.freshness === "stale") {
      stale += 1;
    } else {
      unknown += 1;
    }
  }
  return {
    total: events.length,
    withCoordinates,
    withoutCoordinates: events.length - withCoordinates,
    providerCount: providers.size,
    hazardCount: hazards.size,
    current,
    stale,
    unknown,
  };
}

export interface IncidentAnalyticsSummary {
  total: number;
  operational: number;
  demo: number;
  active: number;
  awaitingReview: number;
  withCoordinates: number;
}

export function summarizeAnalyticsIncidents(
  incidents: PublicIncident[],
): IncidentAnalyticsSummary {
  let operational = 0;
  let demo = 0;
  let active = 0;
  let awaitingReview = 0;
  let withCoordinates = 0;
  for (const incident of incidents) {
    if (incident.data_classification === "demo") {
      demo += 1;
    } else {
      operational += 1;
    }
    if (incident.observed_status === "active") {
      active += 1;
    }
    if (
      incident.verification_status === "unverified" ||
      incident.verification_status === "under_review"
    ) {
      awaitingReview += 1;
    }
    if (
      typeof incident.location.latitude === "number" &&
      typeof incident.location.longitude === "number"
    ) {
      withCoordinates += 1;
    }
  }
  return {
    total: incidents.length,
    operational,
    demo,
    active,
    awaitingReview,
    withCoordinates,
  };
}

export interface AnalyticsDefinition {
  id: string;
  label: string;
  definition: string;
}

export const ANALYTICS_DEFINITIONS: AnalyticsDefinition[] = [
  {
    id: "event-hazard",
    label: "Official events by hazard",
    definition:
      "Counts each loaded official event once, grouped by the backend hazard category. The denominator is the number of filtered official events.",
  },
  {
    id: "event-provider",
    label: "Official events by provider",
    definition:
      "Counts each loaded official event once per distinct provider attached to it. An event carried by two providers appears in both rows, so row counts can exceed the event denominator.",
  },
  {
    id: "event-severity",
    label: "Provider severity distribution",
    definition:
      "Groups events by the provider severity value (event-level value first, then primary source). Case variants are merged; missing values stay in a 'Not reported' row.",
  },
  {
    id: "event-quadrant",
    label: "Coordinates by quadrant",
    definition:
      "Splits the equator at 0° latitude and the prime meridian at 0° longitude. Quadrants are coordinate groupings, not regions or hazard footprints. Records without usable coordinates are counted separately.",
  },
  {
    id: "event-trend",
    label: "Event-time trend",
    definition:
      "Buckets official events by provider occurrence time, falling back to RESQNET first-detection time only when occurrence time is absent. Zero-count buckets inside the observed span mean no loaded record has an event time in that interval.",
  },
  {
    id: "incident-category",
    label: "Public incidents by category",
    definition:
      "Counts each loaded record from the privacy-reduced public incident feed once by its backend category. Official events and public incidents are never combined in one chart.",
  },
  {
    id: "incident-verification",
    label: "Public incidents by review state",
    definition:
      "Counts the public review state supplied by the backend. Rejected records are excluded from the public projection by the API, so they never appear here.",
  },
  {
    id: "incident-risk",
    label: "Public incidents by estimated risk",
    definition:
      "Counts the incident's estimated-risk label. This is an incident field, not a RESQNET flood score or a safety statement.",
  },
  {
    id: "freshness",
    label: "Official event freshness",
    definition:
      "Counts the backend freshness field on each loaded event. Freshness describes the provider timestamp relative to the backend policy; it is not an activity or safety claim.",
  },
];
