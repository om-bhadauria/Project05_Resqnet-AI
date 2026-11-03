import { useCallback, useMemo, useState } from "react";
import type { FormEvent } from "react";

import "../styles/intelligence.css";
import "../styles/analytics.css";
import { useAppData } from "../data/AppDataContext";
import { useReportingData } from "../data/useReportingData";
import {
  NO_PROVIDER_KEY,
  eventProviders,
  eventTimeMs,
  hazardDistribution,
  incidentTimeMs,
  resolveTimeWindow,
  type AnalyticsRangePreset,
} from "../lib/analytics";
import { VERIFICATION_LABELS, formatTimestamp } from "../lib/format";
import {
  categoryLabel,
  OBSERVED_LABELS,
  RISK_LABELS,
  type IncidentObservedStatus,
  type IncidentRisk,
  type RecordMode,
} from "../lib/incidentConsole";
import {
  PUBLIC_PROJECTION_NOTE,
  PUBLIC_SAFETY_NOTE,
  PUBLIC_VERIFICATION_STATUSES,
  hasPublishedCoordinates,
  locationPrecisionLabel,
  publicCategoryLabel,
  publicCoordinateLabel,
  publicObservedLabel,
  publicObservedStatusLabel,
  publicReportedLabel,
  publicRiskLabel,
  publicRiskTone,
  publicVerificationLabel,
  publicVerificationTone,
  recordModeLabel,
  recordModeOf,
  type PublicIncident,
  type PublicVerificationStatus,
} from "../lib/publicIncidents";
import {
  EMPTY_EVENT_REPORT_FILTERS,
  EMPTY_INCIDENT_REPORT_FILTERS,
  OFFICIAL_EVENT_CSV_COLUMNS,
  PUBLIC_INCIDENT_CSV_COLUMNS,
  buildEventsCsv,
  buildIncidentsCsv,
  filterEventReports,
  filterIncidentReports,
  reportFilename,
  reportTimeSpan,
  summarizeEventReports,
  summarizeIncidentReports,
  type EventReportFilters,
  type IncidentReportFilters,
} from "../lib/reports";
import { describeConnection } from "../lib/showcase";
import type { DisasterEvent } from "../lib/types";
import ConnectionPanel from "../components/ConnectionPanel";
import EventDetail from "../components/EventDetail";
import EventRow from "../components/EventRow";
import Icon from "../components/Icon";
import StatePanel from "../components/StatePanel";
import TimeWindowControls from "../components/TimeWindowControls";

function formatCount(value: number): string {
  return value.toLocaleString();
}

