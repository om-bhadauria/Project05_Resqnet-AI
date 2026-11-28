/**
 * Shared deterministic marker clustering using supercluster.
 *
 * Works with MapLibre GL JS and is independent of the map renderer.
 * Can be unit-tested in Node without a DOM.
 */

import Supercluster from "supercluster";
import type { Feature, FeatureCollection, Point } from "geojson";

/** Properties carried by each marker in the cluster index. */
export interface ClusterMarkerProperties {
  eventId: string;
  hazard: string;
  hazardLabel: string;
  title: string;
  freshness: "current" | "stale" | "unknown";
}

/** Summary counts for a cluster. */
export interface ClusterSummary {
  current: number;
  stale: number;
  unknown: number;
}

/** Result of partitioning markers into selected, nearby, and clusterable. */
export interface MarkerPartition<T> {
  selected: T | null;
  nearby: T[];
  clusterable: T[];
}

/** supercluster index options. */
export interface ClusterIndexOptions {
  radius?: number;
  maxZoom?: number;
}

/** One record per event id, in input order. */
export function dedupeMarkers<T extends { eventId: string; latitude: number; longitude: number }>(
  markers: readonly T[],
): T[] {
  const seen = new Set<string>();
  const unique: T[] = [];
  for (const marker of markers) {
    if (
      seen.has(marker.eventId) ||
      !isFiniteCoordinate(marker.latitude, marker.longitude)
    ) {
      continue;
    }
    seen.add(marker.eventId);
    unique.push(marker);
  }
  return unique;
}

/** Check if a coordinate is finite and within WGS84 bounds. */
export function isFiniteCoordinate(latitude: number, longitude: number): boolean {
  return (
    Number.isFinite(latitude) &&
    Number.isFinite(longitude) &&
    latitude >= -90 &&
    latitude <= 90 &&
    longitude >= -180 &&
    longitude <= 180
  );
}

/** Partition markers into selected, nearby, and clusterable groups. */
export function partitionMarkers<T extends { eventId: string }>(
  markers: readonly T[],
  selectedId: string | null,
  nearbyIds: Iterable<string> = [],
): { selected: T | null; nearby: T[]; clusterable: T[] } {
  const highlight = new Set(nearbyIds);
  let selected: T | null = null;
  const nearby: T[] = [];
  const clusterable: T[] = [];
  for (const marker of markers) {
    if (selectedId && marker.eventId === selectedId) {
      if (!selected) {
        selected = marker;
      }
      continue;
    }
    if (new Set(nearbyIds).has(marker.eventId)) {
      nearby.push(marker);
      continue;
    }
    clusterable.push(marker);
  }
  return { selected, nearby, clusterable };
}

/** Default clustering configuration. */
export const CLUSTER_RADIUS = 64;
export const CLUSTER_MAX_ZOOM = 14;
/** supercluster expects [westLng, southLat, eastLng, northLat]. */
export const WORLD_CLUSTER_BBOX: [number, number, number, number] = [
  -180, -85, 180, 85,
];

/** Cluster index type with our property types. */
export type ClusterIndex = ReturnType<typeof createClusterIndex>;

interface ClusterProps {
  eventId: string;
  hazard: string;
  hazardLabel: string;
  title: string;
  freshness: "current" | "stale" | "unknown";
}

interface ClusterReduceProps {
  current: number;
  stale: number;
  unknown: number;
}

interface MarkerInput {
  eventId: string;
  hazard: string;
  hazardLabel: string;
  title: string;
  freshness: "current" | "stale" | "unknown";
  latitude: number;
  longitude: number;
}

/** Create a supercluster index from markers. */
export function createClusterIndex(
  markers: MarkerInput[],
  options: { radius?: number; maxZoom?: number } = {},
) {
  const index = new Supercluster<ClusterProps, ClusterReduceProps>({
    minZoom: 0,
    maxZoom: options.maxZoom ?? 14,
    minPoints: 2,
    radius: options.radius ?? 64,
    extent: 512,
    map: (props) => ({
      current: props.freshness === "current" ? 1 : 0,
      stale: props.freshness === "stale" ? 1 : 0,
      unknown: props.freshness === "unknown" ? 1 : 0,
    }),
    reduce: (accumulated, props) => {
      accumulated.current += props.current;
      accumulated.stale += props.stale;
      accumulated.unknown += props.unknown;
    },
  });

  const uniqueMarkers = dedupeMarkers(markers);
  const features = uniqueMarkers.map((marker) => ({
    type: "Feature" as const,
    geometry: {
      type: "Point" as const,
      coordinates: [marker.longitude, marker.latitude],
    },
    properties: {
      eventId: marker.eventId,
      hazard: marker.hazard,
      hazardLabel: marker.hazardLabel,
      title: marker.title,
      freshness: marker.freshness,
    },
  }));

  return index.load(features);
}

