/**
 * Navigation is data, not markup: one ordered model drives the sidebar,
 * the mobile drawer, the active-route state, and the disabled-module notice.
 * Only the implemented pages are navigable; every other module stays
 * visible and explains that it is not available yet.
 */

export type IconName =
  | "overview"
  | "map"
  | "activity"
  | "weather"
  | "cyclone"
  | "earthquake"
  | "flood"
  | "wildfire"
  | "satellite"
  | "ai"
  | "incident"
  | "teams"
  | "route"
  | "hospital"
  | "shelter"
  | "resources"
  | "analytics"
  | "reports"
  | "database"
  | "audit"
  | "search"
  | "menu"
  | "close"
  | "refresh"
  | "external"
  | "layers"
  | "clock"
  | "pin"
  | "alert"
  | "check"
  | "info"
  | "chevron"
  | "panel-left"
  | "copy"
  | "share"
  | "key"
  | "logout";

export type PagePath =
  | "/overview"
  | "/geospatial"
  | "/map"
  | "/events"
  | "/incidents"
  | "/routes"
  | "/hospitals"
  | "/shelters"
  | "/resources"
  | "/sources"
  | "/weather"
  | "/earthquake"
  | "/cyclone"
  | "/flood"
  | "/wildfire"
  | "/analytics"
  | "/reports"
  | "/risk"
  | "/satellite"
  | "/operator";

export interface NavItem {
  id: string;
  label: string;
  path: string;
  icon: IconName;
  enabled: boolean;
  /** Short description used in tooltips and the unavailable notice. */
  description: string;
}

export interface NavGroup {
  id: string;
  label: string;
  items: NavItem[];
}

export const ENABLED_PATHS: ReadonlySet<string> = new Set<PagePath>([
  "/overview",
  "/map",
  "/events",
  "/incidents",
  "/routes",
  "/hospitals",
  "/shelters",
  "/resources",
  "/sources",
  "/weather",
  "/earthquake",
  "/cyclone",
  "/flood",
  "/wildfire",
  "/analytics",
  "/reports",
  "/risk",
  "/satellite",
]);

export const MODULE_UNAVAILABLE_MESSAGE =
  "This module is planned but not yet available.";

function item(
  id: string,
  label: string,
  path: string,
  icon: IconName,
  description: string,
): NavItem {
  return {
    id,
    label,
    path,
    icon,
    enabled: ENABLED_PATHS.has(path),
    description,
  };
}

