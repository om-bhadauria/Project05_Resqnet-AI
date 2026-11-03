import assert from "node:assert/strict";
import test from "node:test";

import {
  POINT_RISK_INCOMPLETE_MESSAGE,
  POINT_RISK_LOWER_NOTE,
  POINT_RISK_UNAVAILABLE_MESSAGE,
  POINT_RISK_UNKNOWN_NOTE,
  classifyPointRiskOutcome,
  formatAssessmentTime,
  loadPointRiskAssessment,
  parsePointRiskResponse,
  pointRiskFactorContributionText,
  pointRiskFactorExclusionReason,
  pointRiskFactorNormalizedText,
  pointRiskFactorRawText,
  pointRiskFactorWeightText,
  pointRiskLevelLabel,
  pointRiskScoreText,
  pointRiskUrl,
  pointRiskWeatherExclusionNote,
  totalPointRiskContribution,
} from "./pointRiskState.ts";

const TARGET_URL =
  "http://127.0.0.1:8001/api/v1/risk/assessments/point?latitude=12.975000&longitude=77.598000";

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function factor(overrides = {}) {
  return {
    name: "current_rainfall",
    available: true,
    raw_value: 4,
    unit: "mm",
    normalized_value: 0.4,
    weight: 0.4,
    contribution: 0.16,
    source: "open_meteo:model_current",
    freshness: "current",
    ...overrides,
  };
}

function payload(overrides = {}, propertyOverrides = {}) {
  const properties = {
    id: "risk-point-12.97500-77.59800",
    title: "Point flood risk (rule-based, synthetic cell)",
    risk_level: "elevated",
    score: 0.635,
    confidence: "medium",
    depth_estimate_cm: null,
    source: "rule_based_weather_incident_v0.1",
    provenance:
      "Rule-based combination of provider model rainfall, forecast, and eligible public incident evidence.",
    assessed_at: "2026-10-30T05:00:00Z",
    freshness: "current",
    method_version: "flood-rules-v0.1",
    uncertainty_note:
      "Rule-based heuristic. Lower assessed risk, an unknown result, or missing data does not mean the area is safe.",
    is_demo: true,
    factors: [
      factor(),
      factor({
        name: "forecast_rainfall",
        raw_value: 15,
        normalized_value: 0.5,
        weight: 0.25,
        contribution: 0.125,
        source: "open_meteo:model_forecast",
      }),
      factor({
        name: "incident_evidence",
        raw_value: 1,
        unit: "eligible_reports",
        normalized_value: 1,
        weight: 0.35,
        contribution: 0.35,
        source: "public_incident_evidence",
      }),
    ],
    inputs: {
      weather_status: "available",
      weather_freshness: "current",
      weather_provider: "open_meteo",
      weather_retrieved_at: "2026-10-30T04:59:00Z",
      incident_count: 1,
      unverified_incident_count: 0,
      incident_radius_km: 2,
      incident_lookback_minutes: 180,
      demo_inputs: true,
    },
    ...propertyOverrides,
  };
  return {
    data: {
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          id: "risk-point-12.97500-77.59800",
          geometry: {
            type: "Polygon",
            coordinates: [
              [
                [77.593, 12.97],
                [77.603, 12.97],
                [77.603, 12.98],
                [77.593, 12.98],
                [77.593, 12.97],
              ],
            ],
          },
          properties,
        },
      ],
      ...overrides,
    },
    meta: { request_id: "req-point-1" },
  };
}

test("point URL uses a fixed coordinate precision and trims trailing slashes", () => {
  assert.equal(
    pointRiskUrl("http://127.0.0.1:8001/api/v1/", 12.975, 77.598),
    TARGET_URL,
  );
  assert.equal(
    pointRiskUrl("http://127.0.0.1:8001/api/v1", 12.975, 77.598),
    TARGET_URL,
  );
});

test("successful response parses level, score, freshness, confidence, factors, and inputs", () => {
  const outcome = parsePointRiskResponse(payload());

  assert.equal(outcome.kind, "ok");
  const assessment = outcome.assessment;
  assert.equal(assessment.risk_level, "elevated");
  assert.equal(assessment.score, 0.635);
  assert.equal(assessment.freshness, "current");
  assert.equal(assessment.confidence, "medium");
  assert.equal(assessment.method_version, "flood-rules-v0.1");
  assert.equal(assessment.assessed_at, "2026-10-30T05:00:00Z");
  assert.equal(assessment.factors.length, 3);
  assert.equal(assessment.inputs.incident_count, 1);
  assert.equal(assessment.inputs.weather_provider, "open_meteo");
  assert.equal(assessment.inputs.demo_inputs, true);
});

