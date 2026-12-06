/**
 * Pure derivations for every page: freshness summaries, filters, sorting,
 * bounded pagination, and map marker eligibility. Keeping this out of React
 * makes it testable and prevents the UI from inventing statistics.
 */

import { hasCoordinates, parseTimestamp } from "./format";
import { providerSeverity } from "./hazards";
import type { GeoBounds } from "./regions";
import type {
  DataSourceRecord,
  DisasterEvent,
  EventFreshness,
  EventSourceRecord,
  HazardDefinition,
  SourceAvailabilityStatus,
} from "./types";

export const EVENTS_PAGE_SIZE = 12;
/**
 * Safety cap for the map renderer. The global snapshot loads at most 600
 * records and a regional bbox query at most 200, so the cap is not expected to
 * hide data today; if it ever does, the map states how many records it hid.
 */
export const MAP_MARKER_LIMIT = 1000;

export interface FreshnessSummary {
  total: number;
  current: number;
  stale: number;
  unknown: number;
}

export function summarizeFreshness(events: DisasterEvent[]): FreshnessSummary {
  const summary: FreshnessSummary = {
    total: events.length,
    current: 0,
    stale: 0,
    unknown: 0,
  };
  for (const event of events) {
    if (event.freshness === "current") {
      summary.current += 1;
    } else if (event.freshness === "stale") {
      summary.stale += 1;
    } else {
      summary.unknown += 1;
    }
  }
  return summary;
}

export interface ExcludedFreshness {
  /** Records hidden by the active freshness filter. */
  total: number;
  /** Human phrase such as "9 current and 2 unknown-freshness". */
  description: string;
  /** True when at least one hidden record is stale. */
  includesStale: boolean;
}

/**
 * Records a freshness filter hides, broken down by the category that hides
 * them. The stale-filter case is easy to get backwards, so the UI derives its
 * copy from this helper instead of assuming stale records are always excluded.
 */
export function describeExcludedFreshness(
  summary: FreshnessSummary,
  freshness: EventFreshness,
): ExcludedFreshness {
  const groups: string[] = [];
  let total = 0;
  const add = (count: number, label: string) => {
    if (count > 0) {
      groups.push(`${count} ${label}`);
      total += count;
    }
  };
  if (freshness !== "current") {
    add(summary.current, "current");
  }
  if (freshness !== "stale") {
    add(summary.stale, "stale");
  }
  if (freshness !== "unknown") {
    add(summary.unknown, "unknown-freshness");
  }
  const description =
    groups.length === 0
      ? ""
      : groups.length === 1
        ? groups[0]
        : `${groups.slice(0, -1).join(", ")} and ${groups[groups.length - 1]}`;
  return {
    total,
    description,
    includesStale: freshness !== "stale" && summary.stale > 0,
  };
}

export interface SourceSummary {
  total: number;
  reporting: number;
  failing: number;
  stale: number;
  unknown: number;
  unavailable: number;
}

export function summarizeSources(sources: DataSourceRecord[]): SourceSummary {
  const summary: SourceSummary = {
    total: sources.length,
    reporting: 0,
    failing: 0,
    stale: 0,
    unknown: 0,
    unavailable: 0,
  };
  for (const source of sources) {
    if (source.last_successful_ingestion_at) {
      summary.reporting += 1;
    }
    if (source.last_error_category) {
      summary.failing += 1;
    }
    if (source.freshness === "current") {
      // counted in reporting when applicable
    } else if (source.freshness === "stale") {
      summary.stale += 1;
    } else if (source.freshness === "unavailable") {
      summary.unavailable += 1;
    } else {
      summary.unknown += 1;
    }
  }
  return summary;
}

export interface EventFilters {
  /** Legacy single-hazard selection used by the Event list page. */
  hazard?: string;
  /** Map layer selection. An empty array means every hazard is visible. */
  hazards?: string[];
  providerId?: string;
  freshness?: EventFreshness | "all";
  search?: string;
  significantOnly?: boolean;
}

/** Top-level record views. "stale" means stale or unknown, never current. */
export type EventView = "current" | "stale" | "all";

export function eventViewFromQuery(
  value: string | null | undefined,
): EventView {
  return value === "current" || value === "stale" ? value : "all";
}

export function eventsInView(
  events: DisasterEvent[],
  view: EventView,
): DisasterEvent[] {
  if (view === "current") {
    return events.filter((event) => event.freshness === "current");
  }
  if (view === "stale") {
    return events.filter((event) => event.freshness !== "current");
  }
  return [...events];
}

