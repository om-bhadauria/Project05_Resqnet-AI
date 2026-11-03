import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "../test/harness.mjs";
import { makeEvent, makeProviderSource } from "../test/fixtures.mjs";

const { mapSearch } = await loadTestModule();

const london = makeEvent({
  id: "evt-london",
  title: "Flood near London",
  hazard: "flood",
  hazard_label: "Flood",
  location: { label: "London", latitude: 51.5074, longitude: -0.1278 },
  sources: [
    makeProviderSource({
      attributes: { country: "United Kingdom" },
    }),
  ],
});

const paris = makeEvent({
  id: "evt-paris",
  title: "Wildfire near Paris",
  hazard: "wildfire",
  hazard_label: "Wildfire",
  location: { label: "Paris", latitude: 48.8566, longitude: 2.3522 },
  sources: [
    makeProviderSource({
      attributes: { country: "France" },
    }),
  ],
});

const berlin = makeEvent({
  id: "evt-berlin",
  title: "Storm near Berlin",
  hazard: "severe_storm",
  hazard_label: "Severe storm",
  location: { label: "Berlin", latitude: 52.52, longitude: 13.405 },
  sources: [
    makeProviderSource({
      attributes: { country: "Germany" },
    }),
  ],
});

const unmapped = makeEvent({
  id: "evt-unmapped",
  title: "Unmapped flood record",
  location: { label: "No Coordinate Place", latitude: null, longitude: null },
  sources: [
    makeProviderSource({
      attributes: { country: "Nowhere" },
    }),
  ],
});

const all = [london, paris, berlin, unmapped];

test("haversine distance is realistic and rejects unusable points", () => {
  const delhi = { latitude: 28.6139, longitude: 77.209 };
  const mumbai = { latitude: 19.076, longitude: 72.8777 };
  const distance = mapSearch.haversineKm(delhi, mumbai);
  assert.ok(distance > 1100 && distance < 1200, `got ${distance}`);
  assert.equal(mapSearch.haversineKm(delhi, delhi), 0);
  assert.equal(
    mapSearch.haversineKm({ latitude: 120, longitude: 0 }, mumbai),
    null,
  );
  assert.equal(
    mapSearch.haversineKm(delhi, { latitude: 0, longitude: Number.NaN }),
    null,
  );
});

test("nearby records exclude the selection, honour the radius, and sort", () => {
  const withinParis = mapSearch.nearbyLoadedEvents(
    all,
    { id: "evt-london", latitude: 51.5074, longitude: -0.1278 },
    400,
  );
  assert.deepEqual(
    withinParis.map((entry) => entry.event.id),
    ["evt-paris"],
  );
  assert.ok(withinParis[0].distanceKm > 300 && withinParis[0].distanceKm < 400);

  const wide = mapSearch.nearbyLoadedEvents(
    all,
    { id: "evt-london", latitude: 51.5074, longitude: -0.1278 },
    1000,
  );
  assert.deepEqual(
    wide.map((entry) => entry.event.id),
    ["evt-paris", "evt-berlin"],
  );
  assert.ok(wide[1].distanceKm > wide[0].distanceKm);
  assert.equal(
    wide.some((entry) => entry.event.id === "evt-london"),
    false,
    "the selected record must not appear in its own nearby list",
  );
  assert.equal(
    wide.some((entry) => entry.event.id === "evt-unmapped"),
    false,
    "records without coordinates cannot have a distance",
  );

  assert.equal(
    mapSearch.nearbyLoadedEvents(
      all,
      { id: "evt-london", latitude: 51.5074, longitude: -0.1278 },
      1000,
      1,
    ).length,
    1,
  );
  assert.deepEqual(
    mapSearch.nearbyLoadedEvents(
      all,
      { id: "evt-london", latitude: null, longitude: null },
      500,
    ),
    [],
  );
  assert.deepEqual(
    mapSearch.nearbyLoadedEvents(
      all,
      { id: "evt-london", latitude: 51.5074, longitude: -0.1278 },
      0,
    ),
    [],
  );
});

