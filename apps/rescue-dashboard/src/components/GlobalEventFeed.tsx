import { useMemo } from "react";

import {
  SEVERITY_BANDS,
  eventTime,
  eventTimeMs,
  hasActiveFilters,
  primaryProviderName,
  primarySource,
  severityFor,
} from "../disasterEvents";
import type { EventFilters, FilterOptions } from "../disasterEvents";
import { displayLabel } from "../rescueState";
import { formatTime } from "../format";
import type { DisasterEvent } from "../types";
import { Icon } from "./Icon";

interface GlobalEventFeedProps {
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
  onFiltersChange: (filters: EventFilters) => void;
  onResetFilters: () => void;
  onRefresh: () => void;
  onSelectEvent: (event: DisasterEvent) => void;
  onLoadMore: () => void;
}

function locationText(event: DisasterEvent): string {
  const label = event.location.label;
  if (label) return label;
  if (event.location.latitude !== null && event.location.longitude !== null) {
    return (
      event.location.latitude.toFixed(3) +
      ", " +
      event.location.longitude.toFixed(3)
    );
  }
  return "Location not provided";
}

function coordinatesText(event: DisasterEvent): string {
  if (event.location.latitude === null || event.location.longitude === null) {
    return "Coordinates not provided";
  }
  return (
    event.location.latitude.toFixed(4) +
    ", " +
    event.location.longitude.toFixed(4)
  );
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
  onFiltersChange,
  onResetFilters,
  onRefresh,
  onSelectEvent,
  onLoadMore,
}: GlobalEventFeedProps) {
  const active = hasActiveFilters(filters);
  const visible = filteredEvents.slice(0, visibleCount);
  const remaining = Math.max(0, filteredEvents.length - visible.length);
  const loading = state === "loading";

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

  function update<K extends keyof EventFilters>(
    key: K,
    value: EventFilters[K],
  ) {
    onFiltersChange({ ...filters, [key]: value });
  }

  return (
    <section className="surface global-feed" id="official-feed">
      <div className="module-heading">
        <div>
          <p className="eyebrow">GLOBAL OFFICIAL DISASTER FEED</p>
          <h2>All provider events</h2>
          <p className="module-lede">
            Every event returned by the existing local event API, across GDACS,
            NASA EONET and USGS. Each record is a source-reported observation or
            alert and keeps its provider attribution and original identifier.
          </p>
        </div>
        <div className="feed-heading-actions">
          <span className="feed-total">
            {allEvents.length} / {total} loaded · refreshed {safeLoadedAt(loadedAt)}
          </span>
          <button
            type="button"
            className="icon-text-button"
            onClick={onRefresh}
            disabled={loading}
          >
            <Icon name="refresh" size={14} />
            {loading ? "Refreshing…" : "Refresh feed"}
          </button>
        </div>
      </div>

      <div className="provider-chips" aria-label="Provider quick filters">
        <button
          type="button"
          className={"provider-chip" + (filters.provider === "all" ? " active" : "")}
          aria-pressed={filters.provider === "all"}
          onClick={() => update("provider", "all")}
        >
          All providers <span>{allEvents.length}</span>
        </button>
        {options.providers.map((provider) => (
          <button
            type="button"
            key={provider.id}
            className={
              "provider-chip" + (filters.provider === provider.id ? " active" : "")
            }
            aria-pressed={filters.provider === provider.id}
            onClick={() => update("provider", provider.id)}
          >
            {provider.name} <span>{provider.count}</span>
          </button>
        ))}
      </div>

      <div className="feed-filters">
        <label>
          Provider
          <select
            value={filters.provider}
            onChange={(event) => update("provider", event.target.value)}
          >
            <option value="all">All providers</option>
            {options.providers.map((provider) => (
              <option key={provider.id} value={provider.id}>
                {provider.name} ({provider.count})
              </option>
            ))}
          </select>
        </label>
        <label>
          Category
          <select
            value={filters.hazard}
            onChange={(event) => update("hazard", event.target.value)}
          >
            <option value="all">All categories</option>
            {options.hazards.map((hazard) => (
              <option key={hazard.id} value={hazard.id}>
                {hazard.label} ({hazard.count})
              </option>
            ))}
          </select>
        </label>
        <label>
          Severity
          <select
            value={filters.severity}
            onChange={(event) => update("severity", event.target.value)}
          >
            <option value="all">All severity bands</option>
            {SEVERITY_BANDS.map((band) => (
              <option key={band.id} value={band.id}>
                {band.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          From (UTC)
          <input
            type="date"
            value={filters.from}
            onChange={(event) => update("from", event.target.value)}
          />
        </label>
        <label>
          To (UTC)
          <input
            type="date"
            value={filters.to}
            onChange={(event) => update("to", event.target.value)}
          />
        </label>
        <label className="feed-search">
          Location or search
          <input
            type="search"
            value={filters.query}
            placeholder="Title, place, provider, original event ID"
            onChange={(event) => update("query", event.target.value)}
          />
        </label>
        <button
          type="button"
          className="feed-clear"
          onClick={onResetFilters}
          disabled={!active}
        >
          <Icon name="close" size={14} /> Clear filters
        </button>
      </div>

      <div className="feed-result-line">
        <span>
          <strong>{filteredEvents.length}</strong> of {allEvents.length} loaded
          official events match
          {active ? " the active filters" : ""}.
        </span>
        {range && (
          <span className="feed-range">
            Available event dates {range.earliest} → {range.latest} UTC
          </span>
        )}
      </div>

      {warning && (
        <div className="inline-notice warning">
          <Icon name="warning" size={15} />
          <span>{warning}</span>
        </div>
      )}

      {error && allEvents.length > 0 && (
        <div className="inline-notice error">
          <Icon name="warning" size={15} />
          <span>{error} Showing the last successfully loaded records.</span>
          <button type="button" onClick={onRefresh}>
            Retry feed
          </button>
        </div>
      )}

      {state === "loading" && allEvents.length === 0 ? (
        <div className="feed-state" role="status">
          <span className="spinner" />
          <div>
            <strong>Loading every official provider event…</strong>
            <span>
              Reading the bounded `/events` pages from the existing local API.
              No placeholder events are inserted.
            </span>
          </div>
        </div>
      ) : error && allEvents.length === 0 ? (
        <div className="feed-state error" role="alert">
          <Icon name="warning" size={20} />
          <div>
            <strong>Official event feed unavailable</strong>
            <span>{error}</span>
          </div>
          <button type="button" onClick={onRefresh}>
            <Icon name="refresh" size={14} /> Retry event feed
          </button>
        </div>
      ) : filteredEvents.length === 0 ? (
        <div className="feed-state" role="status">
          <Icon name="search" size={20} />
          <div>
            <strong>No official events match</strong>
            <span>
              {allEvents.length === 0
                ? "The event API returned no records for this environment."
                : "Widen or clear the filters. Nothing is added or inferred to fill the list."}
            </span>
          </div>
          {active && (
            <button type="button" onClick={onResetFilters}>
              Clear filters
            </button>
          )}
        </div>
      ) : (
        <ol className="official-feed-list">
          {visible.map((event) => {
            const severity = severityFor(event);
            const source = primarySource(event);
            const duplicate = event.duplicate;
            const duplicateNoted =
              duplicate && duplicate.status && duplicate.status !== "none";
            return (
              <li key={event.id}>
                <button
                  type="button"
                  className={
                    "official-event-card" +
                    (event.id === selectedEventId ? " selected" : "")
                  }
                  onClick={() => onSelectEvent(event)}
                >
                  <span className="official-event-top">
                    <span className={"sev-chip " + severity.band}>
                      {severity.label}
                    </span>
                    <span className="feed-provider">
                      {primaryProviderName(event)}
                    </span>
                    <span className={"freshness-chip " + event.freshness}>
                      {displayLabel(event.freshness)}
                    </span>
                    {duplicateNoted && (
                      <span className="state-chip duplicate">
                        Duplicate {displayLabel(duplicate.status)}
                      </span>
                    )}
                  </span>
                  <strong className="official-event-title">{event.title}</strong>
                  <span className="official-event-meta">
                    <span>{event.hazard_label}</span>
                    <span>{locationText(event)}</span>
                    <span>{timeText(event)}</span>
                    <span className="mono">
                      ID {source?.external_event_id ?? "not provided"}
                    </span>
                    <span className="mono official-event-coords">
                      {coordinatesText(event)}
                    </span>
                  </span>
                  <span className="official-event-detail">
                    Open details <Icon name="chevron" size={13} />
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      )}

      {filteredEvents.length > 0 && (
        <div className="feed-load-more">
          <span>
            Showing {visible.length} of {filteredEvents.length} matching events
            {remaining > 0 ? " · " + remaining + " remaining" : ""}
          </span>
          {remaining > 0 && (
            <button type="button" onClick={onLoadMore} disabled={loading}>
              Load {Math.min(40, remaining)} more
            </button>
          )}
        </div>
      )}

      <p className="feed-footnote">
        Official events are provider observations or alerts, not RESQNET
        operational incidents. The feed does not verify records, create rescue
        tasks, or modify incident review state. Severity bands are either the
        provider value or a disclosed derivation; missing values stay marked as
        not available.
      </p>
    </section>
  );
}
