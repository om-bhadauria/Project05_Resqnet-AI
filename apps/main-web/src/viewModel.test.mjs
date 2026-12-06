import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";
import { NOW, makeDataSource, makeEvent, makeProviderSource } from "./test/fixtures.mjs";

const ui = await loadTestModule();
const { viewModel } = ui;

const flood = makeEvent({ id: "evt-flood" });

const quake = makeEvent({
  id: "evt-quake",
  hazard: "earthquake",
  hazard_label: "Earthquake",
  title: "Earthquake near Ridge",
  description: null,
  location: { label: "Ridge", latitude: null, longitude: null },
  occurrence_at: "2026-10-30T05:00:00Z",
  last_updated_at: "2026-10-30T05:30:00Z",
  freshness: "stale",
  source_status: "Past",
  sources: [
    makeProviderSource({
      provider_id: "usgs",
      provider_name: "USGS",
      external_event_id: "us7000",
      source_severity: null,
      source_url: "https://earthquake.usgs.gov/event/us7000",
    }),
  ],
});

const cyclone = makeEvent({
  id: "evt-cyclone",
  hazard: "cyclone",
  hazard_label: "Cyclone",
  title: "Tropical cyclone offshore",
  location: { label: "Bay of Test", latitude: 15.2, longitude: 88.1 },
  occurrence_at: "2026-10-28T12:00:00Z",
  last_updated_at: "2026-10-28T18:00:00Z",
  freshness: "unknown",
  sources: [
    makeProviderSource({
      provider_id: "eonet",
      provider_name: "NASA EONET",
      external_event_id: "EONET_900",
      source_updated_at: null,
      source_severity: null,
    }),
  ],
});

const crossProvider = makeEvent({
  id: "evt-dup",
  hazard: "wildfire",
  hazard_label: "Wildfire",
  title: "Wildfire complex",
  location: { label: "Dry Range", latitude: -30.5, longitude: 140.2 },
  occurrence_at: "2026-10-30T04:00:00Z",
  last_updated_at: "2026-10-30T06:30:00Z",
  source_severity: "Orange",
  duplicate: {
    status: "suspected",
    of_event_id: "evt-flood",
    reason: "Same coordinates within 15 km.",
  },
  sources: [
    makeProviderSource({ provider_id: "gdacs", provider_name: "GDACS" }),
    makeProviderSource({
      provider_id: "eonet",
      provider_name: "NASA EONET",
      external_event_id: "EONET_901",
      is_primary: false,
      source_severity: null,
    }),
  ],
});

const all = [flood, quake, cyclone, crossProvider];

test("disaster-event views never mix stale or unknown into current", () => {
  assert.deepEqual(
    viewModel.eventsInView(all, "current").map((event) => event.id),
    ["evt-flood", "evt-dup"],
  );
  assert.deepEqual(
    viewModel.eventsInView(all, "stale").map((event) => event.id),
    ["evt-quake", "evt-cyclone"],
  );
  assert.equal(viewModel.eventsInView(all, "all").length, 4);
  const empty = [];
  assert.deepEqual(viewModel.eventsInView(empty, "all"), []);
});

test("event view query values are validated", () => {
  assert.equal(viewModel.eventViewFromQuery("current"), "current");
  assert.equal(viewModel.eventViewFromQuery("stale"), "stale");
  assert.equal(viewModel.eventViewFromQuery("all"), "all");
  assert.equal(viewModel.eventViewFromQuery("CURRENT"), "all");
  assert.equal(viewModel.eventViewFromQuery("active"), "all");
  assert.equal(viewModel.eventViewFromQuery(null), "all");
});

test("freshness summary counts only the three event states", () => {
  assert.deepEqual(viewModel.summarizeFreshness(all), {
    total: 4,
    current: 2,
    stale: 1,
    unknown: 1,
  });
});

test("excluded freshness copy follows the active filter", () => {
  const summary = viewModel.summarizeFreshness(all);
  assert.deepEqual(viewModel.describeExcludedFreshness(summary, "current"), {
    total: 2,
    description: "1 stale and 1 unknown-freshness",
    includesStale: true,
  });
  assert.deepEqual(viewModel.describeExcludedFreshness(summary, "stale"), {
    total: 3,
    description: "2 current and 1 unknown-freshness",
    includesStale: false,
  });
  assert.deepEqual(
    viewModel.describeExcludedFreshness({ total: 0, current: 0, stale: 0, unknown: 0 }, "current"),
    { total: 0, description: "", includesStale: false },
  );
});


