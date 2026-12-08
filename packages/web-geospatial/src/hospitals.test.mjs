import assert from "node:assert/strict";
import test from "node:test";

import { buildFacilityFeatures } from "./lib/hospitals.ts";

test("buildFacilityFeatures plots WGS84 [lon, lat], tracks selection and verification, and excludes rejected or non-finite records", () => {
  const features = buildFacilityFeatures(
    [
      {
        facilityId: "fac-1",
        name: "Riverside Trauma",
        facilityType: "trauma_center",
        verificationStatus: "verified",
        operationalStatus: "operational",
        emergencyDepartmentStatus: "available",
        latitude: 12.9765,
        longitude: 77.5993,
        isDemo: false,
      },
      {
        facilityId: "fac-2",
        name: "North Field Post",
        facilityType: "field_hospital",
        verificationStatus: "pending_verification",
        operationalStatus: "unknown",
        emergencyDepartmentStatus: "unknown",
        latitude: 12.9892,
        longitude: 77.5914,
        isDemo: true,
      },
      {
        facilityId: "fac-rejected",
        name: "Rejected Fake Clinic",
        facilityType: "clinic",
        verificationStatus: "rejected",
        operationalStatus: "closed",
        emergencyDepartmentStatus: "unavailable",
        latitude: 12.95,
        longitude: 77.58,
      },
      {
        facilityId: "fac-nan",
        name: "Corrupt Coords",
        facilityType: "clinic",
        verificationStatus: "verified",
        operationalStatus: "operational",
        emergencyDepartmentStatus: "available",
        latitude: Number.NaN,
        longitude: 77.58,
      },
    ],
    "fac-2",
  );

  assert.equal(features.length, 2);
  assert.deepEqual(features[0].geometry.coordinates, [77.5993, 12.9765]);
  assert.equal(features[0].properties.verified, true);
  assert.equal(features[0].properties.selected, false);
  assert.equal(features[1].properties.facilityId, "fac-2");
  assert.equal(features[1].properties.verified, false);
  assert.equal(features[1].properties.selected, true);
  assert.equal(features[1].properties.isDemo, true);
});
