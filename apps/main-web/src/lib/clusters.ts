/**
 * Deterministic marker clustering for the Global Disaster Map.
 *
 * supercluster works on a Web-Mercator grid and is independent of Leaflet, so
 * the same index can be unit-tested in Node without a DOM. Leaflet remains the
 * only map renderer; this module only decides what is drawn at a zoom level.
 *
 * Counts here are counts of records that were actually passed in. Deduplicating
 * by event id before indexing is deliberate: a cluster must never claim more
 * records than the list/scope summary reports for the same filters.
 */

import Supercluster from "supercluster";
import type { Feature, Point } from "geojson";

import type { EventFreshness } from "./types";
import type { MarkerModel } from "./viewModel";

export interface ClusterMarkerProperties {
  eventId: string;
  hazard: string;
  hazardLabel: string;
  title: string;
  freshness: EventFreshness;
}

export interface ClusterSummary {
  current: number;
  stale: number;
  unknown: number;
}

export interface MarkerPartition {
  /** The selected marker, rendered outside the cluster index. */
  selected: MarkerModel | null;
  /** Nearby markers, rendered outside the cluster index so they stay visible. */
  nearby: MarkerModel[];
  /** Everything else, in input order, for supercluster. */
  clusterable: MarkerModel[];
}

/**
 * Selected and nearby records are drawn individually. Keeping them out of the
 * cluster index means clicking a cluster can never hide the event the detail
 * panel is describing, without duplicating that event on the map.
 */
export function partitionMarkers(
  markers: readonly MarkerModel[],
  selectedId: string | null,
  nearbyIds: Iterable<string> = [],
): MarkerPartition {
  const highlight = new Set(nearbyIds);
  let selected: MarkerModel | null = null;
  const nearby: MarkerModel[] = [];
  const clusterable: MarkerModel[] = [];
  for (const marker of markers) {
    if (selectedId && marker.eventId === selectedId) {
      if (!selected) {
        selected = marker;
      }
      continue;
    }
    if (highlight.has(marker.eventId)) {
      nearby.push(marker);
      continue;
    }
    clusterable.push(marker);
  }
  return { selected, nearby, clusterable };
}

export interface ClusterIndexOptions {
  radius?: number;
  maxZoom?: number;
}

export const CLUSTER_RADIUS = 64;
export const CLUSTER_MAX_ZOOM = 14;
/** supercluster expects [westLng, southLat, eastLng, northLat]. */
export const WORLD_CLUSTER_BBOX: [number, number, number, number] = [
  -180, -85, 180, 85,
];

export type ClusterIndex = Supercluster<ClusterMarkerProperties, ClusterSummary>;

function isFiniteCoordinate(latitude: number, longitude: number): boolean {
  return (
    Number.isFinite(latitude) &&
    Number.isFinite(longitude) &&
    latitude >= -90 &&
    latitude <= 90 &&
    longitude >= -180 &&
    longitude <= 180
  );
}

/** One record per event id, in input order. */
export function dedupeMarkers(markers: readonly MarkerModel[]): MarkerModel[] {
  const seen = new Set<string>();
  const unique: MarkerModel[] = [];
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

export function createClusterIndex(
  markers: readonly MarkerModel[],
  options: ClusterIndexOptions = {},
): ClusterIndex {
  const index = new Supercluster<ClusterMarkerProperties, ClusterSummary>({
    minZoom: 0,
    maxZoom: options.maxZoom ?? CLUSTER_MAX_ZOOM,
    minPoints: 2,
    radius: options.radius ?? CLUSTER_RADIUS,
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

  const features: Array<Feature<Point, ClusterMarkerProperties>> =
    dedupeMarkers(markers).map((marker) => ({
      type: "Feature",
      geometry: {
        type: "Point",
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

export interface EventMapPoint {
  kind: "event";
  key: string;
  latitude: number;
  longitude: number;
  marker: MarkerModel;
}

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
  /** Zoom level at which clicking the cluster separates its children. */
  expansionZoom: number;
}

export type MapPoint = EventMapPoint | ClusterMapPoint;

function clampZoom(zoom: number): number {
  if (!Number.isFinite(zoom)) {
    return 0;
  }
  return Math.min(24, Math.max(0, Math.floor(zoom)));
}

/**
 * Resolve the index into drawable points for a zoom level. Every loaded record
 * appears exactly once, either as a single event or inside exactly one cluster.
 */
export function clusterMapPoints(
  index: ClusterIndex,
  markers: readonly MarkerModel[],
  zoom: number,
  bbox: [number, number, number, number] = WORLD_CLUSTER_BBOX,
): MapPoint[] {
  const safeZoom = clampZoom(zoom);
  const byEventId = new Map(
    dedupeMarkers(markers).map((marker) => [marker.eventId, marker]),
  );
  const points: MapPoint[] = [];
  const seen = new Set<string>();

  for (const feature of index.getClusters(bbox, safeZoom)) {
    const properties = feature.properties;
    if (properties && "cluster" in properties && properties.cluster) {
      const key = `cluster-${properties.cluster_id}`;
      if (seen.has(key)) {
        continue;
      }
      seen.add(key);
      points.push({
        kind: "cluster",
        key,
        clusterId: properties.cluster_id,
        longitude: feature.geometry.coordinates[0],
        latitude: feature.geometry.coordinates[1],
        count: properties.point_count,
        current: properties.current,
        stale: properties.stale,
        unknown: properties.unknown,
        expansionZoom: index.getClusterExpansionZoom(properties.cluster_id),
      });
      continue;
    }

    const eventId = (properties as ClusterMarkerProperties)?.eventId;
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
  index: ClusterIndex,
  clusterId: number,
): string[] {
  return index
    .getLeaves(clusterId, Infinity)
    .map((leaf) => leaf.properties.eventId);
}

/** Total records accounted for by a point list; must equal the marker count. */
export function countMapPointEvents(points: readonly MapPoint[]): number {
  let total = 0;
  for (const point of points) {
    total += point.kind === "cluster" ? point.count : 1;
  }
  return total;
}
