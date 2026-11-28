/**
 * Shared MapLibre style specification for RESQNET-AI.
 *
 * Provides the canonical basemap configuration used by both
 * the Main Website and Rescue Dashboard.
 */

import type { StyleSpecification } from "maplibre-gl";

/** Basemap layer IDs. */
export const BASEMAP_OSM_SOURCE = "basemap-osm";
export const BASEMAP_GIBS_SOURCE = "basemap-gibs";
export const BASEMAP_TERRAIN_SOURCE = "basemap-terrain";

export const BASEMAP_OSM_LAYER = "basemap-osm-layer";
export const BASEMAP_GIBS_LAYER = "basemap-gibs-layer";
export const BASEMAP_HILLSHADE_LAYER = "basemap-hillshade-layer";

/** OSM raster tiles for development/demo use. */
export const OSM_TILE_URL =
  "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

/** Static NASA Blue Marble reference composite. */
export const GIBS_TILE_URL =
  "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/BlueMarble_ShadedRelief_Bathymetry/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpeg";
export const GIBS_MAX_NATIVE_ZOOM = 8;

/** Mapzen Terrarium-encoded elevation tiles hosted by AWS Open Data. */
export const TERRAIN_TILE_URL =
  "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png";
export const TERRAIN_MAX_NATIVE_ZOOM = 15;

/** Supported basemap identifiers. */
export type BasemapId = "default" | "satellite" | "terrain";

/** Build the complete workspace style with all basemap sources and layers. */
export function buildWorkspaceStyle(
  projection: "mercator" | "globe" = "mercator",
): StyleSpecification {
  return {
    version: 8,
    name: "RESQNET geospatial workspace basemaps",
    projection: { type: projection },
    sources: {
      [BASEMAP_OSM_SOURCE]: {
        type: "raster",
        tiles: [OSM_TILE_URL],
        tileSize: 256,
        maxzoom: 19,
        attribution: "© OpenStreetMap contributors (ODbL)",
      },
      [BASEMAP_GIBS_SOURCE]: {
        type: "raster",
        tiles: [GIBS_TILE_URL],
        tileSize: 256,
        maxzoom: GIBS_MAX_NATIVE_ZOOM,
        attribution: "Imagery: NASA GIBS · Blue Marble Shaded Relief and Bathymetry",
      },
      [BASEMAP_TERRAIN_SOURCE]: {
        type: "raster-dem",
        tiles: [TERRAIN_TILE_URL],
        tileSize: 256,
        maxzoom: TERRAIN_MAX_NATIVE_ZOOM,
        encoding: "terrarium",
        attribution: "Elevation: AWS Terrain Tiles (Mapzen Terrarium)",
      },
    },
    layers: [
      {
        id: "workspace-background",
        type: "background",
        paint: { "background-color": "#061019" },
      },
      {
        id: BASEMAP_OSM_LAYER,
        type: "raster",
        source: BASEMAP_OSM_SOURCE,
        paint: {
          "raster-opacity": 0.92,
          "raster-saturation": -0.3,
          "raster-contrast": 0.06,
          "raster-brightness-min": 0.08,
          "raster-brightness-max": 0.78,
        },
      },
      {
        id: BASEMAP_GIBS_LAYER,
        type: "raster",
        source: BASEMAP_GIBS_SOURCE,
        layout: { visibility: "none" },
        paint: {
          "raster-opacity": 1,
          "raster-saturation": 0.05,
          "raster-contrast": 0.08,
        },
      },
      {
        id: BASEMAP_HILLSHADE_LAYER,
        type: "hillshade",
        source: BASEMAP_TERRAIN_SOURCE,
        layout: { visibility: "none" },
        paint: {
          "hillshade-shadow-color": "#03080d",
          "hillshade-highlight-color": "#3f6374",
          "hillshade-accent-color": "#162b38",
          "hillshade-exaggeration": 0.45,
          "hillshade-illumination-direction": 315,
        },
      },
    ],
  };
}

/** Basemap source IDs for each basemap mode. */
export function activeBasemapSourceIds(basemap: BasemapId): string[] {
  if (basemap === "satellite") {
    return [BASEMAP_GIBS_SOURCE];
  }
  if (basemap === "terrain") {
    return [BASEMAP_OSM_SOURCE, BASEMAP_TERRAIN_SOURCE];
  }
  return [BASEMAP_OSM_SOURCE];
}

/** Basemap layer state for a given basemap mode. */
export interface BasemapLayerState {
  osm: {
    visible: boolean;
    opacity: number;
    saturation: number;
    brightnessMax: number;
    contrast: number;
  };
  gibs: { visible: boolean };
  hillshade: { visible: boolean };
}

/** Get layer state for a basemap mode. */
export function basemapLayerState(basemap: BasemapId): BasemapLayerState {
  if (basemap === "satellite") {
    return {
      osm: {
        visible: false,
        opacity: 0.92,
        saturation: -0.3,
        brightnessMax: 0.78,
        contrast: 0.06,
      },
      gibs: { visible: true },
      hillshade: { visible: false },
    };
  }
  if (basemap === "terrain") {
    return {
      osm: {
        visible: true,
        opacity: 0.48,
        saturation: -0.85,
        brightnessMax: 0.5,
        contrast: 0.12,
      },
      gibs: { visible: false },
      hillshade: { visible: true },
    };
  }
  return {
    osm: {
      visible: true,
      opacity: 0.92,
      saturation: -0.3,
      brightnessMax: 0.78,
      contrast: 0.06,
    },
    gibs: { visible: false },
    hillshade: { visible: false },
  };
}

/** Basemap metadata for UI selectors. */
export interface BasemapDefinition {
  id: BasemapId;
  label: string;
  summary: string;
  imageryNote: string;
}

export const BASEMAPS: BasemapDefinition[] = [
  {
    id: "default",
    label: "OpenStreetMap",
    summary: "Standard street map with building footprints and labels.",
    imageryNote: "Raster tiles from OpenStreetMap contributors (ODbL).",
  },
  {
    id: "satellite",
    label: "Satellite",
    summary: "NASA Blue Marble shaded relief and bathymetry composite.",
    imageryNote: "Static reference imagery (native z8), not live or event-time imagery.",
  },
  {
    id: "terrain",
    label: "Terrain",
    summary: "OpenStreetMap with hillshade and elevation exaggeration.",
    imageryNote: "Elevation from AWS Terrain Tiles (Mapzen Terrarium).",
  },
];