/** Event map point (single event). */
export interface EventMapPoint<T> {
  kind: "event";
  key: string;
  latitude: number;
  longitude: number;
  marker: T;
}

/** Cluster map point (cluster of events). */
export interface ClusterMapPoint {
  kind: "cluster";
  key: string;
  clusterId: number;
  latitude: number;
  longitude: number;
  count: number;
  current: number;
  stale: number;
  unknown: number;
  expansionZoom: number;
}

/** Union of event and cluster map points. */
export type MapPoint<T> = EventMapPoint<T> | ClusterMapPoint;

interface ClusterFeatureProperties {
  cluster: true;
  cluster_id: number;
  point_count: number;
  current: number;
  stale: number;
  unknown: number;
}

interface EventFeatureProperties {
  eventId: string;
  hazard: string;
  hazardLabel: string;
  title: string;
  freshness: "current" | "stale" | "unknown";
}

/**
 * Resolve the cluster index into drawable points for a zoom level.
 * Every loaded record appears exactly once, either as a single event or inside exactly one cluster.
 */
export function clusterMapPoints<T extends { eventId: string; latitude: number; longitude: number }>(
  index: ReturnType<typeof createClusterIndex>,
  markers: T[],
  zoom: number,
  bbox: [number, number, number, number] = [-180, -85, 180, 85],
): Array<{ kind: "event"; key: string; latitude: number; longitude: number; marker: T } | {
  kind: "cluster";
  key: string;
  clusterId: number;
  latitude: number;
  longitude: number;
  count: number;
  current: number;
  stale: number;
  unknown: number;
  expansionZoom: number;
}> {
  const safeZoom = Math.min(24, Math.max(0, Math.floor(zoom)));
  const byEventId = new Map(
    dedupeMarkers(markers).map((marker) => [marker.eventId, marker]),
  );
  const points: Array<{
    kind: "event";
    key: string;
    latitude: number;
    longitude: number;
    marker: T;
  } | {
    kind: "cluster";
    key: string;
    clusterId: number;
    latitude: number;
    longitude: number;
    count: number;
    current: number;
    stale: number;
    unknown: number;
    expansionZoom: number;
  }> = [];
  const seen = new Set<string>();

  for (const feature of index.getClusters([-180, -85, 180, 85], Math.min(24, Math.max(0, Math.floor(14))))) {
    const properties = feature.properties as ClusterFeatureProperties | EventFeatureProperties;
    if (properties && "cluster" in properties && properties.cluster) {
      const clusterProps = properties as ClusterFeatureProperties;
      const key = `cluster-${clusterProps.cluster_id}`;
      if (seen.has(key)) {
        continue;
      }
      seen.add(key);
      points.push({
        kind: "cluster",
        key,
        clusterId: clusterProps.cluster_id,
        longitude: feature.geometry.coordinates[0],
        latitude: feature.geometry.coordinates[1],
        count: clusterProps.point_count,
        current: clusterProps.current,
        stale: clusterProps.stale,
        unknown: clusterProps.unknown,
        expansionZoom: index.getClusterExpansionZoom(clusterProps.cluster_id),
      });
      continue;
    }

    const eventProps = properties as EventFeatureProperties;
    const eventId = eventProps.eventId;
    const marker = eventId ? byEventId.get(eventId) : undefined;
    if (!marker || seen.has(eventId)) {
      continue;
    }
    seen.add(eventId);
    points.push({
      kind: "event",
      key: eventId,
      latitude: marker.latitude,
      longitude: marker.longitude,
      marker,
    });
  }

  return points;
}

/** Event ids inside a cluster, for deterministic tests and accessible lists. */
export function clusterLeafIds(
  index: ReturnType<typeof createClusterIndex>,
  clusterId: number,
): string[] {
  return index
    .getLeaves(clusterId, Infinity)
    .map((leaf) => leaf.properties.eventId);
}

/** Total records accounted for by a point list; must equal the marker count. */
export function countMapPointEvents(points: Array<{ kind: "event" | "cluster"; count?: number }>): number {
  let total = 0;
  for (const point of points) {
    total += point.kind === "cluster" ? point.count ?? 0 : 1;
  }
  return total;
}