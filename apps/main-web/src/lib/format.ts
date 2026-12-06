/**
 * Presentation helpers. Timestamps from the API are timezone-aware UTC
 * strings; everything is displayed in UTC so a viewer in another timezone
 * never misreads when a provider last updated a record.
 */

import type {
  DataSourceRecord,
  EventFreshness,
  SourceAvailabilityStatus,
  SourceFreshness,
  VerificationStatus,
} from "./types";

const UTC_FORMATTER = new Intl.DateTimeFormat("en-GB", {
  day: "2-digit",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "UTC",
  timeZoneName: "short",
});

const SHORT_FORMATTER = new Intl.DateTimeFormat("en-GB", {
  day: "2-digit",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "UTC",
  timeZoneName: "short",
});

const DAY_FORMATTER = new Intl.DateTimeFormat("en-GB", {
  weekday: "short",
  day: "2-digit",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

export function parseTimestamp(value: string | null | undefined): Date | null {
  if (!value) {
    return null;
  }
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

export function formatTimestamp(value: string | null | undefined): string {
  const date = parseTimestamp(value);
  return date ? UTC_FORMATTER.format(date) : "Not supplied";
}

export function formatShortTimestamp(value: string | null | undefined): string {
  const date = parseTimestamp(value);
  return date ? SHORT_FORMATTER.format(date) : "Not supplied";
}

/**
 * Secondary local-time line for the detail timeline. UTC remains the primary
 * label everywhere; this only helps a viewer relate a timestamp to their own
 * clock and always states the local zone.
 */
export function formatLocalTimestamp(
  value: string | null | undefined,
): string {
  const date = parseTimestamp(value);
  if (!date) {
    return "Local time unavailable";
  }
  return new Intl.DateTimeFormat("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZoneName: "short",
  }).format(date);
}

/** Label for a `YYYY-MM-DD` timeline bucket, always interpreted as UTC. */
export function formatDayLabel(value: string): string {
  if (value === "unknown") {
    return "Event time not supplied";
  }
  const date = parseTimestamp(`${value}T00:00:00Z`);
  return date ? DAY_FORMATTER.format(date) : "Event time not supplied";
}

/** Human age with an explicit future guard for clock skew. */
export function formatRelativeTime(
  value: string | null | undefined,
  now: number,
): string {
  const date = parseTimestamp(value);
  if (!date) {
    return "Unknown";
  }
  const deltaSeconds = Math.round((date.getTime() - now) / 1000);
  const absolute = Math.abs(deltaSeconds);
  const suffix = deltaSeconds >= 0 ? "from now" : "ago";

  if (absolute < 45) {
    return deltaSeconds >= 0 ? "just now" : "just now";
  }
  if (absolute < 3600) {
    const minutes = Math.max(1, Math.round(absolute / 60));
    return `${minutes} min ${suffix}`;
  }
  if (absolute < 86_400) {
    const hours = Math.round(absolute / 3600);
    return `${hours} h ${suffix}`;
  }
  const days = Math.round(absolute / 86_400);
  return `${days} d ${suffix}`;
}

export const FRESHNESS_LABELS: Record<SourceFreshness, string> = {
  current: "Current",
  stale: "Stale",
  unknown: "Unknown",
  unavailable: "Unavailable",
};

export const FRESHNESS_EXPLANATIONS: Record<SourceFreshness, string> = {
  current:
    "The latest provider timestamp is inside the documented freshness window.",
  stale:
    "The latest provider timestamp is older than the freshness window. Treat the record as historical, not currently active.",
  unknown:
    "No usable provider timestamp was supplied. RESQNET does not treat retrieval time as evidence that the event is current.",
  unavailable:
    "No successful ingestion has completed and the last attempt failed. This is a provider-health state, not evidence that no hazard exists.",
};

export const SOURCE_STATUS_LABELS: Record<SourceAvailabilityStatus, string> = {
  healthy: "Healthy",
  degraded: "Degraded",
  unavailable: "Unavailable",
  disabled: "Disabled",
  unknown: "Unknown",
};

export const SOURCE_STATUS_EXPLANATIONS: Record<SourceAvailabilityStatus, string> = {
  healthy:
    "Enabled, current within the freshness window, and the latest attempt finished without errors or rejections.",
  degraded:
    "A prior fetch succeeded, but the latest attempt failed, rejected invalid records, or is older than the freshness window.",
  unavailable:
    "No successful fetch has completed and the latest attempt failed. This is a provider-health state, not evidence that no hazard exists.",
  disabled: "Ingestion for this provider is disabled in the server registry.",
  unknown: "No ingestion or update attempt has completed yet.",
};

export const VERIFICATION_LABELS: Record<VerificationStatus, string> = {
  unverified: "Unverified",
  under_review: "Under review",
  corroborated: "Corroborated",
  verified: "Verified",
  rejected: "Rejected",
  unknown: "Unknown review state",
};

export const VERIFICATION_EXPLANATION =
  "Source-reported existence is not RESQNET verification. Ingested events start unverified and are not citizen incidents.";

export function displayLabel(value: string | null | undefined): string {
  if (!value) {
    return "Not supplied";
  }
  return value.replaceAll("_", " ");
}

export function formatCoordinate(
  latitude: number | null,
  longitude: number | null,
): string {
  if (typeof latitude !== "number" || typeof longitude !== "number") {
    return "Coordinates unavailable";
  }
  const latHemisphere = latitude >= 0 ? "N" : "S";
  const lonHemisphere = longitude >= 0 ? "E" : "W";
  return `${Math.abs(latitude).toFixed(2)}° ${latHemisphere}, ${Math.abs(
    longitude,
  ).toFixed(2)}° ${lonHemisphere}`;
}

export function formatCoordinatesPrecise(
  latitude: number | null,
  longitude: number | null,
): string {
  if (typeof latitude !== "number" || typeof longitude !== "number") {
    return "Coordinates unavailable";
  }
  return `${latitude.toFixed(4)}, ${longitude.toFixed(4)} (WGS84)`;
}

export function hasCoordinates(
  latitude: number | null | undefined,
  longitude: number | null | undefined,
): boolean {
  return (
    typeof latitude === "number" &&
    typeof longitude === "number" &&
    Number.isFinite(latitude) &&
    Number.isFinite(longitude) &&
    Math.abs(latitude) <= 90 &&
    Math.abs(longitude) <= 180
  );
}

export function lastIngestionTimestamp(
  sources: DataSourceRecord[],
): string | null {
  let newest: number | null = null;
  let newestIso: string | null = null;
  for (const source of sources) {
    const parsed = parseTimestamp(source.last_successful_ingestion_at);
    if (!parsed) {
      continue;
    }
    if (newest === null || parsed.getTime() > newest) {
      newest = parsed.getTime();
      newestIso = source.last_successful_ingestion_at;
    }
  }
  return newestIso;
}

export function freshnessRank(freshness: EventFreshness): number {
  if (freshness === "current") {
    return 0;
  }
  if (freshness === "stale") {
    return 1;
  }
  return 2;
}