test("hazard filtering returns only the requested hazard", () => {
  const result = viewModel.filterEvents(all, { hazard: "flood" });
  assert.deepEqual(result.map((event) => event.id), ["evt-flood"]);
});

test("map layer hazards support multiple selections with freshness", () => {
  assert.deepEqual(
    viewModel
      .filterEvents(all, { hazards: ["flood", "wildfire"] })
      .map((event) => event.id),
    ["evt-flood", "evt-dup"],
  );
  assert.deepEqual(
    viewModel
      .filterEvents(all, { hazards: ["flood", "wildfire"], freshness: "current" })
      .map((event) => event.id),
    ["evt-flood", "evt-dup"],
  );
  assert.deepEqual(
    viewModel
      .filterEvents(all, { hazards: ["wildfire"], freshness: "stale" })
      .map((event) => event.id),
    [],
  );
  assert.equal(
    viewModel.filterEvents(all, { hazards: [] }).length,
    4,
    "an empty layer selection means every hazard is visible",
  );
  assert.deepEqual(
    viewModel
      .filterEvents(all, { hazard: "wildfire", hazards: ["flood", "wildfire"] })
      .map((event) => event.id),
    ["evt-dup"],
    "the legacy single-hazard filter remains an intersection",
  );

  const facets = viewModel.facetCounts(
    all,
    [
      { id: "flood", label: "Flood" },
      { id: "wildfire", label: "Wildfire" },
    ],
    { freshness: "current", hazards: ["flood"] },
  );
  assert.equal(facets.total, 1);
  assert.deepEqual(
    facets.hazards.map((entry) => [entry.hazard, entry.count]),
    [
      ["flood", 1],
      ["wildfire", 1],
    ],
    "layer counts still ignore the layer selection itself",
  );
});

test("provider severity falls back to the primary source for markers", () => {
  const primarySeverity = makeEvent({
    id: "evt-primary-severity",
    source_severity: null,
    sources: [
      makeProviderSource({ source_severity: "Orange", is_primary: true }),
    ],
  });
  const eventSeverity = makeEvent({
    id: "evt-event-severity",
    source_severity: "Red",
    sources: [
      makeProviderSource({ source_severity: "Orange", is_primary: true }),
    ],
  });
  const markers = viewModel.buildMarkers([primarySeverity, eventSeverity]);
  assert.equal(
    markers.find((marker) => marker.eventId === "evt-primary-severity")
      ?.severity,
    "Orange",
  );
  assert.equal(
    markers.find((marker) => marker.eventId === "evt-event-severity")?.severity,
    "Red",
  );
});

test("provider filtering matches any provenance record on the event", () => {
  assert.deepEqual(
    viewModel.filterEvents(all, { providerId: "eonet" }).map((event) => event.id),
    ["evt-cyclone", "evt-dup"],
  );
});

test("freshness filtering never treats stale or unknown as current", () => {
  assert.deepEqual(
    viewModel.filterEvents(all, { freshness: "stale" }).map((event) => event.id),
    ["evt-quake"],
  );
  assert.deepEqual(
    viewModel.filterEvents(all, { freshness: "unknown" }).map((event) => event.id),
    ["evt-cyclone"],
  );
});

test("search matches title, location, provider, and external id case-insensitively", () => {
  assert.deepEqual(
    viewModel.filterEvents(all, { search: "test basin" }).map((event) => event.id),
    ["evt-flood"],
  );
  assert.deepEqual(
    viewModel.filterEvents(all, { search: "NASA" }).map((event) => event.id),
    ["evt-cyclone", "evt-dup"],
  );
  assert.deepEqual(
    viewModel.filterEvents(all, { search: "us7000" }).map((event) => event.id),
    ["evt-quake"],
  );
});

test("provider-severity filter uses provider severity only", () => {
  assert.deepEqual(
    viewModel.filterEvents(all, { significantOnly: true }).map((event) => event.id),
    ["evt-dup"],
  );
  assert.equal(viewModel.isProviderSignalled(flood), false); // no provider severity on the source
  assert.equal(viewModel.isProviderSignalled(crossProvider), true);
  assert.equal(viewModel.isProviderSignalled(quake), false);
});

