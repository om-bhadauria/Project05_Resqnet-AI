/**
 * Hazard-specific derivations shared by the Earthquake, Cyclone, and Wildfire
 * monitoring workspaces.
 *
 * The backend stores provider attributes as-is. This module reads those
 * attributes, labels them as provider values, and never normalises or infers a
 * measurement that the provider did not supply. Alert levels are provider
 * signals, not RESQNET risk scores.
 */

import { mergedAttributes, primarySource } from "./eventDetail";
import { displayLabel } from "./format";
import type { DisasterEvent, ProviderAttributeValue } from "./types";
import { sortEvents } from "./viewModel";

export type HazardModuleId = "earthquake" | "cyclone" | "wildfire";

export type HazardSort =
  | "occurrence_desc"
  | "occurrence_asc"
  | "updated_desc"
  | "magnitude_desc"
  | "alert_desc";

export type HazardSeverityFilter =
  | "all"
  | "major"
  | "moderate"
  | "minor"
  | "red"
  | "orange"
  | "green"
  | "other"
  | "unknown";

export interface HazardFilterOption {
  value: HazardSeverityFilter;
  label: string;
  count: number;
}

export interface HazardMetricDefinition {
  key: string;
  label: string;
  kind: "number" | "text" | "boolean";
  unit?: string;
  note?: string;
}

export interface HazardModuleDefinition {
  id: HazardModuleId;
  path: string;
  navLabel: string;
  title: string;
  eyebrow: string;
  lede: string;
  /** Exact taxonomy values requested from the existing events endpoint. */
  hazardIds: string[];
  severityLabel: string;
  severityHint: string;
  metricDefinitions: HazardMetricDefinition[];
  /** Metrics shown as a compact line on each list row. */
  headlineMetricKeys: string[];
  dataSourceNote: string;
  emptyNote: string;
  limitations: string[];
}

const EARTHQUAKE_METRICS: HazardMetricDefinition[] = [
  {
    key: "magnitude",
    label: "Magnitude",
    kind: "number",
    note: "Provider magnitude value, shown as supplied. RESQNET does not recompute or estimate it.",
  },
  {
    key: "magnitude_type",
    label: "Magnitude type",
    kind: "text",
  },
  {
    key: "depth_km",
    label: "Depth",
    kind: "number",
    unit: "km",
    note: "Provider depth in kilometres. A negative value is shown as supplied.",
  },
  {
    key: "pager_alert",
    label: "PAGER alert",
    kind: "text",
  },
  {
    key: "tsunami",
    label: "Tsunami flag",
    kind: "boolean",
  },
  {
    key: "significance",
    label: "USGS significance",
    kind: "number",
  },
  {
    key: "mmi",
    label: "Maximum intensity (MMI)",
    kind: "number",
  },
  {
    key: "cdi",
    label: "Community intensity (CDI)",
    kind: "number",
  },
  {
    key: "nst",
    label: "Seismic stations",
    kind: "number",
  },
];

const ALERT_METRICS: HazardMetricDefinition[] = [
  {
    key: "alert_level",
    label: "Provider alert level",
    kind: "text",
    note: "Provider-supplied alert level; not a RESQNET risk score.",
  },
  {
    key: "severity_value",
    label: "Provider severity value",
    kind: "number",
  },
  {
    key: "provider_event_type",
    label: "Provider event type",
    kind: "text",
  },
  {
    key: "episode_alert_level",
    label: "Episode alert level",
    kind: "text",
  },
  {
    key: "country",
    label: "Country / region",
    kind: "text",
  },
  {
    key: "iso3",
    label: "ISO3 code",
    kind: "text",
  },
];

export const HAZARD_MODULES: Record<
  HazardModuleId,
  HazardModuleDefinition
