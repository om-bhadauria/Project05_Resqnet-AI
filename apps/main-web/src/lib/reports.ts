/**
 * Pure filtering and export helpers for the Reports & History workspace.
 *
 * Official disaster events and public operational incidents remain two
 * separate record classes here. No helper merges them, and the CSV writers
 * expose only fields already present in the public event/incident payloads.
 * Private reporter identity, organization data, evidence, and full incident
 * descriptions are not part of the public incident projection and are never
 * synthesized.
 */

import {
  NO_PROVIDER_KEY,
  eventProviders,
  eventTimeMs,
  incidentTimeMs,
  isInTimeWindow,
  summarizeAnalyticsEvents,
  summarizeAnalyticsIncidents,
  utcDateLabel,
  type TimeWindow,
} from "./analytics";
import {
  OBSERVED_LABELS,
  RISK_LABELS,
  VERIFICATION_LABELS,
  categoryLabel,
  type IncidentObservedStatus,
  type IncidentRisk,
  type RecordMode,
} from "./incidentConsole";
import type {
  PublicIncident,
  PublicVerificationStatus,
} from "./publicIncidents";
import type { DisasterEvent } from "./types";

export interface EventReportFilters {
  search: string;
  /** Hazard taxonomy id or `"all"`. */
  hazard: string;
  /** Provider id, `"all"`, or `NO_PROVIDER_KEY`. */
  provider: string;
  /** RESQNET review state or `"all"`. */
  verification: string;
}

export const EMPTY_EVENT_REPORT_FILTERS: EventReportFilters = {
  search: "",
  hazard: "all",
  provider: "all",
  verification: "all",
};

export interface IncidentReportFilters {
  search: string;
  category: string;
  verification: PublicVerificationStatus | "all";
  observed: IncidentObservedStatus | "all";
  risk: IncidentRisk | "all";
  mode: RecordMode | "all";
}

export const EMPTY_INCIDENT_REPORT_FILTERS: IncidentReportFilters = {
  search: "",
  category: "all",
  verification: "all",
  observed: "all",
  risk: "all",
  mode: "all",
};

export function eventReportSearchText(event: DisasterEvent): string {
  const sourceText = event.sources.flatMap((source) => [
    source.provider_name,
    source.provider_id,
    source.external_event_id,
    source.source_severity ?? "",
    source.source_status ?? "",
  ]);
  return [
    event.id,
    event.title,
    event.description ?? "",
    event.location.label ?? "",
    event.hazard,
    event.hazard_label,
    event.source_severity ?? "",
    event.source_status ?? "",
    ...sourceText,
  ]
    .join(" ")
    .toLowerCase();
}

export function incidentReportSearchText(incident: PublicIncident): string {
  return [
    incident.id,
    incident.summary,
    incident.location.label,
    incident.category,
    categoryLabel(incident.category),
    incident.verification_status,
    VERIFICATION_LABELS[incident.verification_status],
    incident.observed_status,
    OBSERVED_LABELS[incident.observed_status],
    incident.estimated_risk,
    RISK_LABELS[incident.estimated_risk],
    incident.data_classification === "demo" ? "demo fixture" : "operational",
  ]
    .join(" ")
    .toLowerCase();
}

function newestFirstWithMissingLast(
  leftMs: number | null,
  rightMs: number | null,
): number {
  if (leftMs === null && rightMs === null) return 0;
  if (leftMs === null) return 1;
  if (rightMs === null) return -1;
  return rightMs - leftMs;
}

export function filterEventReports(
  events: DisasterEvent[],
  filters: EventReportFilters,
  window: TimeWindow,
): DisasterEvent[] {
  const needle = filters.search.trim().toLowerCase();
  return events
    .filter((event) => {
      if (!isInTimeWindow(eventTimeMs(event), window)) {
        return false;
      }
      if (filters.hazard !== "all" && event.hazard !== filters.hazard) {
        return false;
      }
      if (
        filters.verification !== "all" &&
        event.verification_status !== filters.verification
      ) {
        return false;
      }
      if (filters.provider !== "all") {
        const providers = eventProviders(event);
        if (filters.provider === NO_PROVIDER_KEY) {
          if (providers.length > 0) {
            return false;
          }
        } else if (
          !providers.some((provider) => provider.id === filters.provider)
        ) {
          return false;
        }
      }
      if (needle && !eventReportSearchText(event).includes(needle)) {
        return false;
      }
      return true;
    })
    .sort((left, right) =>
      newestFirstWithMissingLast(eventTimeMs(left), eventTimeMs(right)),
    );
}

export function filterIncidentReports(
  incidents: PublicIncident[],
  filters: IncidentReportFilters,
  window: TimeWindow,
): PublicIncident[] {
  const needle = filters.search.trim().toLowerCase();
  return incidents
    .filter((incident) => {
      if (!isInTimeWindow(incidentTimeMs(incident), window)) {
        return false;
      }
      if (
        filters.category !== "all" &&
        incident.category !== filters.category
      ) {
        return false;
      }
      if (
        filters.verification !== "all" &&
        incident.verification_status !== filters.verification
      ) {
        return false;
      }
      if (
        filters.observed !== "all" &&
        incident.observed_status !== filters.observed
      ) {
        return false;
      }
      if (filters.risk !== "all" && incident.estimated_risk !== filters.risk) {
        return false;
      }
      if (
        filters.mode !== "all" &&
        incident.data_classification !== filters.mode
      ) {
        return false;
      }
      if (needle && !incidentReportSearchText(incident).includes(needle)) {
        return false;
      }
      return true;
    })
    .sort((left, right) =>
      newestFirstWithMissingLast(
        incidentTimeMs(left),
        incidentTimeMs(right),
      ),
    );
}

