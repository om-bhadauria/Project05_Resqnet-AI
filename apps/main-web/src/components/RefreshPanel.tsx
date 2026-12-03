import { formatShortTimestamp, formatTimestamp } from "../lib/format";
import { toHref } from "../lib/router";
import {
  SHOWCASE_REFRESH_MESSAGE,
  formatRefreshDuration,
  isRefreshJobActive,
  isTerminalRefreshStatus,
  providerDisplayName,
  refreshCounts,
  refreshHint,
  refreshProviderLabel,
  refreshStatusLabel,
} from "../lib/refresh";
import type {
  RefreshJob,
  RefreshJobStatus,
  RefreshProviderProgress,
  RefreshStatusData,
} from "../lib/types";
import Icon from "./Icon";

const STATUS_TONES: Record<RefreshJobStatus, string> = {
  queued: "neutral",
  running: "neutral",
  succeeded: "good",
  partial: "warn",
  failed: "bad",
  interrupted: "warn",
  cancelled: "warn",
};

const PROVIDER_TONES: Record<string, string> = {
  pending: "neutral",
  running: "neutral",
  succeeded: "good",
  partial: "warn",
  failed: "bad",
};

function providerNotes(progress: RefreshProviderProgress): string {
  const parts: string[] = [];
  if (progress.received > 0) {
    parts.push(`${progress.received} received`);
  }
  if (progress.rejected > 0) {
    parts.push(`${progress.rejected} rejected`);
  }
  return parts.join(" · ");
}

export interface RefreshPanelProps {
  mode: "live" | "showcase";
  operatorSignedIn: boolean;
  operatorEntryPath: string;
  job: RefreshJob | null;
  status: RefreshStatusData | null;
  active: boolean;
  isHistorical?: boolean;
  history?: RefreshJob[];
  error: string | null;
  cooldownSeconds: number;
  now?: number;
  onRefreshAll: () => void;
  onRefreshProvider: (providerId: string) => void;
  onDismissError: () => void;
}

