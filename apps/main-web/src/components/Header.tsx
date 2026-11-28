import { useEffect, useRef, useState } from "react";

import { formatShortTimestamp } from "../lib/format";
import {
  isRefreshJobActive,
  refreshDisabledReason,
  refreshHint,
} from "../lib/refresh";
import {
  OFFLINE_SHORT_LABEL,
  describeConnection,
  type ConnectionMode,
} from "../lib/showcase";
import type { RefreshJob } from "../lib/types";
import { toHref } from "../lib/router";
import Icon from "./Icon";

export default function Header({
  connection,
  lastCheckedAt,
  freshnessLabel,
  freshnessDetail,
  searchValue,
  showcase,
  refreshing,
  refreshJob,
  refreshActive,
  refreshCooldownSeconds,
  operatorSignedIn,
  operatorEmail,
  operatorHref,
  operatorActive,
  onSearch,
  onRefresh,
  onOpenNav,
}: {
  connection: ConnectionMode;
  lastCheckedAt: string | null;
  freshnessLabel: string;
  freshnessDetail: string;
  searchValue: string;
  showcase: boolean;
  refreshing: boolean;
  refreshJob: RefreshJob | null;
  refreshActive: boolean;
  refreshCooldownSeconds: number;
  operatorSignedIn: boolean;
  operatorEmail: string | null;
  operatorHref: string;
  operatorActive: boolean;
  onSearch: (query: string) => void;
  onRefresh: () => void;
  onOpenNav: () => void;
}) {
  const [query, setQuery] = useState(searchValue);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    setQuery(searchValue);
  }, [searchValue]);

  const status = describeConnection(connection);
  const jobActive = refreshActive || isRefreshJobActive(refreshJob);
  const disabledReason = jobActive
    ? "A live refresh is already running."
    : refreshDisabledReason({
        mode: showcase ? "showcase" : "live",
        job: refreshJob,
        cooldownSeconds: refreshCooldownSeconds,
        dataLoading: refreshing,
      });
  const disabled = disabledReason !== null;

  let refreshLabel = "Refresh";
  if (jobActive) {
    const totals = refreshJob?.totals;
    refreshLabel =
      totals && totals.providers_total > 0
        ? `${totals.providers_completed}/${totals.providers_total}`
        : "Refreshing";
  } else if (refreshCooldownSeconds > 0) {
    refreshLabel = `${refreshCooldownSeconds}s`;
  }

  const refreshTitle = jobActive
    ? `Live refresh in progress · ${refreshHint(refreshJob) || "contacting registered providers"}`
    : disabledReason ??
      "Start one manual ingestion job for every registered provider. No provider is polled on a schedule.";

  return (
    <header className="rq-header">
      <div className="rq-header-left">
        <button
          type="button"
          className="rq-icon-button rq-menu-button"
          onClick={onOpenNav}
          aria-label="Open navigation"
          aria-controls="rq-sidebar"
        >
          <Icon name="menu" size={18} />
        </button>
        <span className="rq-header-brand" aria-hidden="true">
          RESQNET<span>-AI</span>
        </span>
      </div>

      <form
        className="rq-search"
        role="search"
        onSubmit={(submitEvent) => {
          submitEvent.preventDefault();
          onSearch(query.trim());
          inputRef.current?.blur();
        }}
      >
        <Icon name="search" size={16} />
        <input
          ref={inputRef}
          type="search"
          value={query}
          onChange={(changeEvent) => setQuery(changeEvent.target.value)}
          placeholder="Search loaded events, providers, locations"
          aria-label="Search loaded disaster events"
          title="Search runs against the bounded event snapshot loaded by the website. It does not query the backend full-text index."
          maxLength={80}
        />
        <kbd aria-hidden="true">Enter</kbd>
      </form>

      <div className="rq-header-right">
        <div
          className="rq-header-freshness"
          title={`${freshnessDetail}${lastCheckedAt ? ` Last health check ${formatShortTimestamp(lastCheckedAt)}.` : ""}`}
        >
          <span className="rq-header-fresh-label">Last ingestion</span>
          <strong>{freshnessLabel}</strong>
          <small>{freshnessDetail}</small>
        </div>

        <span
          className={`rq-connection rq-tone-${status.tone}`}
          role="status"
          title={status.detail}
        >
          <span className="rq-dot" aria-hidden="true" />
          <span className="rq-connection-label">{status.label}</span>
        </span>

        {showcase ? (
          <span className="rq-badge rq-badge--showcase" title="Backend is disabled for this build.">
            {OFFLINE_SHORT_LABEL}
          </span>
        ) : !operatorSignedIn ? (
          <a
            className="rq-operator-entry"
            href={toHref(operatorHref)}
            title="Operator access — sign in to refresh provider feeds"
            aria-label="Operator access"
            aria-current={operatorActive ? "page" : undefined}
          >
            <Icon name="key" size={14} />
            <span>Operator</span>
          </a>
        ) : (
          <>
            <button
              type="button"
              className="rq-refresh-button"
              onClick={onRefresh}
              disabled={disabled}
              data-active={jobActive ? "true" : "false"}
              aria-busy={jobActive}
              title={refreshTitle}
              aria-label={
                jobActive ? "Live refresh in progress" : "Start manual live refresh"
              }
            >
              <Icon name="refresh" size={15} />
              <span aria-live="polite">{refreshLabel}</span>
            </button>
            <a
              className="rq-operator-entry rq-operator-entry--signed-in"
              href={toHref(operatorHref)}
              title={`Operator session active${operatorEmail ? ` · ${operatorEmail}` : ""}. Manage or end the session.`}
              aria-label="Operator session"
              aria-current={operatorActive ? "page" : undefined}
            >
              <Icon name="key" size={14} />
              <span>Operator</span>
              <span className="rq-operator-entry-dot" aria-hidden="true" />
            </a>
          </>
        )}
      </div>
    </header>
  );
}