export type EventSort =
  | "occurrence_desc"
  | "occurrence_asc"
  | "updated_desc"
  | "updated_asc";

function numericTime(value: string | null | undefined): number | null {
  const parsed = parseTimestamp(value);
  return parsed ? parsed.getTime() : null;
}

export function eventSearchText(event: DisasterEvent): string {
  const parts: string[] = [
    event.title,
    event.hazard,
    event.hazard_label,
    event.location.label ?? "",
    event.source_severity ?? "",
    event.source_status ?? "",
  ];
  for (const source of event.sources) {
    parts.push(
      source.provider_name,
      source.provider_id,
      source.external_event_id,
      source.source_severity ?? "",
      source.source_status ?? "",
    );
  }
  return parts.join(" ").toLowerCase();
}

export function filterEvents(
  events: DisasterEvent[],
  filters: EventFilters,
): DisasterEvent[] {
  const search = filters.search?.trim().toLowerCase() ?? "";
  const freshness = filters.freshness ?? "all";
  const hazards = filters.hazards?.filter(Boolean) ?? [];
  return events.filter((event) => {
    if (filters.hazard && event.hazard !== filters.hazard) {
      return false;
    }
    if (hazards.length > 0 && !hazards.includes(event.hazard)) {
      return false;
    }
    if (freshness !== "all" && event.freshness !== freshness) {
      return false;
    }
    if (
      filters.providerId &&
      !event.sources.some((source) => source.provider_id === filters.providerId)
    ) {
      return false;
    }
    if (filters.significantOnly && !isProviderSignalled(event)) {
      return false;
    }
    if (search && !eventSearchText(event).includes(search)) {
      return false;
    }
    return true;
  });
}

export function sortEvents(events: DisasterEvent[], sort: EventSort): DisasterEvent[] {
  const copy = [...events];
  copy.sort((left, right) => {
    if (sort === "updated_desc" || sort === "updated_asc") {
      const leftTime = numericTime(left.last_updated_at) ?? 0;
      const rightTime = numericTime(right.last_updated_at) ?? 0;
      return sort === "updated_desc" ? rightTime - leftTime : leftTime - rightTime;
    }
    const leftTime = numericTime(left.occurrence_at) ?? numericTime(left.first_detected_at) ?? 0;
    const rightTime =
      numericTime(right.occurrence_at) ?? numericTime(right.first_detected_at) ?? 0;
    return sort === "occurrence_desc" ? rightTime - leftTime : leftTime - rightTime;
  });
  return copy;
}

export interface Page<T> {
  items: T[];
  page: number;
  pageCount: number;
  total: number;
  from: number;
  to: number;
}

export function paginate<T>(items: T[], requestedPage: number, pageSize: number): Page<T> {
  const total = items.length;
  const pageCount = Math.max(1, Math.ceil(total / pageSize));
  const page = Math.min(Math.max(1, requestedPage), pageCount);
  const start = (page - 1) * pageSize;
  const slice = items.slice(start, start + pageSize);
  return {
    items: slice,
    page,
    pageCount,
    total,
    from: total === 0 ? 0 : start + 1,
    to: start + slice.length,
  };
}

export interface MappableEvents {
  mapped: DisasterEvent[];
  unmapped: DisasterEvent[];
}

export function splitMappable(events: DisasterEvent[]): MappableEvents {
  const mapped: DisasterEvent[] = [];
  const unmapped: DisasterEvent[] = [];
  for (const event of events) {
    if (
      hasCoordinates(event.location.latitude, event.location.longitude)
    ) {
      mapped.push(event);
    } else {
      unmapped.push(event);
    }
  }
  return { mapped, unmapped };
}