> = {
  earthquake: {
    id: "earthquake",
    path: "/earthquake",
    navLabel: "Earthquake Monitoring",
    title: "Earthquake Monitoring",
    eyebrow: "MONITORING & INTELLIGENCE · OFFICIAL SEISMIC FEEDS",
    lede:
      "Provider earthquake records already ingested into RESQNET, with magnitude, depth, location, event time, and source attribution where supplied. Missing values remain missing.",
    hazardIds: ["earthquake"],
    severityLabel: "Magnitude band",
    severityHint:
      "Bands use the provider magnitude attribute. Records without a magnitude are counted separately and are never assigned a default.",
    metricDefinitions: EARTHQUAKE_METRICS,
    headlineMetricKeys: ["magnitude", "depth_km"],
    dataSourceNote:
      "Source: official provider earthquake records (USGS) already ingested into RESQNET. The page does not call a provider directly and preserves each record's review state.",
    emptyNote:
      "No earthquake records are stored for this filter scope. An empty result is not evidence that no earthquakes occurred.",
    limitations: [
      "Magnitude, depth, and alert fields are provider attributes, not RESQNET-normalised measurements.",
      "Missing depth or magnitude is shown as not reported and is never estimated from location or another field.",
      "Magnitude alone does not establish damage, casualties, intensity, or local safety.",
      "Filters and headline counts cover only the bounded records this page loaded.",
    ],
  },
  cyclone: {
    id: "cyclone",
    path: "/cyclone",
    navLabel: "Cyclone Monitoring",
    title: "Cyclone Monitoring",
    eyebrow: "MONITORING & INTELLIGENCE · TROPICAL CYCLONE RECORDS",
    lede:
      "Cyclone and tropical-storm records from official providers already ingested into RESQNET. Provider alert levels, locations, and timestamps are shown as supplied.",
    hazardIds: ["cyclone", "tropical_storm"],
    severityLabel: "Provider alert",
    severityHint:
      "Alert-level filters use the provider value on each record. Unmapped or missing levels stay visible as their own categories.",
    metricDefinitions: ALERT_METRICS,
    headlineMetricKeys: ["alert_level", "provider_event_type"],
    dataSourceNote:
      "Source: cyclone and tropical-storm records already ingested from official providers (GDACS, EONET). This page adds no provider and makes no direct provider request.",
    emptyNote:
      "No cyclone or tropical-storm records are stored. An empty result is not evidence that no cyclones exist.",
    limitations: [
      "No forecast track, cone, wind radii, landfall time, or intensity history is drawn unless the provider stored that geometry or attribute.",
      "A provider alert level is not a RESQNET risk score and does not predict movement.",
      "Current provider records may contain only an event point, so a map marker is not a storm footprint.",
      "Provider status and freshness are shown as supplied and never converted into an activity claim.",
    ],
  },
  wildfire: {
    id: "wildfire",
    path: "/wildfire",
    navLabel: "Wildfire Monitoring",
    title: "Wildfire Monitoring",
    eyebrow: "MONITORING & INTELLIGENCE · PROVIDER FIRE RECORDS",
    lede:
      "Wildfire events reported by official providers already ingested into RESQNET. Locations, timestamps, alert fields, and source attribution are shown as supplied.",
    hazardIds: ["wildfire"],
    severityLabel: "Provider alert",
    severityHint:
      "Alert-level filters use the provider value on each record. Unmapped or missing levels stay visible as their own categories.",
    metricDefinitions: ALERT_METRICS,
    headlineMetricKeys: ["alert_level", "provider_event_type"],
    dataSourceNote:
      "Source: wildfire records already ingested from official providers (GDACS, EONET). No satellite hotspot or perimeter provider is called by this page.",
    emptyNote:
      "No wildfire records are stored. An empty result is not evidence that no fires are active.",
    limitations: [
      "Records are provider event points or provider-supplied geometry. RESQNET does not claim satellite hotspot detection.",
      "No fire perimeter, containment percentage, or burned-area estimate is inferred when the provider omits it.",
      "A low provider alert or an empty result does not mean an area is safe.",
      "Provider freshness describes the provider timestamp, not current fire behaviour.",
    ],
  },
};

export function hazardModuleById(id: HazardModuleId): HazardModuleDefinition {
  return HAZARD_MODULES[id];
}

function eventAttributes(
  event: DisasterEvent,
): Record<string, ProviderAttributeValue> {
  return mergedAttributes(event);
}

const ATTRIBUTE_ALIASES: Record<string, string[]> = {
  alert_level: ["alert_level", "alertlevel"],
  magnitude: ["magnitude", "magnitude_value"],
  depth_km: ["depth_km", "depth"],
};

