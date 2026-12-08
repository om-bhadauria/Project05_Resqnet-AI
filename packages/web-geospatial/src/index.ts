/**
 * RESQNET-AI Web Geospatial Package
 *
 * Canonical shared MapLibre components, utilities, and types for
 * disaster intelligence web applications.
 */

// Main map component
export { SharedMap } from "./components/SharedMap";

// Shared types (from lib/types.ts - canonical geospatial types)
export type {
  MapViewport,
  MapFocus,
  AoiCommand,
  DrawingMode,
  MapApi,
  BasemapId,
  AoiGeometry,
  AoiShape,
  AoiValidationResult,
  Coordinates,
  GeoBounds,
  BBox,
  ProjectionMode,
  DisasterEvent,
  IncidentMarker,
  RiskZonePolygon,
  VerificationStatus,
  RiskLevel,
  EventFreshness,
  HazardType,
  AoiSummary,
  SegmentHazardCategory,
  RouteSegmentOverlay,
  RouteAlternativeOverlay,
  RoutePointMarker,
  RoadClosureOverlay,
  FacilityMarkerOverlay,
  ShelterMarkerOverlay,
  // Compatibility aliases for Main Website migration
  MapViewport as GeospatialViewport,
  MapApi as GeospatialMapApi,
  AoiCommand as GeospatialAoiCommand,
  DrawingMode as GeospatialDrawingMode,
} from "./lib/types";

// Component types (from components/types.ts - UI/component specific types)
export type {
  MarkerModel,
  IncidentMarkerModel,
  EventFeatureProperties,
  ClusterFeatureProperties,
  IncidentFeatureProperties,
} from "./components/types";

// Map icons
export { ensureClusterIcon, ensureEventIcon, ensureIncidentIcon } from "./components/mapIcons";

// Clustering utilities
export {
  dedupeMarkers,
  partitionMarkers,
  createClusterIndex,
  clusterMapPoints,
  clusterLeafIds,
  countMapPointEvents,
  type ClusterMarkerProperties,
  type ClusterSummary,
  type MarkerPartition,
  type ClusterIndexOptions,
  type ClusterIndex,
  type EventMapPoint,
  type ClusterMapPoint,
  type MapPoint,
  CLUSTER_RADIUS,
  CLUSTER_MAX_ZOOM,
  WORLD_CLUSTER_BBOX,
} from "./lib/clustering";

// AOI utilities
export {
  aoiFromGeoJson,
  validateAoi,
  summarizeAoi,
  aoiBounds,
  ringAreaKm2,
} from "./lib/types";

// Projection utilities
export {
  projectMercator,
  unprojectMercator,
  lonToTileX,
  latToTileY,
  tileXToLon,
  tileYToLat,
  boundsOf,
  fitView,
  viewportBBox,
  worldToScreen,
  isPointInViewport,
  MERCATOR_MAX_LAT,
} from "./lib/projection";

// Map styles and basemaps
export {
  buildWorkspaceStyle,
  basemapLayerState,
  activeBasemapSourceIds,
  BASEMAPS,
  OSM_TILE_URL,
  GIBS_TILE_URL,
  TERRAIN_TILE_URL,
  BASEMAP_OSM_SOURCE,
  BASEMAP_GIBS_SOURCE,
  BASEMAP_TERRAIN_SOURCE,
  BASEMAP_OSM_LAYER,
  BASEMAP_GIBS_LAYER,
  BASEMAP_HILLSHADE_LAYER,
  type BasemapDefinition,
  type BasemapLayerState,
} from "./lib/mapStyle";

// Route overlay utilities
export {
  SEGMENT_RISK_COLORS,
  segmentRiskColor,
  buildRouteAlternativeFeatures,
  buildRouteSegmentFeatures,
  buildRoutePointFeatures,
  buildRoadClosureFeatures,
  buildRouteBounds,
} from "./lib/routing";

export { buildFacilityFeatures } from "./lib/hospitals";
export type { FacilityFeatureProperties } from "./lib/hospitals";

export { buildShelterFeatures } from "./lib/shelters";
export type { ShelterFeatureProperties } from "./lib/shelters";
