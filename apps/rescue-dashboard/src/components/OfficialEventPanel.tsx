import { displayLabel } from "../rescueState";
import { formatTime, formatTimestamp } from "../format";
import {
  eventTime,
  freshnessSummary,
  primaryProviderName,
  prioritizeOfficialEvents,
  providerSummaries,
  severityFor,
} from "../disasterEvents";
import type { DataSource, DisasterEvent, RefreshStatus } from "../types";
import { Icon } from "./Icon";
import { OfficialEventDetail } from "./OfficialEventDetail";

interface OfficialEventPanelProps {
  allEvents: DisasterEvent[];
  filteredEvents: DisasterEvent[];
  selectedEvent: DisasterEvent | null;
  sources: DataSource[];
  sourcesError: string | null;
  refreshStatus: RefreshStatus | null;
  refreshStatusError: string | null;
  loading: boolean;
  error: string | null;
  total: number;
  loadedAt: string | null;
  onSelectEvent: (event: DisasterEvent) => void;
  onCloseEvent: () => void;
  onRefresh: () => void;
  onRetrySources: () => void;
}

function safeTime(value: string | null | undefined): string {
  if (!value) return "Not provided";
  if (Number.isNaN(Date.parse(value))) return "Not provided";
  return formatTimestamp(value);
}

