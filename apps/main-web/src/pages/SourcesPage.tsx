import { useMemo } from "react";

import { useAppData } from "../data/AppDataContext";
import { useOperatorSession } from "../data/OperatorSessionContext";
import { formatRelativeTime, lastIngestionTimestamp } from "../lib/format";
import { operatorEntryPath } from "../lib/operatorSession";
import { isRefreshJobActive } from "../lib/refresh";
import type { RefreshProviderProgress } from "../lib/types";
import { summarizeSources } from "../lib/viewModel";
import ConnectionPanel from "../components/ConnectionPanel";
import DataSourceCard from "../components/DataSourceCard";
import Icon from "../components/Icon";
import RefreshPanel from "../components/RefreshPanel";
import StatePanel from "../components/StatePanel";

export default function SourcesPage() {
  const data = useAppData();
  const operator = useOperatorSession();
  const operatorSignedIn = operator.signedIn;
  const operatorHref = operatorEntryPath("/sources");
  const summary = useMemo(() => summarizeSources(data.sources), [data.sources]);
  const lastIngestion = lastIngestionTimestamp(data.sources);
  const offline = data.connection === "offline";
  const loading = data.sourcesState === "loading" && data.sources.length === 0;
  const failed = data.sourcesState === "error" && data.sources.length === 0;

  const refreshProgress = useMemo(() => {
    const map = new Map<string, RefreshProviderProgress>();
    for (const provider of data.refreshJob?.providers ?? []) {
      map.set(provider.provider_id, provider);
    }
    return map;
  }, [data.refreshJob]);

  const allowedProviders = useMemo(
    () => new Set(data.refreshStatus?.allowed_providers ?? []),
    [data.refreshStatus],
  );

  const refreshDisabledReason =
    data.refreshJobActive || isRefreshJobActive(data.refreshJob)
      ? "A live refresh is already running."
      : data.refreshCooldownSeconds > 0
        ? `Refresh available in ${data.refreshCooldownSeconds}s.`
        : data.refreshStatus === null
          ? "Refresh status is unavailable on this server."
          : data.refreshStatus.allowed_providers.length === 0
            ? "No ingestion providers are registered on this server."
            : null;

  return (
    <div className="rq-page rq-page--sources">
      <header className="rq-page-head">
        <div>
          <p className="rq-eyebrow">INTELLIGENCE PROVENANCE</p>
          <h1>Data sources and provider health</h1>
          <p className="rq-lede">
            Registered official providers, their ingestion health, and the
            attribution terms RESQNET records for each. Status here reflects the
            last ingestion attempt — not a guarantee that a provider is reachable
            right now.
          </p>
        </div>
        {data.mode === "live" ? (
          <div className="rq-page-scope">
            <Icon name="database" size={15} />
            <span>
              {data.sources.length} of {data.sourcesTotal} registered
            </span>
          </div>
        ) : null}
      </header>

      <RefreshPanel
        mode={data.mode}
        operatorSignedIn={operatorSignedIn}
        operatorEntryPath={operatorHref}
        job={data.refreshJob}
        status={data.refreshStatus}
        active={data.refreshJobActive}
        isHistorical={data.refreshJobIsHistorical}
        history={data.refreshHistory}
        error={data.refreshError}
        cooldownSeconds={data.refreshCooldownSeconds}
        onRefreshAll={() => data.startRefresh()}
        onRefreshProvider={(providerId) => data.startRefresh([providerId])}
        onDismissError={data.clearRefreshError}
      />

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
          {!loading && (
            <>
          <section className="rq-metrics" aria-label="Provider registry summary">
            <div className="rq-metric">
              <span className="rq-metric-label">Registered providers</span>
              <strong className="rq-metric-value">{summary.total}</strong>
              <span className="rq-metric-note">
                From the backend source registry
              </span>
            </div>
            <div className="rq-metric">
              <span className="rq-metric-label">Ever ingested</span>
              <strong className="rq-metric-value">{summary.reporting}</strong>
              <span className="rq-metric-note">
                Has at least one successful ingestion
              </span>
            </div>
            <div className="rq-metric">
              <span className="rq-metric-label">Last error recorded</span>
              <strong className="rq-metric-value rq-tone-warn">
                {summary.failing}
              </strong>
              <span className="rq-metric-note">
                Carries an error category from its last attempt
              </span>
            </div>
            <div className="rq-metric">
              <span className="rq-metric-label">Stale / unknown providers</span>
              <strong className="rq-metric-value">
                {summary.stale}
                <span className="rq-metric-of">/{summary.unknown}</span>
              </strong>
              <span className="rq-metric-note">
                Freshness state derived from provider timestamps
              </span>
            </div>
            <div className="rq-metric">
              <span className="rq-metric-label">Unavailable</span>
              <strong className="rq-metric-value">{summary.unavailable}</strong>
              <span className="rq-metric-note">
                Failed attempt with no prior success
              </span>
            </div>
          </section>

          <section className="rq-sources-note" aria-label="Licensing note">
            <Icon name="info" size={15} />
            <div>
              <strong>Licensing is reported per provider, not assumed.</strong>
              <p>
                GDACS aggregates feeds supplied by partner agencies whose reuse
                terms differ by event type. RESQNET has not confirmed a single
                GDACS dataset licence or blanket redistribution permission, so
                its card records the JRC attribution without inventing a terms
                URL. Do not redistribute GDACS-derived records without checking
                the originating provider&apos;s terms and retaining the JRC
                disclaimer. The same rule applies to every provider marked
                &ldquo;no confirmed licence URL&rdquo;.
              </p>
            </div>
            {lastIngestion ? (
              <span className="rq-sources-note-time">
                Newest successful ingestion{" "}
                {formatRelativeTime(lastIngestion, Date.now())}
              </span>
            ) : null}
          </section>
            </>
          )}

          {loading ? (
            <div className="rq-source-grid" aria-label="Loading data sources">
              {[0, 1, 2].map((index) => (
                <div key={index} className="rq-skeleton rq-skeleton--source" />
              ))}
            </div>
          ) : null}

          {failed ? (
            <StatePanel
              kind="error"
              title="The provider registry could not be loaded"
              message={data.sourcesError ?? "The data sources request failed."}
              detail="No provider health or licensing information is shown until the request succeeds. Nothing is guessed."
              action={
                <button type="button" className="rq-button" onClick={data.refresh}>
                  Retry data load
                </button>
              }
            />
          ) : null}

          {data.sourcesState === "error" && data.sources.length > 0 ? (
            <StatePanel
              kind="error"
              compact
              title="Provider refresh failed"
              message={data.sourcesError ?? "The latest refresh did not succeed."}
              detail="Showing the last successfully loaded registry values."
            />
          ) : null}

          {!loading && !failed && data.sources.length === 0 ? (
            <StatePanel
              kind="empty"
              title="No providers are registered"
              message="The backend is reachable but its source registry is empty, so there is no ingestion health to report."
              detail="Register and ingest official providers with: python -m app.ingestion.cli --provider all"
            />
          ) : null}

          {data.sources.length > 0 ? (
            <>
              <div className="rq-source-grid">
                {data.sources.map((source) => {
                  const registered =
                    allowedProviders.size === 0 || allowedProviders.has(source.id);
                  const providerReason = !operatorSignedIn
                    ? "Operator sign-in is required to refresh provider feeds."
                    : !registered
                      ? "This provider is not registered with the live refresh service."
                      : data.refreshStatus === null
                        ? "Refresh status is unavailable on this server."
                        : refreshDisabledReason;
                  return (
                    <DataSourceCard
                      key={source.id}
                      source={source}
                      now={Date.now()}
                      refreshProgress={refreshProgress.get(source.id) ?? null}
                      onRefresh={
                        operatorSignedIn && registered
                          ? (providerId) => data.startRefresh([providerId])
                          : undefined
                      }
                      refreshDisabled={providerReason !== null}
                      refreshDisabledReason={providerReason}
                    />
                  );
                })}
              </div>

              <section className="rq-panel rq-sources-foot" aria-label="Ingestion model">
                <div className="rq-panel-head">
                  <div>
                    <h2>How these records are produced</h2>
                    <p className="rq-panel-sub">
                      Server-side ingestion, triggered only by an explicit action
                    </p>
                  </div>
                </div>
                <p className="rq-panel-footnote">
                  The website reads the RESQNET API. Ingesting a provider feed
                  happens only when someone starts a manual refresh here or runs
                  the Phase 1B ingestion CLI on the server; no page load contacts
                  GDACS, NASA EONET, or USGS directly, and there is no scheduler.
                  An empty or failing provider means no fresh records were
                  ingested — it is not evidence that no hazard exists.
                </p>
                <p className="rq-panel-footnote">
                  Provider severity and status values are reproduced exactly as
                  supplied. RESQNET does not convert them into a risk score, and
                  an ingested event is not a verified citizen incident.
                </p>
              </section>
            </>
          ) : null}
        </>
      )}
    </div>
  );
}
