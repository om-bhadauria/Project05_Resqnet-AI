import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";

const ui = await loadTestModule();
const {
  createElement,
  renderToStaticMarkup,
  StatePanel,
  floodIntelligence,
} = ui;

test("flood risk labels and score text separate insufficient data from low and never imply safety", () => {
  assert.equal(floodIntelligence.floodRiskLabel("low"), "Low estimated risk");
  assert.equal(floodIntelligence.floodRiskLabel("moderate"), "Moderate estimated risk");
  assert.equal(floodIntelligence.floodRiskLabel("high"), "High estimated risk");
  assert.equal(floodIntelligence.floodRiskLabel("critical"), "Critical estimated risk");
  assert.equal(
    floodIntelligence.floodRiskLabel("insufficient_data"),
    "Insufficient data",
  );
  assert.equal(
    floodIntelligence.floodRiskScoreText("insufficient_data", 0.0),
    "Insufficient data",
  );
  assert.equal(floodIntelligence.floodRiskScoreText("critical", 0.82), "0.82 / 1.00");
  assert.match(floodIntelligence.FLOOD_SEPARATION_NOTICE, /never guarantees safety/i);
});

test("flood confidence and rainfall formatters handle missing values without fabricating zero", () => {
  assert.equal(floodIntelligence.formatRainMm(null), "Unavailable");
  assert.equal(floodIntelligence.formatRainMm(undefined), "Unavailable");
  assert.equal(floodIntelligence.formatRainMm(18.24, "mm/h"), "18.2 mm/h");
  assert.equal(floodIntelligence.floodConfidenceText("medium", 0.62), "Medium (62%)");
});

test("parseManualCoordinates enforces strict WGS84 bounds", () => {
  assert.equal(floodIntelligence.parseManualCoordinates("", "77.5").ok, false);
  assert.equal(floodIntelligence.parseManualCoordinates("95", "77.5").ok, false);
  assert.equal(floodIntelligence.parseManualCoordinates("12.9", "190").ok, false);
  assert.equal(floodIntelligence.parseManualCoordinates("abc", "77.5").ok, false);
  const ok = floodIntelligence.parseManualCoordinates(" 12.9716 ", " 77.5946 ");
  assert.equal(ok.ok, true);
  if (ok.ok) {
    assert.equal(ok.latitude, 12.9716);
    assert.equal(ok.longitude, 77.5946);
  }
});

test("polygon validator and zone mapper reject malformed coordinates and label reference cells honestly", () => {
  assert.equal(floodIntelligence.isValidPolygonGeometry(null), false);
  assert.equal(
    floodIntelligence.isValidPolygonGeometry({
      type: "Polygon",
      coordinates: [[[0, 0], [1, 1], [2, 0]]],
    }),
    false,
  );
  assert.equal(
    floodIntelligence.isValidPolygonGeometry({
      type: "Polygon",
      coordinates: [[[200, 0], [1, 1], [2, 0], [200, 0]]],
    }),
    false,
  );

  const zones = floodIntelligence.mapFloodZonesToPolygons([
    {
      id: "zone-1",
      area_key: "pt:12.970,77.590",
      area_name: "Bengaluru Cell",
      latitude: 12.97,
      longitude: 77.59,
      geometry: {
        type: "Polygon",
        coordinates: [
          [
            [77.565, 12.945],
            [77.615, 12.945],
            [77.615, 12.995],
            [77.565, 12.995],
            [77.565, 12.945],
          ],
        ],
      },
      geometry_kind: "monitoring_cell",
      is_extent_polygon: false,
      risk_level: "high",
      risk_score: 0.68,
      confidence_score: 0.62,
      confidence_level: "medium",
      freshness: "current",
      method_version: "flood-heuristic-v1.0",
      observation_at: "2026-12-06T12:00:00Z",
      calculated_at: "2026-12-06T12:05:00Z",
      source_identifiers: ["open_meteo", "gdacs"],
      missing_inputs: ["terrain_elevation_dem"],
      explanation: "Elevated 24h rainfall.",
      is_demo: false,
      persisted: false,
    },
    {
      id: "bad-zone",
      area_key: "pt:0,0",
      area_name: "Bad Geometry",
      latitude: 0,
      longitude: 0,
      geometry: { type: "Point", coordinates: [[0]] },
      geometry_kind: "monitoring_cell",
      is_extent_polygon: false,
      risk_level: "low",
      risk_score: 0.1,
      confidence_score: 0.3,
      confidence_level: "low",
      freshness: "stale",
      method_version: "flood-heuristic-v1.0",
      observation_at: null,
      calculated_at: "2026-12-06T12:05:00Z",
      source_identifiers: [],
      missing_inputs: [],
      explanation: "Invalid",
      is_demo: false,
      persisted: false,
    },
  ]);

  assert.equal(zones.length, 1);
  assert.equal(zones[0].riskLevel, "high");
  assert.match(zones[0].provenance, /not actual flood boundary/i);
});

