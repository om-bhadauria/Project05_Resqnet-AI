import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "../test/harness.mjs";

const { regions } = await loadTestModule();

test("every region has a unique id and a valid ordered bbox", () => {
  const ids = regions.REGIONS.map((region) => region.id);
  assert.equal(new Set(ids).size, ids.length);
  assert.deepEqual(ids, [
    "global",
    "asia",
    "india",
    "europe",
    "north_america",
    "south_america",
    "africa",
    "oceania",
  ]);
  for (const region of regions.REGIONS) {
    assert.ok(region.description.length > 20);
    if (region.bbox === null) {
      assert.equal(region.id, "global");
      continue;
    }
    const { west, south, east, north } = region.bbox;
    assert.ok(west >= -180 && east <= 180, `${region.id} longitude range`);
    assert.ok(south >= -90 && north <= 90, `${region.id} latitude range`);
    assert.ok(west < east, `${region.id} west < east`);
    assert.ok(south < north, `${region.id} south < north`);
  }
});

test("Oceania stays inside the API's non-wrapping bbox range", () => {
  const oceania = regions.regionById("oceania");
  assert.equal(oceania.bbox.east, 180);
  assert.match(oceania.description, /180/);
});

test("unknown region ids fall back to Global without inventing a bbox", () => {
  assert.equal(regions.regionById("atlantis").id, "global");
  assert.equal(regions.regionById(null).bbox, null);
  assert.equal(regions.regionById(undefined).id, "global");
});

test("bbox serialization matches the API order and precision", () => {
  assert.equal(
    regions.bboxParam({ west: 68, south: 6, east: 98, north: 36 }),
    "68.00000,6.00000,98.00000,36.00000",
  );
  assert.equal(
    regions.bboxParam({ west: -25, south: 34, east: 60, north: 72 }),
    "-25.00000,34.00000,60.00000,72.00000",
  );
});

test("bbox parsing rejects malformed, reversed, and out-of-range rectangles", () => {
  assert.deepEqual(regions.parseBounds("68,6,98,36"), {
    west: 68,
    south: 6,
    east: 98,
    north: 36,
  });
  assert.equal(regions.parseBounds(null), null);
  assert.equal(regions.parseBounds(""), null);
  assert.equal(regions.parseBounds("1,2,3"), null);
  assert.equal(regions.parseBounds("98,6,68,36"), null);
  assert.equal(regions.parseBounds("68,36,98,6"), null);
  assert.equal(regions.parseBounds("-181,6,98,36"), null);
  assert.equal(regions.parseBounds("68,6,181,36"), null);
  assert.equal(regions.parseBounds("68,6,98,91"), null);
  assert.equal(regions.parseBounds("a,b,c,d"), null);
});

test("intersection returns the shared rectangle or null", () => {
  const asia = regions.regionById("asia").bbox;
  const india = regions.regionById("india").bbox;
  assert.deepEqual(regions.intersectBounds(asia, india), {
    west: 68,
    south: 6,
    east: 98,
    north: 36,
  });
  assert.equal(
    regions.intersectBounds(
      { west: -10, south: -10, east: 0, north: 0 },
      { west: 10, south: 10, east: 20, north: 20 },
    ),
    null,
  );
});

test("region containment includes edges and never claims global bounds", () => {
  const india = regions.regionById("india");
  assert.equal(regions.regionContains(india, 20, 78), true);
  assert.equal(regions.regionContains(india, 6, 68), true);
  assert.equal(regions.regionContains(india, 40, 78), false);
  assert.equal(regions.regionContains(india, Number.NaN, 78), false);
  assert.equal(regions.regionContains(regions.regionById("global"), 0, 0), true);
});

test("region summaries spell out the rectangle instead of a place name", () => {
  assert.match(
    regions.regionSummary(regions.regionById("india")),
    /68°E–98°E, 6°N–36°N/,
  );
  assert.match(
    regions.regionSummary(regions.regionById("south_america")),
    /82°W–34°W, 56°S–13°N/,
  );
  assert.match(
    regions.regionSummary(regions.regionById("oceania")),
    /110°E–180°E/,
  );
  assert.equal(
    regions.regionSummary(regions.regionById("global")),
    "Global scope · no geographic bbox",
  );
});
