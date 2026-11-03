/**
 * Pure helpers for the immersive Overview landing experience.
 *
 * Everything is derived from records the website has already loaded. No
 * geocoder, imagery interpretation, or invented marker position is used.
 */

import type { DisasterEvent } from "./types";

/** Camera target for the landing globe: Asia/India facing the viewer. */
export const OVERVIEW_CENTER: [number, number] = [78.96, 20.59];

/**
 * Landing zoom for desktop/tablet viewports. This is roughly 45% larger than
 * the original z 1.35 landing view while still leaving the compact rail, dock,
 * and contextual panel clear of the globe.
 */
export const OVERVIEW_ZOOM = 1.98;

/**
 * Below this zoom the Overview shows a clean globe. Supercluster then reveals
 * clusters, and individual markers appear as the zoom approaches street level.
 */
export const OVERVIEW_MARKER_MIN_ZOOM = 2.35;

/*
 * MapLibre globe sizing measured on the production build at 1440x900: the
 * rendered disc diameter is ~387 px at z 1.35 and ~693 px at z 2.35, i.e. it
 * grows about 1.79x per zoom level in this range. The landing camera uses that
 * measured curve instead of a guessed formula so desktop can grow while narrow
 * screens stay fully on screen.
 */
const LANDING_REFERENCE_ZOOM = 1.35;
const LANDING_REFERENCE_DIAMETER = 387;
const LANDING_DIAMETER_GROWTH = 1.79;
const LANDING_MIN_ZOOM = 0.9;

/**
 * Responsive landing zoom: request a globe diameter that fits the viewport and
 * convert it back to a MapLibre zoom with the measured growth curve. Phones
 * cap by width, desktop/tablet cap by height. The result always stays below
 * the marker threshold so landing stays free of disaster markers.
 */
export function overviewLandingZoom(
  viewportWidth: number,
  viewportHeight: number,
): number {
  const width = Math.max(1, viewportWidth);
  const height = Math.max(1, viewportHeight);
  const compact = width <= 860;
  const widthBudget = compact ? width - 24 : width * 0.62;
  const heightBudget =
    height * (compact ? 0.55 : width >= 1200 ? 0.62 : 0.66);
  const targetDiameter = Math.max(240, Math.min(widthBudget, heightBudget));
  const zoom =
    LANDING_REFERENCE_ZOOM +
    Math.log(targetDiameter / LANDING_REFERENCE_DIAMETER) /
      Math.log(LANDING_DIAMETER_GROWTH);
  const markerSafe = OVERVIEW_MARKER_MIN_ZOOM - 0.22;
  const capped = Math.min(Math.max(zoom, LANDING_MIN_ZOOM), markerSafe);
  return Math.round(capped * 100) / 100;
}

export interface OverviewFilters {
  hazards: readonly string[];
  /** UTC day key (`YYYY-MM-DD`), or an empty string for any date. */
  date: string;
}

export function eventUtcDateKey(isoTimestamp: string | null): string | null {
  if (!isoTimestamp) {
    return null;
  }
  const parsed = new Date(isoTimestamp);
  if (Number.isNaN(parsed.getTime())) {
    return null;
  }
  return parsed.toISOString().slice(0, 10);
}

export interface OverviewDateOption {
  date: string;
  count: number;
}

/** UTC occurrence days present in the loaded snapshot, newest first. */
export function overviewDateOptions(
  events: readonly DisasterEvent[],
  limit = 10,
): OverviewDateOption[] {
  const counts = new Map<string, number>();
  for (const event of events) {
    const key = eventUtcDateKey(event.occurrence_at);
    if (!key) {
      continue;
    }
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  return [...counts.entries()]
    .map(([date, count]) => ({ date, count }))
    .sort((left, right) => right.date.localeCompare(left.date))
    .slice(0, Math.max(1, limit));
}

export function filterOverviewEvents(
  events: readonly DisasterEvent[],
  filters: OverviewFilters,
): DisasterEvent[] {
  const hazards = new Set(filters.hazards);
  return events.filter((event) => {
    if (hazards.size > 0 && !hazards.has(event.hazard)) {
      return false;
    }
    if (filters.date) {
      return eventUtcDateKey(event.occurrence_at) === filters.date;
    }
    return true;
  });
}

export function overviewDateLabel(date: string): string {
  const parsed = new Date(`${date}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) {
    return date;
  }
  return parsed.toLocaleDateString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}
