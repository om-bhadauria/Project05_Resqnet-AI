/**
 * Shared MapLibre GL JS component for RESQNET-AI.
 *
 * Canonical map component used by both Main Website and Rescue Dashboard.
 * Supports globe/mercator projections, event/incident layers, clustering,
 * AOI drawing, risk zones, and configurable basemaps.
 */

import { useEffect, useRef, useState } from "react";
import {
  Map as MapLibreMap,
  NavigationControl,
  Popup,
  ScaleControl,
  setWorkerUrl,
  type GeoJSONSource,
  type MapGeoJSONFeature,
} from "maplibre-gl";
import maplibreWorkerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import "maplibre-gl/dist/maplibre-gl.css";
import type { Feature, FeatureCollection, Point, Polygon, MultiPolygon, Geometry, GeoJsonProperties } from "geojson";
import {
  TerraDraw,
  TerraDrawPolygonMode,
  TerraDrawRectangleMode,
  TerraDrawSelectMode,
} from "terra-draw";
import { TerraDrawMapLibreGLAdapter } from "terra-draw-maplibre-gl-adapter";

import {
  aoiFromGeoJson,
  type AoiGeometry,
  type AoiShape,
  type BasemapId,
  type FacilityMarkerOverlay,
  type ShelterMarkerOverlay,
  type RiskZonePolygon,
  type RoadClosureOverlay,
  type RouteAlternativeOverlay,
  type RoutePointMarker,
  type RouteSegmentOverlay,
  validateAoi,
  type MapViewport,
  type MapFocus,
  type AoiCommand,
  type MapApi,
} from "../lib/types";
import { buildFacilityFeatures } from "../lib/hospitals";
import { buildShelterFeatures } from "../lib/shelters";
import {
  buildRoadClosureFeatures,
  buildRouteAlternativeFeatures,
  buildRoutePointFeatures,
  buildRouteSegmentFeatures,
} from "../lib/routing";
import type { IncidentMarkerModel, DrawingMode } from "./types";
import {
  BASEMAP_GIBS_LAYER,
  BASEMAP_HILLSHADE_LAYER,
  BASEMAP_OSM_LAYER,
  activeBasemapSourceIds,
  basemapLayerState,
  buildWorkspaceStyle,
} from "../lib/mapStyle";
import {
  WORLD_CLUSTER_BBOX,
  clusterMapPoints,
  createClusterIndex,
  partitionMarkers,
} from "../lib/clustering";
import type { GeoBounds } from "../lib/types";
import type { MarkerModel } from "./types";
import {
  ensureClusterIcon,
  ensureEventIcon,
  ensureIncidentIcon,
} from "./mapIcons";

/**
 * MapLibre assembles its worker URL from `import.meta.url` at runtime, which
 * Vite cannot statically emit. Point it at the bundled asset explicitly so the
 * production build keeps working instead of requesting a missing file.
 */
setWorkerUrl(maplibreWorkerUrl);

const CLUSTER_SOURCE = "rq-geospatial-clusters";
const EVENT_SOURCE = "rq-geospatial-events";
const HIGHLIGHT_SOURCE = "rq-geospatial-highlight";
const INCIDENT_SOURCE = "rq-geospatial-incidents";
const RISK_ZONE_SOURCE = "rq-geospatial-risk-zones";
const ROUTE_ALTS_SOURCE = "rq-geospatial-route-alternatives";
const ROUTE_SEGS_SOURCE = "rq-geospatial-route-segments";
const CLOSURES_SOURCE = "rq-geospatial-road-closures";
const ROUTE_POINTS_SOURCE = "rq-geospatial-route-points";
const FACILITIES_SOURCE = "rq-geospatial-facilities";
const SHELTERS_SOURCE = "rq-geospatial-shelters";

const CLUSTER_HIT_LAYER = "rq-geospatial-cluster-hit";
const CLUSTER_ICON_LAYER = "rq-geospatial-cluster-icon";
const EVENT_HIT_LAYER = "rq-geospatial-event-hit";
const HIGHLIGHT_HALO_LAYER = "rq-geospatial-highlight-halo";
const HIGHLIGHT_ICON_LAYER = "rq-geospatial-highlight-icon";
const EVENT_ICON_LAYER = "rq-geospatial-event-icon";
const INCIDENT_HALO_LAYER = "rq-geospatial-incident-halo";
const INCIDENT_HIT_LAYER = "rq-geospatial-incident-hit";
const INCIDENT_ICON_LAYER = "rq-geospatial-incident-icon";
const RISK_ZONE_LAYER = "rq-geospatial-risk-zone";
const RISK_ZONE_HALO_LAYER = "rq-geospatial-risk-zone-halo";
const ROUTE_ALTS_LAYER = "rq-geospatial-route-alts";
const ROUTE_SEGS_HIT_LAYER = "rq-geospatial-route-segs-hit";
const ROUTE_SEGS_LAYER = "rq-geospatial-route-segs";
const CLOSURES_LAYER = "rq-geospatial-closures";
const ROUTE_POINTS_LAYER = "rq-geospatial-route-points-layer";
const FACILITIES_HALO_LAYER = "rq-geospatial-facilities-halo";
const FACILITIES_LAYER = "rq-geospatial-facilities-layer";
const SHELTERS_HALO_LAYER = "rq-geospatial-shelters-halo";
const SHELTERS_LAYER = "rq-geospatial-shelters-layer";

