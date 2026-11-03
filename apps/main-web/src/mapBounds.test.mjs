import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";

const ui = await loadTestModule();
const { mapBounds } = ui;

function fakeMap(west, south, east, north) {
  return {
    getBounds: () => ({
      getWest: () => west,
      getSouth: () => south,
      getEast: () => east,
      getNorth: () => north,
    }),
  };
}

test("viewport bbox is serialized west,south,east,north with fixed precision", () => {
  assert.equal(
    mapBounds.viewportBounds(fakeMap(-18.1234567, 4.5, 32.9876543, 61.25)),
    "-18.12346,4.50000,32.98765,61.25000",
  );
});

test("viewport bbox clamps wrapped longitudes and latitudes to WGS84", () => {
  assert.equal(
    mapBounds.viewportBounds(fakeMap(-540.4, -120.2, 361.9, 95.6)),
    "-180.00000,-90.00000,180.00000,90.00000",
  );
  assert.equal(
    mapBounds.viewportBounds(fakeMap(-0.000001, -0.000001, 0.000001, 0.000001)),
    "-0.00000,-0.00000,0.00000,0.00000",
  );
});