test("sorting uses provider occurrence and update timestamps", () => {
  assert.deepEqual(
    viewModel.sortEvents(all, "occurrence_desc").map((event) => event.id),
    ["evt-quake", "evt-dup", "evt-flood", "evt-cyclone"],
  );
  assert.deepEqual(
    viewModel.sortEvents(all, "occurrence_asc").map((event) => event.id),
    ["evt-cyclone", "evt-flood", "evt-dup", "evt-quake"],
  );
  assert.deepEqual(
    viewModel.sortEvents(all, "updated_desc").map((event) => event.id),
    ["evt-dup", "evt-flood", "evt-quake", "evt-cyclone"],
  );
});

test("pagination is bounded and reports honest ranges", () => {
  const items = Array.from({ length: 25 }, (_, index) => index + 1);
  const page = viewModel.paginate(items, 3, 10);
  assert.deepEqual(page.items, [21, 22, 23, 24, 25]);
  assert.equal(page.page, 3);
  assert.equal(page.pageCount, 3);
  assert.equal(page.from, 21);
  assert.equal(page.to, 25);

  const clampedHigh = viewModel.paginate(items, 99, 10);
  assert.equal(clampedHigh.page, 3);
  const clampedLow = viewModel.paginate(items, 0, 10);
  assert.equal(clampedLow.page, 1);

  const empty = viewModel.paginate([], 1, 10);
  assert.deepEqual(empty.items, []);
  assert.equal(empty.from, 0);
  assert.equal(empty.to, 0);
  assert.equal(empty.pageCount, 1);
});

test("markers exist only for events with valid coordinates", () => {
  const markers = viewModel.buildMarkers(all);
  assert.deepEqual(
    markers.map((marker) => marker.eventId),
    ["evt-flood", "evt-cyclone", "evt-dup"],
  );
  assert.equal(markers.some((marker) => marker.eventId === "evt-quake"), false);
  for (const marker of markers) {
    assert.equal(Number.isFinite(marker.latitude), true);
    assert.equal(Number.isFinite(marker.longitude), true);
    assert.ok(marker.latitude >= -90 && marker.latitude <= 90);
    assert.ok(marker.longitude >= -180 && marker.longitude <= 180);
  }
});

test("marker output is capped and selection resolves by event id", () => {
  assert.equal(viewModel.buildMarkers(all, 2).length, 2);
  const markers = viewModel.buildMarkers(all);
  assert.equal(viewModel.selectedMarker(markers, "evt-dup")?.hazard, "wildfire");
  assert.equal(viewModel.selectedMarker(markers, "missing"), null);
  assert.equal(viewModel.selectedMarker(markers, null), null);
});

test("mappable splitting counts unplottable events without dropping them", () => {
  const split = viewModel.splitMappable(all);
  assert.equal(split.mapped.length, 3);
  assert.deepEqual(split.unmapped.map((event) => event.id), ["evt-quake"]);
});

test("hazard counts are derived from loaded records and labelled", () => {
  const definitions = [
    { id: "flood", label: "Flood" },
    { id: "earthquake", label: "Earthquake" },
    { id: "wildfire", label: "Wildfire" },
    { id: "cyclone", label: "Cyclone" },
  ];
  const counts = viewModel.hazardCounts(all, definitions);
  assert.deepEqual(counts, [
    { hazard: "flood", label: "Flood", count: 1 },
    { hazard: "earthquake", label: "Earthquake", count: 1 },
    { hazard: "cyclone", label: "Cyclone", count: 1 },
    { hazard: "wildfire", label: "Wildfire", count: 1 },
  ]);
  const unknownLabel = viewModel.hazardCounts(
    [makeEvent({ hazard: "meteor", hazard_label: "Meteor" })],
    [],
  );
  assert.equal(unknownLabel[0].label, "meteor");
});

test("provider counts reflect provenance records, not event totals", () => {
  assert.deepEqual(viewModel.providerCounts(all), [
    { id: "gdacs", name: "GDACS", count: 2 },
    { id: "eonet", name: "NASA EONET", count: 2 },
    { id: "usgs", name: "USGS", count: 1 },
  ]);
});

