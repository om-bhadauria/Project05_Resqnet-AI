import { useMemo } from "react";

import {
  SEVERITY_BANDS,
  eventTime,
  eventTimeMs,
  formatProviderName,
  freshnessSummary,
  hasActiveFilters,
  primaryProviderName,
  primarySource,
  severityFor,
} from "../disasterEvents";
import type { EventFilters, FilterOptions } from "../disasterEvents";
import { displayLabel } from "../rescueState";
import { formatTime } from "../format";
import type { DataSource, DisasterEvent } from "../types";
import { Icon } from "./Icon";

export interface GlobalEventFeedProps {
  allEvents: DisasterEvent[];
  filteredEvents: DisasterEvent[];
  options: FilterOptions;
  filters: EventFilters;
  state: "idle" | "loading" | "loaded" | "error";
  error: string | null;
  warning: string | null;
  total: number;
  loadedAt: string | null;
  selectedEventId: string | null;
  visibleCount: number;
  sources?: DataSource[];
  onFiltersChange: (filters: EventFilters) => void;
  onResetFilters: () => void;
  onRefresh: () => void;
  onSelectEvent: (event: DisasterEvent) => void;
  onLoadMore: () => void;
  onInspectOnMap?: (event: DisasterEvent) => void;
}

function locationText(event: DisasterEvent): string {
  const label = event.location.label;
  if (label) return label;
  if (event.location.latitude !== null && event.location.longitude !== null) {
    return `${event.location.latitude.toFixed(3)}, ${event.location.longitude.toFixed(3)}`;
  }
  return "Location not provided";
}

function coordinatesText(event: DisasterEvent): string {
  if (event.location.latitude === null || event.location.longitude === null) {
    return "Coordinates not provided";
  }
  return `${event.location.latitude.toFixed(4)}, ${event.location.longitude.toFixed(4)}`;
}

function timeText(event: DisasterEvent): string {
  const value = eventTime(event);
  if (!value) return "Time unavailable";
  return formatTime(value);
}

function safeLoadedAt(value: string | null): string {
  if (!value) return "not recorded";
  if (Number.isNaN(Date.parse(value))) return "not recorded";
  return formatTime(value);
}

function getDatePreset(days: number): { from: string; to: string } {
  const now = new Date();
  const past = new Date(now.getTime() - days * 24 * 60 * 60 * 1000);
  return {
    from: past.toISOString().slice(0, 10),
    to: now.toISOString().slice(0, 10),
  };
}

