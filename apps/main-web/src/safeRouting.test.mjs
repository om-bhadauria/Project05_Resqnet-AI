import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";

const ui = await loadTestModule();
const { safeRouting } = ui;

test("validateWgs84CoordinatePair rejects out-of-range and non-finite coordinates", () => {
  assert.equal(safeRouting.validateWgs84CoordinatePair("12.97", "77.59").valid, true);
  assert.equal(safeRouting.validateWgs84CoordinatePair("95.0", "77.59").valid, false);
  assert.equal(safeRouting.validateWgs84CoordinatePair("12.97", "-181").valid, false);
  assert.equal(safeRouting.validateWgs84CoordinatePair("NaN", "77.59").valid, false);
});

test("classificationLabel never presents routes as guaranteed safe", () => {
  assert.equal(safeRouting.classificationLabel("lower_observed_risk"), "Lower observed risk");
  assert.equal(
    safeRouting.classificationLabel("blocked_or_confirmed_affected"),
    "Blocked / confirmed hazard",
  );
  assert.equal(safeRouting.classificationLabel("insufficient_data"), "Insufficient data");
  assert.doesNotMatch(
    safeRouting.classificationLabel("lower_observed_risk"),
    /guaranteed safe/i,
  );
});

test("mapRouteResultToOverlays maps segments, alternatives, origin/dest pins, and closures", () => {
  const sampleResult = {
    assessment_id: "a-1",
    rescue_task_id: null,
    method_version: "route-risk-v1.0",
    calculated_at: "2026-12-07T00:00:00Z",
    origin: { latitude: 12.9782, longitude: 77.6071, label: "Origin Staging" },
    destination: { latitude: 12.9716, longitude: 77.5946, label: "Incident" },
    destination_type: "custom",
    travel_mode: "driving",
    provider: "osrm",
    provider_status: "ready",
    provider_attribution: "OSRM",
    avoidance_requested: true,
    avoidance_enforced: false,
    avoidance_notice: null,
    alternative_count: 1,
    alternatives_note: "1 route",
    recommended_route_index: 0,
    overall_classification: "elevated_risk",
    routes: [
      {
        route_index: 0,
        route_id: "route-1",
        is_recommended: true,
        recommendation_reason: "Single route",
        classification: "elevated_risk",
        overall_risk_score: 0.55,
        confidence_level: "medium",
        distance_km: 2.3,
        duration_minutes: 6.0,
        geometry: {
          type: "LineString",
          coordinates: [
            [77.6071, 12.9782],
            [77.5946, 12.9716],
          ],
        },
        segments: [
          {
            segment_index: 0,
            segment_id: "r0-seg-1",
            road_name: "River Crossing",
            coordinates: [
              [77.6071, 12.9782],
              [77.5946, 12.9716],
            ],
            length_km: 2.3,
            duration_seconds: 360,
            category: "predicted_flood_risk",
            risk_score: 0.55,
            confidence: "medium",
            hazard_hits: [],
            freshness: "current",
            limitations: [],
          },
        ],
        confirmed_impact_segments: 0,
        reported_obstruction_segments: 0,
        predicted_flood_segments: 1,
        nearby_unconfirmed_segments: 0,
        insufficient_data_segments: 0,
        clear_within_coverage_segments: 0,
        exposure_distance_km: 2.3,
        insufficient_distance_km: 0,
        avoidance_enforced: false,
        avoidance_warning: null,
        stale_sources: [],
        missing_sources: [],
        trade_offs: [],
      },
    ],
    closures_in_corridor: [],
    source_freshness: [],
    limitations: [],
    safety_disclaimer: "Advisory only",
    advisory_only_notice: "Advisory only",
  };

  const overlays = safeRouting.mapRouteResultToOverlays(sampleResult, 0, [
    {
      id: "c-1",
      title: "Closure",
      description: null,
      closure_type: "flood_inundation",
      verification_status: "verified",
      severity: "high",
      latitude: 12.975,
      longitude: 77.6,
      radius_meters: 100,
      source: "ops",
      observed_at: "2026-12-07T00:00:00Z",
      expires_at: null,
      freshness: "current",
      is_demo: false,
    },
  ]);

  assert.equal(overlays.alternatives.length, 1);
  assert.equal(overlays.segments.length, 1);
  assert.equal(overlays.points.length, 2);
  assert.equal(overlays.closureOverlays.length, 1);
});
