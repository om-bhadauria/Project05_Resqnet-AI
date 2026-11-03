import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";
import { makeEvent } from "./test/fixtures.mjs";

const ui = await loadTestModule();
const {
  createElement,
  renderToStaticMarkup,
  MapLayers,
  MapLegend,
  MapSearch,
  MapDetailPanel,
  NearbyEvents,
} = ui;

const noop = () => {};

function render(element) {
  return renderToStaticMarkup(element);
}

const hazards = [
  { id: "flood", label: "Flood" },
  { id: "earthquake", label: "Earthquake" },
  { id: "heatwave", label: "Heatwave" },
];

const counts = [
  { hazard: "flood", label: "Flood", count: 4 },
  { hazard: "earthquake", label: "Earthquake", count: 0 },
  { hazard: "heatwave", label: "Heatwave", count: 0 },
];

test("hazard layers list loaded categories and keep an active empty layer switchable", () => {
  const html = render(
    createElement(MapLayers, {
      hazards,
      counts,
      active: ["heatwave"],
      onToggle: noop,
      onShowAll: noop,
    }),
  );

  assert.ok(html.includes("Hazard layers"));
  assert.ok(html.includes("1 of 2 layers"));
  assert.ok(html.includes("Flood"));
  assert.ok(html.includes("Heatwave"));
  assert.equal(html.includes("Earthquake"), false);
  assert.match(html, /aria-pressed="true"/);
  assert.match(html, /aria-pressed="false"/);
  assert.match(html, /0 · no loaded records/);
  assert.match(html, /No loaded records for this hazard/);
  assert.match(html, /Heatmaps/);
  assert.match(html, /Freshness filters still apply/);
});

test("hazard layers say so when the scope has no categories", () => {
  const html = render(
    createElement(MapLayers, {
      hazards: [],
      counts: [],
      active: [],
      onToggle: noop,
      onShowAll: noop,
    }),
  );
  assert.ok(html.includes("No hazards in this scope."));
});

test("map legend renders collapsed and keeps every key available", () => {
  const html = render(createElement(MapLegend, { hazards }));

  assert.match(html, /data-open="false"/);
  assert.match(html, /aria-expanded="false"/);
  assert.match(html, /aria-controls="rq-map-legend-body"/);
  assert.ok(html.includes("Map legend"));
  assert.ok(html.includes("Hazards in scope"));
  assert.ok(html.includes("Flood"));
  assert.ok(html.includes("Earthquake"));
  assert.ok(html.includes("Heatwave"));
  assert.ok(html.includes("Current"));
  assert.ok(html.includes("Stale / unknown"));
  assert.ok(html.includes("Nearby loaded record"));
  assert.ok(html.includes("Selected outside filters"));
  assert.ok(html.includes("Cluster count"));
  assert.ok(html.includes("Provider severity reported"));
  assert.ok(html.includes("not hazard footprints"));
});

test("map legend states an empty scope without inventing categories", () => {
  const html = render(createElement(MapLegend, { hazards: [] }));

  assert.ok(html.includes("No mappable events in this scope."));
  assert.equal(html.includes("rq-hazard "), false);
});

test("map search is labelled as loaded-records-only and has no external geocoder", () => {
  const html = render(
    createElement(MapSearch, {
      events: [makeEvent()],
      onSelectRegion: noop,
      onSelectBounds: noop,
      onSelectEvent: noop,
    }),
  );

  assert.ok(html.includes("Loaded records only · no external geocoder"));
  assert.match(html, /role="combobox"/);
  assert.match(html, /aria-expanded="false"/);
  assert.match(
    html,
    /aria-label="Search loaded map country, place, region, or disaster event"/,
  );
  assert.ok(html.includes("Search loaded country, place, region or event"));
});

test("nearby rows show distance and flag records hidden by the current filters", () => {
  const selected = makeEvent();
  const nearby = makeEvent({
    id: "evt-near",
    hazard: "cyclone",
    hazard_label: "Cyclone",
    title: "Cyclone near Test Basin",
    location: { label: "Nearby Bay", latitude: 13.2, longitude: 77.9 },
    freshness: "stale",
  });

  const html = render(
    createElement(NearbyEvents, {
      selectedEvent: selected,
      rows: [{ event: nearby, distanceKm: 42.4, plotted: false }],
      radiusKm: 100,
      onRadiusChange: noop,
      onSelect: noop,
    }),
  );

  assert.ok(html.includes("Nearby loaded records"));
  assert.ok(html.includes("42 km"));
  assert.ok(html.includes("Cyclone near Test Basin"));
  assert.ok(html.includes("Not in current filters"));
  assert.ok(html.includes("not a complete local or global search"));
  assert.ok(html.includes("great-circle approximations"));
  assert.ok(html.includes("1 loaded record within 100 km."));
});

test("nearby empty states never imply the area is safe", () => {
  const html = render(
    createElement(NearbyEvents, {
      selectedEvent: makeEvent(),
      rows: [],
      radiusKm: 100,
      onRadiusChange: noop,
      onSelect: noop,
    }),
  );

  assert.ok(html.includes("No other loaded record"));
  assert.ok(html.includes("not evidence that the surrounding area is safe"));
});

test("nearby states when the selected event has no coordinates", () => {
  const html = render(
    createElement(NearbyEvents, {
      selectedEvent: makeEvent({
        location: { label: null, latitude: null, longitude: null },
      }),
      rows: [],
      radiusKm: 100,
      onRadiusChange: noop,
      onSelect: noop,
    }),
  );

  assert.ok(html.includes("no usable coordinates"));
  assert.ok(html.includes("No nearby records are invented."));
});

test("the map detail panel composes the shared detail and nearby list", () => {
  const html = render(
    createElement(MapDetailPanel, {
      selectedEventId: "evt-flood-1",
      event: makeEvent(),
      detailState: "idle",
      detailError: null,
      onRetry: noop,
      onClose: noop,
      nearbyRows: [],
      nearbyRadiusKm: 100,
      onNearbyRadiusChange: noop,
      onNearbySelect: noop,
    }),
  );

  assert.ok(html.includes("Selected disaster event"));
  assert.ok(html.includes("Flood in Test Basin"));
  assert.ok(html.includes("Nearby loaded records"));
  assert.ok(html.includes("Copy report link"));
});