export function GlobalEventFeed({
  allEvents,
  filteredEvents,
  options,
  filters,
  state,
  error,
  warning,
  total,
  loadedAt,
  selectedEventId,
  visibleCount,
  sources = [],
  onFiltersChange,
  onResetFilters,
  onRefresh,
  onSelectEvent,
  onLoadMore,
  onInspectOnMap,
}: GlobalEventFeedProps) {
  const active = hasActiveFilters(filters);
  const visible = filteredEvents.slice(0, visibleCount);
  const remaining = Math.max(0, filteredEvents.length - visible.length);
  const loading = state === "loading";

  const freshness = useMemo(() => freshnessSummary(allEvents), [allEvents]);

  const range = useMemo(() => {
    let earliest: number | null = null;
    let latest: number | null = null;
    for (const event of allEvents) {
      const time = eventTimeMs(event);
      if (time === null) continue;
      if (earliest === null || time < earliest) earliest = time;
      if (latest === null || time > latest) latest = time;
    }
    if (earliest === null || latest === null) return null;
    return {
      earliest: new Date(earliest).toISOString().slice(0, 10),
      latest: new Date(latest).toISOString().slice(0, 10),
    };
  }, [allEvents]);

  function update<K extends keyof EventFilters>(key: K, value: EventFilters[K]) {
    onFiltersChange({ ...filters, [key]: value });
  }

  function applyPreset(days: number | null) {
    if (days === null) {
      onFiltersChange({ ...filters, from: "", to: "" });
    } else {
      const preset = getDatePreset(days);
      onFiltersChange({ ...filters, from: preset.from, to: preset.to });
    }
  }

  const activePreset = useMemo(() => {
    if (!filters.from && !filters.to) return "all";
    const p1 = getDatePreset(1);
    if (filters.from === p1.from && filters.to === p1.to) return "24h";
    const p7 = getDatePreset(7);
    if (filters.from === p7.from && filters.to === p7.to) return "7d";
    const p30 = getDatePreset(30);
    if (filters.from === p30.from && filters.to === p30.to) return "30d";
    return "custom";
  }, [filters.from, filters.to]);

  const activeFilterCount = useMemo(() => {
    let count = 0;
    if (filters.provider !== "all") count++;
    if (filters.hazard !== "all") count++;
    if (filters.severity !== "all") count++;
    if (filters.from || filters.to) count++;
    if (filters.query.trim()) count++;
    return count;
  }, [filters]);

  return (
    <section
      className="surface global-feed discovery-workspace"
      id="official-feed"
      aria-label="Global Official Disaster Intelligence & Discovery"
    >
      {/* ---------------------------------------------------------------- */}
      {/* Region A: Intelligence Header & Provider Health                   */}
      {/* ---------------------------------------------------------------- */}
      <header className="discovery-header">
        <div className="discovery-title-block">
          <div className="discovery-eyebrow-row">
            <span className="eyebrow">
              <Icon name="radio" size={13} /> GLOBAL EVENT INTELLIGENCE
            </span>
            <span className="pulse-beacon" />
            <span className="discovery-badge">MULTI-SOURCE DISCOVERY</span>
          </div>
          <h2>Multi-Source Disaster Event Discovery</h2>
          <p className="module-lede">
            Real-time public hazard observations and automated alerts ingested
            from global monitoring networks (GDACS, USGS, and NASA EONET). Each
            event maintains source attribution and original external references.
          </p>
        </div>

        <div className="discovery-telemetry-hud">
          <div className="discovery-telemetry-metrics">
            <div className="telemetry-stat" title="Total official events loaded from API">
              <span className="stat-label">Events Loaded</span>
              <strong className="stat-value">
                {allEvents.length} <small>/ {total || allEvents.length}</small>
              </strong>
            </div>

            <div className="telemetry-stat" title="Freshness of loaded event records">
              <span className="stat-label">Data Freshness</span>
              <div className="freshness-mini-bar">
                <span className="chip-current" title={`${freshness.current} current`}>
                  {freshness.current} current
                </span>
                {freshness.stale > 0 && (
                  <span className="chip-stale" title={`${freshness.stale} stale`}>
                    {freshness.stale} stale
                  </span>
                )}
                {freshness.unknown > 0 && (
                  <span className="chip-unknown" title={`${freshness.unknown} unrecorded freshness`}>
                    {freshness.unknown} unrecorded
                  </span>
                )}
              </div>
            </div>

            <div className="telemetry-stat" title="Active provider integrations">
              <span className="stat-label">Providers</span>
              <div className="provider-indicator-pills">
                {options.providers.map((p) => (
                  <span key={p.id} className="provider-pill-badge" title={`${p.name}: ${p.count} events`}>
                    <span className="provider-dot" />
                    {formatProviderName(p.name)} <strong>{p.count}</strong>
                  </span>
                ))}
              </div>
            </div>
          </div>

          <div className="discovery-action-bar">
            <span className="discovery-refresh-time" title={loadedAt ?? undefined}>
              Refreshed {safeLoadedAt(loadedAt)}
            </span>
            <button
              type="button"
              className="icon-text-button discovery-refresh-btn"
              onClick={onRefresh}
              disabled={loading}
              title="Poll latest provider events from backend"
            >
              <Icon name="refresh" size={13} className={loading ? "spin" : ""} />
              <span>{loading ? "Refreshing…" : "Refresh Feed"}</span>
            </button>
          </div>
        </div>
      </header>

      {/* ---------------------------------------------------------------- */}
      {/* Region B & C: Search & Structured Filter Workspace               */}
      {/* ---------------------------------------------------------------- */}
      <div className="discovery-filter-workbench" aria-label="Event Search and Structured Filters">
        {/* Search Bar Row */}
        <div className="discovery-search-row">
          <div className="search-input-wrapper">
            <Icon name="search" size={15} className="search-icon" />
            <input
              type="search"
              className="discovery-search-input"
              value={filters.query}
              placeholder="Search by event title, location, country, hazard, provider, or external ID…"
              onChange={(e) => update("query", e.target.value)}
              aria-label="Search official disaster events"
            />
            {filters.query && (
              <button
                type="button"
                className="clear-search-btn"
                onClick={() => update("query", "")}
                title="Clear search query"
                aria-label="Clear search"
              >
                <Icon name="close" size={12} />
              </button>
            )}
          </div>

          {/* Quick preset search tags */}
          <div className="quick-search-presets" aria-label="Suggested search tags">
            <span className="preset-label">Quick:</span>
            {["Earthquake", "Flood", "Storm", "Wildfire", "Cyclone"].map((tag) => (
              <button
                type="button"
                key={tag}
                className={
                  "quick-tag" +
                  (filters.query.toLowerCase().includes(tag.toLowerCase())
                    ? " active"
                    : "")
                }
                onClick={() =>
                  update(
                    "query",
                    filters.query.toLowerCase().includes(tag.toLowerCase())
                      ? ""
                      : tag,
                  )
                }
              >
                {tag}
              </button>
            ))}
          </div>
        </div>

        {/* Structured Filter Controls Bar */}
        <div className="structured-filter-bar">
          {/* 1. Hazard Category Filter */}
          <div className="filter-group">
            <label htmlFor="filter-hazard" className="filter-group-label">
              <Icon name="alert" size={12} />
              <span>Hazard</span>
            </label>
            <select
              id="filter-hazard"
              className="filter-select"
              value={filters.hazard}
              onChange={(e) => update("hazard", e.target.value)}
            >
              <option value="all">All Hazards ({allEvents.length})</option>
              {options.hazards.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.label} ({h.count})
                </option>
              ))}
            </select>
          </div>

          {/* 2. Severity Band Filter */}
          <div className="filter-group">
            <label htmlFor="filter-severity" className="filter-group-label">
              <Icon name="shield" size={12} />
              <span>Severity</span>
            </label>
            <select
              id="filter-severity"
              className="filter-select"
              value={filters.severity}
              onChange={(e) => update("severity", e.target.value)}
            >
              <option value="all">All Severity Bands</option>
              {SEVERITY_BANDS.map((band) => (
                <option key={band.id} value={band.id}>
                  {band.label}
                </option>
              ))}
            </select>
          </div>

          {/* 3. Provider Filter */}
          <div className="filter-group">
            <label htmlFor="filter-provider" className="filter-group-label">
              <Icon name="radio" size={12} />
              <span>Provider</span>
            </label>
            <select
              id="filter-provider"
              className="filter-select"
              value={filters.provider}
              onChange={(e) => update("provider", e.target.value)}
            >
              <option value="all">All Providers ({allEvents.length})</option>
              {options.providers.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.count})
                </option>
              ))}
            </select>
          </div>

          {/* 4. Time Range Presets */}
          <div className="filter-group date-preset-group">
            <span className="filter-group-label">
              <Icon name="clock" size={12} />
              <span>Timeframe</span>
            </span>
            <div className="time-preset-pills" role="radiogroup" aria-label="Timeframe presets">
              <button
                type="button"
                className={"time-pill" + (activePreset === "all" ? " active" : "")}
                onClick={() => applyPreset(null)}
              >
                All
              </button>
              <button
                type="button"
                className={"time-pill" + (activePreset === "24h" ? " active" : "")}
                onClick={() => applyPreset(1)}
              >
                24h
              </button>
              <button
                type="button"
                className={"time-pill" + (activePreset === "7d" ? " active" : "")}
                onClick={() => applyPreset(7)}
              >
                7d
              </button>
              <button
                type="button"
                className={"time-pill" + (activePreset === "30d" ? " active" : "")}
                onClick={() => applyPreset(30)}
              >
                30d
              </button>
            </div>
          </div>

          {/* 5. Custom Date Range Inputs */}
          <div className="filter-group date-inputs-group">
            <label className="date-input-label">
              <span>From (UTC)</span>
              <input
                type="date"
                className="filter-date-input"
                value={filters.from}
                onChange={(e) => update("from", e.target.value)}
              />
            </label>
            <label className="date-input-label">
              <span>To (UTC)</span>
              <input
                type="date"
                className="filter-date-input"
                value={filters.to}
                onChange={(e) => update("to", e.target.value)}
              />
            </label>
          </div>

          {/* Reset Action */}
          <div className="filter-reset-wrapper">
            <button
              type="button"
              className="discovery-clear-btn"
              onClick={onResetFilters}
              disabled={!active}
              title="Reset all search queries and filters"
            >
              <Icon name="close" size={12} />
              <span>Reset</span>
            </button>
          </div>
        </div>

        {/* Active Filters Pill Bar & Results Counter */}
        <div className="discovery-status-strip">
          <div className="results-counter">
            <strong>{filteredEvents.length}</strong> matching of{" "}
            <strong>{allEvents.length}</strong> loaded events
            {active && (
              <span className="active-filters-count">
                ({activeFilterCount} filter{activeFilterCount > 1 ? "s" : ""} active)
              </span>
            )}
          </div>

          {/* Removable Active Filter Badges */}
          {active && (
            <div className="active-filter-chips" aria-label="Removable active filters">
              {filters.provider !== "all" && (
                <span className="active-chip">
                  Provider: {formatProviderName(options.providers.find((p) => p.id === filters.provider)?.name ?? filters.provider)}
                  <button type="button" onClick={() => update("provider", "all")} aria-label="Remove provider filter">
                    <Icon name="close" size={10} />
                  </button>
                </span>
              )}
              {filters.hazard !== "all" && (
                <span className="active-chip">
                  Hazard: {options.hazards.find((h) => h.id === filters.hazard)?.label ?? filters.hazard}
                  <button type="button" onClick={() => update("hazard", "all")} aria-label="Remove hazard filter">
                    <Icon name="close" size={10} />
                  </button>
                </span>
              )}
              {filters.severity !== "all" && (
                <span className="active-chip">
                  Severity: {SEVERITY_BANDS.find((b) => b.id === filters.severity)?.label ?? filters.severity}
                  <button type="button" onClick={() => update("severity", "all")} aria-label="Remove severity filter">
                    <Icon name="close" size={10} />
                  </button>
                </span>
              )}
              {(filters.from || filters.to) && (
                <span className="active-chip">
                  Dates: {filters.from || "start"} → {filters.to || "latest"}
                  <button type="button" onClick={() => onFiltersChange({ ...filters, from: "", to: "" })} aria-label="Remove date range filter">
                    <Icon name="close" size={10} />
                  </button>
                </span>
              )}
              {filters.query.trim() && (
                <span className="active-chip">
                  "{filters.query}"
                  <button type="button" onClick={() => update("query", "")} aria-label="Remove query text filter">
                    <Icon name="close" size={10} />
                  </button>
                </span>
              )}
            </div>
          )}

          {range && (
            <span className="feed-range-caption">
              Date Span: {range.earliest} → {range.latest} UTC
            </span>
          )}
        </div>
      </div>

      {/* ---------------------------------------------------------------- */}
      {/* Inline Warnings & Error Feedback                                 */}
      {/* ---------------------------------------------------------------- */}
      {warning && (
        <div className="inline-notice warning" role="status">
          <Icon name="warning" size={15} />
          <span>{warning}</span>
        </div>
      )}

      {error && allEvents.length > 0 && (
        <div className="inline-notice error" role="alert">
          <Icon name="warning" size={15} />
          <span>{error} Showing last cached provider records.</span>
          <button type="button" className="retry-action-btn" onClick={onRefresh}>
            Retry Feed
          </button>
        </div>
      )}

      {/* ---------------------------------------------------------------- */}
      {/* Region D: Event Intelligence Cards Grid                          */}
      {/* ---------------------------------------------------------------- */}
      {state === "loading" && allEvents.length === 0 ? (
        <div className="discovery-empty-state loading" role="status">
          <span className="spinner" />
          <div className="empty-message-block">
            <strong>Ingesting official disaster telemetry…</strong>
            <span>
              Querying live `/events` pages across configured providers. No mock
              events or fabricated coordinates are created.
            </span>
          </div>
        </div>
      ) : error && allEvents.length === 0 ? (
        <div className="discovery-empty-state error" role="alert">
          <Icon name="warning" size={24} />
          <div className="empty-message-block">
            <strong>Official disaster event feed unavailable</strong>
            <span>{error}</span>
          </div>
          <button type="button" className="icon-text-button retry-btn" onClick={onRefresh}>
            <Icon name="refresh" size={14} /> Retry Event Feed
          </button>
        </div>
      ) : filteredEvents.length === 0 ? (
        <div className="discovery-empty-state empty" role="status">
          <Icon name="search" size={24} />
          <div className="empty-message-block">
            <strong>No official events match active criteria</strong>
            <span>
              {allEvents.length === 0
                ? "The event API returned zero records for this environment."
                : "Widen your search query or reset the filters. Records are not artificially generated."}
            </span>
          </div>
          {active && (
            <button type="button" className="icon-text-button reset-filter-btn" onClick={onResetFilters}>
              <Icon name="close" size={13} /> Clear Active Filters
            </button>
          )}
        </div>
      ) : (
        <div className="discovery-grid-wrapper">
          <ol className="event-intel-grid" aria-label="Official disaster events list">
            {visible.map((event) => {
              const severity = severityFor(event);
              const source = primarySource(event);
              const duplicate = event.duplicate;
              const duplicateNoted =
                duplicate && duplicate.status && duplicate.status !== "none";
              const isSelected = event.id === selectedEventId;
              const hasCoords =
                event.location.latitude !== null && event.location.longitude !== null;

              return (
                <li key={event.id} className="event-intel-item">
                  <article
                    className={
                      "event-intel-card sev-tone-" +
                      severity.band +
                      (isSelected ? " selected" : "")
                    }
                  >
                    {/* Visual tone bar */}
                    <div className={"card-tone-bar sev-" + severity.band} />

                    {/* Card Top Badges Row */}
                    <div className="card-top-row">
                      <div className="card-badge-cluster">
                        <span className={"sev-chip " + severity.band} title={severity.basis}>
                          {severity.label}
                        </span>
                        <span className="provider-tag" title={primaryProviderName(event)}>
                          {formatProviderName(primaryProviderName(event))}
                        </span>
                      </div>

                      <div className="card-status-cluster">
                        <span
                          className={"freshness-chip " + event.freshness}
                          title={`Freshness: ${event.freshness}`}
                        >
                          {displayLabel(event.freshness)}
                        </span>
                        {duplicateNoted && (
                          <span
                            className="state-chip duplicate"
                            title={`Duplicate: ${duplicate?.status}`}
                          >
                            DUP
                          </span>
                        )}
                      </div>
                    </div>

                    {/* Event Title */}
                    <h3 className="card-event-title" title={event.title}>
                      {event.title}
                    </h3>

                    {/* Location Row */}
                    <div className="card-location-row" title={locationText(event)}>
                      <Icon name="location" size={13} className="loc-icon" />
                      <span className="loc-text">{locationText(event)}</span>
                    </div>

                    {/* Metadata Telemetry Grid */}
                    <div className="card-telemetry-meta">
                      <div className="meta-pair" title="Hazard category">
                        <span className="meta-key">Hazard</span>
                        <span className="meta-val hazard-val">{event.hazard_label || event.hazard}</span>
                      </div>
                      <div className="meta-pair" title="Time of occurrence or first detection">
                        <span className="meta-key">Timestamp</span>
                        <span className="meta-val">{timeText(event)}</span>
                      </div>
                      <div className="meta-pair" title="WGS84 Coordinates">
                        <span className="meta-key">WGS84</span>
                        <span className="meta-val mono">{coordinatesText(event)}</span>
                      </div>
                      <div className="meta-pair" title="Original External Event ID">
                        <span className="meta-key">External ID</span>
                        <span className="meta-val mono">{source?.external_event_id ?? "—"}</span>
                      </div>
                    </div>

                    {/* Interactive Actions Footer */}
                    <div className="card-action-footer">
                      {hasCoords && onInspectOnMap && (
                        <button
                          type="button"
                          className="card-inspect-map-btn"
                          onClick={() => {
                            onInspectOnMap(event);
                          }}
                          title="Locate and focus this event on the Command Map"
                        >
                          <Icon name="map" size={13} />
                          <span>Inspect on Map</span>
                        </button>
                      )}

                      <button
                        type="button"
                        className="card-open-details-btn"
                        onClick={() => onSelectEvent(event)}
                        title="Open full event records and provider attributes"
                      >
                        <span>Details</span>
                        <Icon name="chevron" size={12} />
                      </button>
                    </div>
                  </article>
                </li>
              );
            })}
          </ol>
        </div>
      )}

      {/* ---------------------------------------------------------------- */}
      {/* Pagination / Load More Bar                                       */}
      {/* ---------------------------------------------------------------- */}
      {filteredEvents.length > 0 && (
        <div className="discovery-pagination-bar">
          <span className="pagination-summary">
            Showing <strong>{visible.length}</strong> of{" "}
            <strong>{filteredEvents.length}</strong> matching events
            {remaining > 0 && ` (${remaining} more available)`}
          </span>
          {remaining > 0 && (
            <button
              type="button"
              className="icon-text-button load-more-btn"
              onClick={onLoadMore}
              disabled={loading}
            >
              <span>Load Next {Math.min(40, remaining)} Records</span>
              <Icon name="chevron" size={12} />
            </button>
          )}
        </div>
      )}

      {/* ---------------------------------------------------------------- */}
      {/* Operational Safety Footnote                                      */}
      {/* ---------------------------------------------------------------- */}
      <footer className="discovery-safety-footer">
        <Icon name="radio" size={14} className="safety-icon" />
        <p>
          <strong>Official Provider Telemetry:</strong> Public source alerts and
          monitoring observations. Ingested events do NOT represent verified
          RESQNET operational incidents, do not alter triage lifecycles, and do
          not automatically deploy response teams. Missing fields remain marked as
          unavailable.
        </p>
      </footer>
    </section>
  );
}
