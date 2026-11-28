import { useEffect, useMemo, useRef, useState } from "react";

import { useAppData } from "../data/AppDataContext";
import { useEventDetail } from "../data/useEventDetail";
import { withEventQuery } from "../lib/eventDetail";
import { formatRelativeTime } from "../lib/format";
import type { EventFreshness } from "../lib/types";
import type { EventSort, EventView } from "../lib/viewModel";
import {
  EVENTS_PAGE_SIZE,
  eventsInView,
  filterEvents,
  hazardCounts,
  isProviderSignalled,
  newestEventTimestamp,
  paginate,
  providerEventCounts,
  sortEvents,
  summarizeFreshness,
} from "../lib/viewModel";
import ConnectionPanel from "../components/ConnectionPanel";
import EventDetail from "../components/EventDetail";
import EventRow from "../components/EventRow";
import EventUnavailable from "../components/EventUnavailable";
import Icon from "../components/Icon";
import StatePanel from "../components/StatePanel";
import "../styles/events.css";

const VIEW_LABELS: Record<EventView, string> = {
  current: "Current",
  stale: "Stale & Historical",
  all: "All records",
};

const VIEW_NOTES: Record<EventView, string> = {
  current: "Provider timestamp inside the active freshness window.",
  stale:
    "Stale and unknown-freshness records. These are historical context, not evidence of current inactivity.",
  all: "Every loaded record in the snapshot; source freshness is highlighted on each row.",
};

const HAZARD_COLOR_MAP: Record<string, string> = {
  earthquake: "var(--rq-hazard-earthquake, #e09f3e)",
  flood: "var(--rq-hazard-flood, #3a86ff)",
  wildfire: "var(--rq-hazard-wildfire, #e63946)",
  cyclone: "var(--rq-hazard-cyclone, #a06cd5)",
  storm: "var(--rq-hazard-storm, #4cc9f0)",
  volcano: "var(--rq-hazard-volcano, #f77f00)",
  drought: "var(--rq-hazard-drought, #d4a373)",
  landslide: "var(--rq-hazard-landslide, #8338ec)",
};