interface SharedMapProps {
  basemap: "default" | "satellite" | "terrain";
  markers: MarkerModel[];
  selectedId: string | null;
  nearby: ReadonlyMap<string, number>;
  contextMarker: MarkerModel | null;
  focus: { bounds: { west: number; south: number; east: number; north: number }; token: number } | null;
  resetToken: number;
  aoi: AoiGeometry | null;
  aoiCommand: { kind: "polygon" | "rectangle" | "edit" | "clear"; token: number } | null;
  /** Globe is opt-in so the advanced workspace keeps its flat working view. */
  projection?: "mercator" | "globe";
  initialCenter?: [number, number];
  initialZoom?: number;
  initialPitch?: number;
  initialBearing?: number;
  /**
   * Markers stay hidden below this zoom. The Overview uses it so the landing
   * globe is clean until the operator zooms toward a region.
   */
  markerMinZoom?: number;
  showBuiltinControls?: boolean;
  /** Public citizen-report markers on their own layer. */
  incidents?: IncidentMarkerModel[];
  selectedIncidentId?: string | null;
  /** Risk zone polygons for flood extent visualization. */
  riskZones?: RiskZonePolygon[];
  /** Phase 4 alternative route geometries. */
  routeAlternatives?: RouteAlternativeOverlay[];
  /** Phase 4 segment-level route risk overlays for the selected route. */
  routeSegments?: RouteSegmentOverlay[];
  selectedRouteSegmentId?: string | null;
  routePoints?: RoutePointMarker[];
  roadClosures?: RoadClosureOverlay[];
  /** Phase 5 verified/scoped medical facility markers. */
  facilities?: FacilityMarkerOverlay[];
  selectedFacilityId?: string | null;
  /** Phase 6 shelter & designated safe-zone markers. */
  shelters?: ShelterMarkerOverlay[];
  selectedShelterId?: string | null;
  apiRef?: { current: MapApi | null };
  onSelect: (eventId: string) => void;
  onSelectIncident?: (incidentId: string) => void;
  onSelectRiskZone?: (zoneId: string) => void;
  onSelectRouteSegment?: (segmentId: string) => void;
  onSelectRouteAlternative?: (routeIndex: number) => void;
  onSelectRoadClosure?: (closureId: string) => void;
  onSelectFacility?: (facilityId: string) => void;
  onSelectShelter?: (shelterId: string) => void;
  onMapClick?: (position: { latitude: number; longitude: number }) => void;
  /**
   * Emitted for a map context-menu/long-press. The host decides whether to
   * prefill a report; the renderer never submits anything.
   */
  onLocationPick?: (position: { latitude: number; longitude: number }) => void;
  onReady?: () => void;
  onFailure?: (message: string) => void;
  onViewport: (viewport: { zoom: number; bounds: { west: number; south: number; east: number; north: number } }) => void;
  onCursor: (position: { latitude: number; longitude: number } | null) => void;
  onAoiChange: (aoi: AoiGeometry | null) => void;
  onAoiError: (reason: string | null) => void;
  onAoiModeChange: (mode: "select" | "polygon" | "rectangle") => void;
  onBasemapError: () => void;
  ariaLabel: string;
}

interface EventProperties {
  eventId: string;
  hazard: string;
  hazardLabel: string;
  title: string;
  freshness: "current" | "stale" | "unknown";
  severity: string | null;
  icon: string;
  role?: "selected" | "context" | "nearby";
}

interface ClusterProperties {
  cluster: true;
  count: number;
  current: number;
  stale: number;
  unknown: number;
  expansionZoom: number;
  longitude: number;
  latitude: number;
  icon: string;
}

interface IncidentProperties {
  incidentId: string;
  category: string;
  label: string;
  verificationStatus: string;
  estimatedRisk: string | null;
  isDemo: boolean;
  icon: string;
  selected: boolean;
}

type EventFeature = Feature<Point, EventProperties>;
type ClusterFeature = Feature<Point, ClusterProperties>;
type IncidentFeature = Feature<Point, IncidentProperties>;

interface EventProperties {
  eventId: string;
  hazard: string;
  hazardLabel: string;
  title: string;
  freshness: "current" | "stale" | "unknown";
  severity: string | null;
  icon: string;
  role?: "selected" | "context" | "nearby";
}

interface ClusterProperties {
  cluster: true;
  count: number;
  current: number;
  stale: number;
  unknown: number;
  expansionZoom: number;
  longitude: number;
  latitude: number;
  icon: string;
}

interface IncidentProperties {
  incidentId: string;
  category: string;
  label: string;
  verificationStatus: string;
  estimatedRisk: string | null;
  isDemo: boolean;
  icon: string;
  selected: boolean;
}

function emptyCollection(): FeatureCollection<Point> {
  return { type: "FeatureCollection", features: [] };
}

function isGeospatialFeature(
  feature: MapGeoJSONFeature,
): feature is MapGeoJSONFeature & { properties: EventProperties } {
  return typeof feature.properties?.eventId === "string";
}

function isIncidentFeature(
  feature: MapGeoJSONFeature,
): feature is MapGeoJSONFeature & { properties: IncidentProperties } {
  return typeof feature.properties?.incidentId === "string";
}

