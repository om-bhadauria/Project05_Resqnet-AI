/**
 * One style for the geospatial workspace containing every B1 basemap. Layers
 * are toggled rather than replacing the style, so event layers and the AOI
 * drawing state survive basemap switches.
 *
 * All three sources are keyless public services. MapTiler is intentionally
 * absent until a restricted public key, plan, and attribution review exist.
 */

import type { StyleSpecification } from "maplibre-gl";

import type { BasemapId } from "./geospatial";

export const BASEMAP_OSM_SOURCE = "basemap-osm";
export const BASEMAP_GIBS_SOURCE = "basemap-gibs";
export const BASEMAP_TERRAIN_SOURCE = "basemap-terrain";

export const BASEMAP_OSM_LAYER = "basemap-osm-layer";
export const BASEMAP_GIBS_LAYER = "basemap-gibs-layer";
export const BASEMAP_HILLSHADE_LAYER = "basemap-hillshade-layer";

/**
 * OSM raster tiles for development/demo use, matching the existing map.
 * A production deployment should use a contracted tile provider.
 */
export const OSM_TILE_URL =
  "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

/** Static NASA Blue Marble reference composite, not daily or event imagery. */
export const GIBS_TILE_URL =
  "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/BlueMarble_ShadedRelief_Bathymetry/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpeg";
export const GIBS_MAX_NATIVE_ZOOM = 8;

/** Mapzen Terrarium-encoded elevation tiles hosted by AWS Open Data. */
export const TERRAIN_TILE_URL =
  "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png";
export const TERRAIN_MAX_NATIVE_ZOOM = 15;

export function buildWorkspaceStyle(): StyleSpecification {
  return {
    version: 8,
    name: "RESQNET geospatial workspace basemaps",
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
        attribution:
          "Imagery: NASA GIBS · Blue Marble Shaded Relief and Bathymetry",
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

export function basemapLayerState(id: BasemapId): BasemapLayerState {
  if (id === "satellite") {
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
  if (id === "terrain") {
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

export function activeBasemapSourceIds(id: BasemapId): string[] {
  if (id === "satellite") {
    return [BASEMAP_GIBS_SOURCE];
  }
  if (id === "terrain") {
    return [BASEMAP_OSM_SOURCE, BASEMAP_TERRAIN_SOURCE];
  }
  return [BASEMAP_OSM_SOURCE];
}