export const NAV_GROUPS: readonly NavGroup[] = [
  {
    id: "overview",
    label: "Overview",
    items: [
      item(
        "overview",
        "Overview",
        "/overview",
        "overview",
        "Global situation summary built from ingested events.",
      ),
    ],
  },
  {
    id: "monitoring",
    label: "Monitoring & Intelligence",
    items: [
      item(
        "map",
        "Global Disaster Map",
        "/map",
        "map",
        "Advanced map exploration with reference basemaps, filters, area-of-interest drawing, event detail, and the same engine as the Overview globe.",
      ),
      item(
        "events",
        "Disaster Events",
        "/events",
        "activity",
        "Browse current, stale, and historical provider records with provenance.",
      ),
      item(
        "weather",
        "Weather Intelligence",
        "/weather",
        "weather",
        "Point current conditions and any provider forecast window, with source, freshness, and limitations.",
      ),
      item(
        "cyclone",
        "Cyclone Monitoring",
        "/cyclone",
        "cyclone",
        "Cyclone and tropical-storm records from official providers, without predicted tracks.",
      ),
      item(
        "earthquake",
        "Earthquake Monitoring",
        "/earthquake",
        "earthquake",
        "Official earthquake records with provider magnitude, depth, severity bands, and map integration.",
      ),
      item(
        "flood",
        "Flood Intelligence",
        "/flood",
        "flood",
        "Observed flood events/reports, rainfall-backed heuristic risk cells, missing inputs, and satellite extent readiness.",
      ),
      item(
        "wildfire",
        "Wildfire Monitoring",
        "/wildfire",
        "wildfire",
        "Official wildfire event records with provider locations, timestamps, and attribution.",
      ),
      item(
        "satellite",
        "Satellite Intelligence",
        "/satellite",
        "satellite",
        "End-to-end AOI workflow: area selection, scene discovery, acquisition, processing, and analysis results with provenance.",
      ),
      item(
        "ai",
        "AI Risk Analysis",
        "/risk",
        "ai",
        "Explainable rule-based point assessment from the existing risk endpoint. Not machine learning or a validated warning system.",
      ),
    ],
  },
  {
    id: "response",
    label: "Response & Coordination",
    items: [
      item(
        "incidents",
        "Incident Management",
        "/incidents",
        "incident",
        "Inspect organization-scoped citizen reports, review verification state, and record authorized verification decisions.",
      ),
      item(
        "teams",
        "Rescue Teams",
        "",
        "teams",
        "Rescue team coordination is not implemented in this phase.",
      ),
      item(
        "routes",
        "Safe Route Planning",
        "/routes",
        "route",
        "Evaluate road routes segment-by-segment against verified closures, corroborated incidents, satellite flood extents, and Flood Intelligence zones.",
      ),
      item(
        "hospitals",
        "Hospitals & Medical",
        "/hospitals",
        "hospital",
        "Verified hospitals, trauma centers, operational status, and bed/ICU capacity freshness.",
      ),
      item(
        "shelters",
        "Shelters & Safe Zones",
        "/shelters",
        "shelter",
        "Verified shelter and safe-zone capacity, service readiness, and flood context.",
      ),
      item(
        "resources",
        "Emergency Resources",
        "/resources",
        "resources",
        "Organization supply catalog, storage locations, lot inventory, requests, allocations, and verified deliveries.",
      ),
    ],
  },
  {
    id: "system",
    label: "Analytics & System",
    items: [
      item(
        "analytics",
        "Analytics & Insights",
        "/analytics",
        "analytics",
        "Counts, distributions, and time buckets derived only from loaded official events and public incidents.",
      ),
      item(
        "reports",
        "Reports & History",
        "/reports",
        "reports",
        "Search, inspect, and export official event history and public incident history as separate record classes.",
      ),
      item(
        "sources",
        "Data Sources",
        "/sources",
        "database",
        "Registered providers, ingestion health, attribution, and licences.",
      ),
      item(
        "audit",
        "Audit Trail",
        "",
        "audit",
        "The audit trail is not implemented in this phase.",
      ),
    ],
  },
];

export function allNavItems(): NavItem[] {
  return NAV_GROUPS.flatMap((group) => group.items);
}

export function navItemForPath(path: string): NavItem | null {
  if (!path) {
    return null;
  }
  return allNavItems().find((entry) => entry.enabled && entry.path === path) ?? null;
}

export type NavSelection =
  | { kind: "navigate"; path: string }
  | { kind: "unavailable"; label: string; message: string };

export function handleNavSelection(item: NavItem): NavSelection {
  if (item.enabled && item.path) {
    return { kind: "navigate", path: item.path };
  }
  return {
    kind: "unavailable",
    label: item.label,
    message: MODULE_UNAVAILABLE_MESSAGE,
  };
}

export const PAGE_TITLES: Record<PagePath, string> = {
  "/overview": "Overview",
  "/geospatial": "Geospatial Workspace",
  "/map": "Global Disaster Map",
  "/events": "Disaster Events",
  "/incidents": "Incident Management",
  "/routes": "Safe Route Planning",
  "/hospitals": "Hospitals & Medical",
  "/shelters": "Shelters & Safe Zones",
  "/resources": "Emergency Resources",
  "/sources": "Data Sources",
  "/weather": "Weather Intelligence",
  "/earthquake": "Earthquake Monitoring",
  "/cyclone": "Cyclone Monitoring",
  "/flood": "Flood Intelligence",
  "/wildfire": "Wildfire Monitoring",
  "/analytics": "Analytics & Insights",
  "/reports": "Reports & History",
  "/risk": "AI Risk Analysis",
  "/satellite": "Satellite Intelligence",
  "/operator": "Operator Access",
};

export function isPagePath(path: string): path is PagePath {
  return path in PAGE_TITLES;
}