test("mapFloodIncidentsToMarkers keeps verification status separate and skips missing coords", () => {
  const markers = floodIntelligence.mapFloodIncidentsToMarkers([
    {
      id: "inc-1",
      category: "flood",
      summary: "Flooded junction",
      location: {
        label: "Central",
        latitude: 12.97,
        longitude: 77.59,
        precision: "approximate",
        precision_meters: 110,
      },
      observed_at: "2026-12-06T11:00:00Z",
      reported_at: "2026-12-06T11:05:00Z",
      observed_status: "active",
      estimated_risk: "unknown",
      verification_status: "verified",
      is_demo: false,
      data_classification: "operational",
    },
    {
      id: "inc-2",
      category: "flood",
      summary: "No coords",
      location: {
        label: "Unknown",
        latitude: null,
        longitude: null,
        precision: "unavailable",
        precision_meters: null,
      },
      observed_at: "2026-12-06T11:00:00Z",
      reported_at: "2026-12-06T11:05:00Z",
      observed_status: "reported",
      estimated_risk: "unknown",
      verification_status: "unverified",
      is_demo: false,
      data_classification: "operational",
    },
  ]);
  assert.equal(markers.length, 1);
  assert.equal(markers[0].verificationStatus, "verified");
});

test("flood safety notices keep predicted risk, observed evidence, and alert gating separated", () => {
  assert.match(floodIntelligence.FLOOD_SEPARATION_NOTICE, /Observed flood events/i);
  assert.match(floodIntelligence.FLOOD_SEPARATION_NOTICE, /flood-heuristic-v1\.0/);
  assert.match(floodIntelligence.FLOOD_EXTENT_UNAVAILABLE_NOTICE, /No validated satellite/i);
  assert.match(floodIntelligence.FLOOD_ALERT_GATE_NOTICE, /never automatically verify incidents or dispatch/i);
  const emptyMarkup = renderToStaticMarkup(
    createElement(StatePanel, {
      kind: "empty",
      compact: true,
      title: "No area selected",
      message: floodIntelligence.FLOOD_EXTENT_UNAVAILABLE_NOTICE,
    }),
  );
  assert.match(emptyMarkup, /No area selected/);
  assert.match(emptyMarkup, /heuristic monitoring reference cells only/);
});

test("Phase 2 distribution, RBAC, and verified supporting-incident helpers enforce safety fences", () => {
  const dist = floodIntelligence.computeFloodRiskDistribution([
    { risk_level: "critical" },
    { risk_level: "high" },
    { risk_level: "moderate" },
    { risk_level: "low" },
    { risk_level: "low" },
    { risk_level: "insufficient_data" },
  ]);
  assert.deepEqual(dist, {
    critical: 1,
    high: 1,
    moderate: 1,
    low: 2,
    insufficient_data: 1,
  });

  assert.equal(floodIntelligence.canPersistFloodAssessment("citizen"), false);
  assert.equal(floodIntelligence.canPersistFloodAssessment("verifier"), true);
  assert.equal(floodIntelligence.canEvaluateFloodAlerts("verifier"), false);
  assert.equal(floodIntelligence.canEvaluateFloodAlerts("coordinator"), true);

  const eligible = floodIntelligence.eligibleFloodSupportingIncidents([
    { id: "1", verification_status: "unverified" },
    { id: "2", verification_status: "under_review" },
    { id: "3", verification_status: "rejected" },
    { id: "4", verification_status: "corroborated" },
    { id: "5", verification_status: "verified" },
  ]);
  assert.deepEqual(
    eligible.map((item) => item.id),
    ["4", "5"],
  );
});
