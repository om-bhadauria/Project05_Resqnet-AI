import type { Feature, Point } from "geojson";

import type { FacilityMarkerOverlay } from "./types";

export interface FacilityFeatureProperties {
  facilityId: string;
  name: string;
  facilityType: string;
  verificationStatus: string;
  operationalStatus: string;
  emergencyDepartmentStatus: string;
  verified: boolean;
  selected: boolean;
  isDemo: boolean;
}

export function buildFacilityFeatures(
  facilities: FacilityMarkerOverlay[],
  selectedFacilityId: string | null = null,
): Array<Feature<Point, FacilityFeatureProperties>> {
  return facilities
    .filter(
      (item) =>
        Number.isFinite(item.latitude) &&
        Number.isFinite(item.longitude) &&
        item.verificationStatus !== "rejected",
    )
    .map((item) => ({
      type: "Feature",
      geometry: {
        type: "Point",
        coordinates: [item.longitude, item.latitude],
      },
      properties: {
        facilityId: item.facilityId,
        name: item.name,
        facilityType: item.facilityType,
        verificationStatus: item.verificationStatus,
        operationalStatus: item.operationalStatus,
        emergencyDepartmentStatus: item.emergencyDepartmentStatus,
        verified: item.verificationStatus === "verified",
        selected: item.facilityId === selectedFacilityId,
        isDemo: Boolean(item.isDemo),
      },
    }));
}