export const summarizeEventReports = summarizeAnalyticsEvents;
export const summarizeIncidentReports = summarizeAnalyticsIncidents;

export interface ReportTimeSpan {
  label: string;
  fromMs: number | null;
  toMs: number | null;
  undated: number;
}

/**
 * The observed span of a record set, used in the generated-report header.
 * `label` is derived from real timestamps only.
 */
export function reportTimeSpan(
  timestamps: Array<number | null>,
): ReportTimeSpan {
  const valid = timestamps.filter(
    (value): value is number => value !== null && Number.isFinite(value),
  );
  const undated = timestamps.length - valid.length;
  if (valid.length === 0) {
    return { label: "No dated records", fromMs: null, toMs: null, undated };
  }
  const fromMs = Math.min(...valid);
  const toMs = Math.max(...valid);
  return {
    label: `${utcDateLabel(fromMs)} – ${utcDateLabel(toMs)}`,
    fromMs,
    toMs,
    undated,
  };
}

export const OFFICIAL_EVENT_CSV_COLUMNS = [
  "event_id",
  "hazard",
  "hazard_label",
  "title",
  "occurrence_at",
  "first_detected_at",
  "last_updated_at",
  "location_label",
  "latitude",
  "longitude",
  "verification_status",
  "freshness",
  "source_severity",
  "source_status",
  "providers",
  "external_ids",
] as const;

export const PUBLIC_INCIDENT_CSV_COLUMNS = [
  "incident_id",
  "category",
  "category_label",
  "summary",
  "location_label",
  "published_latitude",
  "published_longitude",
  "location_precision",
  "precision_meters",
  "observed_at",
  "reported_at",
  "observed_status",
  "estimated_risk",
  "verification_status",
  "is_demo",
  "data_classification",
] as const;

/**
 * Quote every cell and neutralise spreadsheet formula prefixes. Numeric
 * values such as negative coordinates stay numeric, so an export does not turn
 * a coordinate into text.
 */
export function csvCell(value: unknown): string {
  if (value === null || value === undefined) {
    return '""';
  }
  const text = String(value);
  const numeric = text.trim() !== "" && Number.isFinite(Number(text));
  const formulaRisk = !numeric && /^[=+\-@\t\r]/.test(text);
  const safe = formulaRisk ? `'${text}` : text;
  return `"${safe.replaceAll('"', '""')}"`;
}

function csvDocument(header: readonly string[], rows: string[][]): string {
  return [header.map(csvCell).join(","), ...rows.map((row) => row.join(","))]
    .join("\r\n")
    .concat("\r\n");
}

function coordinateText(value: number | null): string {
  return typeof value === "number" && Number.isFinite(value)
    ? String(value)
    : "";
}

export function buildEventsCsv(events: DisasterEvent[]): string {
  const rows = events.map((event) => {
    const providers = event.sources.map((source) => source.provider_name);
    const externalIds = event.sources.map(
      (source) => `${source.provider_id}:${source.external_event_id}`,
    );
    return [
      csvCell(event.id),
      csvCell(event.hazard),
      csvCell(event.hazard_label),
      csvCell(event.title),
      csvCell(event.occurrence_at),
      csvCell(event.first_detected_at),
      csvCell(event.last_updated_at),
      csvCell(event.location.label),
      csvCell(coordinateText(event.location.latitude)),
      csvCell(coordinateText(event.location.longitude)),
      csvCell(event.verification_status),
      csvCell(event.freshness),
      csvCell(event.source_severity),
      csvCell(event.source_status),
      csvCell(providers.join(" | ")),
      csvCell(externalIds.join(" | ")),
    ];
  });
  return csvDocument(OFFICIAL_EVENT_CSV_COLUMNS, rows);
}

export function buildIncidentsCsv(incidents: PublicIncident[]): string {
  const rows = incidents.map((incident) => [
    csvCell(incident.id),
    csvCell(incident.category),
    csvCell(categoryLabel(incident.category)),
    csvCell(incident.summary),
    csvCell(incident.location.label),
    csvCell(coordinateText(incident.location.latitude)),
    csvCell(coordinateText(incident.location.longitude)),
    csvCell(incident.location.precision),
    csvCell(incident.location.precision_meters),
    csvCell(incident.observed_at),
    csvCell(incident.reported_at),
    csvCell(incident.observed_status),
    csvCell(incident.estimated_risk),
    csvCell(incident.verification_status),
    csvCell(incident.is_demo),
    csvCell(incident.data_classification),
  ]);
  return csvDocument(PUBLIC_INCIDENT_CSV_COLUMNS, rows);
}

export type ReportExportKind = "events" | "incidents";

export function reportFilename(
  kind: ReportExportKind,
  generatedAt: string,
): string {
  const day = generatedAt.slice(0, 10);
  return kind === "events"
    ? `resqnet-official-events-${day}.csv`
    : `resqnet-public-incidents-${day}.csv`;
}
