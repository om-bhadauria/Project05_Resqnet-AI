import assert from "node:assert/strict";
import test from "node:test";

import { buildShelterFeatures } from "./lib/shelters.ts";

test("buildShelterFeatures separates shelters vs safe zones, excludes rejected/NaN, preserves WGS84", () => {
  const features = buildShelterFeatures(
    [
      {
        shelterId: "sh-1",
        name: "North Relief Shelter",
        locationKind: "shelter",
        facilityType: "government_shelter",
        verificationStatus: "verified",
        operationalStatus: "operational",
        physicalSafetyAssessed: true,
        latitude: 12.975,
        longitude: 77.601,
        isDemo: false,
      },
      {
        shelterId: "sz-1",
        name: "Hilltop Safe Plaza",
        locationKind: "safe_zone",
        facilityType: "designated_safe_zone",
        verificationStatus: "verified",
        operationalStatus: "operational",
        physicalSafetyAssessed: false,
        latitude: 12.982,
        longitude: 77.612,
        isDemo: true,
      },
      {
        shelterId: "sh-rej",
        name: "Rejected Shelter",
        locationKind: "shelter",
        facilityType: "relief_camp",
        verificationStatus: "rejected",
        operationalStatus: "closed",
        physicalSafetyAssessed: false,
        latitude: 12.97,
        longitude: 77.59,
      },
      {
        shelterId: "sh-nan",
        name: "Invalid Coords",
        locationKind: "shelter",
        facilityType: "relief_camp",
        verificationStatus: "unverified",
        operationalStatus: "unknown",
        physicalSafetyAssessed: false,
        latitude: Number.NaN,
        longitude: 77.59,
      },
    ],
    "sz-1",
  );

  assert.equal(features.length, 2);
  assert.deepEqual(features[0].geometry.coordinates, [77.601, 12.975]);
  assert.equal(features[0].properties.isSafeZone, false);
  assert.equal(features[0].properties.verified, true);
  assert.equal(features[0].properties.selected, false);
  assert.equal(features[0].properties.physicalSafetyAssessed, true);

  assert.deepEqual(features[1].geometry.coordinates, [77.612, 12.982]);
  assert.equal(features[1].properties.locationKind, "safe_zone");
  assert.equal(features[1].properties.isSafeZone, true);
  assert.equal(features[1].properties.selected, true);
  assert.equal(features[1].properties.physicalSafetyAssessed, false);
  assert.equal(features[1].properties.isDemo, true);
});