export default function RefreshPanel({
  mode,
  operatorSignedIn,
  operatorEntryPath,
  job,
  status,
  active,
  isHistorical = false,
  history = [],
  error,
  cooldownSeconds,
  now = Date.now(),
  onRefreshAll,
  onRefreshProvider,
  onDismissError,
}: RefreshPanelProps) {
  if (mode === "showcase") {
    return (
      <section
        className="rq-panel rq-refresh-panel rq-refresh-panel--unavailable"
        aria-label="Live refresh availability"
      >
        <div className="rq-panel-head">
          <div>
            <h2>Live refresh</h2>
            <p className="rq-panel-sub">Manual, server-side ingesting of official feeds</p>
          </div>
          <span className="rq-badge rq-badge--showcase">Unavailable offline</span>
        </div>
        <p className="rq-refresh-notice">
          <Icon name="info" size={15} />
          <span>{SHOWCASE_REFRESH_MESSAGE}</span>
        </p>
        <p className="rq-panel-footnote">
          This showcase build renders saved fixture records. It has no backend
          connection, never calls the ingestion API, and never contacts GDACS,
          NASA EONET, or USGS. Provider freshness and counters shown elsewhere
          are sample values, not live readings.
        </p>
      </section>
    );
  }

  if (!operatorSignedIn) {
    return (
      <section
        className="rq-panel rq-refresh-panel rq-refresh-panel--locked"
        aria-label="Operator sign-in required"
      >
        <div className="rq-panel-head">
          <div>
            <h2>Live refresh</h2>
            <p className="rq-panel-sub">
              Restricted to authenticated rescue operators
            </p>
          </div>
          <span className="rq-badge rq-badge--neutral">Sign-in required</span>
        </div>
        <div className="rq-operator-gate">
          <Icon name="key" size={16} />
          <div>
            <strong>Provider ingestion is operator-only.</strong>
            <p>
              Refresh starts a real server-side ingestion run. Sign in with an
              existing rescue_operator account to see and use the refresh
              controls. No anonymous refresh request is sent.
            </p>
          </div>
          <a className="rq-button" href={toHref(operatorEntryPath)}>
            Operator sign-in
          </a>
        </div>
        <p className="rq-panel-footnote">
          Public provider health, attribution, and licensing below need no
          sign-in. Running a refresh does not verify a citizen incident or
          create a risk score.
        </p>
      </section>
    );
  }

  const jobActive = active || isRefreshJobActive(job);
  const showingHistorical =
    isHistorical && job !== null && isTerminalRefreshStatus(job.status) && !jobActive;
  const previousHistory = history.filter((item) => item.id !== job?.id);
  const cooldown = cooldownSeconds > 0;
  const noProviders = status !== null && status.allowed_providers.length === 0;
  const disabledReason = jobActive
    ? "A live refresh is already running."
    : cooldown
      ? `Refresh available in ${cooldownSeconds}s.`
      : status === null
        ? "Refresh status is loading or unavailable on this server."
        : noProviders
          ? "No ingestion providers are registered on this server."
          : null;
  const counts = job ? refreshCounts(job.totals) : null;
  const completed = job?.totals.providers_completed ?? 0;
  const total = job?.totals.providers_total ?? 0;
  const progressPercent =
    jobActive && total > 0 ? Math.round((completed / total) * 100) : 0;

  return (
    <section className="rq-panel rq-refresh-panel" aria-label="Manual live refresh">
      <div className="rq-panel-head">
        <div>
          <h2>Live refresh</h2>
          <p className="rq-panel-sub">
            One server-side ingestion run per click · no scheduler, no automatic polling
          </p>
        </div>
        <div className="rq-refresh-actions">
          {cooldown ? (
            <span className="rq-refresh-cooldown" role="status">
              Available in {cooldownSeconds}s
            </span>
          ) : null}
          <button
            type="button"
            className="rq-button rq-refresh-trigger"
            onClick={onRefreshAll}
            disabled={disabledReason !== null}
            title={disabledReason ?? "Run one ingestion job for every registered provider."}
          >
            <Icon name="refresh" size={14} />
            {jobActive ? "Refreshing" : "Refresh all providers"}
          </button>
        </div>
      </div>

      {error ? (
        <div className="rq-refresh-alert" role="alert">
          <Icon name="alert" size={15} />
          <p>{error}</p>
          <button
            type="button"
            className="rq-icon-button"
            onClick={onDismissError}
            aria-label="Dismiss refresh error"
          >
            ×
          </button>
        </div>
      ) : null}

      {!job ? (
        <p className="rq-refresh-idle">
          No refresh job has been requested from this browser. The registry
          below still shows each provider&apos;s last recorded attempt.
        </p>
      ) : (
        <>
          <div className="rq-refresh-status-row">
            <span
              className={`rq-badge rq-badge--${STATUS_TONES[job.status]}`}
              role="status"
            >
              {refreshStatusLabel(job)}
            </span>
            {showingHistorical ? (
              <span className="rq-badge rq-badge--neutral">
                Last recorded server refresh (historical)
              </span>
            ) : null}
            <span className="rq-refresh-requested">
              Requested {formatTimestamp(job.requested_at)}
            </span>
          </div>

          {jobActive ? (
            <div
              className="rq-refresh-progress"
              role="progressbar"
              aria-valuemin={0}
              aria-valuemax={Math.max(total, 1)}
              aria-valuenow={completed}
              aria-label="Providers completed"
            >
              <span style={{ width: `${progressPercent}%` }} />
            </div>
          ) : null}

          <div className="rq-refresh-summary">
            <dl className="rq-refresh-times">
              <div>
                <dt>Started</dt>
                <dd>{job.started_at ? formatShortTimestamp(job.started_at) : "Not started"}</dd>
              </div>
              <div>
                <dt>Finished</dt>
                <dd>
                  {job.finished_at
                    ? formatShortTimestamp(job.finished_at)
                    : jobActive
                      ? "In progress"
                      : "Not recorded"}
                </dd>
              </div>
              <div>
                <dt>Duration</dt>
                <dd>{formatRefreshDuration(job, now)}</dd>
              </div>
            </dl>

            {counts ? (
              <div className="rq-refresh-totals" aria-label="Refresh result totals">
                <div>
                  <span>New</span>
                  <strong>{counts.newCount}</strong>
                </div>
                <div>
                  <span>Updated</span>
                  <strong>{counts.updatedCount}</strong>
                </div>
                <div>
                  <span>Unchanged / duplicate</span>
                  <strong>{counts.duplicateCount}</strong>
                </div>
                <div>
                  <span>Rejected</span>
                  <strong className={counts.rejectedCount > 0 ? "rq-tone-warn" : undefined}>
                    {counts.rejectedCount}
                  </strong>
                </div>
                <div>
                  <span>Failed providers</span>
                  <strong className={counts.failedProviders > 0 ? "rq-tone-bad" : undefined}>
                    {counts.failedProviders}
                  </strong>
                </div>
              </div>
            ) : null}
          </div>

          <div className="rq-refresh-table-wrap">
            <table className="rq-refresh-table">
              <caption className="rq-visually-hidden">
                Provider-level results for refresh job {job.id}
              </caption>
              <thead>
                <tr>
                  <th scope="col">Provider</th>
                  <th scope="col">Status</th>
                  <th scope="col">New</th>
                  <th scope="col">Updated</th>
                  <th scope="col">Unchanged</th>
                  <th scope="col">Rejected</th>
                  <th scope="col">Action</th>
                </tr>
              </thead>
              <tbody>
                {job.providers.map((provider) => {
                  const notes = providerNotes(provider);
                  const tone = PROVIDER_TONES[provider.status] ?? "neutral";
                  return (
                    <tr key={provider.provider_id}>
                      <th scope="row">{providerDisplayName(provider.provider_id)}</th>
                      <td>
                        <span className={`rq-tone-${tone}`}>
                          {refreshProviderLabel(provider)}
                        </span>
                        {provider.error_detail ? (
                          <span className="rq-refresh-provider-error">
                            {provider.error_detail}
                          </span>
                        ) : notes ? (
                          <span className="rq-refresh-provider-note">{notes}</span>
                        ) : null}
                      </td>
                      <td>{provider.inserted}</td>
                      <td>{provider.updated}</td>
                      <td>{provider.duplicates}</td>
                      <td>{provider.rejected}</td>
                      <td>
                        <button
                          type="button"
                          className="rq-button rq-button--ghost rq-refresh-table-button"
                          onClick={() => onRefreshProvider(provider.provider_id)}
                          disabled={disabledReason !== null}
                          title={
                            disabledReason ??
                            `Run ingestion for ${providerDisplayName(provider.provider_id)} only.`
                          }
                          aria-label={`Refresh ${providerDisplayName(provider.provider_id)} only`}
                        >
                          Refresh
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {job.error_detail && counts && counts.failedProviders > 0 ? (
            <p className="rq-refresh-footnote">
              A provider failure is isolated: other providers still ran, and the
              previously ingested records for the failed provider were left
              untouched.
            </p>
          ) : null}
        </>
      )}

      {previousHistory.length > 0 ? (
        <div className="rq-refresh-history" aria-label="Previous refresh history">
          <h3>Previous refresh history</h3>
          <ul>
            {previousHistory.map((item) => (
              <li key={item.id}>
                <span>{refreshStatusLabel(item)}</span>
                <span>Requested {formatTimestamp(item.requested_at)}</span>
                <span>{refreshHint(item)}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <p className="rq-panel-footnote">
        Refresh runs the registered GDACS, NASA EONET, and USGS adapters on the
        server. The browser only starts the job and reads its progress. An
        empty or failed provider is not evidence that no hazard exists.
      </p>
    </section>
  );
}
