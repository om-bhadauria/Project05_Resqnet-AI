import type { IconName } from "./nav";
import type { DisasterEvent } from "./types";

/** Hazard-to-icon mapping; unknown taxonomy values fall back to a neutral glyph. */
const HAZARD_ICONS: Record<string, IconName> = {
  cyclone: "cyclone",
  tropical_storm: "cyclone",
  flood: "flood",
  urban_flood: "flood",
  earthquake: "earthquake",
  wildfire: "wildfire",
  tsunami: "flood",
  landslide: "earthquake",
  volcanic_activity: "wildfire",
  drought: "weather",
  heatwave: "weather",
  severe_storm: "weather",
  extreme_weather: "weather",
  other: "alert",
};

const KNOWN_HAZARDS = new Set(Object.keys(HAZARD_ICONS));

export function hazardIcon(hazard: string): IconName {
  return HAZARD_ICONS[hazard] ?? "alert";
}

/** Class-safe tone token; anything outside the taxonomy uses `other`. */
export function hazardTone(hazard: string): string {
  return KNOWN_HAZARDS.has(hazard) ? hazard : "other";
}

/**
 * Marker core shapes are a second, non-colour channel for hazard identity.
 * They never encode severity or magnitude.
 */
export type HazardShape = "diamond" | "drop" | "hex" | "triangle" | "square";

const HAZARD_SHAPES: Record<string, HazardShape> = {
  earthquake: "diamond",
  landslide: "diamond",
  volcanic_activity: "diamond",
  flood: "drop",
  urban_flood: "drop",
  tsunami: "drop",
  cyclone: "hex",
  tropical_storm: "hex",
  severe_storm: "hex",
  extreme_weather: "hex",
  wildfire: "triangle",
  drought: "triangle",
  heatwave: "triangle",
  other: "square",
};

export function hazardShape(hazard: string): HazardShape {
  return HAZARD_SHAPES[hazard] ?? "square";
}

/**
 * Provider-reported severity for an ingested event, using the same fallback
 * order as the event detail: event-level value first, then the primary source.
 * This is never a RESQNET risk score and is never inferred from hazard type.
 */
export function providerSeverity(event: DisasterEvent): string | null {
  const direct = event.source_severity?.trim();
  if (direct) {
    return direct;
  }
  const primary =
    event.sources.find((source) => source.is_primary) ?? event.sources[0];
  const fromSource = primary?.source_severity?.trim();
  return fromSource || null;
}

export const HAZARD_ORDER = [
  "earthquake",
  "flood",
  "urban_flood",
  "cyclone",
  "tropical_storm",
  "wildfire",
  "severe_storm",
  "extreme_weather",
  "tsunami",
  "landslide",
  "volcanic_activity",
  "drought",
  "heatwave",
  "other",
];
