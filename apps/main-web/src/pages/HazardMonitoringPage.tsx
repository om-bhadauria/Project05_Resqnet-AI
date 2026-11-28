import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import "../styles/intelligence.css";
import { useAppData } from "../data/AppDataContext";
import { useEventDetail } from "../data/useEventDetail";
import { useHazardEvents } from "../data/useHazardEvents";
import { formatRelativeTime } from "../lib/format";
import { focusBounds } from "../lib/mapSearch";
import {
  earthquakeMagnitude,
  hazardCapabilityAvailability,
  hazardMetricCoverage,
  hazardMetricRows,
  hazardModuleById,
  hazardRowMetricLine,
  hazardSeverityOptions,
  hazardSortOptions,
  matchesHazardSeverity,
  providerAlertLevel,
  sortHazardEvents,
  type HazardModuleId,
  type HazardSeverityFilter,
  type HazardSort,
} from "../lib/hazardMonitoring";
import type { GeoBounds } from "../lib/regions";
import { describeConnection } from "../lib/showcase";
import type { DisasterEvent, EventFreshness } from "../lib/types";
import {
  EVENTS_PAGE_SIZE,
  buildMarkers,
  filterEvents,
  newestEventTimestamp,
  paginate,
  providerEventCounts,
  summarizeFreshness,
} from "../lib/viewModel";
import ConnectionPanel from "../components/ConnectionPanel";
import EventDetail from "../components/EventDetail";
import EventRow from "../components/EventRow";
import EventUnavailable from "../components/EventUnavailable";
import { SharedMap } from "@resqnet/web-geospatial";
import Icon from "../components/Icon";
import StatePanel from "../components/StatePanel";

const EMPTY_NEARBY = new Map<string, number>();

interface MapFocus {
  bounds: GeoBounds;
  token: number;
}

const NOOP = () => {};

function pointFocus(latitude: number, longitude: number): MapFocus {
  return {
    bounds: focusBounds({
      west: longitude,
      south: latitude,
      east: longitude,
      north: latitude,
    }),
    token: 0,
  };
}

function formatCount(value: number): string {
  return value.toLocaleString();
}