test("location index merges labels, counts records, and omits dead results", () => {
  const duplicate = makeEvent({
    id: "evt-london-2",
    title: "Second London record",
    location: { label: "  london  ", latitude: 51.51, longitude: -0.12 },
    sources: [
      makeProviderSource({
        is_primary: false,
        attributes: { country: "united kingdom " },
      }),
    ],
  });
  const index = mapSearch.buildLocationIndex([...all, duplicate]);

  assert.deepEqual(
    index.countries.map((entry) => [entry.label, entry.count]),
    [
      ["United Kingdom", 2],
      ["France", 1],
      ["Germany", 1],
    ],
  );
  assert.deepEqual(
    index.places.find((entry) => entry.label.toLowerCase() === "london")
      ?.eventIds.sort(),
    ["evt-london", "evt-london-2"],
  );
  assert.equal(
    index.countries.some((entry) => entry.label === "Nowhere"),
    false,
    "a country whose records have no coordinates cannot be fitted",
  );
  assert.equal(
    index.places.some((entry) => entry.label === "No Coordinate Place"),
    false,
  );
  for (const location of [...index.countries, ...index.places]) {
    assert.ok(location.bounds.west <= location.bounds.east);
    assert.ok(location.bounds.south <= location.bounds.north);
  }
});

test("region search uses documented envelopes and invents nothing", () => {
  const index = mapSearch.buildLocationIndex(all);
  const india = mapSearch.searchLoadedLocations(index, "india");
  assert.equal(india[0].kind, "region");
  assert.equal(india[0].regionId, "india");
  assert.deepEqual(india[0].bounds, {
    west: 68,
    south: 6,
    east: 98,
    north: 36,
  });

  const global = mapSearch.searchLoadedLocations(index, "global");
  assert.equal(global[0].regionId, "global");
  assert.equal(global[0].bounds, null);

  assert.deepEqual(
    mapSearch.searchLoadedLocations(index, "atlantis"),
    [],
    "no external gazetteer may manufacture a result",
  );
  assert.deepEqual(mapSearch.searchLoadedLocations(index, "   "), []);
});

test("country and place results stay typed and distinguishable", () => {
  const index = mapSearch.buildLocationIndex(all);
  const results = mapSearch.searchLoadedLocations(index, "london");
  assert.ok(results.length >= 1);
  assert.equal(results[0].kind, "place");
  assert.equal(results[0].label, "London");
  assert.equal(results[0].count, 1);
  assert.match(results[0].detail, /provider place label/);

  const country = mapSearch.searchLoadedLocations(index, "france");
  assert.equal(country[0].kind, "country");
  assert.match(country[0].detail, /country attribute/);

  const prefixed = mapSearch.searchLoadedLocations(index, "par");
  assert.equal(prefixed[0].kind, "place");
  assert.equal(prefixed[0].label, "Paris");
});

test("disaster event results are separate from place results", () => {
  const events = mapSearch.searchLoadedEvents(all, "wildfire");
  assert.equal(events.length, 1);
  assert.equal(events[0].eventId, "evt-paris");
  assert.equal(events[0].hazard, "wildfire");
  assert.match(events[0].detail, /Paris/);

  const index = mapSearch.buildLocationIndex(all);
  const locations = mapSearch.searchLoadedLocations(index, "wildfire");
  assert.equal(
    locations.some((entry) => entry.kind === "place" || entry.kind === "country"),
    false,
    "an event title is never presented as a geographic place",
  );

  assert.deepEqual(mapSearch.searchLoadedEvents(all, "unmatched-query"), []);
});

test("single-point focus bounds stay useful and remain inside WGS84", () => {
  const point = mapSearch.focusBounds({
    west: 10,
    south: 20,
    east: 10,
    north: 20,
  });
  assert.ok(point.east - point.west >= 0.6);
  assert.ok(point.north - point.south >= 0.6);

  const clamped = mapSearch.focusBounds({
    west: -180,
    south: -90,
    east: -180,
    north: -90,
  });
  assert.equal(clamped.west, -180);
  assert.equal(clamped.south, -90);
});

test("distance labels avoid false precision", () => {
  assert.equal(mapSearch.formatDistanceKm(4.26), "4.3 km");
  assert.equal(mapSearch.formatDistanceKm(42.6), "43 km");
  assert.equal(mapSearch.formatDistanceKm(Number.NaN), "Distance unavailable");
});