function attribute(
  event: DisasterEvent,
  key: string,
): ProviderAttributeValue | undefined {
  const attributes = eventAttributes(event);
  const keys = ATTRIBUTE_ALIASES[key] ?? [key];
  for (const candidate of keys) {
    const value = attributes[candidate];
    if (value !== null && value !== undefined) {
      return value;
    }
  }
  return undefined;
}

function numericAttribute(
  event: DisasterEvent,
  key: string,
): number | null {
  const value = attribute(event, key);
  if (typeof value === "number" && Number.isFinite(value)) {
    return value;
  }
  if (typeof value === "string" && value.trim()) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

export function earthquakeMagnitude(event: DisasterEvent): number | null {
  return numericAttribute(event, "magnitude");
}

export function earthquakeDepthKm(event: DisasterEvent): number | null {
  return numericAttribute(event, "depth_km");
}

export interface ProviderAlertLevel {
  raw: string;
  normalized: "red" | "orange" | "green" | null;
}

/** Provider alert level with the event-level severity as a fallback. */
export function providerAlertLevel(
  event: DisasterEvent,
): ProviderAlertLevel | null {
  const attributeValue = attribute(event, "alert_level");
  const primary = primarySource(event);
  const rawCandidate =
    typeof attributeValue === "string" && attributeValue.trim()
      ? attributeValue
      : typeof attributeValue === "number" && Number.isFinite(attributeValue)
        ? String(attributeValue)
        : event.source_severity ??
          primary?.source_severity ??
          null;
  const raw = rawCandidate?.trim();
  if (!raw) {
    return null;
  }
  const normalized = raw.toLowerCase();
  return {
    raw,
    normalized:
      normalized === "red" || normalized === "orange" || normalized === "green"
        ? normalized
        : null,
  };
}

function hasNumericSeverity(event: DisasterEvent): boolean {
  return numericAttribute(event, "severity_value") !== null;
}

function isUsable(value: ProviderAttributeValue | undefined): boolean {
  if (value === null || value === undefined) {
    return false;
  }
  if (typeof value === "string") {
    return value.trim().length > 0;
  }
  if (typeof value === "number") {
    return Number.isFinite(value);
  }
  return true;
}

function formatNumber(value: number): string {
  return new Intl.NumberFormat("en-US", {
    maximumFractionDigits: Math.abs(value) < 10 ? 2 : 1,
  }).format(value);
}

function formatAttributeValue(
  value: ProviderAttributeValue | undefined,
  definition: HazardMetricDefinition,
): string | null {
  if (!isUsable(value)) {
    return null;
  }
  if (typeof value === "boolean") {
    return value ? "Yes" : "No";
  }
  if (typeof value === "number") {
    const unit = definition.unit ? ` ${definition.unit}` : "";
    return `${formatNumber(value)}${unit}`;
  }
  const text = String(value).trim();
  return text || null;
}

export interface HazardMetricRow {
  key: string;
  label: string;
  value: string;
  note?: string;
}

/** Provider attributes that are actually present for this record. */
export function hazardMetricRows(
  event: DisasterEvent,
  moduleId: HazardModuleId,
): HazardMetricRow[] {
  const definition = HAZARD_MODULES[moduleId];
  const rows: HazardMetricRow[] = [];
  for (const metric of definition.metricDefinitions) {
    const value = formatAttributeValue(attribute(event, metric.key), metric);
    if (value === null) {
      continue;
    }
    rows.push({
      key: metric.key,
      label: metric.label,
      value,
      note: metric.note,
    });
  }
  return rows;
}

export interface HazardMetricCoverage {
  key: string;
  label: string;
  count: number;
  total: number;
}

/** How many loaded records carry each provider metric; never a percentage claim. */
export function hazardMetricCoverage(
  events: DisasterEvent[],
  moduleId: HazardModuleId,
): HazardMetricCoverage[] {
  const definition = HAZARD_MODULES[moduleId];
  return definition.metricDefinitions.map((metric) => {
    let count = 0;
    for (const event of events) {
      if (isUsable(attribute(event, metric.key))) {
        count += 1;
      }
    }
    return {
      key: metric.key,
      label: metric.label,
      count,
      total: events.length,
    };
  });
}

export interface HazardHeadline {
  label: string;
  value: string;
  detail: string | null;
}

/** A compact, provider-derived headline for a record. */
export function hazardHeadline(
  event: DisasterEvent,
  moduleId: HazardModuleId,
): HazardHeadline | null {
  if (moduleId === "earthquake") {
    const magnitude = earthquakeMagnitude(event);
    if (magnitude === null) {
      return null;
    }
    const depth = earthquakeDepthKm(event);
    return {
      label: "Magnitude",
      value: `M ${formatNumber(magnitude)}`,
      detail:
        depth === null
          ? "Depth not reported by provider"
          : `Depth ${formatNumber(depth)} km`,
    };
  }

  const alert = providerAlertLevel(event);
  if (alert) {
    return {
      label: "Provider alert",
      value: alert.raw,
      detail:
        alert.normalized === null
          ? "Unmapped provider level; shown as supplied"
          : `${displayLabel(event.hazard)} event`,
    };
  }

  const severity = numericAttribute(event, "severity_value");
  if (severity !== null) {
    return {
      label: "Provider severity value",
      value: formatNumber(severity),
      detail: "No provider alert level on this record",
    };
  }

  return null;
}

export function hazardRowMetricLine(
  event: DisasterEvent,
  moduleId: HazardModuleId,
): string | null {
  const headline = hazardHeadline(event, moduleId);
  if (!headline) {
    return null;
  }
  return headline.detail
    ? `${headline.value} · ${headline.detail}`
    : headline.value;
}

export function matchesHazardSeverity(
  event: DisasterEvent,
  moduleId: HazardModuleId,
  filter: HazardSeverityFilter,
): boolean {
  if (filter === "all") {
    return true;
  }

  if (moduleId === "earthquake") {
    const magnitude = earthquakeMagnitude(event);
    if (filter === "unknown") {
      return magnitude === null;
    }
    if (magnitude === null) {
      return false;
    }
    if (filter === "major") {
      return magnitude >= 4.5;
    }
    if (filter === "moderate") {
      return magnitude >= 2.5 && magnitude < 4.5;
    }
    if (filter === "minor") {
      return magnitude < 2.5;
    }
    return false;
  }

  const alert = providerAlertLevel(event);
  if (filter === "unknown") {
    return alert === null && !hasNumericSeverity(event);
  }
  if (filter === "other") {
    return (
      (alert !== null && alert.normalized === null) ||
      (alert === null && hasNumericSeverity(event))
    );
  }
  if (!alert || alert.normalized === null) {
    return false;
  }
  return alert.normalized === filter;
}

export function hazardSeverityOptions(
  moduleId: HazardModuleId,
  events: DisasterEvent[],
): HazardFilterOption[] {
  const base: Array<{ value: HazardSeverityFilter; label: string }> =
    moduleId === "earthquake"
      ? [
          { value: "all", label: "All magnitudes" },
          { value: "major", label: "M 4.5 and above" },
          { value: "moderate", label: "M 2.5 – 4.49" },
          { value: "minor", label: "Below M 2.5" },
          { value: "unknown", label: "Magnitude not reported" },
        ]
      : [
          { value: "all", label: "All provider levels" },
          { value: "red", label: "Red" },
          { value: "orange", label: "Orange" },
          { value: "green", label: "Green" },
          { value: "other", label: "Other / unmapped" },
          { value: "unknown", label: "Level not reported" },
        ];
  return base.map((option) => ({
    ...option,
    count:
      option.value === "all"
        ? events.length
        : events.filter((event) =>
            matchesHazardSeverity(event, moduleId, option.value),
          ).length,
  }));
}

export function hazardSortOptions(
  moduleId: HazardModuleId,
): Array<{ value: HazardSort; label: string }> {
  const options: Array<{ value: HazardSort; label: string }> = [
    { value: "occurrence_desc", label: "Newest event time" },
    { value: "occurrence_asc", label: "Oldest event time" },
    { value: "updated_desc", label: "Recently updated" },
  ];
  if (moduleId === "earthquake") {
    options.push({ value: "magnitude_desc", label: "Largest magnitude" });
  } else {
    options.push({ value: "alert_desc", label: "Highest provider alert" });
  }
  return options;
}

const ALERT_RANK: Record<string, number> = {
  red: 4,
  orange: 3,
  green: 2,
};

export function sortHazardEvents(
  events: DisasterEvent[],
  moduleId: HazardModuleId,
  sort: HazardSort,
): DisasterEvent[] {
  if (sort === "magnitude_desc") {
    return [...events].sort((left, right) => {
      const leftMagnitude = earthquakeMagnitude(left) ?? -Infinity;
      const rightMagnitude = earthquakeMagnitude(right) ?? -Infinity;
      if (leftMagnitude !== rightMagnitude) {
        return rightMagnitude - leftMagnitude;
      }
      return (
        (Date.parse(right.occurrence_at ?? "") || 0) -
        (Date.parse(left.occurrence_at ?? "") || 0)
      );
    });
  }
  if (sort === "alert_desc") {
    return [...events].sort((left, right) => {
      const leftRank = ALERT_RANK[providerAlertLevel(left)?.normalized ?? ""] ?? 0;
      const rightRank =
        ALERT_RANK[providerAlertLevel(right)?.normalized ?? ""] ?? 0;
      if (leftRank !== rightRank) {
        return rightRank - leftRank;
      }
      return (
        (Date.parse(right.occurrence_at ?? "") || 0) -
        (Date.parse(left.occurrence_at ?? "") || 0)
      );
    });
  }
  return sortEvents(events, sort);
}

export interface HazardLayerAvailability {
  available: boolean;
  title: string;
  detail: string;
}

function geometryType(event: DisasterEvent): string | null {
  const geometry = event.geometry;
  if (!geometry || typeof geometry !== "object") {
    return null;
  }
  const type = (geometry as { type?: unknown }).type;
  return typeof type === "string" ? type : null;
}

const CYCLONE_TRACK_KEYS = [
  "track",
  "track_points",
  "forecast_track",
  "forecast_cone",
  "cone",
  "wind_radii",
  "intensity_history",
];

const WILDFIRE_FOOTPRINT_KEYS = [
  "perimeter",
  "fire_perimeter",
  "burn_area",
  "burned_area",
  "hotspot",
  "satellite_hotspot",
];

/**
 * Cyclone tracks are drawn only when the stored record contains a line
 * geometry or a provider track attribute. Nothing is extrapolated.
 */
export function cycloneTrackAvailability(
  event: DisasterEvent,
): HazardLayerAvailability {
  const type = geometryType(event);
  if (type === "LineString" || type === "MultiLineString") {
    return {
      available: true,
      title: "Provider track geometry stored",
      detail:
        "The stored line geometry is shown as supplied. RESQNET does not extend it into a forecast or predicted path.",
    };
  }
  const attributes = eventAttributes(event);
  const present = CYCLONE_TRACK_KEYS.filter((key) => isUsable(attributes[key]));
  if (present.length > 0) {
    return {
      available: true,
      title: "Provider track attribute stored",
      detail: `Stored field(s): ${present.join(
        ", ",
      )}. Only the supplied value is shown; no predicted path is generated.`,
    };
  }
  return {
    available: false,
    title: "No authoritative track for this record",
    detail:
      "No track, forecast cone, wind radii, or intensity history is stored for this record. RESQNET does not draw or predict a cyclone path.",
  };
}

/** Wildfire footprints are shown only when the provider supplied geometry. */
export function wildfireFootprintAvailability(
  event: DisasterEvent,
): HazardLayerAvailability {
  const type = geometryType(event);
  if (type === "Polygon" || type === "MultiPolygon") {
    return {
      available: true,
      title: "Provider footprint polygon stored",
      detail:
        "The provider-supplied polygon is not a RESQNET satellite hotspot detection or a containment assessment.",
    };
  }
  const attributes = eventAttributes(event);
  const present = WILDFIRE_FOOTPRINT_KEYS.filter((key) => isUsable(attributes[key]));
  if (present.length > 0) {
    return {
      available: true,
      title: "Provider footprint attribute stored",
      detail: `Stored field(s): ${present.join(
        ", ",
      )}. Displaying the value does not make it a RESQNET detection.`,
    };
  }
  return {
    available: false,
    title: "Provider event point only",
    detail:
      "No satellite hotspot layer, fire perimeter, or containment product is integrated or inferred for this record.",
  };
}

export function hazardCapabilityAvailability(
  event: DisasterEvent,
  moduleId: HazardModuleId,
): HazardLayerAvailability | null {
  if (moduleId === "cyclone") {
    return cycloneTrackAvailability(event);
  }
  if (moduleId === "wildfire") {
    return wildfireFootprintAvailability(event);
  }
  return null;
}
