import assert from "node:assert/strict";
import test from "node:test";

import {
  buildRoadClosureFeatures,
  buildRouteAlternativeFeatures,
  buildRouteBounds,
  buildRoutePointFeatures,
  buildRouteSegmentFeatures,
  segmentRiskColor,
} from "./lib/routing.ts";

test("segmentRiskColor keeps verified closures and insufficient data visually distinct", () => {
  assert.equal(segmentRiskColor("verified_road_impact"), "#dc2626");
  assert.equal(segmentRiskColor("reported_obstruction"), "#f97316");
  assert.equal(segmentRiskColor("predicted_flood_risk"), "#eab308");
  assert.equal(segmentRiskColor("insufficient_data"), "#64748b");
  assert.equal(segmentRiskColor("no_observed_hazard"), "#0ea5e9");
});

test("route GeoJSON builders produce valid LineString and Point collections", () => {
  const alts = buildRouteAlternativeFeatures([
    {
      routeIndex: 0,
      routeId: "route-1",
      coordinates: [
        [77.59, 12.97],
        [77.6, 12.98],
      ],
      classification: "lower_observed_risk",
      isSelected: true,
      isRecommended: true,
    },
    {
      routeIndex: 1,
      routeId: "route-2",
      coordinates: [
        [77.59, 12.97],
        [77.61, 12.99],
      ],
      classification: "high_risk",
      isSelected: false,
      isRecommended: false,
    },
  ]);
  assert.equal(alts.length, 1);
  assert.equal(alts[0].properties?.routeIndex, 1);

  const segs = buildRouteSegmentFeatures(
    [
      {
        segmentId: "r0-seg-1",
        routeIndex: 0,
        coordinates: [
          [77.59, 12.97],
          [77.6, 12.98],
        ],
        category: "predicted_flood_risk",
        roadName: "River Road",
        lengthKm: 1.2,
        riskScore: 0.55,
      },
    ],
    "r0-seg-1",
  );
  assert.equal(segs.length, 1);
  assert.equal(segs[0].properties?.selected, true);

  const points = buildRoutePointFeatures([
    { id: "o", role: "origin", label: "Origin", latitude: 12.97, longitude: 77.59 },
    { id: "bad", role: "destination", label: "Bad", latitude: 120, longitude: 77.6 },
  ]);
  assert.equal(points.length, 1);

  const closures = buildRoadClosureFeatures([
    {
      id: "c-1",
      title: "Bridge closed",
      closureType: "bridge_out",
      verificationStatus: "verified",
      severity: "high",
      latitude: 12.975,
      longitude: 77.595,
      source: "ops",
      observedAt: "2026-12-07T00:00:00Z",
    },
  ]);
  assert.equal(closures.length, 1);
  assert.equal(closures[0].properties?.verified, true);
});

test("buildRouteBounds computes padded WGS84 envelope or null when empty", () => {
  assert.equal(buildRouteBounds([]), null);
  const bounds = buildRouteBounds([
    [77.58, 12.96],
    [77.62, 12.99],
  ]);
  assert.ok(bounds);
  assert.ok(bounds.west < 77.58);
  assert.ok(bounds.east > 77.62);
  assert.ok(bounds.south < 12.96);
  assert.ok(bounds.north > 12.99);
});
