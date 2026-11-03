/**
 * Maps validated public bridge records onto the existing renderer models.
 * Keeping this pure means the globe module and its tests never need a DOM,
 * MapLibre, or a network connection.
 */

import type { IncidentMarkerModel } from "../components/GeospatialMap";
import type { MarkerModel } from "../lib/viewModel";
import type { GlobeEvent, GlobeIncident } from "./contract";

export function markerFromGlobeEvent(event: GlobeEvent): MarkerModel {
  return {
    eventId: event.eventId,
    hazard: event.hazard,
    hazardLabel: event.hazardLabel,
    title: event.title,
    latitude: event.latitude,
    longitude: event.longitude,
    freshness: event.freshness,
    severity: event.severity,
    providerId: event.providerId,
  };
}

export function markerFromGlobeEventList(events: GlobeEvent[]): MarkerModel[] {
  return events.map(markerFromGlobeEvent);
}

/**
 * Rejected public reports never reach the map, matching the public feed.
 * Returns null rather than inventing a placeholder marker.
 */
export function incidentMarkerFromGlobeIncident(
  incident: GlobeIncident,
): IncidentMarkerModel | null {
  if (incident.verificationStatus === "rejected") {
    return null;
  }
  return {
    incidentId: incident.incidentId,
    category: incident.category,
    label: incident.summary,
    latitude: incident.latitude,
    longitude: incident.longitude,
    verificationStatus: incident.verificationStatus,
    estimatedRisk: incident.estimatedRisk,
    isDemo: incident.isDemo,
  };
}

export function plottableIncidentMarkers(
  incidents: GlobeIncident[],
): IncidentMarkerModel[] {
  return incidents
    .map(incidentMarkerFromGlobeIncident)
    .filter((marker): marker is IncidentMarkerModel => marker !== null);
}

export interface GlobeLayerCounts {
  officialEvents: number;
  publicReports: number;
  unverifiedReports: number;
  demoReports: number;
}

export function summarizeGlobeLayers(
  events: GlobeEvent[],
  incidents: GlobeIncident[],
): GlobeLayerCounts {
  let publicReports = 0;
  let unverifiedReports = 0;
  let demoReports = 0;
  for (const incident of incidents) {
    if (incident.verificationStatus === "rejected") {
      continue;
    }
    publicReports += 1;
    if (
      incident.verificationStatus === "unverified" ||
      incident.verificationStatus === "unknown"
    ) {
      unverifiedReports += 1;
    }
    if (incident.isDemo) {
      demoReports += 1;
    }
  }
  return {
    officialEvents: events.length,
    publicReports,
    unverifiedReports,
    demoReports,
  };
}
