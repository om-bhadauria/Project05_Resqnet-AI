import type { ReactNode } from "react";

import { toHref } from "../lib/router";
import type { ConnectionMode } from "../lib/showcase";
import type { RefreshJob } from "../lib/types";
import Header from "./Header";
import Sidebar from "./Sidebar";

export interface AppShellProps {
  route: string;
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
  navOpen: boolean;
  notice: string | null;
  onNavigate: (path: string) => void;
  onSearch: (query: string) => void;
  onRefresh: () => void;
  onOpenNav: () => void;
  onCloseNav: () => void;
  onModuleUnavailable: (label: string, detail?: string) => void;
  onDismissNotice: () => void;
  /**
   * The immersive Overview owns the whole viewport: no sidebar, no global
   * header, no footer scroll container. Navigation, search, and telemetry live
   * in the map's floating chrome instead.
   */
  immersive?: boolean;
  children: ReactNode;
}

export default function AppShell({
  route,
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
  navOpen,
  notice,
  onNavigate,
  onSearch,
  onRefresh,
  onOpenNav,
  onCloseNav,
  onModuleUnavailable,
  onDismissNotice,
  immersive = false,
  children,
}: AppShellProps) {
  const toast = (
    <div className="rq-toast-region" aria-live="polite" aria-atomic="true">
      {notice ? (
        <div className="rq-toast" role="status">
          <span>{notice}</span>
          <button
            type="button"
            className="rq-icon-button"
            onClick={onDismissNotice}
            aria-label="Dismiss notice"
          >
            ×
          </button>
        </div>
      ) : null}
    </div>
  );

  if (immersive) {
    return (
      <div className="rq-app rq-app--immersive" data-nav-open="false">
        <a className="rq-skip-link" href="#rq-main">
          Skip to map workspace
        </a>

        <div className="rq-main rq-main--immersive">
          <div className="rq-scroll rq-scroll--immersive">
            <div
              id="rq-main"
              className="rq-content rq-content--immersive"
              tabIndex={-1}
            >
              {children}
            </div>
          </div>
        </div>

        {toast}
      </div>
    );
  }

  return (
    <div className="rq-app" data-nav-open={navOpen ? "true" : "false"}>
      <a className="rq-skip-link" href="#rq-main">
        Skip to main content
      </a>

      <Sidebar
        route={route}
        connection={connection}
        showcase={showcase}
        operatorSignedIn={operatorSignedIn}
        operatorHref={operatorHref}
        navOpen={navOpen}
        onNavigate={onNavigate}
        onModuleUnavailable={onModuleUnavailable}
        onClose={onCloseNav}
      />

      <div className="rq-main">
        <Header
          connection={connection}
          lastCheckedAt={lastCheckedAt}
          freshnessLabel={freshnessLabel}
          freshnessDetail={freshnessDetail}
          searchValue={searchValue}
          showcase={showcase}
          refreshing={refreshing}
          refreshJob={refreshJob}
          refreshActive={refreshActive}
          refreshCooldownSeconds={refreshCooldownSeconds}
          operatorSignedIn={operatorSignedIn}
          operatorEmail={operatorEmail}
          operatorHref={operatorHref}
          operatorActive={operatorActive}
          onSearch={onSearch}
          onRefresh={onRefresh}
          onOpenNav={onOpenNav}
        />

        <div className="rq-scroll">
          <main id="rq-main" className="rq-content" tabIndex={-1}>
            {children}
          </main>
          <footer className="rq-footer">
            <span>
              Official provider records · Source severity is not a RESQNET risk
              score · Not an emergency dispatch service
            </span>
            <span className="rq-footer-links">
              <a
                href="https://www.openstreetmap.org/copyright"
                target="_blank"
                rel="noopener noreferrer"
              >
                © OpenStreetMap contributors
              </a>
              <a href={toHref("/sources")} onClick={(event) => {
                event.preventDefault();
                onNavigate("/sources");
              }}>
                Data sources &amp; licences
              </a>
            </span>
          </footer>
        </div>
      </div>

      <button
        type="button"
        className="rq-scrim"
        onClick={onCloseNav}
        tabIndex={navOpen ? 0 : -1}
        aria-label="Close navigation"
      />

      {toast}
    </div>
  );
}