test("provider event counts count each event once per provider", () => {
  const twoSources = makeEvent({
    id: "evt-two-sources",
    sources: [
      makeProviderSource({ provider_id: "gdacs", is_primary: true }),
      makeProviderSource({ provider_id: "gdacs", external_event_id: "GDACS-2", is_primary: false }),
    ],
  });
  assert.deepEqual(viewModel.providerCounts([twoSources]), [
    { id: "gdacs", name: "GDACS", count: 2 },
  ]);
  assert.deepEqual(viewModel.providerEventCounts([twoSources]), [
    { id: "gdacs", name: "GDACS", count: 1 },
  ]);
  assert.deepEqual(viewModel.providerEventCounts(all), [
    { id: "gdacs", name: "GDACS", count: 2 },
    { id: "eonet", name: "NASA EONET", count: 2 },
    { id: "usgs", name: "USGS", count: 1 },
  ]);
});

test("newest event timestamp ignores missing values", () => {
  assert.equal(
    viewModel.newestEventTimestamp(all),
    "2026-10-30T06:30:00Z",
  );
  assert.equal(viewModel.newestEventTimestamp([]), null);
});

test("latest events are ordered by occurrence time", () => {
  assert.deepEqual(
    viewModel.latestByOccurrence(all, 2).map((event) => event.id),
    ["evt-quake", "evt-dup"],
  );
});

test("source summary separates reporting, error, stale, and unavailable", () => {
  const sources = [
    makeDataSource({ id: "gdacs", freshness: "current" }),
    makeDataSource({
      id: "eonet",
      last_successful_ingestion_at: "2026-10-20T00:00:00Z",
      freshness: "stale",
      last_error_category: "timeout",
    }),
    makeDataSource({
      id: "usgs",
      last_successful_ingestion_at: null,
      freshness: "unavailable",
      last_error_category: "network",
    }),
    makeDataSource({
      id: "new",
      last_successful_ingestion_at: null,
      freshness: "unknown",
      last_error_category: null,
    }),
  ];
  assert.deepEqual(viewModel.summarizeSources(sources), {
    total: 4,
    reporting: 2,
    failing: 2,
    stale: 1,
    unknown: 1,
    unavailable: 1,
  });
});

test("hazard query values are validated rather than trusted", () => {
  assert.equal(viewModel.hazardIdFromQuery("flood"), "flood");
  assert.equal(viewModel.hazardIdFromQuery("FLOOD"), "flood");
  assert.equal(viewModel.hazardIdFromQuery(" urban_flood "), "urban_flood");
  assert.equal(viewModel.hazardIdFromQuery("flood;drop"), undefined);
  assert.equal(viewModel.hazardIdFromQuery(""), undefined);
  assert.equal(viewModel.hazardIdFromQuery(null), undefined);
});

test("event search text does not include unrelated claims", () => {
  const text = viewModel.eventSearchText(crossProvider);
  assert.match(text, /wildfire complex/);
  assert.match(text, /dry range/);
  assert.doesNotMatch(text, /safe/);
  assert.doesNotMatch(text, /verified/);
});

test("facet counts match the list under the same filters", () => {
  const definitions = [
    { id: "flood", label: "Flood" },
    { id: "earthquake", label: "Earthquake" },
    { id: "wildfire", label: "Wildfire" },
    { id: "cyclone", label: "Cyclone" },
  ];

  const currentOnly = viewModel.facetCounts(all, definitions, {
    freshness: "current",
  });
  assert.equal(currentOnly.total, 2);
  assert.deepEqual(
    currentOnly.hazards.map((entry) => [entry.hazard, entry.count]),
    [
      ["flood", 1],
      ["wildfire", 1],
    ],
  );
  // Freshness chips ignore the freshness selection but keep other filters.
  assert.deepEqual(currentOnly.freshness, {
    total: 4,
    current: 2,
    stale: 1,
    unknown: 1,
  });

  const wildfireOnly = viewModel.facetCounts(all, definitions, {
    hazard: "wildfire",
  });
  assert.equal(wildfireOnly.total, 1);
  assert.equal(wildfireOnly.freshness.current, 1);
  assert.equal(wildfireOnly.freshness.stale, 0);
  assert.equal(
    wildfireOnly.hazards.reduce((sum, entry) => sum + entry.count, 0),
    4,
  );

  const combined = viewModel.facetCounts(all, definitions, {
    freshness: "stale",
    hazard: "earthquake",
  });
  assert.equal(combined.total, 1);
});

