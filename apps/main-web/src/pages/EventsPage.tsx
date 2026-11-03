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

const VIEW_LABELS: Record<EventView, string> = {
  current: "Current",
  stale: "Stale & Historical",
  all: "All records",
};

const VIEW_NOTES: Record<EventView, string> = {
  current: "Provider timestamp inside the freshness window.",
  stale:
    "Stale and unknown-freshness records. These are historical, not evidence of inactivity.",
  all: "Every loaded record; freshness is shown on each row.",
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

  const selectedFallback = data.events.find((event) => event.id === selectedId);
  const selectedEvent = detail.event ?? selectedFallback ?? null;
  const offline = data.connection === "offline";
  const loading = data.eventsState === "loading" && data.events.length === 0;
  const failed = data.eventsState === "error" && data.events.length === 0;
  const filtersActive =
    Boolean(search.trim()) ||
    Boolean(hazard) ||
    Boolean(providerId) ||
    freshness !== "all" ||
    significantOnly;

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

  return (
    <div className="rq-page rq-page--events">
      <header className="rq-page-head">
        <div>
          <p className="rq-eyebrow">MONITORING &amp; INTELLIGENCE</p>
          <h1>Disaster Events</h1>
          <p className="rq-lede">
            Provider records loaded into RESQNET, separated by freshness. A
            provider status such as “ongoing” or “open” is shown as supplied and
            is never converted into a RESQNET activity claim.
          </p>
        </div>
        {data.mode === "live" ? (
          <div className="rq-page-scope">
            <Icon name="activity" size={15} />
            <span>
              Snapshot · {data.events.length} of{" "}
              {data.eventsTotal.toLocaleString()} loaded
            </span>
          </div>
        ) : null}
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
          <section
            className="rq-view-tabs"
            role="group"
            aria-label="Record freshness view"
          >
            {(Object.keys(VIEW_LABELS) as EventView[]).map((option) => (
              <button
                key={option}
                type="button"
                className={`rq-view-tab${view === option ? " is-active" : ""}`}
                aria-pressed={view === option}
                onClick={() => handleViewChange(option)}
              >
                <span className="rq-view-tab-label">{VIEW_LABELS[option]}</span>
                <span className="rq-view-tab-main">
                  <strong>{viewCounts[option]}</strong>
                  <span>{VIEW_NOTES[option]}</span>
                </span>
              </button>
            ))}
          </section>

          <p className="rq-snapshot-note" id="event-search-scope">
            Search and filters run over the loaded snapshot only:{" "}
            {data.events.length.toLocaleString()} of{" "}
            {data.eventsTotal.toLocaleString()} records. This is not a global or
            provider-archive search.
          </p>

          <section className="rq-filter-bar" aria-label="Event filters">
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
                  aria-describedby="event-search-scope"
                  title="Search matches loaded fields only: title, location, provider, external ID, hazard, and provider status. It never queries a backend full-text index."
                />
              </span>
            </label>

            <label className="rq-field">
              <span className="rq-field-label">Hazard</span>
              <select value={hazard} onChange={(event) => setHazard(event.target.value)}>
                <option value="">
                  All hazards ({hazardFacet.reduce((sum, entry) => sum + entry.count, 0)})
                </option>
                {definitions.map((definition) => (
                  <option key={definition.id} value={definition.id}>
                    {definition.label} ({hazardFacetById.get(definition.id) ?? 0})
                  </option>
                ))}
              </select>
            </label>

            <label className="rq-field">
              <span className="rq-field-label">Provider</span>
              <select
                value={providerId}
                onChange={(event) => setProviderId(event.target.value)}
              >
                <option value="">
                  All providers ({providerFacet.reduce((sum, entry) => sum + entry.count, 0)})
                </option>
                {providerOptions.map((provider) => (
                  <option key={provider.id} value={provider.id}>
                    {provider.name} ({providerFacetById.get(provider.id) ?? 0})
                  </option>
                ))}
              </select>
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
                  All in this view ({freshnessCounts.total})
                </option>
                <option value="current">
                  Current ({freshnessCounts.current})
                </option>
                <option value="stale">Stale ({freshnessCounts.stale})</option>
                <option value="unknown">
                  Unknown ({freshnessCounts.unknown})
                </option>
              </select>
            </label>

            <label className="rq-field">
              <span className="rq-field-label">Sort</span>
              <select
                value={sort}
                onChange={(event) => setSort(event.target.value as EventSort)}
              >
                <option value="occurrence_desc">Newest event time</option>
                <option value="occurrence_asc">Oldest event time</option>
                <option value="updated_desc">Recently updated</option>
                <option value="updated_asc">Least recently updated</option>
              </select>
            </label>

            <label className="rq-check">
              <input
                type="checkbox"
                checked={significantOnly}
                onChange={(event) => setSignificantOnly(event.target.checked)}
              />
              <span>Provider severity only</span>
            </label>

            {filtersActive ? (
              <button type="button" className="rq-text-button" onClick={clearFilters}>
                Clear filters
              </button>
            ) : null}
          </section>

          {data.eventsState === "error" && data.events.length > 0 ? (
            <StatePanel
              kind="error"
              compact
              title="The latest refresh failed"
              message={data.eventsError ?? "The event list could not be refreshed."}
              detail="The table below is the last successfully loaded snapshot."
              action={
                <button type="button" className="rq-button" onClick={data.refresh}>
                  Retry
                </button>
              }
            />
          ) : null}

          {loading ? (
            <div className="rq-explore">
              <div className="rq-panel">
                <div className="rq-skeleton rq-skeleton--row" />
                <div className="rq-skeleton rq-skeleton--row" />
                <div className="rq-skeleton rq-skeleton--row" />
                <div className="rq-skeleton rq-skeleton--row" />
              </div>
              <div className="rq-panel">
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
                <button type="button" className="rq-button" onClick={data.refresh}>
                  Retry data load
                </button>
              }
            />
          ) : null}

          {!loading && !failed && (
            <div className="rq-explore">
              <section className="rq-panel rq-explore-list" aria-label="Event results">
                <div className="rq-panel-head">
                  <div>
                    <h2>
                      {data.eventsTotal === 0
                        ? "No events ingested"
                        : `${filtered.length} matching record${
                            filtered.length === 1 ? "" : "s"
                          }`}
                    </h2>
                    <p className="rq-panel-sub">
                      {data.eventsTotal === 0
                        ? "The database is reachable but empty."
                        : `${VIEW_LABELS[view]} view${
                            freshness !== "all"
                              ? ` · ${freshness} freshness`
                              : ""
                          } · showing ${pageData.from}–${pageData.to} of ${
                            pageData.total
                          }`}
                    </p>
                  </div>
                  <span className="rq-count-pill">
                    {data.eventsTotal.toLocaleString()} total records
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
                        />
                      ))}
                    </div>
                    <nav className="rq-pager" aria-label="Event pages">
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
                  <EventDetail
                    event={selectedEvent}
                    onClose={() => selectEvent(null)}
                    detailState={detail.state}
                    detailError={detail.error}
                    onRetry={detail.retry}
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
                  <div className="rq-detail-placeholder">
                    <Icon name="pin" size={22} />
                    <h2>Select an event</h2>
                    <p>
                      Choose a row to inspect its provider record, timestamps,
                      source links, attribution, and available severity.
                    </p>
                    <p className="rq-muted-note">
                      Freshness describes the provider timestamp. It does not
                      verify the event or make it a RESQNET risk assessment.
                    </p>
                  </div>
                )}
              </aside>
            </div>
          )}

          <p className="rq-page-footnote">
            Loaded {data.events.length.toLocaleString()} of{" "}
            {data.eventsTotal.toLocaleString()} records · {summary.current} current
            · {summary.stale} stale · {summary.unknown} unknown
            {newestEventTimestamp(data.events)
              ? ` · newest provider update ${formatRelativeTime(
                  newestEventTimestamp(data.events),
                  Date.now(),
                )}`
              : ""}
            . Provider severity is not a RESQNET risk score, and a source event
            is not a verified citizen incident.
          </p>
        </>
      )}
    </div>
  );
}
