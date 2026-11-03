import assert from "node:assert/strict";
import test from "node:test";

import { makeEvent } from "./test/fixtures.mjs";
import { loadTestModule } from "./test/harness.mjs";

const ui = await loadTestModule();
const { overview } = ui;

test("the landing camera faces Asia/India with markers hidden below region zoom", () => {
  const [longitude, latitude] = overview.OVERVIEW_CENTER;
  assert.ok(longitude > 60 && longitude < 100, "landing longitude is Asian");
  assert.ok(latitude > 0 && latitude < 40, "landing latitude is northern India");
  assert.ok(overview.OVERVIEW_ZOOM < overview.OVERVIEW_MARKER_MIN_ZOOM);
  assert.ok(overview.OVERVIEW_MARKER_MIN_ZOOM > 2);
});

test("the desktop landing globe is ~45% larger without revealing markers", () => {
  const desktop = overview.overviewLandingZoom(1440, 900);
  // MapLibre globe diameter grows ~1.79x per zoom (measured on the build).
  const growth = 1.79 ** (desktop - 1.35);
  assert.ok(
    growth >= 1.4 && growth <= 1.5,
    `expected a 40-50% larger globe, got ${growth.toFixed(3)}x at z${desktop}`,
  );
  assert.ok(Math.abs(desktop - overview.OVERVIEW_ZOOM) < 0.02);
  assert.ok(desktop < overview.OVERVIEW_MARKER_MIN_ZOOM - 0.2);
});

test("responsive landing zoom keeps the whole globe on smaller screens", () => {
  const desktop = overview.overviewLandingZoom(1440, 900);
  const tablet = overview.overviewLandingZoom(1024, 768);
  const mobile = overview.overviewLandingZoom(390, 844);

  assert.ok(tablet < desktop, "tablet stays below the desktop growth");
  assert.ok(mobile < tablet, "phones shrink further to fit their width");
  assert.ok(mobile <= 1.3, "a 390 px phone keeps a fully visible sphere");

  for (const [width, height] of [
    [320, 568],
    [390, 844],
    [640, 900],
    [768, 1024],
    [1024, 768],
    [1440, 900],
    [2560, 1440],
  ]) {
    const zoom = overview.overviewLandingZoom(width, height);
    assert.ok(zoom >= 0.9, `zoom floor at ${width}x${height}`);
    assert.ok(
      zoom < overview.OVERVIEW_MARKER_MIN_ZOOM,
      `landing markers stay hidden at ${width}x${height}`,
    );
  }
});

test("date options use provider occurrence days, newest first, with counts", () => {
  const events = [
    makeEvent({ id: "a", occurrence_at: "2026-10-29T08:00:00Z" }),
    makeEvent({ id: "b", occurrence_at: "2026-10-31T01:00:00Z" }),
    makeEvent({ id: "c", occurrence_at: "2026-10-31T22:00:00Z" }),
    makeEvent({ id: "d", occurrence_at: null }),
    makeEvent({ id: "e", occurrence_at: "not-a-date" }),
  ];
  assert.deepEqual(overview.overviewDateOptions(events), [
    { date: "2026-10-31", count: 2 },
    { date: "2026-10-29", count: 1 },
  ]);
});

test("date labels render a stable UTC day", () => {
  assert.equal(overview.overviewDateLabel("2026-10-31"), "31 Oct 2026");
  assert.equal(overview.overviewDateLabel("bad"), "bad");
});

test("filters combine hazards and UTC day without touching freshness", () => {
  const events = [
    makeEvent({
      id: "flood-current",
      hazard: "flood",
      freshness: "current",
      occurrence_at: "2026-10-31T08:00:00Z",
    }),
    makeEvent({
      id: "flood-stale",
      hazard: "flood",
      freshness: "stale",
      occurrence_at: "2026-10-30T08:00:00Z",
    }),
    makeEvent({
      id: "quake",
      hazard: "earthquake",
      freshness: "current",
      occurrence_at: "2026-10-31T09:00:00Z",
    }),
  ];

  const delhiDay = overview.filterOverviewEvents(events, {
    hazards: [],
    date: "2026-10-31",
  });
  assert.deepEqual(
    delhiDay.map((event) => event.id),
    ["flood-current", "quake"],
  );

  const floodOnly = overview.filterOverviewEvents(events, {
    hazards: ["flood"],
    date: "",
  });
  assert.deepEqual(
    floodOnly.map((event) => event.id),
    ["flood-current", "flood-stale"],
  );

  const combined = overview.filterOverviewEvents(events, {
    hazards: ["flood"],
    date: "2026-10-30",
  });
  assert.deepEqual(
    combined.map((event) => event.id),
    ["flood-stale"],
  );

  // Freshness is an attribute, never a filter side effect.
  assert.equal(combined[0].freshness, "stale");
});
