import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";
import { NOW } from "./test/fixtures.mjs";

const ui = await loadTestModule();
const { format } = ui;

test("timestamps render in UTC regardless of the viewer timezone", () => {
  const rendered = format.formatTimestamp("2026-10-30T06:00:00Z");
  assert.match(rendered, /30 Oct 2026/);
  assert.match(rendered, /06:00/);
  assert.match(rendered, /UTC/);
});

test("missing or invalid timestamps are labelled, never guessed", () => {
  assert.equal(format.formatTimestamp(null), "Not supplied");
  assert.equal(format.formatTimestamp("not-a-date"), "Not supplied");
  assert.equal(format.formatShortTimestamp(undefined), "Not supplied");
});

test("relative time handles past, present, future, and invalid input", () => {
  assert.equal(format.formatRelativeTime("2026-10-30T06:59:40Z", NOW), "just now");
  assert.equal(format.formatRelativeTime("2026-10-30T06:50:00Z", NOW), "10 min ago");
  assert.equal(format.formatRelativeTime("2026-10-30T04:00:00Z", NOW), "3 h ago");
  assert.equal(format.formatRelativeTime("2026-10-28T07:00:00Z", NOW), "2 d ago");
  assert.equal(format.formatRelativeTime("2026-10-30T07:05:00Z", NOW), "5 min from now");
  assert.equal(format.formatRelativeTime(null, NOW), "Unknown");
});

test("coordinate validation rejects missing, non-finite, and out-of-range values", () => {
  assert.equal(format.hasCoordinates(12.9, 77.5), true);
  assert.equal(format.hasCoordinates(90, 180), true);
  assert.equal(format.hasCoordinates(-90, -180), true);
  assert.equal(format.hasCoordinates(90.1, 0), false);
  assert.equal(format.hasCoordinates(0, 180.1), false);
  assert.equal(format.hasCoordinates(null, 77.5), false);
  assert.equal(format.hasCoordinates(Number.NaN, 77.5), false);
  assert.equal(format.hasCoordinates(undefined, undefined), false);
});

test("coordinates are formatted with hemispheres and precision", () => {
  assert.equal(format.formatCoordinate(12.9, 77.5), "12.90° N, 77.50° E");
  assert.equal(format.formatCoordinate(-33.86, -151.2), "33.86° S, 151.20° W");
  assert.equal(
    format.formatCoordinate(null, null),
    "Coordinates unavailable",
  );
  assert.equal(
    format.formatCoordinatesPrecise(12.9, 77.5),
    "12.9000, 77.5000 (WGS84)",
  );
});

test("freshness labels explain that stale is not active", () => {
  assert.deepEqual(Object.keys(format.FRESHNESS_LABELS).sort(), [
    "current",
    "stale",
    "unavailable",
    "unknown",
  ]);
  assert.match(format.FRESHNESS_EXPLANATIONS.stale, /not currently active/i);
  assert.match(format.FRESHNESS_EXPLANATIONS.unknown, /does not treat retrieval time/i);
  assert.match(format.FRESHNESS_EXPLANATIONS.unavailable, /not evidence that no hazard exists/i);
  for (const explanation of Object.values(format.FRESHNESS_EXPLANATIONS)) {
    assert.doesNotMatch(explanation, /\bsafe\b/i);
  }
});

test("verification wording separates source existence from RESQNET review", () => {
  assert.equal(format.VERIFICATION_LABELS.unverified, "Unverified");
  assert.match(format.VERIFICATION_EXPLANATION, /not RESQNET verification/i);
});

test("display labels replace underscores without inventing values", () => {
  assert.equal(format.displayLabel("urban_flood"), "urban flood");
  assert.equal(format.displayLabel(null), "Not supplied");
});

test("lastIngestionTimestamp picks the newest valid provider ingestion", () => {
  const sources = [
    { last_successful_ingestion_at: "2026-10-30T05:00:00Z" },
    { last_successful_ingestion_at: null },
    { last_successful_ingestion_at: "2026-10-30T06:11:00Z" },
    { last_successful_ingestion_at: "invalid" },
  ];
  assert.equal(
    format.lastIngestionTimestamp(sources),
    "2026-10-30T06:11:00Z",
  );
  assert.equal(format.lastIngestionTimestamp([]), null);
});

test("freshness ranking orders current before stale before unknown", () => {
  assert.deepEqual(
    ["unknown", "stale", "current"].sort(
      (left, right) => format.freshnessRank(left) - format.freshnessRank(right),
    ),
    ["current", "stale", "unknown"],
  );
});