export function OfficialEventPanel({
  allEvents,
  filteredEvents,
  selectedEvent,
  sources,
  sourcesError,
  refreshStatus,
  refreshStatusError,
  loading,
  error,
  total,
  loadedAt,
  onSelectEvent,
  onCloseEvent,
  onRefresh,
  onRetrySources,
}: OfficialEventPanelProps) {
  const freshness = freshnessSummary(allEvents);
  const summaries = providerSummaries(allEvents);
  const priorities = prioritizeOfficialEvents(filteredEvents).slice(0, 8);
  const latestJob = refreshStatus?.latest_job ?? null;
  const derivedCount = (providerId: string) =>
    summaries.find((summary) => summary.providerId === providerId)?.count ?? null;

  return (
    <aside
      className="official-panel"
      id="official-event-panel"
      aria-label="Official disaster intelligence"
    >
      <div className="official-panel-heading">
        <div>
          <p className="eyebrow">OFFICIAL EVENT INTELLIGENCE</p>
          <h2>Global provider feed</h2>
        </div>
        <span className="intel-count">
          {allEvents.length} / {total} events
        </span>
      </div>

      <div className="official-summary-strip">
        <div>
          <strong>{allEvents.length}</strong>
          <span>loaded</span>
        </div>
        <div>
          <strong className="current">{freshness.current}</strong>
          <span>current</span>
        </div>
        <div>
          <strong className="stale">{freshness.stale}</strong>
          <span>stale</span>
        </div>
        <div>
          <strong>{summaries.length}</strong>
          <span>providers</span>
        </div>
        <div>
          <strong className="unknown">{freshness.unknown}</strong>
          <span>unknown freshness</span>
        </div>
      </div>

      {selectedEvent ? (
        <OfficialEventDetail event={selectedEvent} onClose={onCloseEvent} />
      ) : (
        <article className="intel-card official-priority-card">
          <div className="intel-heading">
            <span className="intel-icon">
              <Icon name="pulse" size={16} />
            </span>
            <h3>High-priority official events</h3>
            <span className="state-chip neutral">TRIAGE AID</span>
          </div>

          {loading && allEvents.length === 0 ? (
            <p>Loading all official provider events from the local API…</p>
          ) : error && allEvents.length === 0 ? (
            <div className="official-inline-error">
              <p className="intel-error">{error}</p>
              <button type="button" onClick={onRefresh}>
                <Icon name="refresh" size={14} /> Retry event feed
              </button>
            </div>
          ) : priorities.length === 0 ? (
            <p>
              {allEvents.length === 0
                ? "No official events were returned by the API."
                : "No official events match the current filters. Clear or widen the filters in the global feed below."}
            </p>
          ) : (
            <ol className="official-priority-list">
              {priorities.map((event, index) => {
                const severity = severityFor(event);
                return (
                  <li key={event.id}>
                    <button
                      type="button"
                      className="official-priority-row"
                      onClick={() => onSelectEvent(event)}
                    >
                      <span className="official-priority-rank">
                        {String(index + 1).padStart(2, "0")}
                      </span>
                      <span className="official-priority-body">
                        <strong>{event.title}</strong>
                        <span>
                          {severity.label} · {primaryProviderName(event)} ·{" "}
                          {event.hazard_label} ·{" "}
                          {eventTime(event) ? formatTime(eventTime(event)!) : "time unavailable"}
                        </span>
                      </span>
                      <span className={"sev-dot " + severity.band} />
                    </button>
                  </li>
                );
              })}
            </ol>
          )}
          <span className="intel-requirement">
            Deterministic ordering by provider severity, hazard, freshness and
            recency. It is a triage aid, not a validated severity model or
            safety statement.
          </span>
        </article>
      )}

      <article className="intel-card" id="official-providers">
        <div className="intel-heading">
          <span className="intel-icon">
            <Icon name="radio" size={16} />
          </span>
          <h3>Provider health</h3>
          <span className="state-chip live">
            {sources.length > 0 ? "API SOURCES" : "NOT LOADED"}
          </span>
        </div>

        {sourcesError && (
          <div className="official-inline-error">
            <p className="intel-error">{sourcesError}</p>
            <button type="button" onClick={onRetrySources}>
              <Icon name="refresh" size={14} /> Retry provider health
            </button>
          </div>
        )}

        {sources.length === 0 ? (
          <p>
            {sourcesError
              ? "Provider health could not be read. Event counts below are derived from loaded event records."
              : "Loading provider health and ingestion status…"}
          </p>
        ) : (
          <ul className="provider-health-list">
            {sources.map((source) => (
              <li key={source.id}>
                <div className="provider-health-heading">
                  <strong>{source.name}</strong>
                  <span className={"freshness-chip " + (source.status ?? source.freshness)}>
                    {displayLabel(source.status ?? source.freshness)}
                  </span>
                </div>
                <span className="provider-health-meta">
                  {derivedCount(source.id) === null
                    ? "No loaded events"
                    : derivedCount(source.id) + " loaded events"}{" "}
                  · last success {safeTime(source.last_successful_update_at)}
                </span>
                <span className="provider-health-meta">
                  Last attempt {safeTime(source.last_attempted_update_at)} ·
                  received {source.last_received_records ?? "—"} · rejected{" "}
                  {source.last_rejected_records ?? "—"}
                </span>
                {source.last_error_category ? (
                  <span className="provider-error">
                    <Icon name="warning" size={13} /> Last error:{" "}
                    {displayLabel(source.last_error_category)}
                  </span>
                ) : (
                  <span className="provider-ok">No ingestion error reported</span>
                )}
              </li>
            ))}
          </ul>
        )}

        {sourcesError && summaries.length > 0 && (
          <ul className="provider-health-list derived">
            {summaries.map((summary) => (
              <li key={summary.providerId}>
                <div className="provider-health-heading">
                  <strong>{summary.providerName}</strong>
                  <span className="state-chip neutral">
                    {summary.count} events
                  </span>
                </div>
                <span className="provider-health-meta">
                  {summary.current} current · {summary.stale} stale ·{" "}
                  {summary.missingCoordinates} without coordinates
                </span>
              </li>
            ))}
          </ul>
        )}
      </article>

      <article className="intel-card" id="official-refresh">
        <div className="intel-heading">
          <span className="intel-icon">
            <Icon name="refresh" size={16} />
          </span>
          <h3>Refresh and freshness</h3>
          <span className="state-chip neutral">READ-ONLY</span>
        </div>
        <p className="official-refresh-line">
          Dashboard data loaded {safeTime(loadedAt)}.
        </p>
        {refreshStatusError ? (
          <p className="intel-error">{refreshStatusError}</p>
        ) : latestJob ? (
          <>
            <div className="official-refresh-row">
              <span className={"state-chip " + (latestJob.status === "succeeded" ? "live" : "warning")}>
                {displayLabel(latestJob.status)}
              </span>
              <span>
                Last ingestion job finished {safeTime(latestJob.finished_at)}
              </span>
            </div>
            <ul className="refresh-provider-list">
              {latestJob.providers.map((provider) => (
                <li key={provider.provider_id}>
                  <strong>{provider.provider_id.toUpperCase()}</strong>
                  <span>
                    {displayLabel(provider.status)} · received {provider.received}{" "}
                    · accepted {provider.accepted} · rejected {provider.rejected}
                  </span>
                  {provider.error_category && (
                    <span className="provider-error">
                      {displayLabel(provider.error_category)}
                    </span>
                  )}
                </li>
              ))}
            </ul>
            {latestJob.error_category && (
              <p className="intel-error">
                Job error: {displayLabel(latestJob.error_category)}
              </p>
            )}
          </>
        ) : (
          <p>No ingestion refresh job has been recorded.</p>
        )}
        <button type="button" className="official-refresh-button" onClick={onRefresh} disabled={loading}>
          <Icon name="refresh" size={14} />
          {loading ? "Refreshing event data…" : "Refresh event data"}
        </button>
        <span className="intel-requirement">
          This refresh re-reads GET endpoints for events, provider health and
          refresh status. It does not start a provider ingestion job and does
          not change any incident.
        </span>
      </article>

      <div className="official-separation-note">
        <Icon name="shield" size={15} />
        <span>
          Official events remain separate from RESQNET operational incidents.
          Loading provider data never verifies an incident or changes its review
          lifecycle.
        </span>
      </div>
    </aside>
  );
}