test("parse drops ids, titles, and geometry so coordinates are never rendered", () => {
  const outcome = parsePointRiskResponse(payload());
  assert.equal(outcome.kind, "ok");

  const serialized = JSON.stringify(outcome.assessment);
  assert.equal("id" in outcome.assessment, false);
  assert.equal("title" in outcome.assessment, false);
  assert.equal("geometry" in outcome.assessment, false);
  assert.equal(serialized.includes("risk-point"), false);
  assert.equal(serialized.includes("coordinates"), false);
  assert.equal(serialized.includes("synthetic cell"), false);
});

test("unknown assessment is labelled unknown and not scored", () => {
  const outcome = parsePointRiskResponse(
    payload({}, {
      risk_level: "unknown",
      score: 0,
      confidence: "low",
      freshness: "unavailable",
      factors: [
        factor({
          available: false,
          raw_value: null,
          normalized_value: 0,
          weight: 0,
          contribution: 0,
          freshness: "unavailable",
        }),
      ],
      inputs: {
        weather_status: "unavailable",
        weather_freshness: "unavailable",
        weather_provider: "open_meteo",
        weather_retrieved_at: "2026-10-30T04:59:00Z",
        incident_count: 0,
        unverified_incident_count: 0,
        incident_radius_km: 2,
        incident_lookback_minutes: 180,
        demo_inputs: true,
      },
    }),
  );

  assert.equal(outcome.kind, "ok");
  assert.equal(pointRiskLevelLabel(outcome.assessment.risk_level), "Unknown risk");
  assert.equal(pointRiskScoreText(outcome.assessment), "Not scored");
  assert.match(POINT_RISK_UNKNOWN_NOTE, /does not mean low risk/);
  assert.equal(
    pointRiskWeatherExclusionNote(outcome.assessment),
    "No usable weather or incident inputs were available; risk is unknown, not low.",
  );
});

test("empty feature collections are reported as empty, not an error", () => {
  assert.deepEqual(
    parsePointRiskResponse({ data: { type: "FeatureCollection", features: [] } }),
    { kind: "empty" },
  );
});

test("missing feature collections are reported defensively", () => {
  assert.deepEqual(parsePointRiskResponse({ data: {} }), {
    kind: "error",
    message: POINT_RISK_INCOMPLETE_MESSAGE,
  });
  assert.deepEqual(parsePointRiskResponse({ data: { features: "nope" } }), {
    kind: "error",
    message: POINT_RISK_INCOMPLETE_MESSAGE,
  });
  assert.deepEqual(parsePointRiskResponse(null), {
    kind: "error",
    message: POINT_RISK_INCOMPLETE_MESSAGE,
  });
});

test("a feature without assessment properties is reported defensively", () => {
  assert.deepEqual(
    parsePointRiskResponse({
      data: { features: [{ type: "Feature", id: "x" }] },
    }),
    { kind: "error", message: POINT_RISK_INCOMPLETE_MESSAGE },
  );
});

test("missing individual fields fall back without throwing", () => {
  const outcome = parsePointRiskResponse({
    data: { features: [{ properties: {} }] },
  });

  assert.equal(outcome.kind, "ok");
  assert.equal(outcome.assessment.risk_level, "unknown");
  assert.equal(outcome.assessment.confidence, "low");
  assert.equal(outcome.assessment.freshness, "unavailable");
  assert.equal(outcome.assessment.score, 0);
  assert.equal(outcome.assessment.assessed_at, null);
  assert.deepEqual(outcome.assessment.factors, []);
  assert.equal(outcome.assessment.inputs, null);
  assert.equal(formatAssessmentTime(outcome.assessment.assessed_at), "Unknown time");
});

