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

export type NavItemStatus = "active" | "external" | "partial" | "planned";

export interface NavItem {
  id: string;
  label: string;
  path: string;
  icon: IconName;
  enabled: boolean;
  status: NavItemStatus;
  statusLabel: string | null;
  externalUrl?: string;
  /** Short description used in tooltips and the unavailable notice. */
  description: string;
}

export interface NavGroup {
  id: string;
  label: string;
  items: NavItem[];
}

export const DEFAULT_LOCAL_RESCUE_CONSOLE_URL = "http://127.0.0.1:5173";
export const DEFAULT_PRODUCTION_RESCUE_CONSOLE_URL =
  "https://resqnet-rescue-dashboard.vercel.app";

export function resolveRescueDashboardUrl(
  envOverride?: string | null,
  isProd?: boolean,
): string {
  const envUrl =
    typeof envOverride === "string"
      ? envOverride.trim()
      : (
          (import.meta as { env?: Record<string, string | undefined> }).env
            ?.VITE_RESCUE_DASHBOARD_URL ?? ""
        ).trim();
  if (envUrl && /^https?:\/\//i.test(envUrl)) {
    return envUrl.replace(/\/+$/, "");
  }
  const prod =
    typeof isProd === "boolean"
      ? isProd
      : Boolean(
          (import.meta as { env?: { PROD?: boolean } }).env?.PROD,
        );
  return prod
    ? DEFAULT_PRODUCTION_RESCUE_CONSOLE_URL
    : DEFAULT_LOCAL_RESCUE_CONSOLE_URL;
}

export const RESCUE_DASHBOARD_URL = resolveRescueDashboardUrl();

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

export const AUDIT_TRAIL_PARTIAL_DESCRIPTION =
  "Backend audit APIs available; unified audit dashboard pending.";

function item(
  id: string,
  label: string,
  path: string,
  icon: IconName,
  description: string,
  options: {
    status?: NavItemStatus;
    statusLabel?: string | null;
    externalUrl?: string;
  } = {},
): NavItem {
  const enabled = ENABLED_PATHS.has(path);
  const status: NavItemStatus =
    options.status ?? (enabled ? "active" : options.externalUrl ? "external" : "planned");
  const statusLabel =
    options.statusLabel !== undefined
      ? options.statusLabel
      : status === "external"
        ? "Console"
        : status === "partial"
          ? "Partial"
          : status === "planned"
            ? "Planned"
            : null;
  return {
    id,
    label,
    path,
    icon,
    enabled,
    status,
    statusLabel,
    ...(options.externalUrl ? { externalUrl: options.externalUrl } : {}),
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
        "Organization rescue team roster, availability, matching, and task dispatch operate in the Rescue Operations Console.",
        {
          status: "external",
          statusLabel: "Rescue App",
          externalUrl: RESCUE_DASHBOARD_URL,
        },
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
        AUDIT_TRAIL_PARTIAL_DESCRIPTION,
        {
          status: "partial",
          statusLabel: "Partial",
        },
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
  | { kind: "external"; label: string; url: string; message: string }
  | { kind: "unavailable"; label: string; status: NavItemStatus; message: string };

export function handleNavSelection(item: NavItem): NavSelection {
  if (item.enabled && item.path) {
    return { kind: "navigate", path: item.path };
  }
  if (item.externalUrl) {
    return {
      kind: "external",
      label: item.label,
      url: item.externalUrl,
      message: item.description,
    };
  }
  return {
    kind: "unavailable",
    label: item.label,
    status: item.status,
    message:
      item.status === "partial" ? item.description : MODULE_UNAVAILABLE_MESSAGE,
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