export function SharedMap({
  basemap,
  markers,
  selectedId,
  nearby,
  contextMarker,
  focus,
  resetToken,
  aoi,
  aoiCommand,
  projection = "mercator",
  initialCenter = [18, 8],
  initialZoom = 1.6,
  initialPitch = 0,
  initialBearing = 0,
  markerMinZoom = 0,
  showBuiltinControls = true,
  incidents = [],
  selectedIncidentId = null,
  riskZones = [],
  routeAlternatives = [],
  routeSegments = [],
  selectedRouteSegmentId = null,
  routePoints = [],
  roadClosures = [],
  facilities = [],
  selectedFacilityId = null,
  shelters = [],
  selectedShelterId = null,
  apiRef,
  onSelect,
  onSelectIncident,
  onSelectRiskZone,
  onSelectRouteSegment,
  onSelectRouteAlternative,
  onSelectRoadClosure,
  onSelectFacility,
  onSelectShelter,
  onMapClick,
  onLocationPick,
  onReady,
  onFailure,
  onViewport,
  onCursor,
  onAoiChange,
  onAoiError,
  onAoiModeChange,
  onBasemapError,
  ariaLabel,
}: SharedMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const terraRef = useRef<TerraDraw | null>(null);
  const panControlRef = useRef<(enabled: boolean) => void>(() => {});
  const popupRef = useRef<Popup | null>(null);
  const [ready, setReady] = useState(false);
  const [mapFailure, setMapFailure] = useState<string | null>(null);
  const latest = useRef({
    basemap,
    selectedId,
    markerMinZoom,
    onSelect,
    onSelectIncident,
    onSelectRiskZone,
    onSelectRouteSegment,
    onSelectRouteAlternative,
    onSelectRoadClosure,
    onSelectFacility,
    onSelectShelter,
    onMapClick,
    onLocationPick,
    onReady,
    onFailure,
    onViewport,
    onCursor,
    onAoiChange,
    onAoiError,
    onAoiModeChange,
    onBasemapError,
  });
  latest.current = {
    basemap,
    selectedId,
    markerMinZoom,
    onSelect,
    onSelectIncident,
    onSelectRiskZone,
    onSelectRouteSegment,
    onSelectRouteAlternative,
    onSelectRoadClosure,
    onSelectFacility,
    onSelectShelter,
    onMapClick,
    onLocationPick,
    onReady,
    onFailure,
    onViewport,
    onCursor,
    onAoiChange,
    onAoiError,
    onAoiModeChange,
    onBasemapError,
  };
  const drawnShape = useRef<AoiShape | null>(aoi?.shape ?? null);
  const lastFocusToken = useRef(focus?.token ?? 0);
  const lastResetToken = useRef(resetToken);
  const lastAoiCommand = useRef(aoiCommand?.token ?? -1);
  const reportedSource = useRef<string | null>(null);

  const partition = partitionMarkers(
    markers,
    selectedId,
    [...nearby.keys()],
  );
  const baseHighlights: Array<{
    marker: MarkerModel;
    role: "selected" | "context" | "nearby";
  }> = [];
  if (partition.selected) {
    baseHighlights.push({ marker: partition.selected, role: "selected" });
  } else if (contextMarker) {
    baseHighlights.push({ marker: contextMarker, role: "context" });
  }

  const renderRef = useRef<() => void>(() => {});
  renderRef.current = () => {
    const map = mapRef.current;
    if (!map) {
      return;
    }
    const clusterSource = map.getSource(CLUSTER_SOURCE) as
      | GeoJSONSource
      | undefined;
    const eventSource = map.getSource(EVENT_SOURCE) as
      | GeoJSONSource
      | undefined;
    const highlightSource = map.getSource(HIGHLIGHT_SOURCE) as
      | GeoJSONSource
      | undefined;
    if (!clusterSource || !eventSource || !highlightSource) {
      return;
    }

    // The immersive Overview deliberately starts with no markers. Selected
    // highlights stay visible so a search result or shared event link still
    // has a map anchor before the operator zooms into a region.
    const markersVisible = map.getZoom() >= latest.current.markerMinZoom;
    const clusterable = markersVisible ? partition.clusterable : [];
    const nearbyMarkers = markersVisible ? partition.nearby : [];
    const highlightRows = [...baseHighlights];
    if (markersVisible) {
      for (const marker of nearbyMarkers) {
        highlightRows.push({ marker, role: "nearby" });
      }
    }
    containerRef.current?.setAttribute(
      "data-markers-visible",
      markersVisible ? "true" : "false",
    );
    const index = createClusterIndex(clusterable);
    const points = clusterMapPoints(
      index,
      clusterable,
      map.getZoom(),
      WORLD_CLUSTER_BBOX,
    );
    const clusterFeatures: ClusterFeature[] = [];
    const eventFeatures: EventFeature[] = [];

    for (const point of points) {
      if (point.kind === "cluster") {
        const mixed = point.current < point.count;
        clusterFeatures.push({
          type: "Feature",
          geometry: {
            type: "Point",
            coordinates: [point.longitude, point.latitude],
          },
          properties: {
            cluster: true,
            count: point.count,
            current: point.current,
            stale: point.stale,
            unknown: point.unknown,
            expansionZoom: point.expansionZoom,
            longitude: point.longitude,
            latitude: point.latitude,
            icon: ensureClusterIcon(map, point.count, mixed),
          },
        });
        continue;
      }
      eventFeatures.push({
        type: "Feature",
        geometry: {
          type: "Point",
          coordinates: [point.longitude, point.latitude],
        },
        properties: {
          eventId: point.marker.eventId,
          hazard: point.marker.hazard,
          hazardLabel: point.marker.hazardLabel,
          title: point.marker.title,
          freshness: point.marker.freshness,
          severity: point.marker.severity,
          icon: ensureEventIcon(map, point.marker),
        },
      });
    }

    const highlightFeatures: EventFeature[] = highlightRows.map((row) => ({
      type: "Feature",
      geometry: {
        type: "Point",
        coordinates: [row.marker.longitude, row.marker.latitude],
      },
      properties: {
        eventId: row.marker.eventId,
        hazard: row.marker.hazard,
        hazardLabel: row.marker.hazardLabel,
        title: row.marker.title,
        freshness: row.marker.freshness,
        severity: row.marker.severity,
        icon: ensureEventIcon(map, row.marker),
        role: row.role,
      },
    }));

    clusterSource.setData({
      type: "FeatureCollection",
      features: clusterFeatures,
    });
    eventSource.setData({
      type: "FeatureCollection",
      features: eventFeatures,
    });
    highlightSource.setData({
      type: "FeatureCollection",
      features: highlightFeatures,
    });
  };

  useEffect(() => {
    if (!ready) {
      return;
    }
    renderRef.current();
    // Marker, selection, or nearby changes redraw the current zoom level.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, markers, selectedId, nearby, contextMarker]);

  useEffect(() => {
    if (!ready) {
      return;
    }
    const map = mapRef.current;
    const source = map?.getSource(INCIDENT_SOURCE) as GeoJSONSource | undefined;
    if (!map || !source) {
      return;
    }
    const features: IncidentFeature[] = incidents.map((incident) => ({
      type: "Feature",
      geometry: {
        type: "Point",
        coordinates: [incident.longitude, incident.latitude],
      },
      properties: {
        incidentId: incident.incidentId,
        category: incident.category,
        label: incident.label,
        verificationStatus: incident.verificationStatus,
        estimatedRisk: incident.estimatedRisk,
        isDemo: incident.isDemo,
        icon: ensureIncidentIcon(map, incident),
        selected: selectedIncidentId === incident.incidentId,
      },
    }));
    source.setData({ type: "FeatureCollection", features });
  }, [ready, incidents, selectedIncidentId]);

  useEffect(() => {
    if (!ready) {
      return;
    }
    const map = mapRef.current;
    const source = map?.getSource(RISK_ZONE_SOURCE) as GeoJSONSource | undefined;
    if (!map || !source) {
      return;
    }
    const features = riskZones.map((zone) => ({
      type: "Feature" as const,
      geometry: zone.geometry as Geometry,
      properties: {
        id: zone.id,
        title: zone.title,
        riskLevel: zone.riskLevel,
        score: zone.score,
        confidence: zone.confidence,
        depthEstimateCm: zone.depthEstimateCm,
        source: zone.source,
        provenance: zone.provenance,
        assessedAt: zone.assessedAt,
        freshness: zone.freshness,
        methodVersion: zone.methodVersion,
        uncertaintyNote: zone.uncertaintyNote,
        isDemo: zone.isDemo,
      },
    }));
    source.setData({ type: "FeatureCollection", features });
  }, [ready, riskZones]);

  useEffect(() => {
    if (!ready) return;
    const map = mapRef.current;
    const altsSource = map?.getSource(ROUTE_ALTS_SOURCE) as GeoJSONSource | undefined;
    const segsSource = map?.getSource(ROUTE_SEGS_SOURCE) as GeoJSONSource | undefined;
    const ptsSource = map?.getSource(ROUTE_POINTS_SOURCE) as GeoJSONSource | undefined;
    const closureSource = map?.getSource(CLOSURES_SOURCE) as GeoJSONSource | undefined;
    if (!map || !altsSource || !segsSource || !ptsSource || !closureSource) return;

    altsSource.setData({
      type: "FeatureCollection",
      features: buildRouteAlternativeFeatures(routeAlternatives),
    });
    segsSource.setData({
      type: "FeatureCollection",
      features: buildRouteSegmentFeatures(routeSegments, selectedRouteSegmentId),
    });
    ptsSource.setData({
      type: "FeatureCollection",
      features: buildRoutePointFeatures(routePoints),
    });
    closureSource.setData({
      type: "FeatureCollection",
      features: buildRoadClosureFeatures(roadClosures),
    });
    const facilitiesSource = map?.getSource(FACILITIES_SOURCE) as GeoJSONSource | undefined;
    facilitiesSource?.setData({
      type: "FeatureCollection",
      features: buildFacilityFeatures(facilities, selectedFacilityId),
    });
    const sheltersSource = map?.getSource(SHELTERS_SOURCE) as GeoJSONSource | undefined;
    sheltersSource?.setData({
      type: "FeatureCollection",
      features: buildShelterFeatures(shelters, selectedShelterId),
    });
  }, [
    ready,
    routeAlternatives,
    routeSegments,
    selectedRouteSegmentId,
    routePoints,
    roadClosures,
    facilities,
    selectedFacilityId,
    shelters,
    selectedShelterId,
  ]);

  useEffect(() => {
    if (!containerRef.current) {
      return;
    }
    let disposed = false;
    let map: MapLibreMap;
    try {
      map = new MapLibreMap({
        container: containerRef.current,
        style: buildWorkspaceStyle(projection),
        center: initialCenter,
        zoom: initialZoom,
        pitch: initialPitch,
        bearing: initialBearing,
        minZoom: 0,
        maxZoom: 18,
        maxPitch: projection === "globe" ? 85 : 60,
        attributionControl: false,
        dragRotate: true,
      });
    } catch (error) {
      const message =
        error instanceof Error
          ? error.message
          : "The map renderer could not start.";
      setMapFailure(message);
      latest.current.onFailure?.(message);
      return;
    }
    mapRef.current = map;
    if (projection === "globe") {
      // Real MapLibre globe projection, not a flat map styled as a sphere.
      // MapLibre requires the style to be loaded before projection and sky
      // can be changed, so apply it on style.load when necessary.
      containerRef.current.dataset.projection = "globe";
      const applyGlobe = () => {
        try {
          if (map.getProjection()?.type !== "globe") {
            map.setProjection({ type: "globe" });
          }
          containerRef.current?.setAttribute("data-projection-active", "globe");
        } catch (error) {
          containerRef.current?.setAttribute(
            "data-projection-error",
            error instanceof Error ? error.message : "globe projection failed",
          );
          return;
        }
        try {
          map.setSky({
            "sky-color": "#07141f",
            "horizon-color": "#143d51",
            "fog-color": "#061019",
            "sky-horizon-blend": 0.55,
            "horizon-fog-blend": 0.6,
            "fog-ground-blend": 0.65,
            "atmosphere-blend": [
              "interpolate",
              ["linear"],
              ["zoom"],
              0,
              0.9,
              6,
              0,
            ],
          });
        } catch {
          // Atmosphere is decorative; the globe still renders without it.
        }
      };
      if (map.isStyleLoaded()) {
        applyGlobe();
      } else {
        map.once("style.load", applyGlobe);
      }
    } else {
      containerRef.current.dataset.projection = "mercator";
    }
    if (showBuiltinControls) {
      map.addControl(
        new NavigationControl({
          showZoom: true,
          showCompass: true,
          visualizePitch: false,
        }),
        "top-left",
      );
      map.addControl(
        new ScaleControl({ unit: "metric", maxWidth: 130 }),
        "bottom-right",
      );
    }
    if (apiRef) {
      apiRef.current = {
        zoomIn: () => map.zoomIn({ duration: 350 }),
        zoomOut: () => map.zoomOut({ duration: 350 }),
        resetNorth: () => map.easeTo({ bearing: 0, pitch: 0, duration: 450 }),
        resetView: () =>
          map.easeTo({
            center: initialCenter,
            zoom: initialZoom,
            bearing: initialBearing,
            pitch: initialPitch,
            duration: 800,
          }),
        flyToBounds: (bounds) =>
          map.fitBounds(
            [
              [bounds.west, bounds.south],
              [bounds.east, bounds.north],
            ],
            { padding: 72, maxZoom: 8, duration: 850 },
          ),
        flyToEvent: (longitude, latitude, zoom = 6) =>
          map.easeTo({
            center: [longitude, latitude],
            zoom: Math.max(zoom, latest.current.markerMinZoom + 1),
            duration: 900,
          }),
        getZoom: () => map.getZoom(),
      };
    }

    const canvas = map.getCanvas();
    canvas.setAttribute("tabindex", "0");
    canvas.setAttribute("role", "application");

    const emitViewport = () => {
      const bounds = map.getBounds();
      latest.current.onViewport({
        zoom: map.getZoom(),
        bounds: {
          west: bounds.getWest(),
          south: bounds.getSouth(),
          east: bounds.getEast(),
          north: bounds.getNorth(),
        },
      });
    };

    const showPopup = (
      feature: MapGeoJSONFeature,
      longitude: number,
      latitude: number,
    ) => {
      if (!popupRef.current) {
        return;
      }
      const element = document.createElement("div");
      element.className = "rq-geo-popup-body";
      if (isIncidentFeature(feature)) {
        const properties = feature.properties;
        const title = document.createElement("strong");
        title.textContent = properties.label;
        const meta = document.createElement("span");
        meta.textContent = `Public report · ${properties.verificationStatus} · approximate location${
          properties.estimatedRisk
            ? ` · estimated risk ${properties.estimatedRisk}`
            : ""
        }`;
        element.append(title, meta);
      } else if (isGeospatialFeature(feature)) {
        const properties = feature.properties;
        const title = document.createElement("strong");
        title.textContent = properties.title;
        const meta = document.createElement("span");
        meta.textContent = `${properties.hazardLabel} · ${properties.freshness} freshness${
          properties.severity
            ? ` · provider severity ${properties.severity}`
            : ""
        }`;
        element.append(title, meta);
      } else {
        const properties = feature.properties as ClusterProperties;
        const title = document.createElement("strong");
        title.textContent = `${properties.count} plotted records`;
        const meta = document.createElement("span");
        meta.textContent = "Cluster · click to zoom in";
        element.append(title, meta);
      }
      popupRef.current
        .setLngLat([longitude, latitude])
        .setDOMContent(element)
        .addTo(map);
    };

    const addEventLayers = () => {
      if (map.getSource(CLUSTER_SOURCE)) {
        return;
      }
      map.addSource(CLUSTER_SOURCE, {
        type: "geojson",
        data: emptyCollection(),
      });
      map.addSource(EVENT_SOURCE, {
        type: "geojson",
        data: emptyCollection(),
      });
      map.addSource(HIGHLIGHT_SOURCE, {
        type: "geojson",
        data: emptyCollection(),
      });
      map.addSource(INCIDENT_SOURCE, {
        type: "geojson",
        data: emptyCollection(),
      });
      map.addSource(RISK_ZONE_SOURCE, {
        type: "geojson",
        data: emptyCollection(),
      });
      map.addSource(ROUTE_ALTS_SOURCE, {
        type: "geojson",
        data: emptyCollection(),
      });
      map.addSource(ROUTE_SEGS_SOURCE, {
        type: "geojson",
        data: emptyCollection(),
      });
      map.addSource(CLOSURES_SOURCE, {
        type: "geojson",
        data: emptyCollection(),
      });
      map.addSource(ROUTE_POINTS_SOURCE, {
        type: "geojson",
        data: emptyCollection(),
      });
      map.addSource(FACILITIES_SOURCE, {
        type: "geojson",
        data: emptyCollection(),
      });
      map.addSource(SHELTERS_SOURCE, {
        type: "geojson",
        data: emptyCollection(),
      });

      map.addLayer({
        id: CLUSTER_HIT_LAYER,
        type: "circle",
        source: CLUSTER_SOURCE,
        paint: {
          "circle-radius": 22,
          "circle-color": "#000000",
          "circle-opacity": 0.01,
        },
      });
      map.addLayer({
        id: CLUSTER_ICON_LAYER,
        type: "symbol",
        source: CLUSTER_SOURCE,
        layout: {
          "icon-image": ["get", "icon"],
          "icon-size": 1,
          "icon-allow-overlap": true,
          "icon-ignore-placement": true,
        },
      });
      map.addLayer({
        id: EVENT_HIT_LAYER,
        type: "circle",
        source: EVENT_SOURCE,
        paint: {
          "circle-radius": 11,
          "circle-color": "#000000",
          "circle-opacity": 0.01,
        },
      });
      map.addLayer({
        id: HIGHLIGHT_HALO_LAYER,
        type: "circle",
        source: HIGHLIGHT_SOURCE,
        paint: {
          "circle-radius": [
            "match",
            ["get", "role"],
            "nearby",
            9,
            12,
          ],
          "circle-color": [
            "match",
            ["get", "role"],
            "context",
            "#d3a04a",
            "nearby",
            "#68c4e2",
            "#8ad6ee",
          ],
          "circle-opacity": 0.16,
          "circle-stroke-color": [
            "match",
            ["get", "role"],
            "context",
            "#d3a04a",
            "nearby",
            "#68c4e2",
            "#8ad6ee",
          ],
          "circle-stroke-width": 2,
          "circle-stroke-opacity": 0.95,
        },
      });
      map.addLayer({
        id: EVENT_ICON_LAYER,
        type: "symbol",
        source: EVENT_SOURCE,
        layout: {
          "icon-image": ["get", "icon"],
          "icon-size": 1,
          "icon-allow-overlap": true,
          "icon-ignore-placement": true,
        },
      });
      map.addLayer({
        id: HIGHLIGHT_ICON_LAYER,
        type: "symbol",
        source: HIGHLIGHT_SOURCE,
        layout: {
          "icon-image": ["get", "icon"],
          "icon-size": 1,
          "icon-allow-overlap": true,
          "icon-ignore-placement": true,
        },
      });
      map.addLayer({
        id: INCIDENT_HALO_LAYER,
        type: "circle",
        source: INCIDENT_SOURCE,
        paint: {
          "circle-radius": ["case", ["get", "selected"], 15, 10],
          "circle-color": ["case", ["get", "selected"], "#8ad6ee", "#d3a04a"],
          "circle-opacity": ["case", ["get", "selected"], 0.2, 0.08],
          "circle-stroke-color": [
            "case",
            ["get", "selected"],
            "#8ad6ee",
            "#d3a04a",
          ],
          "circle-stroke-width": ["case", ["get", "selected"], 2.2, 1.2],
          "circle-stroke-opacity": 0.9,
        },
      });
      map.addLayer({
        id: INCIDENT_HIT_LAYER,
        type: "circle",
        source: INCIDENT_SOURCE,
        paint: {
          "circle-radius": 18,
          "circle-color": "#000000",
          "circle-opacity": 0.01,
        },
      });
      map.addLayer({
        id: INCIDENT_ICON_LAYER,
        type: "symbol",
        source: INCIDENT_SOURCE,
        layout: {
          "icon-image": ["get", "icon"],
          "icon-size": 1,
          "icon-allow-overlap": true,
          "icon-ignore-placement": true,
        },
      });
      // Risk zone polygons layer
      map.addLayer({
        id: RISK_ZONE_HALO_LAYER,
        type: "line",
        source: RISK_ZONE_SOURCE,
        paint: {
          "line-color": [
            "match",
            ["get", "riskLevel"],
            "critical",
            "#b93838",
            "high",
            "#cf7373",
            "moderate",
            "#d3a04a",
            "elevated",
            "#d3a04a",
            "low",
            "#68c4e2",
            "lower",
            "#68c4e2",
            "#8f9eb0",
          ],
          "line-width": 3,
          "line-opacity": 0.85,
        },
      });
      map.addLayer({
        id: RISK_ZONE_LAYER,
        type: "fill",
        source: RISK_ZONE_SOURCE,
        paint: {
          "fill-color": [
            "match",
            ["get", "riskLevel"],
            "critical",
            "#b93838",
            "high",
            "#cf7373",
            "moderate",
            "#d3a04a",
            "elevated",
            "#d3a04a",
            "low",
            "#68c4e2",
            "lower",
            "#68c4e2",
            "#8f9eb0",
          ],
          "fill-opacity": 0.3,
          "fill-outline-color": [
            "match",
            ["get", "riskLevel"],
            "critical",
            "#b93838",
            "high",
            "#cf7373",
            "moderate",
            "#d3a04a",
            "elevated",
            "#d3a04a",
            "low",
            "#68c4e2",
            "lower",
            "#68c4e2",
            "#8f9eb0",
          ],
        },
      });
      // Phase 4 Safe Routing layers
      map.addLayer({
        id: ROUTE_ALTS_LAYER,
        type: "line",
        source: ROUTE_ALTS_SOURCE,
        layout: { "line-cap": "round", "line-join": "round" },
        paint: {
          "line-color": "#94a3b8",
          "line-width": 3,
          "line-opacity": 0.65,
          "line-dasharray": [2, 2],
        },
      });
      map.addLayer({
        id: ROUTE_SEGS_HIT_LAYER,
        type: "line",
        source: ROUTE_SEGS_SOURCE,
        layout: { "line-cap": "round", "line-join": "round" },
        paint: {
          "line-color": "#000000",
          "line-width": 16,
          "line-opacity": 0.01,
        },
      });
      map.addLayer({
        id: ROUTE_SEGS_LAYER,
        type: "line",
        source: ROUTE_SEGS_SOURCE,
        layout: { "line-cap": "round", "line-join": "round" },
        paint: {
          "line-color": [
            "match",
            ["get", "category"],
            "verified_road_impact",
            "#dc2626",
            "reported_obstruction",
            "#f97316",
            "predicted_flood_risk",
            "#eab308",
            "nearby_hazard_unconfirmed",
            "#facc15",
            "insufficient_data",
            "#64748b",
            "no_observed_hazard",
            "#0ea5e9",
            "#0ea5e9",
          ],
          "line-width": ["case", ["==", ["get", "selected"], true], 7, 4.5],
          "line-opacity": 0.92,
        },
      });
      map.addLayer({
        id: CLOSURES_LAYER,
        type: "circle",
        source: CLOSURES_SOURCE,
        paint: {
          "circle-radius": 8,
          "circle-color": ["case", ["==", ["get", "verified"], true], "#dc2626", "#f59e0b"],
          "circle-stroke-color": "#ffffff",
          "circle-stroke-width": 2,
        },
      });
      map.addLayer({
        id: ROUTE_POINTS_LAYER,
        type: "circle",
        source: ROUTE_POINTS_SOURCE,
        paint: {
          "circle-radius": 9,
          "circle-color": [
            "match",
            ["get", "role"],
            "origin",
            "#0284c7",
            "destination",
            "#10b981",
            "#6366f1",
          ],
          "circle-stroke-color": "#ffffff",
          "circle-stroke-width": 2.5,
        },
      });
      map.addLayer({
        id: FACILITIES_HALO_LAYER,
        type: "circle",
        source: FACILITIES_SOURCE,
        paint: {
          "circle-radius": ["case", ["==", ["get", "selected"], true], 14, 11],
          "circle-color": ["case", ["==", ["get", "verified"], true], "#0ea5e9", "#64748b"],
          "circle-opacity": ["case", ["==", ["get", "selected"], true], 0.38, 0.16],
        },
      });
      map.addLayer({
        id: FACILITIES_LAYER,
        type: "circle",
        source: FACILITIES_SOURCE,
        paint: {
          "circle-radius": ["case", ["==", ["get", "selected"], true], 9, 7],
          "circle-color": [
            "case",
            ["!=", ["get", "verified"], true],
            "#6366f1",
            [
              "match",
              ["get", "operationalStatus"],
              "operational",
              "#059669",
              "limited",
              "#d97706",
              "temporarily_unavailable",
              "#dc2626",
              "closed",
              "#dc2626",
              "#0284c7",
            ],
          ],
          "circle-stroke-color": "#ffffff",
          "circle-stroke-width": ["case", ["==", ["get", "verified"], true], 2.5, 1.5],
          "circle-opacity": ["case", ["==", ["get", "verified"], true], 0.96, 0.78],
        },
      });
      map.addLayer({
        id: SHELTERS_HALO_LAYER,
        type: "circle",
        source: SHELTERS_SOURCE,
        paint: {
          "circle-radius": ["case", ["==", ["get", "selected"], true], 15, ["==", ["get", "isSafeZone"], true], 13, 11],
          "circle-color": ["case", ["==", ["get", "isSafeZone"], true], "#6366f1", "#0284c7"],
          "circle-opacity": ["case", ["==", ["get", "selected"], true], 0.36, 0.16],
        },
      });
      map.addLayer({
        id: SHELTERS_LAYER,
        type: "circle",
        source: SHELTERS_SOURCE,
        paint: {
          "circle-radius": ["case", ["==", ["get", "selected"], true], 10, ["==", ["get", "isSafeZone"], true], 9, 7],
          "circle-color": [
            "case",
            ["!=", ["get", "verified"], true],
            "#64748b",
            [
              "match",
              ["get", "operationalStatus"],
              "limited_capacity",
              "#d97706",
              "temporarily_unavailable",
              "#dc2626",
              "closed",
              "#dc2626",
              ["case", ["==", ["get", "isSafeZone"], true], "#6366f1", "#0284c7"],
            ],
          ],
          "circle-stroke-color": ["case", ["==", ["get", "isSafeZone"], true], "#c7d2fe", "#ffffff"],
          "circle-stroke-width": ["case", ["==", ["get", "verified"], true], 2.5, 1.5],
          "circle-opacity": ["case", ["==", ["get", "verified"], true], 0.95, 0.78],
        },
      });
    };

    const startTerraDraw = () => {
      if (terraRef.current) {
        return;
      }
      const aoiStyle = {
        fillColor: "#68c4e2",
        fillOpacity: 0.14,
        outlineColor: "#68c4e2",
        outlineOpacity: 0.95,
        outlineWidth: 2,
        closingPointColor: "#8ad6ee",
        closingPointWidth: 5,
        closingPointOutlineColor: "#08121b",
        closingPointOutlineWidth: 2,
        coordinatePointColor: "#8ad6ee",
        coordinatePointWidth: 5,
        coordinatePointOutlineColor: "#08121b",
        coordinatePointOutlineWidth: 2,
        editedPointColor: "#d3a04a",
        editedPointWidth: 5,
        editedPointOutlineColor: "#08121b",
        editedPointOutlineWidth: 2,
      } as const;
      const draw = new TerraDraw({
        adapter: new TerraDrawMapLibreGLAdapter({ map }),
        modes: [
          new TerraDrawRectangleMode({ styles: aoiStyle }),
          new TerraDrawPolygonMode({ styles: aoiStyle }),
          new TerraDrawSelectMode({
            flags: {
              polygon: {
                feature: {
                  draggable: true,
                  coordinates: {
                    draggable: true,
                    midpoints: true,
                    deletable: true,
                  },
                },
              },
              rectangle: {
                feature: {
                  draggable: true,
                },
              },
            },
            styles: {
              selectedPolygonColor: "#68c4e2",
              selectedPolygonFillOpacity: 0.18,
              selectedPolygonOutlineColor: "#8ad6ee",
              selectedPolygonOutlineWidth: 2,
              selectionPointColor: "#8ad6ee",
              selectionPointWidth: 7,
              selectionPointOutlineColor: "#08121b",
              selectionPointOutlineWidth: 2,
              midPointColor: "#d3a04a",
              midPointWidth: 5,
              midPointOutlineColor: "#08121b",
              midPointOutlineWidth: 2,
            },
          }),
        ],
      });
      draw.start();
      terraRef.current = draw;
      draw.setMode("select");

      /**
       * The adapter normally toggles panning with the drawing mode, but that
       * proved unreliable with MapLibre 6 here: a rectangle drag panned the
       * map instead of drawing. Keep panning off explicitly while a draw mode
       * is active, and restore it as soon as drawing ends.
       */
      const setPanEnabled = (enabled: boolean) => {
        if (enabled) {
          map.dragPan.enable();
          map.dragRotate.enable();
        } else {
          map.dragPan.disable();
          map.dragRotate.disable();
        }
      };
      panControlRef.current = setPanEnabled;

      const readShape = (): AoiShape | null => drawnShape.current;

      draw.on("finish", (id, context) => {
        // Select-mode drags and coordinate edits also emit "finish". They are
        // handled by the "change" listener below; treating them as a new draw
        // would reclassify a moved rectangle as a polygon.
        if (context.action !== "draw") {
          return;
        }
        const feature = draw.getSnapshotFeature(id);
        if (!feature) {
          return;
        }
        const shape: AoiShape =
          context.mode === "rectangle" ? "rectangle" : "polygon";
        const candidate = aoiFromGeoJson(feature.geometry as { type: "Polygon"; coordinates: Array<Array<[number, number]>> }, shape);
        if (!candidate) {
          draw.removeFeatures([id]);
          latest.current.onAoiChange(null);
          latest.current.onAoiError("The drawn geometry is not a polygon.");
          setPanEnabled(true);
          draw.setMode("select");
          latest.current.onAoiModeChange("select");
          return;
        }
        const validation = validateAoi(candidate);
        if (!validation.valid) {
          draw.removeFeatures([id]);
          latest.current.onAoiChange(null);
          latest.current.onAoiError(validation.reason ?? null);
          setPanEnabled(true);
          draw.setMode("select");
          latest.current.onAoiModeChange("select");
          return;
        }
        drawnShape.current = shape;
        latest.current.onAoiChange(candidate);
        latest.current.onAoiError(null);
        setPanEnabled(true);
        draw.setMode("select");
        latest.current.onAoiModeChange("select");
      });

      draw.on("change", () => {
        if (draw.getMode() !== "select") {
          return;
        }
        const shape = readShape();
        if (!shape) {
          return;
        }
        const snapshot = draw.getSnapshot();
        if (snapshot.length !== 1) {
          return;
        }
        const candidate = aoiFromGeoJson(snapshot[0].geometry as { type: "Polygon"; coordinates: Array<Array<[number, number]>> }, shape);
        if (!candidate) {
          latest.current.onAoiError("The edited geometry is not a polygon.");
          return;
        }
        const validation = validateAoi(candidate);
        if (!validation.valid) {
          latest.current.onAoiError(validation.reason ?? null);
          return;
        }
        latest.current.onAoiChange(candidate);
        latest.current.onAoiError(null);
      });

      const handleKey = (event: KeyboardEvent) => {
        if (event.key !== "Escape") {
          return;
        }
        if (draw.getMode() === "rectangle" || draw.getMode() === "polygon") {
          setPanEnabled(true);
          draw.setMode("select");
          latest.current.onAoiModeChange("select");
        }
      };
      window.addEventListener("keydown", handleKey);
      return () => window.removeEventListener("keydown", handleKey);
    };

    let removeTerraKeyHandler: (() => void) | undefined;

    map.on("load", () => {
      if (disposed) {
        return;
      }
      try {
        addEventLayers();
      } catch (err) {
        console.warn("[SharedMap] Failed to register event layers:", err);
      }
      try {
        removeTerraKeyHandler = startTerraDraw();
      } catch (err) {
        console.warn("[SharedMap] Failed to initialize TerraDraw:", err);
      }
      setReady(true);
      try {
        map.resize();
        emitViewport();
        renderRef.current();
      } catch (err) {
        console.warn("[SharedMap] Initial render sync failed:", err);
      }
      latest.current.onReady?.();
    });

    map.on("moveend", () => {
      if (disposed) {
        return;
      }
      renderRef.current();
      emitViewport();
    });

    map.on("mousemove", (event) => {
      latest.current.onCursor({
        latitude: event.lngLat.lat,
        longitude: event.lngLat.lng,
      });
      const features = map.queryRenderedFeatures(event.point, {
        layers: [
          HIGHLIGHT_ICON_LAYER,
          EVENT_ICON_LAYER,
          CLUSTER_ICON_LAYER,
          INCIDENT_ICON_LAYER,
        ],
      });
      if (features.length === 0) {
        canvas.style.cursor = "";
        popupRef.current?.remove();
        return;
      }
      canvas.style.cursor = "pointer";
      const feature =
        features.find(isGeospatialFeature) ??
        features.find(isIncidentFeature) ??
        features[0];
      showPopup(feature, event.lngLat.lng, event.lngLat.lat);
    });

    map.on("mouseout", () => {
      latest.current.onCursor(null);
      canvas.style.cursor = "";
      popupRef.current?.remove();
    });

    map.on("click", (event) => {
      if (disposed) {
        return;
      }
      const draw = terraRef.current;
      if (
        draw &&
        (draw.getMode() === "rectangle" || draw.getMode() === "polygon")
      ) {
        return;
      }
      const features = map.queryRenderedFeatures(event.point, {
        layers: [
          HIGHLIGHT_ICON_LAYER,
          EVENT_ICON_LAYER,
          CLUSTER_ICON_LAYER,
          INCIDENT_ICON_LAYER,
          FACILITIES_LAYER,
          SHELTERS_LAYER,
          CLOSURES_LAYER,
          ROUTE_SEGS_HIT_LAYER,
          ROUTE_ALTS_LAYER,
          RISK_ZONE_LAYER,
        ],
      });
      const feature = features[0];
      if (!feature) {
        latest.current.onMapClick?.({
          latitude: event.lngLat.lat,
          longitude: event.lngLat.lng,
        });
        return;
      }
      if (feature.layer?.id === FACILITIES_LAYER && typeof feature.properties?.facilityId === "string") {
        latest.current.onSelectFacility?.(feature.properties.facilityId);
        return;
      }
      if (feature.layer?.id === SHELTERS_LAYER && typeof feature.properties?.shelterId === "string") {
        latest.current.onSelectShelter?.(feature.properties.shelterId);
        return;
      }
      if (feature.layer?.id === CLOSURES_LAYER && typeof feature.properties?.closureId === "string") {
        latest.current.onSelectRoadClosure?.(feature.properties.closureId);
        return;
      }
      if (feature.layer?.id === ROUTE_SEGS_HIT_LAYER && typeof feature.properties?.segmentId === "string") {
        latest.current.onSelectRouteSegment?.(feature.properties.segmentId);
        return;
      }
      if (feature.layer?.id === ROUTE_ALTS_LAYER && typeof feature.properties?.routeIndex === "number") {
        latest.current.onSelectRouteAlternative?.(feature.properties.routeIndex);
        return;
      }
      if (feature.layer?.id === CLUSTER_ICON_LAYER) {
        const properties = feature.properties as ClusterProperties;
        map.easeTo({
          center: [properties.longitude, properties.latitude],
          zoom: Math.min(properties.expansionZoom, 12),
          duration: 500,
        });
        return;
      }
      const eventFeature = features.find(isGeospatialFeature);
      if (eventFeature) {
        latest.current.onSelect(eventFeature.properties.eventId);
        return;
      }
      const incidentFeature = features.find(isIncidentFeature);
      if (incidentFeature) {
        latest.current.onSelectIncident?.(incidentFeature.properties.incidentId);
        return;
      }
      const zoneFeature = features.find((item) => item.layer?.id === RISK_ZONE_LAYER);
      if (zoneFeature && typeof zoneFeature.properties?.id === "string") {
        latest.current.onSelectRiskZone?.(zoneFeature.properties.id);
      }
    });

    map.on("contextmenu", (event) => {
      if (disposed) {
        return;
      }
      latest.current.onLocationPick?.({
        latitude: event.lngLat.lat,
        longitude: event.lngLat.lng,
      });
    });

    map.on("error", (event) => {
      const sourceId = (event as { sourceId?: string }).sourceId;
      if (
        sourceId &&
        activeBasemapSourceIds(latest.current.basemap).includes(sourceId) &&
        reportedSource.current !== sourceId
      ) {
        reportedSource.current = sourceId;
        latest.current.onBasemapError();
      }
    });

    popupRef.current = new Popup({
      closeButton: false,
      closeOnClick: false,
      offset: 12,
      className: "rq-geo-popup",
    });

    const observer = new ResizeObserver(() => map.resize());
    observer.observe(containerRef.current);

    const handleWindowResize = () => {
      try {
        map.resize();
      } catch {
        // Map may be disposed
      }
    };
    window.addEventListener("resize", handleWindowResize);

    return () => {
      disposed = true;
      window.removeEventListener("resize", handleWindowResize);
      observer.disconnect();
      removeTerraKeyHandler?.();
      popupRef.current?.remove();
      popupRef.current = null;
      terraRef.current?.stop();
      terraRef.current = null;
      if (apiRef) {
        apiRef.current = null;
      }
      map.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) {
      return;
    }
    const state = basemapLayerState(basemap);
    try {
      map.setLayoutProperty(
        BASEMAP_OSM_LAYER,
        "visibility",
        state.osm.visible ? "visible" : "none",
      );
      map.setPaintProperty(
        BASEMAP_OSM_LAYER,
        "raster-opacity",
        state.osm.opacity,
      );
      map.setPaintProperty(
        BASEMAP_OSM_LAYER,
        "raster-saturation",
        state.osm.saturation,
      );
      map.setPaintProperty(
        BASEMAP_OSM_LAYER,
        "raster-brightness-max",
        state.osm.brightnessMax,
      );
      map.setPaintProperty(
        BASEMAP_OSM_LAYER,
        "raster-contrast",
        state.osm.contrast,
      );
      map.setLayoutProperty(
        BASEMAP_GIBS_LAYER,
        "visibility",
        state.gibs.visible ? "visible" : "none",
      );
      map.setLayoutProperty(
        BASEMAP_HILLSHADE_LAYER,
        "visibility",
        state.hillshade.visible ? "visible" : "none",
      );
      reportedSource.current = null;
    } catch {
      // A style update before the load event is retried by this effect once
      // `ready` flips. Rendering failures are surfaced by MapLibre's error
      // stream rather than hidden with a substitute image.
    }
  }, [basemap, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || resetToken === lastResetToken.current) {
      return;
    }
    lastResetToken.current = resetToken;
    map.fitBounds(
      [
        [-179.9, -58],
        [179.9, 76],
      ],
      { padding: 18, duration: 600 },
    );
  }, [resetToken, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !focus || focus.token === lastFocusToken.current) {
      return;
    }
    lastFocusToken.current = focus.token;
    map.fitBounds(
      [
        [focus.bounds.west, focus.bounds.south],
        [focus.bounds.east, focus.bounds.north],
      ],
      { padding: 56, maxZoom: 8, duration: 700 },
    );
  }, [focus, ready]);

  useEffect(() => {
    if (!ariaLabel) {
      return;
    }
    mapRef.current?.getCanvas().setAttribute("aria-label", ariaLabel);
  }, [ariaLabel, ready]);

  useEffect(() => {
    const draw = terraRef.current;
    const command = aoiCommand;
    if (!ready || !draw || !command) {
      return;
    }
    if (command.token === lastAoiCommand.current) {
      return;
    }
    lastAoiCommand.current = command.token;
    latest.current.onAoiError(null);

    if (command.kind === "clear") {
      drawnShape.current = null;
      draw.clear();
      panControlRef.current(true);
      draw.setMode("select");
      latest.current.onAoiChange(null);
      latest.current.onAoiModeChange("select");
      return;
    }
    if (command.kind === "edit") {
      const snapshot = draw.getSnapshot();
      const featureId = snapshot[0]?.id;
      if (snapshot.length === 1 && featureId !== undefined) {
        panControlRef.current(true);
        draw.setMode("select");
        draw.selectFeature(featureId);
        latest.current.onAoiModeChange("select");
      }
      return;
    }

    // One AOI at a time: a new draw replaces the previous outline.
    drawnShape.current = command.kind;
    draw.clear();
    panControlRef.current(false);
    latest.current.onAoiChange(null);
    draw.setMode(command.kind);
    latest.current.onAoiModeChange(command.kind);
  }, [aoiCommand, ready]);

  return (
    <div className="rq-geo-map-shell">
      <div
        ref={containerRef}
        className="rq-geo-map"
        aria-label={ariaLabel}
      />
      {mapFailure ? (
        <div className="rq-geo-map-failure" role="alert">
          <strong>The map renderer could not start.</strong>
          <span>{mapFailure}</span>
          <span>
            No substitute map, imagery, or markers are shown. Event and AOI
            controls remain unavailable until the renderer loads.
          </span>
        </div>
      ) : null}
    </div>
  );
}

export { CLUSTER_SOURCE, EVENT_SOURCE, HIGHLIGHT_SOURCE, INCIDENT_SOURCE, RISK_ZONE_SOURCE };