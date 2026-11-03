import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";
import { makeEvent, makeProviderSource } from "./test/fixtures.mjs";

const ui = await loadTestModule();
const { riskAnalysis } = ui;

function assessment(overrides = {}) {
  return {
    risk_level: "elevated",
    score: 0.4,
    confidence: "low",
    freshness: "stale",
    assessed_at: "2026-10-30T07:00:00Z",
    method_version: "flood-rules-v0.1",
    uncertainty_note: "Rainfall was excluded; the result relies on reports.",
    is_demo: true,
    provenance: "rule_based_weather_incident_v0.1",
    inputs: {
      weather_status: "unavailable",
      weather_freshness: "unavailable",
      weather_provider: "open-meteo",
      weather_retrieved_at: null,
      incident_count: 2,
      unverified_incident_count: 1,
      incident_radius_km: 2,
      incident_lookback_minutes: 180,
      demo_inputs: false,
    },
    factors: [
      {
        name: "current_rainfall",
        available: false,
        raw_value: null,
        unit: "mm",
        normalized_value: 0,
        weight: 0,
        contribution: 0,
        source: "open-meteo:model_current",
        freshness: "unavailable",
      },
      {
        name: "forecast_rainfall",
        available: true,
        raw_value: 12,
        unit: "mm",
        normalized_value: 0.4,
        weight: 0.4,
        contribution: 0.16,
        source: "open-meteo:model_forecast",
        freshness: "current",
      },
      {
        name: "incident_evidence",
        available: true,
        raw_value: 2,
        unit: "eligible_reports",
        normalized_value: 0.4,
        weight: 0.6,
        contribution: 0.24,
        source: "public_incident_evidence",
        freshness: "current",
      },
    ],
    ...overrides,
  };
}

test("risk targets come from event coordinates or manual input only", () => {
  const event = makeEvent({
    id: "evt-1",
    hazard: "flood",
    hazard_label: "Flood",
    location: { label: "Riverside", latitude: 12.975, longitude: 77.598 },
    source_severity: "Orange",
    sources: [
      makeProviderSource({
        provider_id: "gdacs",
        provider_name: "GDACS",
        source_severity: "Orange",
      }),
    ],
  });
  const target = riskAnalysis.riskTargetFromEvent(event);
  assert.equal(target.eventId, "evt-1");
  assert.equal(target.label, "Riverside");
  assert.equal(target.hazardLabel, "Flood");
  assert.equal(target.provider, "GDACS");
  assert.equal(target.sourceSeverity, "Orange");

  assert.equal(
    riskAnalysis.riskTargetFromEvent(
      makeEvent({
        location: { label: "No point", latitude: null, longitude: null },
      }),
    ),
    null,
  );

  const manual = riskAnalysis.manualRiskTarget("12.975", "77.598");
  assert.equal(manual.kind, "ok");
  assert.equal(manual.target.eventId, null);
  assert.equal(riskAnalysis.isManualTarget(manual.target), true);

  assert.deepEqual(riskAnalysis.manualRiskTarget("", "77.5"), {
    kind: "error",
    message: "Enter both a latitude and a longitude.",
  });
  assert.equal(
    riskAnalysis.manualRiskTarget("91", "77.5").kind,
    "error",
  );
  assert.equal(
    riskAnalysis.manualRiskTarget("12", "181").kind,
    "error",
  );
  assert.equal(
    riskAnalysis.manualRiskTarget("north", "77.5").kind,
    "error",
  );
});

test("observed facts stay separate from the rule-set estimate", () => {
  const event = makeEvent({
    location: { label: "Riverside", latitude: 12.975, longitude: 77.598 },
    source_severity: "Orange",
    verification_status: "under_review",
  });
  const target = riskAnalysis.riskTargetFromEvent(event);
  const facts = riskAnalysis.observedFacts(event, target);
  const keys = facts.map((fact) => fact.key);
  assert.deepEqual(keys, [
    "target",
    "hazard",
    "provider",
    "severity",
    "status",
    "occurrence",
    "freshness",
    "verification",
  ]);
  assert.ok(
    facts.some((fact) => fact.value === "Orange"),
    "provider severity must be shown as observed",
  );
  assert.ok(
    facts.some((fact) => fact.note === "Provider label only; not a RESQNET risk score."),
  );

  const manual = riskAnalysis.manualRiskTarget("12", "77");
  const manualFacts = riskAnalysis.observedFacts(null, manual.target);
  assert.ok(
    manualFacts.some((fact) => fact.value === "No official event linked"),
  );
});

test("factor explanations reuse the server arithmetic and exclusion reasons", () => {
  const factors = riskAnalysis.explainRiskFactors(assessment());
  assert.equal(factors.length, 3);
  const current = factors.find((factor) => factor.name === "current_rainfall");
  assert.equal(current.available, false);
  assert.match(current.exclusionReason, /weather context was unavailable/i);
  assert.equal(current.barShare, 0);

  const forecast = factors.find((factor) => factor.name === "forecast_rainfall");
  assert.equal(forecast.rawText, "12.00 mm");
  assert.equal(forecast.normalizedText, "40%");
  assert.equal(forecast.weightText, "40%");
  assert.equal(forecast.contributionText, "0.160");
  assert.ok(Math.abs(forecast.barShare - 0.16 / 0.24) < 1e-9);
});

test("risk labels never call a lower or unknown result safe", () => {
  assert.equal(riskAnalysis.riskLevelText("high"), "High estimated risk");
  assert.equal(riskAnalysis.riskLevelText("lower"), "Lower assessed risk");
  assert.equal(riskAnalysis.riskLevelText("unknown"), "Unknown risk");
  assert.equal(riskAnalysis.riskTone("high"), "bad");
  assert.equal(riskAnalysis.riskTone("elevated"), "warn");
  assert.equal(riskAnalysis.riskTone("lower"), "neutral");
  assert.equal(riskAnalysis.riskTone("unknown"), "neutral");

  assert.match(riskAnalysis.RISK_NOT_ML_NOTE, /not machine learning/i);
  assert.match(riskAnalysis.RISK_NOT_ML_NOTE, /validated early-warning/i);
  assert.match(riskAnalysis.RISK_SAFETY_NOTE, /never means an area is safe/i);
  assert.match(riskAnalysis.RISK_SCOPE_NOTE, /flood-rules-v0.1/);
});

test("used-input note names only usable factors or an unknown result", () => {
  assert.match(
    riskAnalysis.usedInputsNote(assessment()),
    /Forecast rainfall, Incident evidence/,
  );
  assert.match(
    riskAnalysis.usedInputsNote(
      assessment({
        factors: assessment().factors.map((factor) => ({
          ...factor,
          available: false,
          weight: 0,
          contribution: 0,
        })),
      }),
    ),
    /unknown, unscored result/,
  );
});
