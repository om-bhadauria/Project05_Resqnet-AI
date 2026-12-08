import type { Feature, LineString, Point } from "geojson";
import type {
  GeoBounds,
  RoadClosureOverlay,
  RouteAlternativeOverlay,
  RoutePointMarker,
  RouteSegmentOverlay,
  SegmentHazardCategory,
} from "./types";

export const SEGMENT_RISK_COLORS: Record<SegmentHazardCategory, string> = {
  verified_road_impact: "#dc2626",
  reported_obstruction: "#f97316",
  predicted_flood_risk: "#eab308",
  nearby_hazard_unconfirmed: "#facc15",
  insufficient_data: "#64748b",
  no_observed_hazard: "#0ea5e9",
};

export function segmentRiskColor(category: SegmentHazardCategory): string {
  return SEGMENT_RISK_COLORS[category] ?? "#64748b";
}

export function buildRouteAlternativeFeatures(
  alternatives: ReadonlyArray<RouteAlternativeOverlay>,
): Feature<LineString>[] {
  return alternatives
    .filter((alt) => !alt.isSelected && alt.coordinates.length >= 2)
    .map((alt) => ({
      type: "Feature",
      geometry: {
        type: "LineString",
        coordinates: alt.coordinates,
      },
      properties: {
        routeIndex: alt.routeIndex,
        routeId: alt.routeId,
        classification: alt.classification,
        isRecommended: alt.isRecommended,
      },
    }));
}

export function buildRouteSegmentFeatures(
  segments: ReadonlyArray<RouteSegmentOverlay>,
  selectedSegmentId: string | null = null,
): Feature<LineString>[] {
  return segments
    .filter((seg) => seg.coordinates.length >= 2)
    .map((seg) => ({
      type: "Feature",
      geometry: {
        type: "LineString",
        coordinates: seg.coordinates,
      },
      properties: {
        segmentId: seg.segmentId,
        routeIndex: seg.routeIndex,
        category: seg.category,
        roadName: seg.roadName ?? "",
        lengthKm: seg.lengthKm,
        riskScore: seg.riskScore,
        selected: selectedSegmentId === seg.segmentId,
      },
    }));
}

export function buildRoutePointFeatures(
  points: ReadonlyArray<RoutePointMarker>,
): Feature<Point>[] {
  return points
    .filter(
      (pt) =>
        Number.isFinite(pt.latitude) &&
        Number.isFinite(pt.longitude) &&
        Math.abs(pt.latitude) <= 90 &&
        Math.abs(pt.longitude) <= 180,
    )
    .map((pt) => ({
      type: "Feature",
      geometry: {
        type: "Point",
        coordinates: [pt.longitude, pt.latitude],
      },
      properties: {
        pointId: pt.id,
        role: pt.role,
        label: pt.label,
      },
    }));
}

export function buildRoadClosureFeatures(
  closures: ReadonlyArray<RoadClosureOverlay>,
): Feature<Point>[] {
  return closures
    .filter(
      (item) =>
        Number.isFinite(item.latitude) &&
        Number.isFinite(item.longitude) &&
        Math.abs(item.latitude) <= 90 &&
        Math.abs(item.longitude) <= 180,
    )
    .map((item) => ({
      type: "Feature",
      geometry: {
        type: "Point",
        coordinates: [item.longitude, item.latitude],
      },
      properties: {
        closureId: item.id,
        title: item.title,
        closureType: item.closureType,
        verificationStatus: item.verificationStatus,
        severity: item.severity,
        verified:
          item.verificationStatus === "verified" ||
          item.verificationStatus === "corroborated",
      },
    }));
}

export function buildRouteBounds(
  coordinatesList: ReadonlyArray<ReadonlyArray<number>>,
): GeoBounds | null {
  let west = 180;
  let south = 90;
  let east = -180;
  let north = -90;
  let count = 0;
  for (const coord of coordinatesList) {
    if (coord.length < 2) continue;
    const lon = Number(coord[0]);
    const lat = Number(coord[1]);
    if (!Number.isFinite(lon) || !Number.isFinite(lat)) continue;
    west = Math.min(west, lon);
    east = Math.max(east, lon);
    south = Math.min(south, lat);
    north = Math.max(north, lat);
    count += 1;
  }
  if (count === 0) return null;
  const padLon = Math.max(0.005, (east - west) * 0.15);
  const padLat = Math.max(0.005, (north - south) * 0.15);
  return {
    west: Math.max(-180, west - padLon),
    south: Math.max(-85, south - padLat),
    east: Math.min(180, east + padLon),
    north: Math.min(85, north + padLat),
  };
}