function downloadCsv(filename: string, content: string): void {
  const blob = new Blob([content], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

interface ExportRecord {
  kind: "events" | "incidents";
  count: number;
  generatedAt: string;
  windowLabel: string;
}

type ReportTab = "events" | "incidents";

interface FilterOption {
  value: string;
  label: string;
  count: number;
}

export default function ReportsPage() {
  const data = useAppData();
  const offline = data.connection === "offline";
  const showcase = data.mode === "showcase";
  const reporting = useReportingData(!offline && !showcase);

  const [tab, setTab] = useState<ReportTab>("events");
  const [preset, setPreset] = useState<AnalyticsRangePreset>("all");
  const [customFrom, setCustomFrom] = useState("");
  const [customTo, setCustomTo] = useState("");
  const [nowMs, setNowMs] = useState(() => Date.now());

  const [eventFilters, setEventFilters] = useState<EventReportFilters>(
    EMPTY_EVENT_REPORT_FILTERS,
  );
  const [eventSearchDraft, setEventSearchDraft] = useState("");
  const [selectedEventId, setSelectedEventId] = useState<string | null>(null);

  const [incidentFilters, setIncidentFilters] = useState<IncidentReportFilters>(
    EMPTY_INCIDENT_REPORT_FILTERS,
  );
  const [incidentSearchDraft, setIncidentSearchDraft] = useState("");
  const [selectedIncidentId, setSelectedIncidentId] = useState<string | null>(
    null,
  );
  const [lastExport, setLastExport] = useState<ExportRecord | null>(null);

  const window = useMemo(
    () => resolveTimeWindow(preset, customFrom, customTo, nowMs),
    [preset, customFrom, customTo, nowMs],
  );

  const filteredEvents = useMemo(
    () => filterEventReports(reporting.events, eventFilters, window),
    [reporting.events, eventFilters, window],
  );
  const filteredIncidents = useMemo(
    () => filterIncidentReports(reporting.incidents, incidentFilters, window),
    [reporting.incidents, incidentFilters, window],
  );

  const eventSummary = useMemo(
    () => summarizeEventReports(filteredEvents),
    [filteredEvents],
  );
  const incidentSummary = useMemo(
    () => summarizeIncidentReports(filteredIncidents),
    [filteredIncidents],
  );
  const eventSpan = useMemo(
    () => reportTimeSpan(filteredEvents.map((event) => eventTimeMs(event))),
    [filteredEvents],
  );
  const incidentSpan = useMemo(
    () =>
      reportTimeSpan(
        filteredIncidents.map((incident) => incidentTimeMs(incident)),
      ),
    [filteredIncidents],
  );

  const hazardOptions = useMemo<FilterOption[]>(
    () =>
      hazardDistribution(reporting.events).map((entry) => ({
        value: entry.key,
        label: entry.label,
        count: entry.count,
      })),
    [reporting.events],
  );

  const providerOptions = useMemo<FilterOption[]>(() => {
    const counts = new Map<string, { label: string; count: number }>();
    for (const event of reporting.events) {
      const providers = eventProviders(event);
      if (providers.length === 0) {
        const row = counts.get(NO_PROVIDER_KEY) ?? {
          label: "Provider not supplied",
          count: 0,
        };
        row.count += 1;
        counts.set(NO_PROVIDER_KEY, row);
        continue;
      }
      for (const entry of providers) {
        const row = counts.get(entry.id) ?? { label: entry.label, count: 0 };
        row.count += 1;
        counts.set(entry.id, row);
      }
    }
    return [...counts.entries()]
      .map(([value, row]) => ({
        value,
        label: row.label,
        count: row.count,
      }))
      .sort(
        (left, right) =>
          right.count - left.count || left.label.localeCompare(right.label),
      );
  }, [reporting.events]);

  const categoryOptions = useMemo<FilterOption[]>(() => {
    const counts = new Map<string, number>();
    for (const incident of reporting.incidents) {
      counts.set(incident.category, (counts.get(incident.category) ?? 0) + 1);
    }
    return [...counts.entries()]
      .map(([value, count]) => ({
        value,
        count,
        label: categoryLabel(value),
      }))
      .sort(
        (left, right) =>
          right.count - left.count || left.label.localeCompare(right.label),
      );
  }, [reporting.incidents]);

  const selectedEvent: DisasterEvent | null =
    filteredEvents.find((event) => event.id === selectedEventId) ?? null;
  const selectedIncident: PublicIncident | null =
    filteredIncidents.find((incident) => incident.id === selectedIncidentId) ??
    null;

  const refreshAll = useCallback(() => {
    setNowMs(Date.now());
    reporting.refresh();
  }, [reporting]);

  function submitEventSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setEventFilters((current) => ({
      ...current,
      search: eventSearchDraft,
    }));
  }

  function submitIncidentSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setIncidentFilters((current) => ({
      ...current,
      search: incidentSearchDraft,
    }));
  }

  function clearEventFilters() {
    setEventFilters(EMPTY_EVENT_REPORT_FILTERS);
    setEventSearchDraft("");
  }

  function clearIncidentFilters() {
    setIncidentFilters(EMPTY_INCIDENT_REPORT_FILTERS);
    setIncidentSearchDraft("");
  }

  function exportEvents() {
    if (filteredEvents.length === 0) {
      return;
    }
    const generatedAt = new Date().toISOString();
    downloadCsv(
      reportFilename("events", generatedAt),
      buildEventsCsv(filteredEvents),
    );
    setLastExport({
      kind: "events",
      count: filteredEvents.length,
      generatedAt,
      windowLabel: window.label,
    });
  }

  function exportIncidents() {
    if (filteredIncidents.length === 0) {
      return;
    }
    const generatedAt = new Date().toISOString();
    downloadCsv(
      reportFilename("incidents", generatedAt),
      buildIncidentsCsv(filteredIncidents),
    );
    setLastExport({
      kind: "incidents",
      count: filteredIncidents.length,
      generatedAt,
      windowLabel: window.label,
    });
  }

  if (offline || showcase) {
    const connection = describeConnection(
      showcase ? "offline" : data.connection,
      data.connectionDetail,
    );
    return (
      <div className="rq-page rq-page--reports">
        <header className="rq-page-head">
          <div>
            <p className="rq-eyebrow">ANALYTICS &amp; SYSTEM</p>
            <h1>Reports &amp; history</h1>
            <p className="rq-lede">
              Reports are assembled from records loaded from the backend. No
              historical report or export is generated offline.
            </p>
          </div>
        </header>
        <ConnectionPanel
          mode={data.mode}
          connection={data.connection}
          detail={data.connectionDetail}
          onRetry={data.refresh}
        />
        <StatePanel
          kind="offline"
          title="Reports are not generated offline"
          message="Official event history and the public incident feed require the backend. No sample report is substituted."
          detail={connection.label}
        />
      </div>
    );
  }

  const eventsUnavailable =
    reporting.eventsState === "error" && reporting.events.length === 0;
  const eventsLoading =
    (reporting.eventsState === "loading" || reporting.eventsState === "idle") &&
    reporting.events.length === 0;
  const incidentsUnavailable =
    reporting.incidentsState === "error" && reporting.incidents.length === 0;
  const incidentsLoading =
    (reporting.incidentsState === "loading" ||
      reporting.incidentsState === "idle") &&
    reporting.incidents.length === 0;

  return (
    <div className="rq-page rq-page--reports">
      <header className="rq-page-head">
        <div>
          <p className="rq-eyebrow">ANALYTICS &amp; SYSTEM</p>
          <h1>Reports &amp; history</h1>
          <p className="rq-lede">
            Search loaded official event history and the public operational
            incident history, inspect details, and export the filtered records
            you can actually see. The two record classes are never merged.
          </p>
        </div>
        <div className="rq-page-scope">
          <Icon name="reports" size={15} />
          <span>
            {formatCount(reporting.events.length)} events ·{" "}
            {formatCount(reporting.incidents.length)} public incidents loaded
          </span>
        </div>
      </header>

      <section className="rq-panel rq-report-scope" aria-label="Report scope">
        <div className="rq-panel-head">
          <div>
            <h2>Report scope</h2>
            <p className="rq-panel-sub">
              The date window applies to both record classes. Each tab has its
              own filters, summaries, and export.
            </p>
          </div>
          <span className="rq-count-pill">Window: {window.label}</span>
        </div>
        <div className="rq-report-scope-grid">
          <TimeWindowControls
            preset={preset}
            customFrom={customFrom}
            customTo={customTo}
            invalid={window.invalid}
            onPresetChange={setPreset}
            onFromChange={setCustomFrom}
            onToChange={setCustomTo}
          />
          <div className="rq-report-sources">
            <p>
              <strong>Official events</strong> are read from the existing{" "}
              <code>GET /api/v1/events</code> endpoint. The page loads a bounded
              snapshot of {formatCount(reporting.events.length)} of{" "}
              {formatCount(reporting.eventsTotal)} reported records
              {reporting.eventsTruncated ? " (truncated)" : ""}.
            </p>
            <p>
              <strong>Public incidents</strong> are read from the existing{" "}
              <code>GET /api/v1/incidents</code> privacy-reduced projection.
            </p>
            <p>
              Audit records, organization-only reports, reporter identity,
              descriptions, evidence, and exact stored coordinates are not part
              of this workspace.
            </p>
          </div>
        </div>
      </section>

      <div className="rq-tabs" role="tablist" aria-label="Report record class">
        <button
          type="button"
          role="tab"
          id="rq-tab-events"
          aria-selected={tab === "events"}
          aria-controls="rq-panel-events"
          className={`rq-tab${tab === "events" ? " is-active" : ""}`}
          onClick={() => setTab("events")}
        >
          Official events
          <span className="rq-tab-count">
            {formatCount(filteredEvents.length)}
          </span>
        </button>
        <button
          type="button"
          role="tab"
          id="rq-tab-incidents"
          aria-selected={tab === "incidents"}
          aria-controls="rq-panel-incidents"
          className={`rq-tab${tab === "incidents" ? " is-active" : ""}`}
          onClick={() => setTab("incidents")}
        >
          Public incidents
          <span className="rq-tab-count">
            {formatCount(filteredIncidents.length)}
          </span>
        </button>
      </div>

      <section
        id="rq-panel-events"
        role="tabpanel"
        aria-labelledby="rq-tab-events"
        hidden={tab !== "events"}
        className="rq-report-panel"
      >
        <form
          className="rq-filter-bar"
          role="search"
          onSubmit={submitEventSearch}
          aria-label="Official event report filters"
        >
          <label className="rq-field rq-field--search">
            <span className="rq-field-label">Search</span>
            <span className="rq-input-wrap">
              <Icon name="search" size={15} />
              <input
                type="search"
                value={eventSearchDraft}
                onChange={(event) => setEventSearchDraft(event.target.value)}
                placeholder="Title, location, provider, external ID"
                maxLength={80}
              />
            </span>
          </label>
          <label className="rq-field">
            <span className="rq-field-label">Hazard</span>
            <select
              value={eventFilters.hazard}
              onChange={(event) =>
                setEventFilters((current) => ({
                  ...current,
                  hazard: event.target.value,
                }))
              }
            >
              <option value="all">All loaded hazards</option>
              {hazardOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label} ({option.count})
                </option>
              ))}
            </select>
          </label>
          <label className="rq-field">
            <span className="rq-field-label">Provider</span>
            <select
              value={eventFilters.provider}
              onChange={(event) =>
                setEventFilters((current) => ({
                  ...current,
                  provider: event.target.value,
                }))
              }
            >
              <option value="all">All loaded providers</option>
              {providerOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label} ({option.count})
                </option>
              ))}
            </select>
          </label>
          <label className="rq-field">
            <span className="rq-field-label">Review state</span>
            <select
              value={eventFilters.verification}
              onChange={(event) =>
                setEventFilters((current) => ({
                  ...current,
                  verification: event.target.value,
                }))
              }
            >
              <option value="all">All review states</option>
              {Object.entries(VERIFICATION_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <div className="rq-filter-actions">
            <button type="submit" className="rq-button">
              Apply search
            </button>
            <button
              type="button"
              className="rq-button rq-button--ghost"
              onClick={clearEventFilters}
            >
              Clear filters
            </button>
            <button
              type="button"
              className="rq-text-button"
              onClick={refreshAll}
              disabled={reporting.eventsState === "loading"}
            >
              {reporting.eventsState === "loading" ? "Reloading…" : "Reload data"}
            </button>
          </div>
        </form>

        <p className="rq-snapshot-note">
          Search and filters run over the loaded event snapshot, not the whole
          provider archive. Active window: {window.label}.
        </p>

        <section className="rq-metrics" aria-label="Official event report summary">
          <div className="rq-metric">
            <span className="rq-metric-label">Records</span>
            <strong className="rq-metric-value">
              {formatCount(eventSummary.total)}
            </strong>
            <span className="rq-metric-note">Matching the active filters</span>
          </div>
          <div className="rq-metric">
            <span className="rq-metric-label">With coordinates</span>
            <strong className="rq-metric-value">
              {formatCount(eventSummary.withCoordinates)}
            </strong>
            <span className="rq-metric-note">
              {formatCount(eventSummary.withoutCoordinates)} without
            </span>
          </div>
          <div className="rq-metric">
            <span className="rq-metric-label">Providers</span>
            <strong className="rq-metric-value">
              {formatCount(eventSummary.providerCount)}
            </strong>
            <span className="rq-metric-note">Distinct providers attached</span>
          </div>
          <div className="rq-metric">
            <span className="rq-metric-label">Current freshness</span>
            <strong className="rq-metric-value">
              {formatCount(eventSummary.current)}
            </strong>
            <span className="rq-metric-note">
              {eventSummary.stale} stale · {eventSummary.unknown} unknown
            </span>
          </div>
          <div className="rq-metric">
            <span className="rq-metric-label">Hazards</span>
            <strong className="rq-metric-value">
              {formatCount(eventSummary.hazardCount)}
            </strong>
            <span className="rq-metric-note">Backend hazard categories</span>
          </div>
        </section>

        <section className="rq-panel rq-report-export" aria-label="Event export">
          <div>
            <h3>Export official events</h3>
            <p>
              {formatCount(filteredEvents.length)} filtered record
              {filteredEvents.length === 1 ? "" : "s"} · observed span{" "}
              {eventSpan.label}
              {eventSpan.undated > 0
                ? ` · ${eventSpan.undated} without a usable time`
                : ""}
              .
            </p>
            <p className="rq-muted-note">
              CSV columns: {OFFICIAL_EVENT_CSV_COLUMNS.join(", ")}. Cells are
              quoted, and formula-like text is neutralized for spreadsheet
              safety.
            </p>
            <p className="rq-muted-note">
              Generated timestamps come from the record itself. No total is
              estimated for undated or truncated records.
            </p>
          </div>
          <button
            type="button"
            className="rq-button"
            onClick={exportEvents}
            disabled={filteredEvents.length === 0}
          >
            Download event CSV
          </button>
        </section>

        {eventsUnavailable ? (
          <StatePanel
            kind="error"
            title="Official event history is unavailable"
            message={
              reporting.eventsError ?? "The event history request failed."
            }
            detail="No report rows or totals are substituted."
            action={
              <button type="button" className="rq-button" onClick={refreshAll}>
                Retry data load
              </button>
            }
          />
        ) : eventsLoading ? (
          <StatePanel
            kind="loading"
            title="Loading official event history"
            message="Reading the bounded event snapshot from the backend."
          />
        ) : filteredEvents.length === 0 ? (
          <StatePanel
            kind="empty"
            title="No official events match this report"
            message={
              reporting.events.length === 0
                ? "The backend reports no official events. An empty history is not evidence that no hazard occurred."
                : "The loaded snapshot has events, but none match the active search, date, hazard, provider, or review-state filters."
            }
            action={
              <button
                type="button"
                className="rq-button"
                onClick={clearEventFilters}
              >
                Clear event filters
              </button>
            }
          />
        ) : (
          <div className="rq-report-workspace">
            <aside
              className="rq-panel rq-report-list"
              aria-label="Official event report rows"
            >
              <div className="rq-panel-head">
                <div>
                  <h2>Official events</h2>
                  <p className="rq-panel-sub">
                    {formatCount(filteredEvents.length)} matching records, newest
                    event time first.
                  </p>
                </div>
                <span className="rq-count-pill">
                  {formatCount(eventSummary.total)}
                </span>
              </div>
              <div className="rq-event-list">
                {filteredEvents.map((event) => (
                  <EventRow
                    key={event.id}
                    event={event}
                    selected={event.id === selectedEvent?.id}
                    onSelect={(eventId) =>
                      setSelectedEventId((current) =>
                        current === eventId ? null : eventId,
                      )
                    }
                  />
                ))}
              </div>
            </aside>

            <div className="rq-report-detail">
              {selectedEvent ? (
                <EventDetail
                  event={selectedEvent}
                  onClose={() => setSelectedEventId(null)}
                />
              ) : (
                <div className="rq-panel rq-report-placeholder">
                  <Icon name="activity" size={22} />
                  <h2>Select an event row</h2>
                  <p>
                    Open a loaded provider record to inspect its identity,
                    timestamps, impact fields, provenance, and preserved
                    verification state.
                  </p>
                  <p className="rq-muted-note">
                    The detail is the same shared event view used elsewhere.
                    Provider severity and risk wording are never upgraded by
                    this report.
                  </p>
                </div>
              )}
            </div>
          </div>
        )}
      </section>

      <section
        id="rq-panel-incidents"
        role="tabpanel"
        aria-labelledby="rq-tab-incidents"
        hidden={tab !== "incidents"}
        className="rq-report-panel"
      >
        <form
          className="rq-filter-bar"
          role="search"
          onSubmit={submitIncidentSearch}
          aria-label="Public incident report filters"
        >
          <label className="rq-field rq-field--search">
            <span className="rq-field-label">Search</span>
            <span className="rq-input-wrap">
              <Icon name="search" size={15} />
              <input
                type="search"
                value={incidentSearchDraft}
                onChange={(event) => setIncidentSearchDraft(event.target.value)}
                placeholder="Summary, location, category, incident ID"
                maxLength={80}
              />
            </span>
          </label>
          <label className="rq-field">
            <span className="rq-field-label">Category</span>
            <select
              value={incidentFilters.category}
              onChange={(event) =>
                setIncidentFilters((current) => ({
                  ...current,
                  category: event.target.value,
                }))
              }
            >
              <option value="all">All loaded categories</option>
              {categoryOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label} ({option.count})
                </option>
              ))}
            </select>
          </label>
          <label className="rq-field">
            <span className="rq-field-label">Verification</span>
            <select
              value={incidentFilters.verification}
              onChange={(event) =>
                setIncidentFilters((current) => ({
                  ...current,
                  verification: event.target
                    .value as PublicVerificationStatus | "all",
                }))
              }
            >
              <option value="all">All public states</option>
              {PUBLIC_VERIFICATION_STATUSES.map((status) => (
                <option key={status} value={status}>
                  {publicVerificationLabel(status)}
                </option>
              ))}
            </select>
          </label>
          <label className="rq-field">
            <span className="rq-field-label">Observed status</span>
            <select
              value={incidentFilters.observed}
              onChange={(event) =>
                setIncidentFilters((current) => ({
                  ...current,
                  observed: event.target.value as
                    | IncidentObservedStatus
                    | "all",
                }))
              }
            >
              <option value="all">All statuses</option>
              {Object.entries(OBSERVED_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="rq-field">
            <span className="rq-field-label">Estimated risk</span>
            <select
              value={incidentFilters.risk}
              onChange={(event) =>
                setIncidentFilters((current) => ({
                  ...current,
                  risk: event.target.value as IncidentRisk | "all",
                }))
              }
            >
              <option value="all">All levels</option>
              {Object.entries(RISK_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="rq-field">
            <span className="rq-field-label">Record type</span>
            <select
              value={incidentFilters.mode}
              onChange={(event) =>
                setIncidentFilters((current) => ({
                  ...current,
                  mode: event.target.value as RecordMode | "all",
                }))
              }
            >
              <option value="all">Operational + demo</option>
              <option value="operational">Operational</option>
              <option value="demo">Demo fixture</option>
            </select>
          </label>
          <div className="rq-filter-actions">
            <button type="submit" className="rq-button">
              Apply search
            </button>
            <button
              type="button"
              className="rq-button rq-button--ghost"
              onClick={clearIncidentFilters}
            >
              Clear filters
            </button>
            <button
              type="button"
              className="rq-text-button"
              onClick={refreshAll}
              disabled={reporting.incidentsState === "loading"}
            >
              {reporting.incidentsState === "loading"
                ? "Reloading…"
                : "Reload data"}
            </button>
          </div>
        </form>

        <p className="rq-snapshot-note">
          Filters and exports use the loaded public snapshot. {PUBLIC_PROJECTION_NOTE}
        </p>

        <section
          className="rq-metrics"
          aria-label="Public incident report summary"
        >
          <div className="rq-metric">
            <span className="rq-metric-label">Records</span>
            <strong className="rq-metric-value">
              {formatCount(incidentSummary.total)}
            </strong>
            <span className="rq-metric-note">Matching the active filters</span>
          </div>
          <div className="rq-metric">
            <span className="rq-metric-label">Operational</span>
            <strong className="rq-metric-value">
              {formatCount(incidentSummary.operational)}
            </strong>
            <span className="rq-metric-note">Non-demo records</span>
          </div>
          <div className="rq-metric">
            <span className="rq-metric-label">Demo fixtures</span>
            <strong className="rq-metric-value rq-tone-warn">
              {formatCount(incidentSummary.demo)}
            </strong>
            <span className="rq-metric-note">Practice records stay labelled</span>
          </div>
          <div className="rq-metric">
            <span className="rq-metric-label">Active</span>
            <strong className="rq-metric-value">
              {formatCount(incidentSummary.active)}
            </strong>
            <span className="rq-metric-note">Observed status active</span>
          </div>
          <div className="rq-metric">
            <span className="rq-metric-label">Awaiting review</span>
            <strong className="rq-metric-value">
              {formatCount(incidentSummary.awaitingReview)}
            </strong>
            <span className="rq-metric-note">Unverified or under review</span>
          </div>
        </section>

        <section className="rq-panel rq-report-export" aria-label="Incident export">
          <div>
            <h3>Export public incidents</h3>
            <p>
              {formatCount(filteredIncidents.length)} filtered record
              {filteredIncidents.length === 1 ? "" : "s"} · observed span{" "}
              {incidentSpan.label}
              {incidentSpan.undated > 0
                ? ` · ${incidentSpan.undated} without a usable time`
                : ""}
              .
            </p>
            <p className="rq-muted-note">
              CSV columns: {PUBLIC_INCIDENT_CSV_COLUMNS.join(", ")}. These are
              the fields already exposed by the public projection; no private
              field is synthesized.
            </p>
            <p className="rq-muted-note">{PUBLIC_SAFETY_NOTE}</p>
          </div>
          <button
            type="button"
            className="rq-button"
            onClick={exportIncidents}
            disabled={filteredIncidents.length === 0}
          >
            Download incident CSV
          </button>
        </section>

        {lastExport ? (
          <p className="rq-export-note" role="status">
            Last export: {lastExport.kind === "events" ? "official events" : "public incidents"} ·
            {" "}
            {formatCount(lastExport.count)} rows · generated{" "}
            {formatTimestamp(lastExport.generatedAt)} · window{" "}
            {lastExport.windowLabel}.
          </p>
        ) : null}

        {incidentsUnavailable ? (
          <StatePanel
            kind="error"
            title="Public incident history is unavailable"
            message={
              reporting.incidentsError ??
              "The public incident history request failed."
            }
            detail="No report rows or totals are substituted."
            action={
              <button type="button" className="rq-button" onClick={refreshAll}>
                Retry data load
              </button>
            }
          />
        ) : incidentsLoading ? (
          <StatePanel
            kind="loading"
            title="Loading public incident history"
            message="Reading the privacy-reduced public feed."
          />
        ) : filteredIncidents.length === 0 ? (
          <StatePanel
            kind="empty"
            title="No public incidents match this report"
            message={
              reporting.incidents.length === 0
                ? "The public feed returned no records. An empty history is not a safety signal."
                : "The loaded feed has records, but none match the active search, date, category, verification, status, risk, or record-type filters."
            }
            action={
              <button
                type="button"
                className="rq-button"
                onClick={clearIncidentFilters}
              >
                Clear incident filters
              </button>
            }
          />
        ) : (
          <div className="rq-report-workspace">
            <aside
              className="rq-panel rq-report-list"
              aria-label="Public incident report rows"
            >
              <div className="rq-panel-head">
                <div>
                  <h2>Public incidents</h2>
                  <p className="rq-panel-sub">
                    {formatCount(filteredIncidents.length)} matching records,
                    newest observed time first.
                  </p>
                </div>
                <span className="rq-count-pill">
                  {formatCount(incidentSummary.total)}
                </span>
              </div>
              <div className="rq-incident-items">
                {filteredIncidents.map((incident) => (
                  <button
                    type="button"
                    key={incident.id}
                    className={`rq-event-row${
                      incident.id === selectedIncident?.id ? " is-selected" : ""
                    }`}
                    onClick={() =>
                      setSelectedIncidentId((current) =>
                        current === incident.id ? null : incident.id,
                      )
                    }
                    aria-pressed={incident.id === selectedIncident?.id}
                  >
                    <span className="rq-event-row-top">
                      <strong className="rq-event-title">
                        {incident.location.label}
                      </strong>
                      <span
                        className={`rq-badge rq-badge--${publicVerificationTone(
                          incident.verification_status,
                        )}`}
                      >
                        {publicVerificationLabel(incident.verification_status)}
                      </span>
                    </span>
                    <span className="rq-event-meta">
                      <span>{publicCategoryLabel(incident)}</span>
                      <span className="rq-sep">·</span>
                      <span>{publicObservedStatusLabel(incident)}</span>
                      <span className="rq-sep">·</span>
                      <span>{publicRiskLabel(incident)} risk</span>
                    </span>
                    <span className="rq-event-foot">
                      <span className="rq-event-meta">
                        Observed {publicObservedLabel(incident)}
                      </span>
                      <span
                        className={`rq-badge rq-badge--${
                          recordModeOf(incident) === "demo" ? "warn" : "good"
                        }`}
                      >
                        {recordModeLabel(incident)}
                      </span>
                    </span>
                  </button>
                ))}
              </div>
            </aside>

            <div className="rq-report-detail">
              {selectedIncident ? (
                <article
                  className="rq-panel"
                  aria-labelledby="rq-report-incident-title"
                >
                  <div className="rq-section-head">
                    <div>
                      <p className="rq-eyebrow">PUBLIC INCIDENT DETAIL</p>
                      <h2 id="rq-report-incident-title">
                        {selectedIncident.location.label}
                      </h2>
                    </div>
                    <div className="rq-badge-row">
                      <span
                        className={`rq-badge rq-badge--${
                          recordModeOf(selectedIncident) === "demo"
                            ? "warn"
                            : "good"
                        }`}
                      >
                        {recordModeLabel(selectedIncident)}
                      </span>
                      <span
                        className={`rq-badge rq-badge--${publicVerificationTone(
                          selectedIncident.verification_status,
                        )}`}
                      >
                        {publicVerificationLabel(
                          selectedIncident.verification_status,
                        )}
                      </span>
                    </div>
                  </div>

                  <p className="rq-incident-description">
                    {selectedIncident.summary}
                  </p>

                  <dl className="rq-incident-meta">
                    <div>
                      <dt>Incident ID</dt>
                      <dd className="rq-mono">{selectedIncident.id}</dd>
                    </div>
                    <div>
                      <dt>Category</dt>
                      <dd>{publicCategoryLabel(selectedIncident)}</dd>
                    </div>
                    <div>
                      <dt>Verification</dt>
                      <dd>{publicVerificationLabel(selectedIncident.verification_status)}</dd>
                    </div>
                    <div>
                      <dt>Observed status</dt>
                      <dd>{publicObservedStatusLabel(selectedIncident)}</dd>
                    </div>
                    <div>
                      <dt>Estimated risk</dt>
                      <dd
                        className={`rq-tone-${publicRiskTone(
                          selectedIncident.estimated_risk,
                        )}`}
                      >
                        {publicRiskLabel(selectedIncident)}
                      </dd>
                    </div>
                    <div>
                      <dt>Record type</dt>
                      <dd>{recordModeLabel(selectedIncident)}</dd>
                    </div>
                    <div>
                      <dt>Reported at</dt>
                      <dd>{publicReportedLabel(selectedIncident)}</dd>
                    </div>
                    <div>
                      <dt>Observed at</dt>
                      <dd>{publicObservedLabel(selectedIncident)}</dd>
                    </div>
                    <div>
                      <dt>Location</dt>
                      <dd>{selectedIncident.location.label}</dd>
                    </div>
                    <div>
                      <dt>Published coordinates</dt>
                      <dd className="rq-mono">
                        {hasPublishedCoordinates(selectedIncident)
                          ? publicCoordinateLabel(selectedIncident)
                          : "Not published"}
                      </dd>
                    </div>
                    <div>
                      <dt>Location precision</dt>
                      <dd>{locationPrecisionLabel(selectedIncident)}</dd>
                    </div>
                  </dl>

                  <p className="rq-page-footnote">{PUBLIC_PROJECTION_NOTE}</p>
                  <p className="rq-page-footnote">{PUBLIC_SAFETY_NOTE}</p>
                </article>
              ) : (
                <div className="rq-panel rq-report-placeholder">
                  <Icon name="incident" size={22} />
                  <h2>Select an incident row</h2>
                  <p>
                    Open a public incident to inspect its category, timestamps,
                    published precision, review state, and estimated-risk label.
                  </p>
                  <p className="rq-muted-note">
                    Reporter identity, organization data, evidence, and exact
                    stored coordinates are not exposed by the public API.
                  </p>
                </div>
              )}
            </div>
          </div>
        )}
      </section>

      <p className="rq-page-footnote">
        Official events and public incidents are separate record classes. This
        workspace never merges them, never restores rejected records, and never
        exports a field the public API withholds. Audit records and
        organization-only reports are not included.
      </p>
    </div>
  );
}