test("timeline groups use UTC days, newest first, newest occurrence inside", () => {
  const groups = viewModel.groupByUtcDay(all);
  assert.deepEqual(
    groups.map((group) => group.date),
    ["2026-10-30", "2026-10-29", "2026-10-28"],
  );
  assert.deepEqual(
    groups[0].events.map((event) => event.id),
    ["evt-quake", "evt-dup"],
  );
  assert.deepEqual(
    groups[1].events.map((event) => event.id),
    ["evt-flood"],
  );
  assert.equal(groups[2].events[0].id, "evt-cyclone");

  const undated = makeEvent({
    id: "evt-undated",
    occurrence_at: null,
    first_detected_at: "not-a-date",
    last_updated_at: "also-not-a-date",
  });
  const withUndated = viewModel.groupByUtcDay([undated, ...all]);
  assert.equal(withUndated.at(-1).date, "unknown");
});

test("map scope explains every filtered record", () => {
  const markers = viewModel.buildMarkers(all);
  const scope = viewModel.summarizeMapScope(all, markers);
  assert.deepEqual(scope, {
    filtered: 4,
    mappable: 3,
    unmapped: 1,
    displayed: 3,
    hidden: 0,
    inViewport: null,
  });

  const capped = viewModel.summarizeMapScope(all, markers.slice(0, 2));
  assert.equal(capped.displayed, 2);
  assert.equal(capped.hidden, 1);

  const viewport = viewModel.summarizeMapScope(all, markers, {
    west: 70,
    south: 10,
    east: 80,
    north: 15,
  });
  assert.equal(viewport.inViewport, 1);
});

test("inserted records are derived only when all counters exist", () => {
  assert.equal(viewModel.insertedRecords(makeDataSource()), 12);
  assert.equal(
    viewModel.insertedRecords(
      makeDataSource({
        last_accepted_records: null,
        last_updated_records: null,
        last_duplicate_records: null,
      }),
    ),
    null,
  );
  assert.equal(
    viewModel.insertedRecords(
      makeDataSource({ last_updated_records: null }),
    ),
    null,
  );
  assert.equal(
    viewModel.insertedRecords(
      makeDataSource({
        last_accepted_records: 2,
        last_updated_records: 2,
        last_duplicate_records: 1,
      }),
    ),
    0,
  );
});

test("primary provenance prefers the marked primary record", () => {
  assert.equal(viewModel.primarySource(crossProvider).provider_id, "gdacs");
  const secondaryFirst = makeEvent({
    sources: [
      makeProviderSource({ provider_id: "eonet", is_primary: false }),
      makeProviderSource({ provider_id: "gdacs", is_primary: true }),
    ],
  });
  assert.equal(viewModel.primarySource(secondaryFirst).provider_id, "gdacs");
  assert.equal(
    viewModel.primarySource(makeEvent({ sources: [] })),
    null,
  );
});

test("fixture timestamps stay relative to the fixed test clock", () => {
  assert.ok(NOW > Date.parse("2026-10-30T06:30:00Z"));
});

test("resolveSourceStatus distinguishes healthy, degraded, unavailable, disabled, and unknown", () => {
  assert.equal(
    viewModel.resolveSourceStatus(
      makeDataSource({
        enabled: true,
        status: undefined,
        freshness: "current",
        last_error_category: null,
        last_rejected_records: 0,
      }),
    ),
    "healthy",
  );
  assert.equal(
    viewModel.resolveSourceStatus(
      makeDataSource({
        enabled: false,
        status: "disabled",
      }),
    ),
    "disabled",
  );
  assert.equal(
    viewModel.resolveSourceStatus(
      makeDataSource({
        enabled: true,
        status: undefined,
        freshness: "unavailable",
        last_successful_update_at: null,
        last_error_category: "unavailable",
      }),
    ),
    "unavailable",
  );
  assert.equal(
    viewModel.resolveSourceStatus(
      makeDataSource({
        enabled: true,
        status: undefined,
        freshness: "stale",
        last_rejected_records: 0,
      }),
    ),
    "degraded",
  );
  assert.equal(
    viewModel.resolveSourceStatus(
      makeDataSource({
        enabled: true,
        status: undefined,
        freshness: "unknown",
        last_successful_update_at: null,
        last_error_category: null,
      }),
    ),
    "unknown",
  );
});
