/**
 * MapLibre icon utilities for shared map component.
 *
 * Creates and manages MapLibre icon images for events, incidents, and clusters.
 */

import type { Map as MapLibreMap, StyleImageSource } from "maplibre-gl";
import type { MarkerModel } from "./types";

const CLUSTER_COLORS = [
  "#68c4e2", // small
  "#8ad6ee", // medium
  "#d3a04a", // large
];

/** Ensure cluster icon exists in map style. */
export function ensureClusterIcon(
  map: MapLibreMap,
  count: number,
  mixed: boolean,
): string {
  const id = `cluster-${count}-${mixed ? "mixed" : "single"}`;
  if (map.hasImage(id)) {
    return id;
  }

  const size = count >= 100 ? 44 : count >= 10 ? 38 : 32;
  const tier = size >= 44 ? 2 : size >= 38 ? 1 : 0;
  const color = mixed ? "#d3a04a" : CLUSTER_COLORS[tier];

  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d")!;

  // Draw circle
  ctx.beginPath();
  ctx.arc(size / 2, size / 2, size / 2 - 2, 0, 2 * Math.PI);
  ctx.fillStyle = color;
  ctx.fill();

  // Draw count text
  ctx.fillStyle = "#08121b";
  ctx.font = `bold ${size * 0.4}px Inter, system-ui, sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(String(count), size / 2, size / 2 + 1);

  // Add mixed indicator
  if (mixed) {
    ctx.beginPath();
    ctx.arc(size / 2, size / 2, size / 2 - 4, 0, 2 * Math.PI);
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 2;
    ctx.stroke();
  }

  map.addImage(id, canvas as unknown as StyleImageSource, { pixelRatio: 1 });
  return id;
}

/** Hazard tone mapping for event icons. */
const HAZARD_TONES: Record<string, string> = {
  earthquake: "#d3a04a",
  flood: "#64b8d8",
  urban_flood: "#56a9c9",
  cyclone: "#8ea9e0",
  tropical_storm: "#7d99d1",
  wildfire: "#d98d5f",
  severe_storm: "#93a6c4",
  extreme_weather: "#a3b3c9",
  tsunami: "#7f9bd6",
  landslide: "#b09372",
  volcanic_activity: "#c47d7d",
  drought: "#bfa96f",
  heatwave: "#d48670",
  other: "#93a1b2",
};

/** Hazard shape mapping for event icons. */
const HAZARD_SHAPES: Record<string, string> = {
  earthquake: "diamond",
  flood: "drop",
  urban_flood: "drop",
  cyclone: "swirl",
  tropical_storm: "swirl",
  wildfire: "flame",
  severe_storm: "cloud",
  extreme_weather: "cloud",
  tsunami: "wave",
  landslide: "triangle",
  volcanic_activity: "mountain",
  drought: "sun",
  heatwave: "sun",
  other: "circle",
};

/** Create SVG icon for an event marker. */
function createEventIconSVG(hazard: string, freshness: string, severity: string | null, selected: boolean): string {
  const tone = HAZARD_TONES[hazard] || HAZARD_TONES.other;
  const shape = HAZARD_SHAPES[hazard] || "circle";
  const staleClass = freshness === "current" ? "" : " is-stale";
  const selectedClass = selected ? " is-selected" : "";
  const severityClass = severity ? " has-severity" : "";

  const shapeSVG = getShapeSVG(shape);

  return `
    <span class="rq-marker rq-marker--${tone} rq-marker--shape-${shape}${staleClass}${selectedClass}${severityClass}"
          role="img"
          aria-label="${hazard} source point, ${freshness} freshness${severity ? `, provider severity ${severity}` : ""}">
      <span class="rq-marker-glyph rq-marker-glyph--${shape}" aria-hidden="true">
        ${shapeSVG}
      </span>
      ${severity ? '<span class="rq-marker-severity" aria-hidden="true"></span>' : ""}
    </span>
  `;
}

function getShapeSVG(shape: string): string {
  switch (shape) {
    case "diamond":
      return '<svg viewBox="0 0 24 24"><path d="M12 2 L22 12 L12 22 L2 12 Z" fill="currentColor"/></svg>';
    case "drop":
      return '<svg viewBox="0 0 24 24"><path d="M12 2 C8 2 4 6 4 10 C4 16 12 22 12 22 S20 16 20 10 C20 6 16 2 12 2 Z" fill="currentColor"/></svg>';
    case "swirl":
      return '<svg viewBox="0 0 24 24"><path d="M12 2 C16 2 18 6 18 10 C18 14 14 18 10 18 C6 18 2 14 2 10 C2 6 6 2 12 2 Z" fill="currentColor"/></svg>';
    case "flame":
      return '<svg viewBox="0 0 24 24"><path d="M12 2 C10 6 6 10 4 14 C4 18 8 22 12 22 S20 18 20 14 C20 10 16 6 12 2 Z" fill="currentColor"/></svg>';
    case "cloud":
      return '<svg viewBox="0 0 24 24"><path d="M12 2 C8 2 4 6 4 10 C4 14 8 18 12 18 S20 14 20 10 C20 6 16 2 12 2 Z" fill="currentColor"/></svg>';
    case "wave":
      return '<svg viewBox="0 0 24 24"><path d="M2 12 Q6 8 12 12 Q18 16 22 12" stroke="currentColor" stroke-width="2" fill="none"/></svg>';
    case "triangle":
      return '<svg viewBox="0 0 24 24"><path d="M12 2 L22 22 L2 22 Z" fill="currentColor"/></svg>';
    case "mountain":
      return '<svg viewBox="0 0 24 24"><path d="M12 2 L22 22 L14 22 L12 10 L10 22 L2 22 Z" fill="currentColor"/></svg>';
    case "sun":
      return '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="5" fill="currentColor"/></svg>';
    default:
      return '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8" fill="currentColor"/></svg>';
  }
}

/** Ensure event icon exists in map style. */
export function ensureEventIcon(
  map: MapLibreMap,
  marker: MarkerModel,
): string {
  const id = `event-${marker.hazard}-${marker.freshness}-${marker.severity || "none"}-${marker.eventId}`;
  if (map.hasImage(id)) {
    return id;
  }

  const svg = createEventIconSVG(marker.hazard, marker.freshness, marker.severity, false);
  const canvas = document.createElement("canvas");
  canvas.width = 32;
  canvas.height = 32;
  const ctx = canvas.getContext("2d")!;

  // Draw SVG onto canvas
  const img = new Image();
  img.src = "data:image/svg+xml;base64," + btoa(svg);
  img.onload = () => {
    ctx.drawImage(img, 0, 0, 32, 32);
    map.addImage(`event-${marker.eventId}`, canvas as unknown as StyleImageSource, { pixelRatio: 1 });
  };

  // Return a placeholder ID that will be replaced when image loads
  return `event-${marker.eventId}`;
}

/** Ensure incident icon exists in map style. */
export function ensureIncidentIcon(
  map: MapLibreMap,
  incident: { category: string; verificationStatus: string; estimatedRisk: string | null; isDemo: boolean; incidentId: string },
): string {
  const id = `incident-${incident.incidentId}-${incident.verificationStatus}-${incident.estimatedRisk}-${incident.isDemo}`;
  if (map.hasImage(id)) {
    return id;
  }

  const riskColors: Record<string, string> = {
    high: "#cf7373",
    elevated: "#d3a04a",
    lower: "#5fb99c",
    unknown: "#8f9eb0",
  };

  const verificationColors: Record<string, string> = {
    verified: "#5fb99c",
    corroborated: "#5fb99c",
    under_review: "#d3a04a",
    unverified: "#8f9eb0",
    rejected: "#cf7373",
  };

  const riskColor = riskColors[incident.estimatedRisk ?? "unknown"] || "#8f9eb0";
  const verificationColor = verificationColors[incident.verificationStatus] || "#8f9eb0";

  const canvas = document.createElement("canvas");
  canvas.width = 32;
  canvas.height = 42;
  const ctx = canvas.getContext("2d")!;

  // Draw pin shape
  ctx.beginPath();
  ctx.moveTo(16, 0);
  ctx.quadraticCurveTo(16, 14, 32, 42);
  ctx.quadraticCurveTo(16, 14, 0, 0);
  ctx.closePath();
  ctx.fillStyle = riskColor;
  ctx.fill();

  // Draw verification badge
  ctx.beginPath();
  ctx.arc(16, 14, 8, 0, 2 * Math.PI);
  ctx.fillStyle = verificationColor;
  ctx.fill();

  // Draw verification symbol
  ctx.fillStyle = "#08121b";
  ctx.font = "bold 10px Inter, system-ui, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  const symbols: Record<string, string> = {
    verified: "✓",
    corroborated: "≈",
    under_review: "…",
    unverified: "?",
    rejected: "✕",
  };
  ctx.fillText(symbols[incident.verificationStatus] || "?", 16, 15);

  // Add demo indicator
  if (incident.isDemo) {
    ctx.fillStyle = "#d3a04a";
    ctx.font = "bold 7px Inter, system-ui, sans-serif";
    ctx.fillText("DEMO", 16, 30);
  }

  map.addImage(`incident-${incident.incidentId}`, canvas as unknown as StyleImageSource, { pixelRatio: 1 });
  return `incident-${incident.incidentId}`;
}