test("HTTP failures surface the server message or a safe fallback", async () => {
  const withMessage = await loadPointRiskAssessment(TARGET_URL, async () =>
    jsonResponse({ error: { message: "Point assessment rejected." } }, 429),
  );
  assert.deepEqual(withMessage, {
    kind: "error",
    message: "Point assessment rejected.",
  });

  const withoutBody = await loadPointRiskAssessment(TARGET_URL, async () =>
    new Response(null, { status: 503 }),
  );
  assert.deepEqual(withoutBody, {
    kind: "error",
    message: POINT_RISK_UNAVAILABLE_MESSAGE,
  });
});

test("network failures are reported as errors and retry can recover", async () => {
  let calls = 0;
  const fetcher = async () => {
    calls += 1;
    if (calls === 1) {
      throw new TypeError("Failed to fetch");
    }
    return jsonResponse(payload());
  };

  const first = await loadPointRiskAssessment(TARGET_URL, fetcher);
  assert.deepEqual(first, {
    kind: "error",
    message: POINT_RISK_UNAVAILABLE_MESSAGE,
  });

  const retried = await loadPointRiskAssessment(TARGET_URL, fetcher);
  assert.equal(retried.kind, "ok");
  assert.equal(calls, 2);
});

test("aborted requests are reported as aborted rather than errors", async () => {
  const outcome = await loadPointRiskAssessment(TARGET_URL, async () => {
    const error = new Error("aborted");
    error.name = "AbortError";
    throw error;
  });

  assert.deepEqual(outcome, { kind: "aborted" });
});

test("stale and unavailable weather factors name why rainfall was excluded", () => {
  const unavailableInputs = {
    weather_status: "unavailable",
    weather_freshness: "unavailable",
    weather_provider: "open_meteo",
    weather_retrieved_at: "2026-10-30T04:59:00Z",
    incident_count: 1,
    unverified_incident_count: 0,
    incident_radius_km: 2,
    incident_lookback_minutes: 180,
    demo_inputs: true,
  };
  const current = factor({
    available: false,
    normalized_value: 0,
    weight: 0,
    contribution: 0,
    freshness: "unavailable",
  });
  const forecast = factor({
    name: "forecast_rainfall",
    available: false,
    normalized_value: 0,
    weight: 0,
    contribution: 0,
    freshness: "unavailable",
  });
  const incidents = factor({
    name: "incident_evidence",
    raw_value: 1,
    unit: "eligible_reports",
    normalized_value: 1,
    weight: 1,
    contribution: 1,
    source: "public_incident_evidence",
  });

  assert.equal(
    pointRiskFactorExclusionReason(current, unavailableInputs),
    "Excluded: weather context was unavailable for this assessment.",
  );
  assert.equal(
    pointRiskFactorExclusionReason(forecast, unavailableInputs),
    "Excluded: weather context was unavailable for this assessment.",
  );
  assert.equal(pointRiskFactorExclusionReason(incidents, unavailableInputs), null);

  assert.equal(
    pointRiskWeatherExclusionNote({
      inputs: unavailableInputs,
      factors: [current, forecast, incidents],
      risk_level: "elevated",
    }),
    "Rainfall factors were excluded; the score relies on eligible incident evidence only.",
  );

  assert.equal(
    pointRiskFactorExclusionReason(current, {
      ...unavailableInputs,
      weather_status: "available",
      weather_freshness: "stale",
    }),
    "Excluded: weather context was stale and was not used.",
  );
  assert.equal(
    pointRiskFactorExclusionReason(
      factor({ available: false, freshness: "stale" }),
      null,
    ),
    "Excluded: weather data was stale.",
  );
});

test("incident-only exclusion explains radius and lookback without identities", () => {
  const incidentFactor = factor({
    name: "incident_evidence",
    available: false,
    raw_value: null,
    unit: "eligible_reports",
    normalized_value: 0,
    weight: 0,
    contribution: 0,
    freshness: "unavailable",
  });

  const reason = pointRiskFactorExclusionReason(incidentFactor, {
    weather_status: "available",
    weather_freshness: "current",
    weather_provider: "open_meteo",
    weather_retrieved_at: "2026-10-30T04:59:00Z",
    incident_count: 0,
    unverified_incident_count: 2,
    incident_radius_km: 2,
    incident_lookback_minutes: 180,
    demo_inputs: true,
  });

  assert.equal(
    reason,
    "Excluded: no eligible verified, corroborated, or under-review incident reports within 2 km in the last 180 minutes.",
  );
  assert.equal(/incident id|reporter|description/i.test(reason), false);
});

