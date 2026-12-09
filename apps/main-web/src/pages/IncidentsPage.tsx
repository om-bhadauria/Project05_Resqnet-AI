import { useCallback, useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";

import { useAppData } from "../data/AppDataContext";
import { classifyApiError, errorMessage, isAbortError, type ClassifiedApiError } from "../lib/api";
import { OBSERVED_LABELS, RISK_LABELS } from "../lib/incidentConsole";
import { RESCUE_DASHBOARD_URL } from "../lib/nav";
import { resolveDirectoryState } from "../lib/pageStates";
import {
  EMPTY_PUBLIC_FILTERS,
  PUBLIC_PROJECTION_NOTE,
  PUBLIC_SAFETY_NOTE,
  PUBLIC_VERIFICATION_STATUSES,
  filterPublicIncidents,
  formatRescueSummaryMetrics,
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
  recordModeOf,
  recordModeLabel as publicRecordModeLabel,
  shortIncidentId,
  summarizePublicIncidents,
  type PublicIncident,
  type PublicIncidentFilters,
  type PublicRescueSummary,
} from "../lib/publicIncidents";
import type { Envelope } from "../lib/types";
import StatePanel from "../components/StatePanel";

type LoadState = "idle" | "loading" | "ready" | "error";

export default function IncidentsPage() {
  const data = useAppData();

  const [publicRecords, setPublicRecords] = useState<PublicIncident[]>([]);
  const [publicState, setPublicState] = useState<LoadState>("loading");
  const [publicHasLoaded, setPublicHasLoaded] = useState(false);
  const [publicError, setPublicError] = useState<string | null>(null);
  const [publicErrorInfo, setPublicErrorInfo] = useState<ClassifiedApiError | null>(null);
  const [rescueSummary, setRescueSummary] = useState<PublicRescueSummary | null>(null);
  const [rescueSummaryError, setRescueSummaryError] = useState<string | null>(null);
  const [publicFilters, setPublicFilters] =
    useState<PublicIncidentFilters>(EMPTY_PUBLIC_FILTERS);
  const [publicSearchDraft, setPublicSearchDraft] = useState("");
  const [publicSelectedId, setPublicSelectedId] = useState<string | null>(null);

  const publicSummary = useMemo(
    () => summarizePublicIncidents(publicRecords),
    [publicRecords],
  );
  const visiblePublicRecords = useMemo(
    () => filterPublicIncidents(publicRecords, publicFilters),
    [publicRecords, publicFilters],
  );
  const publicSelected = useMemo(
    () =>
      visiblePublicRecords.find((record) => record.id === publicSelectedId) ??
      visiblePublicRecords[0] ??
      null,
    [visiblePublicRecords, publicSelectedId],
  );

  const rescueMetrics = useMemo(
    () => formatRescueSummaryMetrics(rescueSummary),
    [rescueSummary],
  );

  const loadPublicFeed = useCallback(
    async (signal?: AbortSignal) => {
      setPublicState("loading");
      setPublicError(null);
      setPublicErrorInfo(null);
      setRescueSummaryError(null);
      try {
        const [envelope, summaryResult] = await Promise.allSettled([
          data.client.get<Envelope<PublicIncident[]>>("/incidents", { signal }),
          data.client.get<Envelope<PublicRescueSummary>>(
            "/rescue-tasks/public-summary",
            { signal },
          ),
        ]);
        if (summaryResult.status === "fulfilled") {
          setRescueSummary(summaryResult.value.data);
        } else if (!isAbortError(summaryResult.reason)) {
          setRescueSummary(null);
          setRescueSummaryError("Coordination summary unavailable.");
        }
        if (envelope.status === "rejected") {
          throw envelope.reason;
        }
        const feedData = envelope.value.data;
        setPublicRecords(feedData);
        setPublicHasLoaded(true);
        setPublicSelectedId((current) =>
          current && feedData.some((record) => record.id === current)
            ? current
            : feedData[0]?.id ?? null,
        );
        setPublicState("ready");
      } catch (caught) {
        if (isAbortError(caught)) {
          return;
        }
        setPublicHasLoaded(false);
        setPublicError(errorMessage(caught));
        setPublicErrorInfo(classifyApiError(caught));
        setPublicRecords([]);
        setPublicSelectedId(null);
        setPublicState("error");
      }
    },
    [data.client],
  );

  useEffect(() => {
    if (data.mode === "showcase") {
      setPublicState("idle");
      return;
    }
    const controller = new AbortController();
    void loadPublicFeed(controller.signal);
    return () => controller.abort();
  }, [data.mode, loadPublicFeed]);

  function submitPublicSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPublicFilters((current) => ({
      ...current,
      search: publicSearchDraft,
    }));
  }

  function clearPublicFilters() {
    setPublicFilters(EMPTY_PUBLIC_FILTERS);
    setPublicSearchDraft("");
  }

  if (data.mode === "showcase") {
    return (
      <div className="rq-page rq-page--incidents">
        <header className="rq-page-head">
          <div>
            <p className="rq-eyebrow">RESPONSE &amp; COORDINATION</p>
            <h1>Incident management</h1>
          </div>
        </header>
        <StatePanel
          kind="info"
          title="The public incident feed requires a live backend"
          message="This preview is an offline showcase build. It never sends incident requests."
          detail="Rebuild without the showcase flag to read the privacy-reduced public feed from the configured API."
        />
      </div>
    );
  }

  return (
    <div className="rq-page rq-page--incidents">
      <header className="rq-page-head">
        <div>
          <p className="rq-eyebrow">RESPONSE &amp; COORDINATION</p>
          <h1>Incident management</h1>
          <p className="rq-lede">
            Browse the public, privacy-reduced incident feed without an account.
            Verification decisions and organization-scoped review are handled
            separately in the authorized operator dashboard.
          </p>
        </div>
      </header>

      <section className="rq-metrics" aria-label="Public incident summary">
        <div className="rq-metric">
          <span className="rq-metric-label">Loaded records</span>
          <strong className="rq-metric-value">{publicSummary.total}</strong>
          <span className="rq-metric-note">From the public feed</span>
        </div>
        <div className="rq-metric">
          <span className="rq-metric-label">Visible after filters</span>
          <strong className="rq-metric-value">
            {visiblePublicRecords.length}
          </strong>
          <span className="rq-metric-note">Matching the active filters</span>
        </div>
        <div className="rq-metric">
          <span className="rq-metric-label">Active</span>
          <strong className="rq-metric-value">{publicSummary.active}</strong>
          <span className="rq-metric-note">Observed status active</span>
        </div>
        <div className="rq-metric">
          <span className="rq-metric-label">Awaiting review</span>
          <strong className="rq-metric-value">
            {publicSummary.awaitingReview}
          </strong>
          <span className="rq-metric-note">Unverified or under review</span>
        </div>
        <div className="rq-metric">
          <span className="rq-metric-label">Demo fixtures</span>
          <strong className="rq-metric-value rq-tone-warn">
            {publicSummary.demo}
          </strong>
          <span className="rq-metric-note">Seeded practice records</span>
        </div>
      </section>

      <section className="rq-metrics" aria-label="Operational rescue coordination summary (read-only)">
        <div className="rq-metric">
          <span className="rq-metric-label">Active rescue tasks</span>
          <strong className="rq-metric-value">{rescueMetrics.activeTasks}</strong>
          <span className="rq-metric-note">{rescueMetrics.classificationNote}</span>
        </div>
        <div className="rq-metric">
          <span className="rq-metric-label">Completed tasks</span>
          <strong className="rq-metric-value">{rescueMetrics.completedTasks}</strong>
          <span className="rq-metric-note">Read-only organization totals</span>
        </div>
        <div className="rq-metric">
          <span className="rq-metric-label">Rescue units (redacted)</span>
          <strong className="rq-metric-value">{rescueSummary ? `${rescueSummary.teams_available}/${rescueSummary.teams_total}` : "N/A"}</strong>
          <span className="rq-metric-note">{rescueMetrics.unitsStatus}</span>
        </div>
        <div className="rq-metric">
          <span className="rq-metric-label">Coordinated incidents</span>
          <strong className="rq-metric-value">{rescueMetrics.coordinatedIncidents}</strong>
          <span className="rq-metric-note">
            {rescueSummaryError ?? `Updated ${rescueMetrics.computedAtLabel}`}
          </span>
        </div>
      </section>

      {rescueSummary && (
        <p className="rq-page-footnote" role="note">
          <strong>Rescue Coordination Summary (Read-Only):</strong>{" "}
          {rescueSummary.disclaimer} Dispatch and roster editing happen strictly inside the{" "}
          <a
            href={RESCUE_DASHBOARD_URL}
            target="_blank"
            rel="noopener noreferrer"
          >
            Rescue Operations Console
          </a>
          .
        </p>
      )}

      <form className="rq-filter-bar" role="search" onSubmit={submitPublicSearch}>
        <label className="rq-field rq-field--search">
          <span className="rq-field-label">Search</span>
          <span className="rq-input-wrap">
            <input
              type="search"
              value={publicSearchDraft}
              onChange={(event) => setPublicSearchDraft(event.target.value)}
              placeholder="Summary, location, category, or incident ID"
              aria-label="Search public incidents"
            />
          </span>
        </label>
        <label className="rq-field">
          <span className="rq-field-label">Verification</span>
          <select
            value={publicFilters.verification}
            onChange={(event) =>
              setPublicFilters((current) => ({
                ...current,
                verification: event.target
                  .value as PublicIncidentFilters["verification"],
              }))
            }
          >
            <option value="all">All states</option>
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
            value={publicFilters.observed}
            onChange={(event) =>
              setPublicFilters((current) => ({
                ...current,
                observed: event.target
                  .value as PublicIncidentFilters["observed"],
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
          <span className="rq-field-label">Severity</span>
          <select
            value={publicFilters.risk}
            onChange={(event) =>
              setPublicFilters((current) => ({
                ...current,
                risk: event.target.value as PublicIncidentFilters["risk"],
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
            value={publicFilters.mode}
            onChange={(event) =>
              setPublicFilters((current) => ({
                ...current,
                mode: event.target.value as PublicIncidentFilters["mode"],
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
            onClick={clearPublicFilters}
          >
            Clear filters
          </button>
          <button
            type="button"
            className="rq-text-button"
            onClick={() => void loadPublicFeed()}
            disabled={publicState === "loading"}
          >
            {publicState === "loading" ? "Reloading…" : "Reload feed"}
          </button>
        </div>
      </form>

      <p className="rq-page-footnote">
        Search and filters apply to the loaded public snapshot.{" "}
        {PUBLIC_PROJECTION_NOTE}
      </p>

      {(() => {
        const verifiedCount = publicRecords.filter(
          (r) =>
            r.verification_status === "verified" ||
            r.verification_status === "corroborated",
        ).length;
        const descriptor = resolveDirectoryState({
          entityPlural: "public incidents",
          isLoading: publicState === "loading",
          totalCount: publicRecords.length,
          visibleCount: visiblePublicRecords.length,
          verifiedCount,
          error: publicState === "error" ? publicErrorInfo : null,
          offline: data.connection === "offline",
          hasLoaded: publicHasLoaded,
          offlineDetail: data.connectionDetail,
          emptyRecordsMessage:
            "The API returned an empty public incident list. The service is working normally; an empty collection never proves an area is safe.",
          noVerifiedMessage:
            "Loaded incident reports are still unverified or awaiting review, and none match active filters.",
          emptyFilteredMessage:
            "No public incident matches the active search and filters.",
        });
        if (!descriptor) return null;
        return (
          <StatePanel
            kind={descriptor.panelKind}
            title={descriptor.title}
            message={publicError ?? descriptor.message}
            detail={descriptor.detail}
            action={
              descriptor.kind === "empty_filtered" ||
              descriptor.kind === "no_verified" ? (
                <button
                  type="button"
                  className="rq-button"
                  onClick={clearPublicFilters}
                >
                  Clear filters
                </button>
              ) : descriptor.kind !== "loading" ? (
                <button
                  type="button"
                  className="rq-button"
                  onClick={() => void loadPublicFeed()}
                >
                  {descriptor.kind === "empty_records"
                    ? "Reload feed"
                    : "Retry"}
                </button>
              ) : undefined
            }
          />
        );
      })()}

      {visiblePublicRecords.length > 0 ? (
        <div className="rq-incident-console">
          <aside
            className="rq-panel rq-incident-list"
            aria-label="Public incident list"
          >
            <div className="rq-panel-head">
              <div>
                <p className="rq-eyebrow">PUBLIC FEED</p>
                <h2>Privacy-reduced records</h2>
              </div>
              <span className="rq-count">
                {visiblePublicRecords.length}/{publicRecords.length}
              </span>
            </div>

            <div className="rq-incident-items">
              {visiblePublicRecords.map((record) => (
                <button
                  type="button"
                  key={record.id}
                  className={`rq-event-row${
                    record.id === publicSelected?.id ? " is-selected" : ""
                  }`}
                  onClick={() => setPublicSelectedId(record.id)}
                  aria-pressed={record.id === publicSelected?.id}
                >
                  <span className="rq-event-row-top">
                    <strong className="rq-event-title">
                      {record.location.label}
                    </strong>
                    <span
                      className={`rq-badge rq-badge--${publicVerificationTone(
                        record.verification_status,
                      )}`}
                    >
                      {publicVerificationLabel(record.verification_status)}
                    </span>
                  </span>
                  <span className="rq-event-meta">
                    <span>{publicCategoryLabel(record)}</span>
                    <span className="rq-sep">·</span>
                    <span>{publicObservedStatusLabel(record)}</span>
                    <span className="rq-sep">·</span>
                    <span>{publicRiskLabel(record)} risk</span>
                  </span>
                  <span className="rq-event-foot">
                    <span className="rq-event-meta">
                      Reported {publicReportedLabel(record)}
                    </span>
                    <span
                      className={`rq-badge rq-badge--${
                        recordModeOf(record) === "demo" ? "warn" : "good"
                      }`}
                    >
                      {publicRecordModeLabel(record)}
                    </span>
                  </span>
                  <span className="rq-event-meta">
                    <span className="rq-mono">
                      {shortIncidentId(record.id)}…
                    </span>
                    <span className="rq-sep">·</span>
                    <span>{locationPrecisionLabel(record)}</span>
                  </span>
                </button>
              ))}
            </div>
            {publicState === "loading" ? (
              <p className="rq-page-footnote" role="status">
                Refreshing the public feed…
              </p>
            ) : null}
          </aside>

          <div className="rq-incident-detail">
            {!publicSelected ? (
              <StatePanel
                kind="empty"
                title="No public incident selected"
                message="Select a record from the public feed."
              />
            ) : (
              <article
                className="rq-panel"
                aria-labelledby="rq-public-incident-title"
              >
                <div className="rq-section-head">
                  <div>
                    <p className="rq-eyebrow">PUBLIC INCIDENT DETAIL</p>
                    <h2 id="rq-public-incident-title">
                      {publicSelected.location.label}
                    </h2>
                  </div>
                  <div className="rq-badge-row">
                    <span
                      className={`rq-badge rq-badge--${
                        recordModeOf(publicSelected) === "demo"
                          ? "warn"
                          : "good"
                      }`}
                    >
                      {publicRecordModeLabel(publicSelected)}
                    </span>
                    <span
                      className={`rq-badge rq-badge--${publicVerificationTone(
                        publicSelected.verification_status,
                      )}`}
                    >
                      {publicVerificationLabel(
                        publicSelected.verification_status,
                      )}
                    </span>
                  </div>
                </div>

                <p className="rq-incident-description">
                  {publicSelected.summary}
                </p>

                <dl className="rq-incident-meta">
                  <div>
                    <dt>Incident ID</dt>
                    <dd className="rq-mono">{publicSelected.id}</dd>
                  </div>
                  <div>
                    <dt>Category</dt>
                    <dd>{publicCategoryLabel(publicSelected)}</dd>
                  </div>
                  <div>
                    <dt>Verification</dt>
                    <dd>
                      <span
                        className={`rq-badge rq-badge--${publicVerificationTone(
                          publicSelected.verification_status,
                        )}`}
                      >
                        {publicVerificationLabel(
                          publicSelected.verification_status,
                        )}
                      </span>
                    </dd>
                  </div>
                  <div>
                    <dt>Observed status</dt>
                    <dd>{publicObservedStatusLabel(publicSelected)}</dd>
                  </div>
                  <div>
                    <dt>Estimated risk</dt>
                    <dd
                      className={`rq-tone-${publicRiskTone(
                        publicSelected.estimated_risk,
                      )}`}
                    >
                      {publicRiskLabel(publicSelected)}
                    </dd>
                  </div>
                  <div>
                    <dt>Record type</dt>
                    <dd>{publicRecordModeLabel(publicSelected)}</dd>
                  </div>
                  <div>
                    <dt>Reported at</dt>
                    <dd>{publicReportedLabel(publicSelected)}</dd>
                  </div>
                  <div>
                    <dt>Observed at</dt>
                    <dd>{publicObservedLabel(publicSelected)}</dd>
                  </div>
                  <div>
                    <dt>Location</dt>
                    <dd>{publicSelected.location.label}</dd>
                  </div>
                  <div>
                    <dt>Published coordinates</dt>
                    <dd className="rq-mono">
                      {hasPublishedCoordinates(publicSelected)
                        ? publicCoordinateLabel(publicSelected)
                        : "Not published"}
                    </dd>
                  </div>
                  <div>
                    <dt>Location precision</dt>
                    <dd>{locationPrecisionLabel(publicSelected)}</dd>
                  </div>
                </dl>

                <p className="rq-page-footnote">{PUBLIC_PROJECTION_NOTE}</p>
                <p className="rq-page-footnote">{PUBLIC_SAFETY_NOTE}</p>
              </article>
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}