export default function EventsPage({
  initialQuery,
  initialView,
  onNavigate,
  selectedEventId = null,
  onEventSelect = () => {},
}: {
  initialQuery: string;
  initialView: EventView;
  onNavigate: (path: string) => void;
  selectedEventId?: string | null;
  onEventSelect?: (eventId: string | null) => void;
}) {
  const data = useAppData();
  const [search, setSearch] = useState(initialQuery);
  const [view, setView] = useState<EventView>(initialView);
  const [hazard, setHazard] = useState("");
  const [providerId, setProviderId] = useState("");
  const [freshness, setFreshness] = useState<EventFreshness | "all">("all");
  const [sort, setSort] = useState<EventSort>("occurrence_desc");
  const [page, setPage] = useState(1);
  const [significantOnly, setSignificantOnly] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(selectedEventId);
  const detailRef = useRef<HTMLDivElement | null>(null);
  const detail = useEventDetail(selectedId);

  useEffect(() => {
    setSearch(initialQuery);
  }, [initialQuery]);

  useEffect(() => {
    setView(initialView);
  }, [initialView]);

  // The hash query is the source of truth for the selected event, so a
  // back/forward navigation or a shared link selects the same record.
  useEffect(() => {
    setSelectedId(selectedEventId);
  }, [selectedEventId]);

  const selectEvent = (eventId: string | null) => {
    setSelectedId(eventId);
    onEventSelect(eventId);
  };

  useEffect(() => {
    setPage(1);
  }, [search, hazard, providerId, freshness, sort, significantOnly, view]);

  const definitions = data.hazards?.hazards ?? [];
  const summary = useMemo(() => summarizeFreshness(data.events), [data.events]);
  const viewFiltered = useMemo(
    () => eventsInView(data.events, view),
    [data.events, view],
  );
  const matchedExceptFreshness = useMemo(
    () =>
      filterEvents(viewFiltered, {
        hazard: hazard || undefined,
        providerId: providerId || undefined,
        search,
        significantOnly,
      }),
    [viewFiltered, hazard, providerId, search, significantOnly],
  );
  const filtered = useMemo(
    () => filterEvents(matchedExceptFreshness, { freshness }),
    [matchedExceptFreshness, freshness],
  );
  const sorted = useMemo(() => sortEvents(filtered, sort), [filtered, sort]);
  const pageData = useMemo(
    () => paginate(sorted, page, EVENTS_PAGE_SIZE),
    [sorted, page],
  );

  const viewBase = useMemo(
    () =>
      filterEvents(data.events, {
        hazard: hazard || undefined,
        providerId: providerId || undefined,
        search,
        significantOnly,
        freshness,
      }),
    [data.events, hazard, providerId, search, significantOnly, freshness],
  );
  const viewCounts = useMemo(
    () => ({
      current: eventsInView(viewBase, "current").length,
      stale: eventsInView(viewBase, "stale").length,
      all: viewBase.length,
    }),
    [viewBase],
  );
  const freshnessCounts = useMemo(
    () => summarizeFreshness(matchedExceptFreshness),
    [matchedExceptFreshness],
  );
  const hazardFacet = useMemo(
    () =>
      hazardCounts(
        filterEvents(viewFiltered, {
          providerId: providerId || undefined,
          search,
          significantOnly,
          freshness,
        }),
        definitions,
      ),
    [
      viewFiltered,
      providerId,
      search,
      significantOnly,
      freshness,
      definitions,
    ],
  );
  const providerFacet = useMemo(
    () =>
      providerEventCounts(
        filterEvents(viewFiltered, {
          hazard: hazard || undefined,
          search,
          significantOnly,
          freshness,
        }),
      ),
    [viewFiltered, hazard, search, significantOnly, freshness],
  );

  const highSeverityCount = useMemo(
    () =>
      data.events.filter(
        (event) => isProviderSignalled(event) || Boolean(event.source_severity),
      ).length,
    [data.events],
  );

  const threatDistribution = useMemo(() => {
    const total = data.events.length;
    if (total === 0) return [];
    return hazardFacet
      .filter((h) => h.count > 0)
      .map((h) => ({
        hazard: h.hazard,
        label: h.label,
        count: h.count,
        pct: Math.round((h.count / total) * 1000) / 10,
        color: HAZARD_COLOR_MAP[h.hazard] ?? "var(--rq-accent, #68c4e2)",
      }))
      .sort((a, b) => b.count - a.count);
  }, [hazardFacet, data.events.length]);

  const selectedFallback = data.events.find((event) => event.id === selectedId);
  const selectedEvent = detail.event ?? selectedFallback ?? null;
  const offline = data.connection === "offline";
  const loading = data.eventsState === "loading" && data.events.length === 0;
  const failed = data.eventsState === "error" && data.events.length === 0;

  useEffect(() => {
    if (!selectedId || window.innerWidth > 1100) {
      return;
    }
    const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches
      ? "auto"
      : "smooth";
    detailRef.current?.scrollIntoView({ behavior, block: "start" });
  }, [selectedId]);

  const clearFilters = () => {
    setSearch("");
    setHazard("");
    setProviderId("");
    setFreshness("all");
    setSignificantOnly(false);
  };

  const handleViewChange = (nextView: EventView) => {
    setView(nextView);
    setPage(1);
    const params = withEventQuery(new URLSearchParams(), selectedId);
    if (nextView !== "all") {
      params.set("view", nextView);
    }
    if (search.trim()) {
      params.set("q", search.trim());
    }
    const serialized = params.toString();
    onNavigate(`/events${serialized ? `?${serialized}` : ""}`);
  };

  const hazardFacetById = new Map(
    hazardFacet.map((entry) => [entry.hazard, entry.count]),
  );
  const providerFacetById = new Map(
    providerFacet.map((entry) => [entry.id, entry.count]),
  );
  const providerOptions = providerEventCounts(data.events);
  const viewEmpty = viewFiltered.length === 0;

  const activeFilterList = useMemo(() => {
    const list: { key: string; label: string; onRemove: () => void }[] = [];
    if (search.trim()) {
      list.push({
        key: "search",
        label: `Search: "${search.trim()}"`,
        onRemove: () => setSearch(""),
      });
    }
    if (hazard) {
      const def = definitions.find((d) => d.id === hazard);
      list.push({
        key: "hazard",
        label: `Hazard: ${def?.label ?? hazard}`,
        onRemove: () => setHazard(""),
      });
    }
    if (providerId) {
      const prov = providerOptions.find((p) => p.id === providerId);
      list.push({
        key: "provider",
        label: `Provider: ${prov?.name ?? providerId}`,
        onRemove: () => setProviderId(""),
      });
    }
    if (freshness !== "all") {
      list.push({
        key: "freshness",
        label: `Freshness: ${freshness}`,
        onRemove: () => setFreshness("all"),
      });
    }
    if (significantOnly) {
      list.push({
        key: "severe",
        label: "Severe alerts only",
        onRemove: () => setSignificantOnly(false),
      });
    }
    return list;
  }, [
    search,
    hazard,
    providerId,
    freshness,
    significantOnly,
    definitions,
    providerOptions,
  ]);

  return (
    <div className="rq-page rq-page--events">
      {/* 1. Intelligence Command Header */}
      <header className="rq-events-header">
        <div className="rq-events-header-top">
          <div className="rq-events-title-wrap">
            <div className="rq-events-eyebrow">
              <span className="rq-events-beacon" />
              <span>Operational Intelligence · Official Records</span>
            </div>
            <h1 className="rq-events-title">Disaster Records &amp; Events</h1>
            <p className="rq-events-lede">
              Official provider-reported hazard events synchronized into RESQNET, strictly categorized by source freshness. Provider status tags reflect original provider reporting and do not constitute independent RESQNET verification.
            </p>
          </div>
          <div className="rq-events-header-meta">
            <div className="rq-events-status-card">
              <Icon name="activity" size={16} />
              <div className="rq-events-status-text">
                <strong>
                  {data.mode === "live" ? "Live Snapshot Sync" : "Showcase Environment"}
                </strong>
                <span>
                  {data.events.length} of {data.eventsTotal.toLocaleString()} records loaded
                  {newestEventTimestamp(data.events)
                    ? ` · Updated ${formatRelativeTime(
                        newestEventTimestamp(data.events),
                        Date.now(),
                      )}`
                    : ""}
                </span>
              </div>
            </div>
            <button
              type="button"
              className="rq-events-refresh-btn"
              onClick={data.refresh}
              disabled={data.eventsState === "loading"}
              title="Refresh disaster events snapshot"
            >
              <Icon
                name="refresh"
                size={13}
                className={
                  data.eventsState === "loading" ? "rq-events-spin" : undefined
                }
              />
              <span>Refresh</span>
            </button>
          </div>
        </div>
      </header>

      {offline || data.mode === "showcase" ? (
        <ConnectionPanel
          mode={data.mode}
          connection={data.connection}
          detail={data.connectionDetail}
          onRetry={data.refresh}
        />
      ) : null}

      {!offline && data.mode === "live" && (
        <>
          {/* 2. Ascend-Style 4-KPI Metric Strip */}
          <section
            className="rq-events-kpis"
            aria-label="Disaster intelligence metrics"
          >
            <div className="rq-events-kpi-card">
              <div className="rq-events-kpi-head">
                <span className="rq-events-kpi-label">Total Disaster Records</span>
                <Icon name="database" size={14} />
              </div>
              <div className="rq-events-kpi-metric">
                {data.eventsTotal.toLocaleString()}
              </div>
              <div className="rq-events-kpi-sub">
                <span>{data.events.length} in client snapshot</span>
                <span className="rq-events-kpi-tag rq-events-kpi-tag--info">
                  Ingested
                </span>
              </div>
            </div>

            <div className="rq-events-kpi-card">
              <div className="rq-events-kpi-head">
                <span className="rq-events-kpi-label">Active Freshness Window</span>
                <Icon name="activity" size={14} />
              </div>
              <div className="rq-events-kpi-metric rq-events-kpi-metric--highlight">
                {summary.current.toLocaleString()}
              </div>
              <div className="rq-events-kpi-sub">
                <span>Inside provider freshness window</span>
                <span className="rq-events-kpi-tag rq-events-kpi-tag--good">
                  Current
                </span>
              </div>
            </div>

            <div className="rq-events-kpi-card">
              <div className="rq-events-kpi-head">
                <span className="rq-events-kpi-label">Historical &amp; Stale</span>
                <Icon name="clock" size={14} />
              </div>
              <div className="rq-events-kpi-metric">
                {(summary.stale + summary.unknown).toLocaleString()}
              </div>
              <div className="rq-events-kpi-sub">
                <span>
                  {summary.stale} stale · {summary.unknown} unknown
                </span>
                <span className="rq-events-kpi-tag rq-events-kpi-tag--warn">
                  Archive
                </span>
              </div>
            </div>

            <div className="rq-events-kpi-card">
              <div className="rq-events-kpi-head">
                <span className="rq-events-kpi-label">Provider-Signalled Alerts</span>
                <Icon name="alert" size={14} />
              </div>
              <div className="rq-events-kpi-metric rq-events-kpi-metric--warn">
                {highSeverityCount.toLocaleString()}
              </div>
              <div className="rq-events-kpi-sub">
                <span>Official source severity flagged</span>
                <span className="rq-events-kpi-tag rq-events-kpi-tag--warn">
                  Severe
                </span>
              </div>
            </div>
          </section>

          {/* 3. Threat Distribution Strip */}
          {threatDistribution.length > 0 ? (
            <section
              className="rq-events-threat-strip"
              aria-label="Hazard category breakdown"
            >
              <div className="rq-events-threat-header">
                <span className="rq-events-threat-title">
                  Observed Hazard Distribution
                </span>
                <span className="rq-events-threat-note">
                  Loaded snapshot ({data.events.length} records)
                </span>
              </div>
              <div className="rq-events-threat-bar">
                {threatDistribution.map((item) => (
                  <div
                    key={item.hazard}
                    className="rq-events-threat-segment"
                    style={{ width: `${item.pct}%`, backgroundColor: item.color }}
                    title={`${item.label}: ${item.count} (${item.pct}%)`}
                  />
                ))}
              </div>
              <div className="rq-events-threat-legend">
                {threatDistribution.map((item) => (
                  <span key={item.hazard} className="rq-events-threat-pill">
                    <span
                      className="rq-events-threat-dot"
                      style={{ backgroundColor: item.color }}
                    />
                    <span>{item.label}</span>
                    <strong>{item.count}</strong>
                    <span style={{ opacity: 0.7 }}>({item.pct}%)</span>
                  </span>
                ))}
              </div>
            </section>
          ) : null}

          {/* 4. View Switcher Tabs (Ascend Segmented Control) */}
          <section
            className="rq-events-view-tabs"
            role="group"
            aria-label="Record freshness view"
          >
            {(Object.keys(VIEW_LABELS) as EventView[]).map((option) => (
              <button
                key={option}
                type="button"
                className={`rq-events-view-tab${view === option ? " is-active" : ""}`}
                aria-pressed={view === option}
                onClick={() => handleViewChange(option)}
              >
                <div className="rq-events-view-tab-top">
                  <span className="rq-events-view-tab-label">
                    {VIEW_LABELS[option]}
                  </span>
                  <span className="rq-events-view-tab-badge">
                    {viewCounts[option]}
                  </span>
                </div>
                <span className="rq-events-view-tab-note">
                  {VIEW_NOTES[option]}
                </span>
              </button>
            ))}
          </section>

          {/* 5. Search & Advanced Filter Deck */}
          <section
            className="rq-events-filter-deck"
            aria-label="Event search and filters"
          >
            <div className="rq-events-filter-row">
              <div className="rq-events-field rq-events-field--search">
                <label className="rq-events-field-label" htmlFor="event-search-input">
                  Search Loaded Records
                </label>
                <div className="rq-events-input-wrap">
                  <Icon name="search" size={15} />
                  <input
                    id="event-search-input"
                    type="search"
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                    placeholder="Search by title, location, provider, external ID…"
                    maxLength={80}
                    title="Search matches loaded fields only: title, location, provider, external ID, hazard, and provider status."
                  />
                  {search ? (
                    <button
                      type="button"
                      className="rq-events-search-clear"
                      onClick={() => setSearch("")}
                      aria-label="Clear search input"
                    >
                      ✕
                    </button>
                  ) : null}
                </div>
              </div>

              <div className="rq-events-field">
                <label
                  className="rq-events-field-label"
                  htmlFor="event-hazard-select"
                >
                  Hazard Type
                </label>
                <div className="rq-events-select-wrap">
                  <select
                    id="event-hazard-select"
                    value={hazard}
                    onChange={(event) => setHazard(event.target.value)}
                  >
                    <option value="">
                      All hazards (
                      {hazardFacet.reduce((sum, entry) => sum + entry.count, 0)})
                    </option>
                    {definitions.map((definition) => (
                      <option key={definition.id} value={definition.id}>
                        {definition.label} (
                        {hazardFacetById.get(definition.id) ?? 0})
                      </option>
                    ))}
                  </select>
                  <Icon
                    name="chevron"
                    size={12}
                    className="rq-events-select-chevron"
                  />
                </div>
              </div>

              <div className="rq-events-field">
                <label
                  className="rq-events-field-label"
                  htmlFor="event-provider-select"
                >
                  Data Provider
                </label>
                <div className="rq-events-select-wrap">
                  <select
                    id="event-provider-select"
                    value={providerId}
                    onChange={(event) => setProviderId(event.target.value)}
                  >
                    <option value="">
                      All providers (
                      {providerFacet.reduce(
                        (sum, entry) => sum + entry.count,
                        0,
                      )})
                    </option>
                    {providerOptions.map((provider) => (
                      <option key={provider.id} value={provider.id}>
                        {provider.name} ({providerFacetById.get(provider.id) ?? 0}
                        )
                      </option>
                    ))}
                  </select>
                  <Icon
                    name="chevron"
                    size={12}
                    className="rq-events-select-chevron"
                  />
                </div>
              </div>

              <div className="rq-events-field">
                <label
                  className="rq-events-field-label"
                  htmlFor="event-freshness-select"
                >
                  Freshness
                </label>
                <div className="rq-events-select-wrap">
                  <select
                    id="event-freshness-select"
                    value={freshness}
                    onChange={(event) =>
                      setFreshness(event.target.value as EventFreshness | "all")
                    }
                  >
                    <option value="all">
                      All in this view ({freshnessCounts.total})
                    </option>
                    <option value="current">
                      Current ({freshnessCounts.current})
                    </option>
                    <option value="stale">
                      Stale ({freshnessCounts.stale})
                    </option>
                    <option value="unknown">
                      Unknown ({freshnessCounts.unknown})
                    </option>
                  </select>
                  <Icon
                    name="chevron"
                    size={12}
                    className="rq-events-select-chevron"
                  />
                </div>
              </div>

              <div className="rq-events-field">
                <label className="rq-events-field-label" htmlFor="event-sort-select">
                  Sort Order
                </label>
                <div className="rq-events-select-wrap">
                  <select
                    id="event-sort-select"
                    value={sort}
                    onChange={(event) => setSort(event.target.value as EventSort)}
                  >
                    <option value="occurrence_desc">Newest event time</option>
                    <option value="occurrence_asc">Oldest event time</option>
                    <option value="updated_desc">Recently updated</option>
                    <option value="updated_asc">Least recently updated</option>
                  </select>
                  <Icon
                    name="chevron"
                    size={12}
                    className="rq-events-select-chevron"
                  />
                </div>
              </div>

              <label className="rq-events-check">
                <input
                  type="checkbox"
                  checked={significantOnly}
                  onChange={(event) => setSignificantOnly(event.target.checked)}
                />
                <span>Severe alerts only</span>
              </label>
            </div>

            {activeFilterList.length > 0 ? (
              <div className="rq-events-active-filters">
                <span className="rq-events-active-label">Active Filters:</span>
                {activeFilterList.map((tag) => (
                  <span key={tag.key} className="rq-events-filter-tag">
                    <span>{tag.label}</span>
                    <button
                      type="button"
                      onClick={tag.onRemove}
                      aria-label={`Remove filter ${tag.label}`}
                    >
                      ×
                    </button>
                  </span>
                ))}
                <button
                  type="button"
                  className="rq-events-clear-all"
                  onClick={clearFilters}
                >
                  Clear all filters
                </button>
              </div>
            ) : null}
          </section>

          {data.eventsState === "error" && data.events.length > 0 ? (
            <StatePanel
              kind="error"
              compact
              title="The latest refresh failed"
              message={
                data.eventsError ?? "The event list could not be refreshed."
              }
              detail="The table below is the last successfully loaded snapshot."
              action={
                <button
                  type="button"
                  className="rq-button"
                  onClick={data.refresh}
                >
                  Retry
                </button>
              }
            />
          ) : null}

          {loading ? (
            <div className="rq-events-workspace">
              <div className="rq-events-feed">
                <div className="rq-skeleton rq-skeleton--row" />
                <div className="rq-skeleton rq-skeleton--row" />
                <div className="rq-skeleton rq-skeleton--row" />
                <div className="rq-skeleton rq-skeleton--row" />
              </div>
              <div className="rq-events-detail-pane">
                <div className="rq-skeleton rq-skeleton--row" />
              </div>
            </div>
          ) : null}

          {failed ? (
            <StatePanel
              kind="error"
              title="Events are unavailable"
              message={data.eventsError ?? "The event list request failed."}
              detail="No sample events are substituted. Retry after checking the backend."
              action={
                <button
                  type="button"
                  className="rq-button"
                  onClick={data.refresh}
                >
                  Retry data load
                </button>
              }
            />
          ) : null}

          {!loading && !failed && (
            <div className="rq-events-workspace">
              {/* Left Column: Records Feed & Table */}
              <section
                className="rq-events-feed"
                aria-label="Disaster record results"
              >
                <div className="rq-events-feed-header">
                  <div className="rq-events-feed-title-wrap">
                    <h2 className="rq-events-feed-title">
                      {data.eventsTotal === 0
                        ? "No events ingested"
                        : `${filtered.length} matching record${
                            filtered.length === 1 ? "" : "s"
                          }`}
                    </h2>
                    <span className="rq-events-feed-range">
                      {data.eventsTotal === 0
                        ? "Database reachable but empty"
                        : `${VIEW_LABELS[view]} view · Showing ${pageData.from}–${pageData.to} of ${pageData.total}`}
                    </span>
                  </div>
                  <span className="rq-events-feed-badge">
                    {data.eventsTotal.toLocaleString()} total in database
                  </span>
                </div>

                {data.eventsTotal === 0 ? (
                  <StatePanel
                    kind="empty"
                    title="No official events have been ingested"
                    message="This is not evidence that no hazards exist. Run the Phase 1B ingestion command with a provider that reports data."
                    detail="python -m app.ingestion.cli --provider all --database-url <migrated database>"
                  />
                ) : viewEmpty ? (
                  <StatePanel
                    kind="empty"
                    title={`No ${VIEW_LABELS[view].toLowerCase()} records`}
                    message={
                      view === "current"
                        ? `This snapshot holds ${summary.stale} stale and ${summary.unknown} unknown-freshness records. They are not relabelled as current.`
                        : "This snapshot holds no stale or unknown-freshness records."
                    }
                    action={
                      <button
                        type="button"
                        className="rq-button"
                        onClick={() => handleViewChange("all")}
                      >
                        Show all records
                      </button>
                    }
                  />
                ) : pageData.items.length === 0 ? (
                  <StatePanel
                    kind="empty"
                    title="No events match these filters"
                    message={`The ${VIEW_LABELS[view].toLowerCase()} view has records, but none match the active filters. Counts on each filter show what is available.`}
                    action={
                      <button
                        type="button"
                        className="rq-button"
                        onClick={clearFilters}
                      >
                        Clear filters
                      </button>
                    }
                  />
                ) : (
                  <>
                    <div className="rq-events-list">
                      {pageData.items.map((event) => (
                        <EventRow
                          key={event.id}
                          event={event}
                          selected={event.id === selectedId}
                          onSelect={selectEvent}
                        />
                      ))}
                    </div>

                    {/* Pagination Controls */}
                    <nav
                      className="rq-events-pager"
                      aria-label="Event records pagination"
                    >
                      <span className="rq-events-pager-info" aria-live="polite">
                        Page {pageData.page} of {pageData.pageCount} (
                        {pageData.total} records)
                      </span>
                      <div className="rq-events-pager-controls">
                        <button
                          type="button"
                          className="rq-events-pager-btn"
                          onClick={() =>
                            setPage((current) => Math.max(1, current - 1))
                          }
                          disabled={pageData.page <= 1}
                        >
                          <Icon name="chevron" size={12} style={{ transform: "rotate(90deg)" }} />
                          <span>Previous</span>
                        </button>
                        <button
                          type="button"
                          className="rq-events-pager-btn"
                          onClick={() =>
                            setPage((current) =>
                              Math.min(pageData.pageCount, current + 1),
                            )
                          }
                          disabled={pageData.page >= pageData.pageCount}
                        >
                          <span>Next</span>
                          <Icon name="chevron" size={12} style={{ transform: "rotate(-90deg)" }} />
                        </button>
                      </div>
                    </nav>
                  </>
                )}
              </section>

              {/* Right Column: Event Detail Inspector */}
              <aside className="rq-events-detail-pane" ref={detailRef}>
                {selectedEvent ? (
                  <EventDetail
                    event={selectedEvent}
                    onClose={() => selectEvent(null)}
                    detailState={detail.state}
                    detailError={detail.error}
                    onRetry={detail.retry}
                    onNavigate={onNavigate}
                  />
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
                      title="Loading selected event"
                      message="Reading this record from the backend. The rest of the loaded snapshot stays available."
                    />
                  )
                ) : (
                  <div className="rq-events-detail-placeholder">
                    <Icon name="pin" size={28} />
                    <h3>Select an Event Record</h3>
                    <p>
                      Choose an event row to inspect its provider record, precise coordinates, timeline, source links, and impact metrics.
                    </p>
                    <p style={{ color: "var(--rq-text-faint)", fontSize: "0.72rem" }}>
                      Source freshness describes the original provider timestamp. It does not independently verify the event or constitute a RESQNET risk score.
                    </p>
                  </div>
                )}
              </aside>
            </div>
          )}

          <p className="rq-page-footnote" style={{ marginTop: "32px" }}>
            Loaded {data.events.length.toLocaleString()} of{" "}
            {data.eventsTotal.toLocaleString()} records · {summary.current} current
            · {summary.stale} stale · {summary.unknown} unknown
            {newestEventTimestamp(data.events)
              ? ` · newest provider update ${formatRelativeTime(
                  newestEventTimestamp(data.events),
                  Date.now(),
                )}`
              : ""}
            . Provider severity is not a RESQNET risk score, and an official disaster event is not a verified citizen incident.
          </p>
        </>
      )}
    </div>
  );
}