test("factor values render raw, normalized, effective weight, and contribution", () => {
  assert.equal(pointRiskFactorRawText(factor()), "4.00 mm");
  assert.equal(
    pointRiskFactorRawText(
      factor({
        name: "incident_evidence",
        raw_value: 1,
        unit: "eligible_reports",
        normalized_value: 1,
        weight: 0.35,
        contribution: 0.35,
      }),
    ),
    "1 eligible report",
  );
  assert.equal(
    pointRiskFactorRawText(factor({ raw_value: null })),
    "Not available",
  );
  assert.equal(pointRiskFactorNormalizedText(factor()), "40%");
  assert.equal(pointRiskFactorWeightText(factor()), "40%");
  assert.equal(pointRiskFactorContributionText(factor()), "0.160");
});

test("contribution totals match the score and ignore excluded factors", () => {
  const outcome = parsePointRiskResponse(payload());
  assert.equal(outcome.kind, "ok");

  const total = totalPointRiskContribution(outcome.assessment.factors);
  assert.equal(total, 0.635);
  assert.equal(Math.abs(total - outcome.assessment.score) < 1e-9, true);

  const withExcluded = [
    factor({ available: false, contribution: 0.9 }),
    factor({ contribution: 0.16 }),
  ];
  assert.equal(totalPointRiskContribution(withExcluded), 0.16);
});

test("lower risk is never described as safe", () => {
  const label = pointRiskLevelLabel("lower");
  assert.equal(label, "Lower assessed risk");
  assert.equal(/safe/i.test(label), false);
  assert.match(POINT_RISK_LOWER_NOTE, /not a safety guarantee/);
});

test("request classification ignores stale and aborted outcomes", () => {
  const outcome = parsePointRiskResponse(payload());
  const assessment = outcome.assessment;

  assert.deepEqual(classifyPointRiskOutcome(outcome, 1, 2), { kind: "ignore" });
  assert.deepEqual(classifyPointRiskOutcome(outcome, 2, 2), {
    kind: "apply",
    assessment,
  });
  assert.deepEqual(classifyPointRiskOutcome({ kind: "aborted" }, 3, 3), {
    kind: "ignore",
  });
  assert.deepEqual(classifyPointRiskOutcome({ kind: "empty" }, 3, 3), {
    kind: "empty",
  });
  assert.deepEqual(
    classifyPointRiskOutcome({ kind: "error", message: "nope" }, 3, 3),
    { kind: "error", message: "nope" },
  );
});

function deferred() {
  let resolve;
  const promise = new Promise((settle) => {
    resolve = settle;
  });
  return { promise, resolve };
}

test("a slow response for an old target cannot overwrite the current target", async () => {
  let currentRequestId = 0;
  const decisions = [];

  const track = async (responsePromise) => {
    const requestId = ++currentRequestId;
    const outcome = await loadPointRiskAssessment(TARGET_URL, () => responsePromise);
    decisions.push(
      classifyPointRiskOutcome(outcome, requestId, currentRequestId),
    );
  };

  const slow = deferred();
  const fast = deferred();
  const slowRun = track(slow.promise);
  const fastRun = track(fast.promise);

  fast.resolve(jsonResponse(payload({}, { score: 0.635, risk_level: "elevated" })));
  await fastRun;
  slow.resolve(
    jsonResponse(payload({}, { score: 0.12, risk_level: "lower" })),
  );
  await slowRun;

  assert.equal(decisions.length, 2);
  // The current target (started last) resolves first and is applied.
  assert.equal(decisions[0].kind, "apply");
  assert.equal(decisions[0].assessment.risk_level, "elevated");
  assert.equal(decisions[0].assessment.score, 0.635);
  // The superseded target resolves later and is ignored, so its lower score
  // can never overwrite the current target.
  assert.deepEqual(decisions[1], { kind: "ignore" });
});

test("assessment times are rendered in UTC and degrade safely", () => {
  const label = formatAssessmentTime("2026-10-30T05:00:00Z");
  assert.match(label, /Oct 30/);
  assert.match(label, /UTC/);
  assert.equal(formatAssessmentTime(null), "Unknown time");
  assert.equal(formatAssessmentTime("not-a-date"), "Unknown time");
});