export interface MarkerModel {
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

/** Resolve a clicked marker id to its model; unknown ids select nothing. */
export function selectedMarker(
  markers: MarkerModel[],
  eventId: string | null,
): MarkerModel | null {
  if (!eventId) {
    return null;
  }
  return markers.find((marker) => marker.eventId === eventId) ?? null;
}

export function buildMarkers(
  events: DisasterEvent[],
  limit: number = MAP_MARKER_LIMIT,
): MarkerModel[] {
  const markers: MarkerModel[] = [];
  for (const event of events) {
    if (markers.length >= limit) {
      break;
    }
    if (!hasCoordinates(event.location.latitude, event.location.longitude)) {
      continue;
    }
    markers.push({
      eventId: event.id,
      hazard: event.hazard,
      hazardLabel: event.hazard_label,
      title: event.title,
      latitude: event.location.latitude as number,
      longitude: event.location.longitude as number,
      freshness: event.freshness,
      severity: providerSeverity(event),
      providerId: event.sources[0]?.provider_id ?? "unknown",
    });
  }
  return markers;
}

export interface HazardCount {
  hazard: string;
  label: string;
  count: number;
}

export function hazardCounts(
  events: DisasterEvent[],
  hazards: HazardDefinition[],
): HazardCount[] {
  const counts = new Map<string, number>();
  for (const event of events) {
    counts.set(event.hazard, (counts.get(event.hazard) ?? 0) + 1);
  }
  const labelById = new Map(hazards.map((hazard) => [hazard.id, hazard.label]));
  return [...counts.entries()]
    .map(([hazard, count]) => ({
      hazard,
      label: labelById.get(hazard) ?? hazard.replaceAll("_", " "),
      count,
    }))
    .sort((left, right) => right.count - left.count);
}

/**
 * Events attributed to each provider, counting an event once even when the
 * provider appears in multiple provenance records. Filter options use this;
 * `providerCounts` reports provenance rows instead.
 */
export function providerEventCounts(
  events: DisasterEvent[],
): Array<{ id: string; name: string; count: number }> {
  const counts = new Map<string, { name: string; count: number }>();
  for (const event of events) {
    const seen = new Set<string>();
    for (const source of event.sources) {
      if (seen.has(source.provider_id)) {
        continue;
      }
      seen.add(source.provider_id);
      const current = counts.get(source.provider_id);
      if (current) {
        current.count += 1;
      } else {
        counts.set(source.provider_id, {
          name: source.provider_name,
          count: 1,
        });
      }
    }
  }
  return [...counts.entries()]
    .map(([id, value]) => ({ id, name: value.name, count: value.count }))
    .sort((left, right) => right.count - left.count);
}

export function providerCounts(events: DisasterEvent[]): Array<{ id: string; name: string; count: number }> {
  const counts = new Map<string, { name: string; count: number }>();
  for (const event of events) {
    for (const source of event.sources) {
      const current = counts.get(source.provider_id);
      if (current) {
        current.count += 1;
      } else {
        counts.set(source.provider_id, {
          name: source.provider_name,
          count: 1,
        });
      }
    }
  }
  return [...counts.entries()]
    .map(([id, value]) => ({ id, name: value.name, count: value.count }))
    .sort((left, right) => right.count - left.count);
}

/** A provider-supplied severity/PAGER level, not a RESQNET risk score. */
export function isProviderSignalled(event: DisasterEvent): boolean {
  if (event.source_severity) {
    return true;
  }
  return event.sources.some((source) => Boolean(source.source_severity));
}

export function latestByOccurrence(
  events: DisasterEvent[],
  limit: number,
): DisasterEvent[] {
  return sortEvents(events, "occurrence_desc").slice(0, limit);
}

export function newestEventTimestamp(events: DisasterEvent[]): string | null {
  let newest: string | null = null;
  let newestTime = -Infinity;
  for (const event of events) {
    for (const candidate of [event.last_updated_at, event.occurrence_at]) {
      const time = numericTime(candidate);
      if (time !== null && time > newestTime) {
        newestTime = time;
        newest = candidate;
      }
    }
  }
  return newest;
}

export function hazardIdFromQuery(value: string | null): string | undefined {
  if (!value) {
    return undefined;
  }
  const trimmed = value.trim().toLowerCase();
  return /^[a-z][a-z0-9_]{1,63}$/.test(trimmed) ? trimmed : undefined;
}

/** Primary provenance record for attribution; never invents a provider. */
export function primarySource(event: DisasterEvent): EventSourceRecord | null {
  return event.sources.find((source) => source.is_primary) ?? event.sources[0] ?? null;
}

export interface EventDayGroup {
  /** UTC calendar day, `YYYY-MM-DD`, or `unknown` when no timestamp parsed. */
  date: string;
  events: DisasterEvent[];
}

function eventDayDate(event: DisasterEvent): string {
  const candidate =
    event.occurrence_at ?? event.first_detected_at ?? event.last_updated_at;
  const parsed = parseTimestamp(candidate);
  return parsed ? parsed.toISOString().slice(0, 10) : "unknown";
}

/**
 * Newest UTC day first, newest occurrence first inside each day. The label is
 * rendered by the caller so this stays timezone-safe and testable.
 */
export function groupByUtcDay(events: DisasterEvent[]): EventDayGroup[] {
  const groups = new Map<string, DisasterEvent[]>();
  for (const event of events) {
    const date = eventDayDate(event);
    const bucket = groups.get(date);
    if (bucket) {
      bucket.push(event);
    } else {
      groups.set(date, [event]);
    }
  }
  return [...groups.entries()]
    .map(([date, bucket]) => ({
      date,
      events: sortEvents(bucket, "occurrence_desc"),
    }))
    .sort((left, right) => {
      if (left.date === "unknown") return 1;
      if (right.date === "unknown") return -1;
      return right.date.localeCompare(left.date);
    });
}

export interface FacetCounts {
  /** Counts among events matching every active filter except hazard. */
  hazards: HazardCount[];
  /** Freshness counts matching every active filter except freshness. */
  freshness: FreshnessSummary;
  /** Count matching every active filter; the same list the page renders. */
  total: number;
}

/**
 * Facet counts for filter chips. Each chip shows what selecting it would
 * yield with the other filters held, so a chip and the result list agree.
 */
export function facetCounts(
  events: DisasterEvent[],
  hazards: HazardDefinition[],
  filters: EventFilters,
): FacetCounts {
  return {
    hazards: hazardCounts(
      filterEvents(events, { ...filters, hazard: undefined, hazards: undefined }),
      hazards,
    ),
    freshness: summarizeFreshness(
      filterEvents(events, { ...filters, freshness: "all" }),
    ),
    total: filterEvents(events, filters).length,
  };
}

export function markerInBounds(marker: MarkerModel, bounds: GeoBounds): boolean {
  return (
    marker.longitude >= bounds.west &&
    marker.longitude <= bounds.east &&
    marker.latitude >= bounds.south &&
    marker.latitude <= bounds.north
  );
}

export interface MapScopeSummary {
  /** Records matching the active filters in the loaded snapshot/bbox response. */
  filtered: number;
  /** Records with usable coordinates. */
  mappable: number;
  /** Records that cannot be plotted because coordinates are absent. */
  unmapped: number;
  /** Markers handed to the renderer (after the display cap). */
  displayed: number;
  /** Mappable records withheld by the display cap; never silent. */
  hidden: number;
  /** Displayed markers inside the supplied viewport bounds, if any. */
  inViewport: number | null;
}

export function summarizeMapScope(
  events: DisasterEvent[],
  markers: MarkerModel[],
  bounds?: GeoBounds | null,
): MapScopeSummary {
  const split = splitMappable(events);
  return {
    filtered: events.length,
    mappable: split.mapped.length,
    unmapped: split.unmapped.length,
    displayed: markers.length,
    hidden: Math.max(0, split.mapped.length - markers.length),
    inViewport:
      bounds === undefined || bounds === null
        ? null
        : markers.filter((marker) => markerInBounds(marker, bounds)).length,
  };
}

export function resolveSourceStatus(
  source: DataSourceRecord,
): SourceAvailabilityStatus {
  if (source.status) {
    return source.status;
  }
  if (!source.enabled) {
    return "disabled";
  }
  if (source.last_error_category && !source.last_successful_update_at) {
    return "unavailable";
  }
  if (!source.last_successful_update_at) {
    return "unknown";
  }
  if (
    source.last_error_category !== null ||
    (source.last_rejected_records !== null && source.last_rejected_records > 0) ||
    source.freshness === "stale"
  ) {
    return "degraded";
  }
  return "healthy";
}

/**
 * Records inserted by the last ingestion, derived from the documented
 * counter contract `accepted = inserted + updated + duplicates`. Returns
 * `null` rather than guessing when the provider does not report all counters.
 */
export function insertedRecords(source: DataSourceRecord): number | null {
  if (typeof source.last_inserted_records === "number") {
    return source.last_inserted_records;
  }
  if (
    source.last_accepted_records === null ||
    source.last_updated_records === null ||
    source.last_duplicate_records === null
  ) {
    return null;
  }
  return Math.max(
    0,
    source.last_accepted_records -
      source.last_updated_records -
      source.last_duplicate_records,
  );
}
