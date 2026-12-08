import type { Feature, Point } from "geojson";

import type { ShelterMarkerOverlay } from "./types";

export interface ShelterFeatureProperties {
  shelterId: string;
  name: string;
  locationKind: "shelter" | "safe_zone";
  isSafeZone: boolean;
  facilityType: string;
  verificationStatus: string;
  operationalStatus: string;
  physicalSafetyAssessed: boolean;
  verified: boolean;
  selected: boolean;
  isDemo: boolean;
}

export function buildShelterFeatures(
  shelters: ShelterMarkerOverlay[],
  selectedShelterId: string | null = null,
): Array<Feature<Point, ShelterFeatureProperties>> {
  return shelters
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
        shelterId: item.shelterId,
        name: item.name,
        locationKind: item.locationKind,
        isSafeZone: item.locationKind === "safe_zone",
        facilityType: item.facilityType,
        verificationStatus: item.verificationStatus,
        operationalStatus: item.operationalStatus,
        physicalSafetyAssessed: item.physicalSafetyAssessed,
        verified: item.verificationStatus === "verified",
        selected: item.shelterId === selectedShelterId,
        isDemo: Boolean(item.isDemo),
      },
    }));
}