export default function HazardMonitoringPage({
  moduleId,
  selectedEventId,
  onEventSelect,
}: {
  moduleId: HazardModuleId;
  selectedEventId: string | null;
  onEventSelect: (eventId: string | null) => void;
}) {
  const module = hazardModuleById(moduleId);
  const data = useAppData();
  const offline = data.connection === "offline";
  const showcase = data.mode === "showcase";
  const hazard = useHazardEvents(module.hazardIds, !offline && !showcase);

  const [search, setSearch] = useState("");
  const [freshness, setFreshness] = useState<EventFreshness | "all">("all");
  const [severity, setSeverity] = useState<HazardSeverityFilter>("all");
  const [sort, setSort] = useState<HazardSort>("occurrence_desc");
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState<string | null>(selectedEventId);
  const [focus, setFocus] = useState<MapFocus | null>(null);
  const detail = useEventDetail(selectedId);
  const detailRef = useRef<HTMLDivElement | null>(null);
  const focusToken = useRef(0);

  useEffect(() => {
    setSelectedId(selectedEventId);
  }, [selectedEventId]);

  useEffect(() => {
    setPage(1);
  }, [search, freshness, severity, sort]);

  const selectEvent = useCallback(
    (eventId: string | null) => {
      setSelectedId(eventId);
      onEventSelect(eventId);
    },
    [onEventSelect],
  );

  const freshnessBase = useMemo(
    () => filterEvents(hazard.events, { search }),
    [hazard.events, search],
  );
  const freshnessCounts = useMemo(
    () => summarizeFreshness(freshnessBase),
    [freshnessBase],
  );
  const severityBase = useMemo(
    () => filterEvents(hazard.events, { search, freshness }),
    [hazard.events, search, freshness],
  );
  const severityOptions = useMemo(
    () => hazardSeverityOptions(moduleId, severityBase),
    [moduleId, severityBase],
  );
  const matched = useMemo(
    () =>
      severityBase.filter((event) =>
        matchesHazardSeverity(event, moduleId, severity),
      ),
    [severityBase, moduleId, severity],
  );
  const sorted = useMemo(
    () => sortHazardEvents(matched, moduleId, sort),
    [matched, moduleId, sort],
  );
  const pageData = useMemo(
    () => paginate(sorted, page, EVENTS_PAGE_SIZE),
    [sorted, page],
  );

  const summary = useMemo(
    () => summarizeFreshness(hazard.events),
    [hazard.events],
  );
  const coverage = useMemo(
    () => hazardMetricCoverage(hazard.events, moduleId),
    [hazard.events, moduleId],
  );
  const providers = useMemo(
    () => providerEventCounts(hazard.events),
    [hazard.events],
  );
  const largestMagnitude = useMemo(() => {
    let largest: number | null = null;
    for (const event of hazard.events) {
      const magnitude = earthquakeMagnitude(event);
      if (magnitude !== null && (largest === null || magnitude > largest)) {
        largest = magnitude;
      }
    }
    return largest;
  }, [hazard.events]);
  const alertCounts = useMemo(() => {
    let red = 0;
    let orange = 0;
    let other = 0;
    for (const event of hazard.events) {
      const alert = providerAlertLevel(event);
      if (alert?.normalized === "red") {
        red += 1;
      } else if (alert?.normalized === "orange") {
        orange += 1;
      } else {
        other += 1;
      }
    }
    return { red, orange, other };
  }, [hazard.events]);

  const selectedFallback =
    hazard.events.find((event) => event.id === selectedId) ?? null;
  const selectedEvent = detail.event ?? selectedFallback ?? null;
  const selectedLatitude = selectedEvent?.location.latitude ?? null;
  const selectedLongitude = selectedEvent?.location.longitude ?? null;
  const selectedMappable =
    typeof selectedLatitude === "number" &&
    typeof selectedLongitude === "number";

  useEffect(() => {
    if (
      selectedEventId === null ||
      typeof selectedLatitude !== "number" ||
      typeof selectedLongitude !== "number"
    ) {
      return;
    }
    focusToken.current += 1;
    setFocus({
      bounds: pointFocus(selectedLatitude, selectedLongitude).bounds,
      token: focusToken.current,
    });
  }, [selectedEventId, selectedLatitude, selectedLongitude]);

  useEffect(() => {
    if (!selectedId || window.innerWidth > 1100) {
      return;
    }
    const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches
      ? "auto"
      : "smooth";
    detailRef.current?.scrollIntoView({ behavior, block: "start" });
  }, [selectedId]);

  const markers = useMemo(() => buildMarkers(matched), [matched]);
  const unmapped = matched.length - markers.length;
  const selectedMarker = useMemo(() => {
    if (!selectedEvent || !selectedMappable) {
      return null;
    }
    return buildMarkers([selectedEvent])[0] ?? null;
  }, [selectedEvent, selectedMappable]);
  const selectedOnMap =
    selectedId !== null && markers.some((marker) => marker.eventId === selectedId);

  const capability = selectedEvent
    ? hazardCapabilityAvailability(selectedEvent, moduleId)
    : null;
  const selectedMetrics = useMemo(
    () => (selectedEvent ? hazardMetricRows(selectedEvent, moduleId) : []),
    [selectedEvent, moduleId],
  );

  const filtersActive =
    Boolean(search.trim()) || freshness !== "all" || severity !== "all";
  const clearFilters = () => {
    setSearch("");
    setFreshness("all");
    setSeverity("all");
  };

  const loading =
    (hazard.state === "loading" || hazard.state === "idle") &&
    hazard.events.length === 0;
  const failed = hazard.state === "error" && hazard.events.length === 0;
  const connection = describeConnection(
    showcase ? "offline" : data.connection,
    data.connectionDetail,
  );

  if (offline || showcase) {
    return (
      <div className="rq-page rq-page--intel">
        <header className="rq-page-head">
          <div>
            <p className="rq-eyebrow">{module.eyebrow}</p>
            <h1>{module.title}</h1>
            <p className="rq-lede">{module.lede}</p>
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
          title={`${module.navLabel} is not loaded offline`}
          message="The record list, filters, and map are disabled in this state. No sample hazard records or metrics are substituted."
          detail={connection.label}
        />
      </div>
    );
  }

  const newest = newestEventTimestamp(hazard.events);

  return (
    <div className="rq-page rq-page--intel">
      <header className="rq-page-head">
        <div>
          <p className="rq-eyebrow">{module.eyebrow}</p>
          <h1>{module.title}</h1>
          <p className="rq-lede">{module.lede}</p>
        </div>
        <div className="rq-page-scope">
          <Icon name={moduleId} size={15} />
          <span>
            {formatCount(hazard.events.length)} of{" "}
            {formatCount(hazard.total)} records loaded
          </span>
        </div>
      </header>

      <section className="rq-intel-scope" aria-label="Module scope">
        <Icon name="info" size={16} />
        <div>
          <p>{module.dataSourceNote}</p>
          <p className="rq-intel-scope-note">
            {module.severityHint} Filters, counts, and statistics cover only the{" "}
            {formatCount(hazard.events.length)} record
            {hazard.events.length === 1 ? "" : "s"} this page loaded
            {hazard.truncated
              ? ` (bounded load of ${formatCount(hazard.total)} reported)`
              : ""}
            .
          </p>
        </div>
      </section>

      <section className="rq-intel-stats" aria-label="Loaded record summary">
        <div className="rq-intel-stat">
          <span className="rq-intel-stat-label">Loaded records</span>
          <strong>{formatCount(hazard.events.length)}</strong>
          <span className="rq-intel-stat-note">
            {hazard.truncated
              ? `of ${formatCount(hazard.total)} reported · bounded load`
              : `of ${formatCount(hazard.total)} reported`}
          </span>
        </div>
        <div className="rq-intel-stat">
          <span className="rq-intel-stat-label">Current freshness</span>
          <strong>{formatCount(summary.current)}</strong>
          <span className="rq-intel-stat-note">
            {summary.stale} stale · {summary.unknown} unknown
          </span>
        </div>
        {moduleId === "earthquake" ? (
          <>
            <div className="rq-intel-stat">
              <span className="rq-intel-stat-label">Largest magnitude</span>
              <strong>
                {largestMagnitude === null
                  ? "Not reported"
                  : `M ${largestMagnitude}`}
              </strong>
              <span className="rq-intel-stat-note">
                Largest provider magnitude among loaded records
              </span>
            </div>
            <div className="rq-intel-stat">
              <span className="rq-intel-stat-label">Depth reported</span>
              <strong>
                {coverage.find((entry) => entry.key === "depth_km")?.count ?? 0}
              </strong>
              <span className="rq-intel-stat-note">
                of {formatCount(hazard.events.length)} loaded records
              </span>
            </div>
          </>
        ) : (
          <>
            <div className="rq-intel-stat">
              <span className="rq-intel-stat-label">Red provider alert</span>
              <strong>{formatCount(alertCounts.red)}</strong>
              <span className="rq-intel-stat-note">
                Orange: {formatCount(alertCounts.orange)}
              </span>
            </div>
            <div className="rq-intel-stat">
              <span className="rq-intel-stat-label">Alert level reported</span>
              <strong>
                {coverage.find((entry) => entry.key === "alert_level")?.count ?? 0}
              </strong>
              <span className="rq-intel-stat-note">
                of {formatCount(hazard.events.length)} loaded records
              </span>
            </div>
          </>
        )}
      </section>

      <section
        className="rq-panel rq-intel-coverage"
        aria-label="Provider field coverage"
      >
        <div className="rq-panel-head">
          <div>
            <h2>Provider field coverage</h2>
            <p className="rq-panel-sub">
              How many loaded records carry each provider value. A value the
              provider omits stays missing and is never estimated.
            </p>
          </div>
        </div>
        <ul className="rq-intel-coverage-list">
          {coverage.map((entry) => (
            <li key={entry.key}>
              <span>{entry.label}</span>
              <span className={entry.count === 0 ? "is-zero" : undefined}>
                {formatCount(entry.count)} / {formatCount(entry.total)}
              </span>
            </li>
          ))}
        </ul>
        <p className="rq-intel-inline-note">
          Providers in this scope:{" "}
          {providers.length > 0
            ? providers
                .map((provider) => `${provider.name} (${provider.count})`)
                .join(", ")
            : "none attributed on the loaded records"}.
        </p>
      </section>

      <section className="rq-filter-bar" aria-label={`${module.title} filters`}>
        <label className="rq-field rq-field--search">
          <span className="rq-field-label">Search</span>
          <span className="rq-input-wrap">
            <Icon name="search" size={15} />
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Title, location, provider, external ID"
              maxLength={80}
              aria-describedby={`${moduleId}-search-scope`}
            />
          </span>
        </label>

        <label className="rq-field">
          <span className="rq-field-label">Freshness</span>
          <select
            value={freshness}
            onChange={(event) =>
              setFreshness(event.target.value as EventFreshness | "all")
            }
          >
            <option value="all">
              All in this scope ({freshnessCounts.total})
            </option>
            <option value="current">Current ({freshnessCounts.current})</option>
            <option value="stale">Stale ({freshnessCounts.stale})</option>
            <option value="unknown">
              Unknown ({freshnessCounts.unknown})
            </option>
          </select>
        </label>

        <label className="rq-field">
          <span className="rq-field-label">{module.severityLabel}</span>
          <select
            value={severity}
            onChange={(event) =>
              setSeverity(event.target.value as HazardSeverityFilter)
            }
          >
            {severityOptions.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label} ({option.count})
              </option>
            ))}
          </select>
        </label>

        <label className="rq-field">
          <span className="rq-field-label">Sort</span>
          <select
            value={sort}
            onChange={(event) => setSort(event.target.value as HazardSort)}
          >
            {hazardSortOptions(moduleId).map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>

        {filtersActive ? (
          <button type="button" className="rq-text-button" onClick={clearFilters}>
            Clear filters
          </button>
        ) : null}
      </section>

      <p className="rq-snapshot-note" id={`${moduleId}-search-scope`}>
        Search and filters run over the {formatCount(hazard.events.length)}{" "}
        records this page loaded from the existing events endpoint
        {hazard.truncated
          ? `, not the ${formatCount(hazard.total)} records the backend reports`
          : ""}
        . This is not a provider-archive search.
      </p>

      <section className="rq-panel rq-intel-map-panel" aria-label="Hazard map">
        <div className="rq-panel-head">
          <div>
            <h2>{module.navLabel} map</h2>
            <p className="rq-panel-sub">
              Provider event points only. {formatCount(markers.length)} of{" "}
              {formatCount(matched.length)} matching records carry coordinates
              {unmapped > 0
                ? `; ${formatCount(unmapped)} have no coordinates and are not plotted`
                : ""}
              .
            </p>
          </div>
          <span className="rq-count-pill">
            {formatCount(matched.length)} matching
          </span>
        </div>
        <div className="rq-intel-map">
          <SharedMap
            basemap="default"
            markers={markers}
            selectedId={selectedId}
            nearby={EMPTY_NEARBY}
            contextMarker={selectedOnMap ? null : selectedMarker}
            focus={focus}
            resetToken={0}
            aoi={null}
            aoiCommand={null}
            projection="mercator"
            initialCenter={[18, 8]}
            initialZoom={1.6}
            markerMinZoom={1}
            showBuiltinControls={true}
            incidents={[]}
            selectedIncidentId={null}
            riskZones={[]}
            onSelect={selectEvent}
            onSelectIncident={NOOP}
            onLocationPick={NOOP}
            onReady={NOOP}
            onFailure={NOOP}
            onViewport={NOOP}
            onCursor={NOOP}
            onAoiChange={NOOP}
            onAoiError={NOOP}
            onAoiModeChange={NOOP}
            onBasemapError={NOOP}
            ariaLabel={`${module.navLabel} provider event map`}
          />
        </div>
        <p className="rq-map-attribution">
          Basemap ©{" "}
          <a
            href="https://www.openstreetmap.org/copyright"
            target="_blank"
            rel="noopener noreferrer"
          >
            OpenStreetMap contributors
          </a>
          . A marker is a provider event location, not a footprint, track, or
          predicted path.
        </p>
      </section>

      <div className="rq-explore">
        <section className="rq-panel rq-explore-list" aria-label="Hazard records">
          <div className="rq-panel-head">
            <div>
              <h2>
                {hazard.total === 0
                  ? "No records ingested"
                  : `${formatCount(matched.length)} matching record${
                      matched.length === 1 ? "" : "s"
                    }`}
              </h2>
              <p className="rq-panel-sub">
                {hazard.total === 0
                  ? "The database is reachable but has no records for this hazard scope."
                  : `Showing ${pageData.from}–${pageData.to} of ${formatCount(
                      pageData.total,
                    )} matching loaded records`}
              </p>
            </div>
            <span className="rq-count-pill">
              {formatCount(hazard.total)} reported total
            </span>
          </div>

          {hazard.state === "error" && hazard.events.length > 0 ? (
            <StatePanel
              kind="error"
              compact
              title="The latest hazard record refresh failed"
              message={hazard.error ?? "The event list could not be refreshed."}
              detail="The list below is the last successfully loaded set of records."
              action={
                <button type="button" className="rq-button" onClick={hazard.refresh}>
                  Retry
                </button>
              }
            />
          ) : null}

          {loading ? (
            <div className="rq-intel-list-skeleton">
              <div className="rq-skeleton rq-skeleton--row" />
              <div className="rq-skeleton rq-skeleton--row" />
              <div className="rq-skeleton rq-skeleton--row" />
              <div className="rq-skeleton rq-skeleton--row" />
            </div>
          ) : failed ? (
            <StatePanel
              kind="error"
              title={`${module.navLabel} records are unavailable`}
              message={hazard.error ?? "The event list request failed."}
              detail="No sample hazard records are substituted. Retry after checking the backend."
              action={
                <button type="button" className="rq-button" onClick={hazard.refresh}>
                  Retry data load
                </button>
              }
            />
          ) : hazard.total === 0 ? (
            <StatePanel
              kind="empty"
              title={`No ${module.navLabel.toLowerCase()} records`}
              message={module.emptyNote}
              detail={module.dataSourceNote}
            />
          ) : matched.length === 0 ? (
            <StatePanel
              kind="empty"
              title="No records match these filters"
              message="The loaded scope has records, but none match the active filters. Counts on each filter show what is available."
              action={
                <button type="button" className="rq-button" onClick={clearFilters}>
                  Clear filters
                </button>
              }
            />
          ) : (
            <>
              <div className="rq-event-list">
                {pageData.items.map((event) => (
                  <EventRow
                    key={event.id}
                    event={event}
                    selected={event.id === selectedId}
                    onSelect={selectEvent}
                    metricLine={hazardRowMetricLine(event, moduleId)}
                  />
                ))}
              </div>
              <nav className="rq-pager" aria-label="Hazard record pages">
                <button
                  type="button"
                  className="rq-button rq-button--ghost"
                  onClick={() => setPage((current) => Math.max(1, current - 1))}
                  disabled={pageData.page <= 1}
                >
                  Previous
                </button>
                <span aria-live="polite">
                  Page {pageData.page} of {pageData.pageCount}
                </span>
                <button
                  type="button"
                  className="rq-button rq-button--ghost"
                  onClick={() =>
                    setPage((current) =>
                      Math.min(pageData.pageCount, current + 1),
                    )
                  }
                  disabled={pageData.page >= pageData.pageCount}
                >
                  Next
                </button>
              </nav>
            </>
          )}
        </section>

        <aside className="rq-panel rq-detail-column" ref={detailRef}>
          {selectedEvent ? (
            <>
              {capability ? (
                <section
                  className={`rq-intel-capability ${
                    capability.available ? "is-available" : "is-unavailable"
                  }`}
                  aria-label="Hazard layer availability"
                >
                  <h3>{capability.title}</h3>
                  <p>{capability.detail}</p>
                </section>
              ) : (
                <section
                  className="rq-intel-capability is-available"
                  aria-label="Provider measurement note"
                >
                  <h3>Provider measurement attributes</h3>
                  <p>
                    Magnitude, depth, and related fields below are provider
                    attributes stored with this record. Missing values are
                    shown as not reported and are never estimated.
                  </p>
                </section>
              )}

              {selectedMetrics.length > 0 ? (
                <section
                  className="rq-intel-selected"
                  aria-label="Selected provider metrics"
                >
                  <h3>Provider metrics on this record</h3>
                  <dl className="rq-intel-metrics">
                    {selectedMetrics.map((row) => (
                      <div key={row.key} className="rq-intel-metric">
                        <dt>{row.label}</dt>
                        <dd>{row.value}</dd>
                        {row.note ? (
                          <dd className="rq-intel-metric-note">{row.note}</dd>
                        ) : null}
                      </div>
                    ))}
                  </dl>
                </section>
              ) : null}

              <EventDetail
                event={selectedEvent}
                onClose={() => selectEvent(null)}
                detailState={detail.state}
                detailError={detail.error}
                onRetry={detail.retry}
              />
            </>
          ) : selectedId ? (
            detail.state === "error" ? (
              <EventUnavailable
                eventId={selectedId}
                message={detail.error}
                onClear={() => selectEvent(null)}
              />
            ) : (
              <StatePanel
                kind="loading"
                compact
                title="Loading selected record"
                message="Reading this provider record from the backend. The rest of the loaded records stay available."
              />
            )
          ) : (
            <div className="rq-detail-placeholder">
              <Icon name={moduleId} size={22} />
              <h2>Select a record</h2>
              <p>
                Choose a row or map marker to inspect provider values,
                timestamps, source attribution, and the record's preserved
                verification state.
              </p>
              <p className="rq-muted-note">
                Provider severity and freshness are shown as supplied. Neither
                is a RESQNET risk score or confirmation of local safety.
              </p>
            </div>
          )}
        </aside>
      </div>

      <section className="rq-panel rq-intel-limits" aria-label="Module limitations">
        <div className="rq-panel-head">
          <div>
            <h2>What this workspace does not do</h2>
            <p className="rq-panel-sub">
              These limits apply to every record on this page.
            </p>
          </div>
        </div>
        <ul className="rq-intel-list">
          {module.limitations.map((limitation) => (
            <li key={limitation}>{limitation}</li>
          ))}
        </ul>
      </section>

      <p className="rq-page-footnote">
        {formatCount(hazard.events.length)} of {formatCount(hazard.total)}{" "}
        provider records loaded · {summary.current} current · {summary.stale}{" "}
        stale · {summary.unknown} unknown
        {newest
          ? ` · newest provider update ${formatRelativeTime(newest, Date.now())}`
          : ""}
        . Provider alerts are not RESQNET risk scores, and an empty result is
        not evidence that a hazard is absent.
      </p>
    </div>
  );
}
