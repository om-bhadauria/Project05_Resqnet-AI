import { displayLabel, formatRelativeTime, formatTimestamp } from "../lib/format";
import {
  providerDisplayName,
  refreshProviderLabel,
} from "../lib/refresh";
import type {
  DataSourceRecord,
  RefreshProviderProgress,
} from "../lib/types";
import { insertedRecords, resolveSourceStatus } from "../lib/viewModel";
import { AvailabilityBadge, FreshnessBadge, HazardChip } from "./Badges";
import Icon from "./Icon";

function counterValue(value: number | null): string {
  return value === null ? "—" : String(value);
}

const PROVIDER_TONES: Record<string, string> = {
  pending: "neutral",
  running: "neutral",
  succeeded: "good",
  partial: "warn",
  failed: "bad",
};

export default function DataSourceCard({
  source,
  now,
  refreshProgress = null,
  onRefresh,
  refreshDisabled = false,
  refreshDisabledReason = null,
}: {
  source: DataSourceRecord;
  now: number;
  refreshProgress?: RefreshProviderProgress | null;
  onRefresh?: (providerId: string) => void;
  refreshDisabled?: boolean;
  refreshDisabledReason?: string | null;
}) {
  const inserted = insertedRecords(source);
  const availability = resolveSourceStatus(source);
  const countersRecorded =
    source.last_accepted_records !== null ||
    source.last_received_records !== null;

  return (
    <article className="rq-source-card" aria-label={`${source.name} provider`}>
      <header className="rq-source-card-head">
        <div>
          <div className="rq-source-title">
            <h2>{source.name}</h2>
            <span className="rq-badge rq-badge--subtle">
              {displayLabel(source.category)}
            </span>
            <AvailabilityBadge status={availability} />
            <span
              className="rq-badge rq-badge--subtle"
              title="Whether the server-side ingestion adapters run this provider."
            >
              {source.enabled ? "Ingestion enabled" : "Ingestion disabled"}
            </span>
          </div>
          <p className="rq-source-sub">
            {source.data_format ?? "Data format not recorded"} ·{" "}
            {source.geographic_coverage ?? "Coverage not recorded"}
          </p>
        </div>
        <FreshnessBadge value={source.freshness} />
      </header>

      <div className="rq-source-hazards">
        {source.supported_hazards.map((hazard) => (
          <HazardChip
            key={hazard}
            hazard={hazard}
            label={displayLabel(hazard)}
          />
        ))}
      </div>

      <dl className="rq-source-health">
        <div>
          <dt>Last ingestion attempt</dt>
          <dd>
            {source.last_ingestion_attempted_at ? (
              <>
                {formatTimestamp(source.last_ingestion_attempted_at)}
                <span className="rq-kv-sub">
                  {formatRelativeTime(source.last_ingestion_attempted_at, now)}
                </span>
              </>
            ) : (
              "No attempt recorded"
            )}
          </dd>
        </div>
        <div>
          <dt>Last successful ingestion</dt>
          <dd>
            {source.last_successful_ingestion_at ? (
              <>
                {formatTimestamp(source.last_successful_ingestion_at)}
                <span className="rq-kv-sub">
                  {formatRelativeTime(source.last_successful_ingestion_at, now)}
                </span>
              </>
            ) : (
              "No successful ingestion recorded"
            )}
          </dd>
        </div>
        <div>
          <dt>Last successful provider fetch</dt>
          <dd>
            {source.last_successful_update_at
              ? formatTimestamp(source.last_successful_update_at)
              : "No successful fetch recorded"}
          </dd>
        </div>
        <div>
          <dt>Expected update cadence</dt>
          <dd>
            {source.expected_update_interval_minutes !== null
              ? `About every ${source.expected_update_interval_minutes} min`
              : "Not stated by the provider"}
          </dd>
        </div>
        <div>
          <dt>Last error category</dt>
          <dd>
            {source.last_error_category
              ? displayLabel(source.last_error_category)
              : "No error recorded"}
          </dd>
        </div>
        <div>
          <dt>Authentication</dt>
          <dd>
            {source.authentication.required
              ? source.authentication.note ?? "Required"
              : "Not required"}
          </dd>
        </div>
      </dl>

      <div className="rq-counters" aria-label="Last ingestion counters">
        <div>
          <span>Received</span>
          <strong>{counterValue(source.last_received_records)}</strong>
        </div>
        <div>
          <span>Accepted</span>
          <strong>{counterValue(source.last_accepted_records)}</strong>
        </div>
        <div>
          <span>Rejected</span>
          <strong>{counterValue(source.last_rejected_records)}</strong>
        </div>
        <div>
          <span>Inserted</span>
          <strong>{counterValue(inserted)}</strong>
        </div>
        <div>
          <span>Updated</span>
          <strong>{counterValue(source.last_updated_records)}</strong>
        </div>
        <div>
          <span>Duplicates</span>
          <strong>{counterValue(source.last_duplicate_records)}</strong>
        </div>
      </div>
      <p className="rq-counter-note">
        {countersRecorded
          ? inserted === null
            ? "Inserted is not shown because this record is missing at least one of the accepted, updated, or duplicate counters."
            : "Inserted is derived as accepted − updated − duplicates; the API does not expose it as a separate field. Accepted counts inserted, updated, and duplicate records."
          : "No ingestion counters have been recorded for this provider yet."}
      </p>

      <footer className="rq-source-card-foot">
        {onRefresh ? (
          <div className="rq-source-refresh">
            <div className="rq-source-refresh-main">
              <button
                type="button"
                className="rq-button rq-button--ghost rq-source-refresh-button"
                onClick={() => onRefresh(source.id)}
                disabled={refreshDisabled}
                data-active={
                  refreshProgress?.status === "running" ? "true" : "false"
                }
                title={
                  refreshDisabledReason ??
                  `Run the registered ingestion adapter for ${providerDisplayName(source.id)} only.`
                }
                aria-label={`Refresh ${providerDisplayName(source.id)} feed only`}
              >
                <Icon name="refresh" size={13} />
                Refresh feed
              </button>
              {refreshProgress ? (
                <span className="rq-source-refresh-state">
                  <span
                    className={`rq-tone-${
                      PROVIDER_TONES[refreshProgress.status] ?? "neutral"
                    }`}
                  >
                    {refreshProviderLabel(refreshProgress)}
                  </span>
                  <span className="rq-source-refresh-counts">
                    {refreshProgress.inserted} new · {refreshProgress.updated}{" "}
                    updated · {refreshProgress.duplicates} unchanged
                  </span>
                </span>
              ) : (
                <span className="rq-source-refresh-state rq-muted-note">
                  No refresh job result for this provider yet.
                </span>
              )}
            </div>
            {refreshProgress?.error_detail ? (
              <p className="rq-source-refresh-error">
                {refreshProgress.error_detail}
              </p>
            ) : null}
          </div>
        ) : null}
        <div className="rq-source-links">
          {source.documentation_url ? (
            <a
              href={source.documentation_url}
              target="_blank"
              rel="noopener noreferrer"
            >
              Official source documentation
              <Icon name="external" size={13} />
            </a>
          ) : (
            <span className="rq-muted-note">No documentation URL recorded.</span>
          )}
          {source.license_url ? (
            <a href={source.license_url} target="_blank" rel="noopener noreferrer">
              Licence and reuse terms
              <Icon name="external" size={13} />
            </a>
          ) : (
            <span className="rq-muted-note">
              No confirmed licence URL recorded — do not assume reuse rights.
            </span>
          )}
        </div>
        {source.attribution ? (
          <p className="rq-attribution">{source.attribution}</p>
        ) : (
          <p className="rq-attribution rq-muted-note">
            No attribution text recorded for this provider.
          </p>
        )}
      </footer>
    </article>
  );
}
