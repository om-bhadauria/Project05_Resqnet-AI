/**
 * Canvas-generated marker and cluster images for the MapLibre workspace.
 * Shapes and colours mirror the classic map's hazard identity so the two
 * surfaces describe the same records the same way. No sprite server, glyph
 * server, or remote icon asset is required.
 */

import type { Map as MapLibreMap } from "maplibre-gl";

import { hazardShape, hazardTone, type HazardShape } from "../lib/hazards";
import type { MarkerModel } from "../lib/viewModel";

const PIXEL_RATIO = 2;
const EVENT_SIZE = 26;

const FALLBACK_TONES: Record<string, string> = {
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

function toneColor(hazard: string): string {
  const tone = hazardTone(hazard);
  if (typeof window !== "undefined") {
    const value = window
      .getComputedStyle(document.documentElement)
      .getPropertyValue(`--rq-hazard-${tone}`)
      .trim();
    if (value) {
      return value;
    }
  }
  return FALLBACK_TONES[tone] ?? FALLBACK_TONES.other;
}

export function eventIconId(marker: Pick<MarkerModel, "hazard" | "freshness" | "severity">): string {
  const tone = hazardTone(marker.hazard);
  const freshness = marker.freshness === "current" ? "current" : "stale";
  const severity = marker.severity ? "sev" : "plain";
  return `rq-event-${tone}-${freshness}-${severity}`;
}

function drawShape(
  context: CanvasRenderingContext2D,
  shape: HazardShape,
  centerX: number,
  centerY: number,
  radius: number,
): void {
  context.beginPath();
  if (shape === "diamond") {
    context.moveTo(centerX, centerY - radius);
    context.lineTo(centerX + radius, centerY);
    context.lineTo(centerX, centerY + radius);
    context.lineTo(centerX - radius, centerY);
  } else if (shape === "triangle") {
    context.moveTo(centerX, centerY - radius);
    context.lineTo(centerX + radius * 0.94, centerY + radius * 0.75);
    context.lineTo(centerX - radius * 0.94, centerY + radius * 0.75);
  } else if (shape === "hex") {
    for (let index = 0; index < 6; index += 1) {
      const angle = (Math.PI / 3) * index - Math.PI / 2;
      const x = centerX + Math.cos(angle) * radius;
      const y = centerY + Math.sin(angle) * radius;
      if (index === 0) {
        context.moveTo(x, y);
      } else {
        context.lineTo(x, y);
      }
    }
  } else if (shape === "drop") {
    context.moveTo(centerX, centerY - radius);
    context.bezierCurveTo(
      centerX + radius * 0.82,
      centerY - radius * 0.08,
      centerX + radius * 0.74,
      centerY + radius * 0.82,
      centerX,
      centerY + radius * 0.82,
    );
    context.bezierCurveTo(
      centerX - radius * 0.74,
      centerY + radius * 0.82,
      centerX - radius * 0.82,
      centerY - radius * 0.08,
      centerX,
      centerY - radius,
    );
  } else {
    const half = radius * 0.78;
    context.rect(centerX - half, centerY - half, half * 2, half * 2);
  }
  context.closePath();
  context.fill();
  context.stroke();
}

export function ensureEventIcon(
  map: MapLibreMap,
  marker: Pick<MarkerModel, "hazard" | "freshness" | "severity">,
): string {
  const id = eventIconId(marker);
  if (map.hasImage(id)) {
    return id;
  }
  const size = EVENT_SIZE * PIXEL_RATIO;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext("2d");
  if (!context) {
    return id;
  }
  const center = size / 2;
  const radius = 8.2 * PIXEL_RATIO;
  context.globalAlpha = marker.freshness === "current" ? 1 : 0.55;
  context.fillStyle = toneColor(marker.hazard);
  context.strokeStyle = "#08121b";
  context.lineWidth = 1.4 * PIXEL_RATIO;
  drawShape(context, hazardShape(marker.hazard), center, center, radius);

  if (marker.severity) {
    context.globalAlpha = marker.freshness === "current" ? 1 : 0.8;
    context.beginPath();
    context.arc(
      center + radius * 0.82,
      center - radius * 0.82,
      3.1 * PIXEL_RATIO,
      0,
      Math.PI * 2,
    );
    context.fillStyle = "#f2f7fb";
    context.fill();
    context.lineWidth = 1.2 * PIXEL_RATIO;
    context.strokeStyle = "#08121b";
    context.stroke();
  }

  map.addImage(id, context.getImageData(0, 0, size, size), {
    pixelRatio: PIXEL_RATIO,
  });
  return id;
}

function clusterSize(count: number): number {
  return count >= 100 ? 52 : count >= 10 ? 44 : 36;
}

export function clusterIconId(count: number, mixed: boolean): string {
  return `rq-cluster-${count}-${mixed ? "mixed" : "current"}`;
}

export function ensureClusterIcon(
  map: MapLibreMap,
  count: number,
  mixed: boolean,
): string {
  const id = clusterIconId(count, mixed);
  if (map.hasImage(id)) {
    return id;
  }
  const cssSize = clusterSize(count);
  const size = cssSize * PIXEL_RATIO;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext("2d");
  if (!context) {
    return id;
  }
  const center = size / 2;
  const radius = center - 3 * PIXEL_RATIO;

  context.beginPath();
  context.arc(center, center, radius, 0, Math.PI * 2);
  context.fillStyle = "rgba(8, 13, 20, 0.94)";
  context.fill();
  context.lineWidth = 2.5 * PIXEL_RATIO;
  context.strokeStyle = mixed ? "#d3a04a" : "#68c4e2";
  context.stroke();

  context.beginPath();
  context.arc(center, center, radius - 5 * PIXEL_RATIO, 0, Math.PI * 2);
  context.lineWidth = 1 * PIXEL_RATIO;
  context.strokeStyle = mixed
    ? "rgba(211, 160, 74, 0.28)"
    : "rgba(104, 196, 226, 0.28)";
  context.stroke();

  context.fillStyle = "#eaf4fb";
  context.font = `700 ${13 * PIXEL_RATIO}px Inter, system-ui, sans-serif`;
  context.textAlign = "center";
  context.textBaseline = "middle";
  context.fillText(String(count), center, center + 0.5 * PIXEL_RATIO);

  map.addImage(id, context.getImageData(0, 0, size, size), {
    pixelRatio: PIXEL_RATIO,
  });
  return id;
}

const INCIDENT_SIZE = 22;

export interface IncidentIconModel {
  verificationStatus: string;
  isDemo: boolean;
}

export function incidentIconId(
  incident: Pick<IncidentIconModel, "verificationStatus" | "isDemo">,
): string {
  const status = incident.verificationStatus.toLowerCase();
  const established = status === "verified" || status === "corroborated";
  return `rq-incident-${established ? "established" : "unverified"}-${
    incident.isDemo ? "demo" : "live"
  }`;
}

export function ensureIncidentIcon(
  map: MapLibreMap,
  incident: IncidentIconModel,
): string {
  const id = incidentIconId(incident);
  if (map.hasImage(id)) {
    return id;
  }
  const size = INCIDENT_SIZE * PIXEL_RATIO;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext("2d");
  if (!context) {
    return id;
  }
  const center = size / 2;
  const status = incident.verificationStatus.toLowerCase();
  const established = status === "verified" || status === "corroborated";
  const accent = established ? "#68c4e2" : "#d3a04a";

  context.beginPath();
  context.arc(center, center, 7.4 * PIXEL_RATIO, 0, Math.PI * 2);
  context.fillStyle = incident.isDemo
    ? "rgba(8, 18, 27, 0.72)"
    : "rgba(8, 18, 27, 0.9)";
  context.fill();
  context.lineWidth = 2.2 * PIXEL_RATIO;
  context.strokeStyle = incident.isDemo ? "#93a1b2" : accent;
  if (!established) {
    context.setLineDash([3 * PIXEL_RATIO, 2 * PIXEL_RATIO]);
  }
  context.stroke();
  context.setLineDash([]);

  context.beginPath();
  context.arc(center, center, 2.6 * PIXEL_RATIO, 0, Math.PI * 2);
  context.fillStyle = incident.isDemo ? "#93a1b2" : accent;
  context.fill();

  map.addImage(id, context.getImageData(0, 0, size, size), {
    pixelRatio: PIXEL_RATIO,
  });
  return id;
}
