import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";

const ui = await loadTestModule();
const { geospatial, geospatialStyle } = ui;

function rectangle(
  west,
  south,
  east,
  north,
  shape = "rectangle",
) {
  return {
    type: "Polygon",
    shape,
    coordinates: [
      [
        [west, south],
        [east, south],
        [east, north],
        [west, north],
        [west, south],
      ],
    ],
  };
}

test("three keyless B1 basemaps are defined in a stable order", () => {
  assert.deepEqual(
    geospatial.BASEMAPS.map((basemap) => basemap.id),
    ["default", "satellite", "terrain"],
  );
  for (const basemap of geospatial.BASEMAPS) {
    assert.equal(basemap.requiresKey, false);
    assert.ok(basemap.attribution.length > 0);
    assert.ok(basemap.imageryNote.length > 0);
  }
});

test("the satellite basemap is described as a static reference composite", () => {
  const satellite = geospatial.basemapById("satellite");
  assert.match(satellite.imageryNote, /static/i);
  assert.match(satellite.imageryNote, /not live/i);
  assert.match(satellite.imageryNote, /flood-extent/i);
  assert.equal(satellite.provider, "NASA GIBS");
});

test("unknown basemap query values fall back to default", () => {
  assert.equal(geospatial.parseBasemapId(null), "default");
  assert.equal(geospatial.parseBasemapId(""), "default");
  assert.equal(geospatial.parseBasemapId("Satellite"), "satellite");
  assert.equal(geospatial.parseBasemapId("terrain"), "terrain");
  assert.equal(geospatial.parseBasemapId("maptiler"), "default");
});

test("a rectangle AOI validates and reports geodesic area and bounds", () => {
  const aoi = rectangle(-10, 0, 10, 10);
  assert.deepEqual(geospatial.validateAoi(aoi), { valid: true });
  const summary = geospatial.summarizeAoi(aoi);
  assert.ok(summary);
  assert.equal(summary.shape, "rectangle");
  assert.equal(summary.vertexCount, 4);
  assert.deepEqual(summary.bounds, {
    west: -10,
    east: 10,
    south: 0,
    north: 10,
  });
  assert.deepEqual(summary.center, [0, 5]);
  // A 20° x 10° equatorial band is roughly 2.47 million km².
  assert.ok(summary.areaKm2 > 2_400_000 && summary.areaKm2 < 2_550_000);
});

test("AOI validation rejects unclosed, self-intersecting, and tiny outlines", () => {
  const unclosed = rectangle(-10, 0, 10, 10);
  unclosed.coordinates[0].pop();
  assert.equal(geospatial.validateAoi(unclosed).valid, false);

  const bowtie = {
    type: "Polygon",
    shape: "polygon",
    coordinates: [
      [
        [0, 0],
        [10, 10],
        [10, 0],
        [0, 10],
        [0, 0],
      ],
    ],
  };
  const bowtieValidation = geospatial.validateAoi(bowtie);
  assert.equal(bowtieValidation.valid, false);
  assert.match(bowtieValidation.reason, /intersects itself/);

  const tiny = rectangle(0, 0, 0.00001, 0.00001);
  const tinyValidation = geospatial.validateAoi(tiny);
  assert.equal(tinyValidation.valid, false);
  assert.match(tinyValidation.reason, /too small/);
});

test("AOI validation rejects antimeridian crossings and out-of-range corners", () => {
  const crossing = rectangle(179, -5, -179, 5);
  const crossingValidation = geospatial.validateAoi(crossing);
  assert.equal(crossingValidation.valid, false);
  assert.match(crossingValidation.reason, /antimeridian/);

  const outOfRange = rectangle(-10, 95, 10, 100);
  assert.equal(geospatial.validateAoi(outOfRange).valid, false);
});

test("a polygon has at least three corners and a closing point", () => {
  const line = {
    type: "Polygon",
    shape: "polygon",
    coordinates: [
      [
        [0, 0],
        [1, 1],
        [0, 0],
      ],
    ],
  };
  assert.equal(geospatial.validateAoi(line).valid, false);
});

test("GeoJSON conversion ignores altitude and rejects malformed shapes", () => {
  assert.deepEqual(
    geospatial.aoiFromGeoJson(
      {
        type: "Polygon",
        coordinates: [
          [
            [10, 20, 30],
            [11, 20, 0],
            [11, 21, 0],
            [10, 20, 30],
          ],
        ],
      },
      "polygon",
    ),
    {
      type: "Polygon",
      shape: "polygon",
      coordinates: [
        [
          [10, 20],
          [11, 20],
          [11, 21],
          [10, 20],
        ],
      ],
    },
  );
  assert.equal(
    geospatial.aoiFromGeoJson(
      { type: "LineString", coordinates: [[0, 0], [1, 1]] },
      "polygon",
    ),
    null,
  );
  assert.equal(
    geospatial.aoiFromGeoJson(
      { type: "Polygon", coordinates: [[[0, "x"], [1, 1]]] },
      "polygon",
    ),
    null,
  );
  assert.equal(
    geospatial.aoiFromGeoJson(
      { type: "Polygon", coordinates: [[[0, 0]], [[1, 1]]] },
      "polygon",
    ),
    null,
  );
});

test("workspace query state is validated and preserves unrelated keys", () => {
  const query = new URLSearchParams("event=evt-1&basemap=satellite&panel=closed");
  assert.deepEqual(geospatial.workspaceStateFromQuery(query), {
    basemap: "satellite",
    panel: "closed",
  });

  const closed = geospatial.withWorkspaceState(query, {
    basemap: "terrain",
    panel: "closed",
  });
  assert.equal(closed.get("event"), "evt-1");
  assert.equal(closed.get("basemap"), "terrain");
  assert.equal(closed.get("panel"), "closed");

  const cleared = geospatial.withWorkspaceState(closed, {
    basemap: "default",
    panel: "open",
  });
  assert.equal(cleared.get("basemap"), null);
  assert.equal(cleared.get("panel"), null);
  assert.equal(cleared.get("event"), "evt-1");

  assert.deepEqual(
    geospatial.workspaceStateFromQuery(
      new URLSearchParams("basemap=evil&panel=yes"),
    ),
    { basemap: "default", panel: "open" },
  );
});

test("telemetry formats coordinates, zoom, area, and bounds honestly", () => {
  assert.equal(
    geospatial.formatCoordinatePair(18, 8),
    "18.0000° N · 8.0000° E",
  );
  assert.equal(
    geospatial.formatCoordinatePair(-33.86, -151.2),
    "33.8600° S · 151.2000° W",
  );
  assert.equal(geospatial.formatCoordinatePair(Number.NaN, 8), "—");
  assert.equal(geospatial.formatZoomLevel(1.64), "z 1.6");
  assert.equal(geospatial.formatZoomLevel(Number.NaN), "z —");
  assert.equal(geospatial.formatAoiArea(1234.4), "1,234 km²");
  assert.equal(geospatial.formatAoiArea(0.5), "0.500 km²");
  assert.equal(geospatial.formatAoiArea(0.001), "<0.01 km²");
  assert.equal(
    geospatial.formatBounds({ west: -10, south: 0, east: 10, north: 10 }),
    "0.00°N–10.00°N, 10.00°W–10.00°E",
  );
});

test("the workspace style contains only keyless basemap sources", () => {
  const style = geospatialStyle.buildWorkspaceStyle();
  assert.equal(style.version, 8);
  assert.deepEqual(Object.keys(style.sources).sort(), [
    "basemap-gibs",
    "basemap-osm",
    "basemap-terrain",
  ]);
  assert.equal(style.sources["basemap-gibs"].type, "raster");
  assert.equal(style.sources["basemap-gibs"].maxzoom, 8);
  assert.equal(style.sources["basemap-terrain"].type, "raster-dem");
  assert.equal(style.sources["basemap-terrain"].encoding, "terrarium");
  assert.equal(style.sources["basemap-osm"].type, "raster");

  const serialized = JSON.stringify(style);
  assert.doesNotMatch(serialized, /[?&]key=/i);
  assert.doesNotMatch(serialized, /maptiler/i);
  assert.match(serialized, /NASA GIBS/);
  assert.match(serialized, /OpenStreetMap/);
  assert.match(serialized, /AWS Terrain Tiles/);
});

test("basemap layer state toggles visibility without changing the style", () => {
  const style = geospatialStyle.buildWorkspaceStyle();
  assert.ok(style.layers.find((layer) => layer.id === "basemap-gibs-layer"));
  assert.ok(
    style.layers.find((layer) => layer.id === "basemap-hillshade-layer"),
  );

  const fallback = geospatialStyle.basemapLayerState("default");
  assert.equal(fallback.osm.visible, true);
  assert.equal(fallback.gibs.visible, false);
  assert.equal(fallback.hillshade.visible, false);

  const satellite = geospatialStyle.basemapLayerState("satellite");
  assert.equal(satellite.osm.visible, false);
  assert.equal(satellite.gibs.visible, true);
  assert.equal(satellite.hillshade.visible, false);

  const terrain = geospatialStyle.basemapLayerState("terrain");
  assert.equal(terrain.osm.visible, true);
  assert.ok(terrain.osm.opacity < fallback.osm.opacity);
  assert.equal(terrain.hillshade.visible, true);
  assert.deepEqual(geospatialStyle.activeBasemapSourceIds("terrain"), [
    "basemap-osm",
    "basemap-terrain",
  ]);
});
