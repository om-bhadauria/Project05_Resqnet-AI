import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

import { AppDataProvider, useAppData } from "./data/AppDataContext";
import {
  OperatorSessionProvider,
  useOperatorSession,
} from "./data/OperatorSessionContext";
import {
  eventIdFromQuery,
  withEventQuery,
} from "./lib/eventDetail";
import { formatRelativeTime, lastIngestionTimestamp } from "./lib/format";
import {
  withWorkspaceState,
  type WorkspaceState,
} from "./lib/geospatial";
import { MODULE_UNAVAILABLE_MESSAGE, isPagePath } from "./lib/nav";
import {
  OPERATOR_PATH,
  operatorEntryPath,
  sanitizeReturnTo,
} from "./lib/operatorSession";
import { documentTitle, parseHash } from "./lib/router";
import { eventViewFromQuery } from "./lib/viewModel";
import AppShell from "./components/AppShell";
import StatePanel from "./components/StatePanel";
import EventsPage from "./pages/EventsPage";
import IncidentsPage from "./pages/IncidentsPage";
import OperatorPage from "./pages/OperatorPage";
import OverviewPage from "./pages/OverviewPage";
import SourcesPage from "./pages/SourcesPage";

const GeospatialPage = lazy(() => import("./pages/GeospatialPage"));
const WeatherPage = lazy(() => import("./pages/WeatherPage"));
const HazardMonitoringPage = lazy(() => import("./pages/HazardMonitoringPage"));
const AnalyticsPage = lazy(() => import("./pages/AnalyticsPage"));
const ReportsPage = lazy(() => import("./pages/ReportsPage"));
const RiskAnalysisPage = lazy(() => import("./pages/RiskAnalysisPage"));
const SatellitePage = lazy(() => import("./pages/SatellitePage"));
const FloodIntelligencePage = lazy(() => import("./pages/FloodIntelligencePage"));
const SafeRoutePlanningPage = lazy(() => import("./pages/SafeRoutePlanningPage"));
const HospitalsPage = lazy(() => import("./pages/HospitalsPage"));
const SheltersPage = lazy(() => import("./pages/SheltersPage"));
const ResourcesPage = lazy(() => import("./pages/ResourcesPage"));

function hazardModuleForPath(path: string): "earthquake" | "cyclone" | "wildfire" {
  if (path === "/cyclone") {
    return "cyclone";
  }
  if (path === "/wildfire") {
    return "wildfire";
  }
  return "earthquake";
}

const NOTICE_TIMEOUT_MS = 6000;

/**
 * Hash routing keeps every page addressable from a static host. The hash is
 * the only source of truth for the current route, so refreshes, script-opened
 * links, and the back button all behave consistently.
 */
function useHashRoute() {
  const [hash, setHash] = useState(() =>
    typeof window === "undefined" ? "#/overview" : window.location.hash,
  );

  useEffect(() => {
    const handleChange = () => setHash(window.location.hash);
    window.addEventListener("hashchange", handleChange);
    return () => window.removeEventListener("hashchange", handleChange);
  }, []);

  const navigate = useCallback((path: string) => {
    if (typeof window === "undefined") {
      return;
    }
    const target = `#${path}`;
    if (window.location.hash === target) {
      // Same address: refresh local state without relying on a hashchange.
      setHash(target);
      return;
    }
    window.location.hash = target;
  }, []);

  return { route: parseHash(hash), navigate };
}

function NotFoundPage({ onNavigate }: { onNavigate: (path: string) => void }) {
  return (
    <div className="rq-page">
      <StatePanel
        kind="empty"
        title="Page not found"
        message="This address does not match a page in the RESQNET-AI website shell."
        detail="Implemented modules are listed in the sidebar. Modules that are still planned stay labelled and explain their status when selected."
        action={
          <button
            type="button"
            className="rq-button"
            onClick={() => onNavigate("/overview")}
          >
            Go to Overview
          </button>
        }
      />
    </div>
  );
}

function WebsiteShell() {
  const data = useAppData();
  const operator = useOperatorSession();
  const { route, navigate } = useHashRoute();
  const [navOpen, setNavOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const now = Date.now();

  const activePath = route.path;
  const known = isPagePath(activePath);

  useEffect(() => {
    setNavOpen(false);
  }, [activePath]);

  useEffect(() => {
    if (typeof document === "undefined") {
      return;
    }
    document.title = known
      ? documentTitle(activePath)
      : "Page not found · RESQNET-AI";
  }, [activePath, known]);

  useEffect(() => {
    if (!notice) {
      return;
    }
    const timer = window.setTimeout(() => setNotice(null), NOTICE_TIMEOUT_MS);
    return () => window.clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    if (data.refreshError) {
      setNotice(data.refreshError);
    }
  }, [data.refreshError]);

  useEffect(() => {
    if (operator.notice) {
      setNotice(operator.notice);
    }
  }, [operator.notice]);

  useEffect(() => {
    if (!navOpen) {
      return;
    }
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setNavOpen(false);
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [navOpen]);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    window.scrollTo({ top: 0, behavior: "auto" });
  }, [activePath]);

  const lastIngestion = useMemo(
    () => lastIngestionTimestamp(data.sources),
    [data.sources],
  );

  let freshnessLabel = "None recorded";
  let freshnessDetail =
    data.sources.length === 0
      ? "No providers registered in the backend"
      : "No successful ingestion recorded yet";

  if (data.mode === "showcase") {
    freshnessLabel = "Not connected";
    freshnessDetail = "Offline showcase build · no backend requests";
  } else if (data.connection === "offline") {
    freshnessLabel = "Unavailable";
    freshnessDetail = "No backend connection · no provider timestamps";
  } else if (lastIngestion) {
    freshnessLabel = formatRelativeTime(lastIngestion, now);
    freshnessDetail = `Newest successful ingestion across ${data.sources.length} registered provider${
      data.sources.length === 1 ? "" : "s"
    }`;
  } else if (data.connection === "checking" || data.sourcesState === "loading") {
    freshnessLabel = "Checking";
    freshnessDetail = "Reading the provider registry";
  }

  const searchValue =
    route.path === "/events" ? (route.query.get("q") ?? "") : "";

  const currentLocation = useMemo(() => {
    const query = route.query.toString();
    return `${route.path}${query ? `?${query}` : ""}`;
  }, [route.path, route.query]);

  // Only known public pages can be resumed after sign-in. On the operator page
  // itself the requested destination comes from its own query parameter.
  const operatorReturnTo = sanitizeReturnTo(
    route.path === OPERATOR_PATH
      ? route.query.get("returnTo")
      : currentLocation,
  );
  const operatorHref = operatorEntryPath(operatorReturnTo);

  const handleNavigate = useCallback(
    (path: string) => {
      navigate(path);
      setNavOpen(false);
    },
    [navigate],
  );

  const handleSearch = useCallback(
    (query: string) => {
      const params = new URLSearchParams();
      if (query) {
        params.set("q", query);
      }
      // Keep the active Disaster Events view so a header search does not
      // silently move the user from Stale & Historical back to All records.
      const view =
        route.path === "/events" ? eventViewFromQuery(route.query.get("view")) : "all";
      if (view !== "all") {
        params.set("view", view);
      }
      const serialized = params.toString();
      navigate(`/events${serialized ? `?${serialized}` : ""}`);
      setNavOpen(false);
    },
    [navigate, route.path, route.query],
  );

  const handleModuleUnavailable = useCallback(
    (label: string, detail?: string) => {
      setNotice(`${label} — ${detail ?? MODULE_UNAVAILABLE_MESSAGE}`);
    },
    [],
  );

  const handleDismissNotice = useCallback(() => {
    setNotice(null);
    operator.dismissNotice();
  }, [operator]);

  const selectedEventId = eventIdFromQuery(route.query);

  const handleEventSelect = useCallback(
    (eventId: string | null) => {
      const query = withEventQuery(route.query, eventId);
      const serialized = query.toString();
      navigate(`${route.path}${serialized ? `?${serialized}` : ""}`);
    },
    [navigate, route.path, route.query],
  );

  const handleWorkspaceState = useCallback(
    (patch: Partial<WorkspaceState>) => {
      const query = withWorkspaceState(route.query, patch);
      const serialized = query.toString();
      const path =
        route.path === "/geospatial" || route.path === "/map"
          ? route.path
          : "/map";
      navigate(`${path}${serialized ? `?${serialized}` : ""}`);
    },
    [navigate, route.path, route.query],
  );

  if (known && (route.path === "/map" || route.path === "/geospatial")) {
    const variant = route.path === "/geospatial" ? "legacy" : "global";
    return (
      <Suspense
        fallback={
          <div className="rq-geo-workspace">
            <div className="rq-geo-suspense" role="status">
              <span className="rq-spinner" />
              {variant === "legacy"
                ? "Loading the compatibility workspace"
                : "Loading the global disaster map"}
            </div>
          </div>
        }
      >
        <GeospatialPage
          variant={variant}
          query={route.query}
          selectedEventId={selectedEventId}
          onEventSelect={handleEventSelect}
          onWorkspaceState={handleWorkspaceState}
          onNavigate={handleNavigate}
        />
      </Suspense>
    );
  }

  let page: ReactNode;
  if (!route.isKnown || !known) {
    page = <NotFoundPage onNavigate={handleNavigate} />;
  } else if (route.path === "/events") {
    page = (
      <EventsPage
        initialQuery={searchValue}
        initialView={eventViewFromQuery(route.query.get("view"))}
        selectedEventId={selectedEventId}
        onEventSelect={handleEventSelect}
        onNavigate={handleNavigate}
      />
    );
  } else if (route.path === "/sources") {
    page = <SourcesPage />;
  } else if (route.path === OPERATOR_PATH) {
    page = (
      <OperatorPage returnTo={operatorReturnTo} onNavigate={handleNavigate} />
    );
  } else if (route.path === "/incidents") {
    page = <IncidentsPage />;
  } else if (
    route.path === "/analytics" ||
    route.path === "/reports" ||
    route.path === "/risk"
  ) {
    page = (
      <Suspense
        fallback={
          <div className="rq-page">
            <StatePanel
              kind="loading"
              compact
              title="Loading the analytics workspace"
              message="Loading the record query layer and chart components."
            />
          </div>
        }
      >
        {route.path === "/analytics" ? (
          <AnalyticsPage />
        ) : route.path === "/reports" ? (
          <ReportsPage />
        ) : (
          <RiskAnalysisPage />
        )}
      </Suspense>
    );
  } else if (route.path === "/flood") {
    page = (
      <Suspense
        fallback={
          <div className="rq-page">
            <StatePanel
              kind="loading"
              compact
              title="Loading Flood Intelligence"
              message="Loading rainfall, observed flood events, and heuristic risk assessment layers."
            />
          </div>
        }
      >
        <FloodIntelligencePage />
      </Suspense>
    );
  } else if (route.path === "/routes") {
    page = (
      <Suspense
        fallback={
          <div className="rq-page">
            <StatePanel
              kind="loading"
              compact
              title="Loading Safe Route Planning"
              message="Loading routing provider status, corridor closures, and map overlays."
            />
          </div>
        }
      >
        <SafeRoutePlanningPage query={route.query} />
      </Suspense>
    );
  } else if (route.path === "/hospitals") {
    page = (
      <Suspense
        fallback={
          <div className="rq-page">
            <StatePanel
              kind="loading"
              compact
              title="Loading Hospitals & Medical Infrastructure"
              message="Loading facility registry, operational status, and capacity freshness."
            />
          </div>
        }
      >
        <HospitalsPage onNavigate={handleNavigate} />
      </Suspense>
    );
  } else if (route.path === "/shelters") {
    page = (
      <Suspense
        fallback={
          <div className="rq-page">
            <StatePanel
              kind="loading"
              compact
              title="Loading Shelters & Safe Zones"
              message="Loading shelter registry, verification state, capacity freshness, and flood context."
            />
          </div>
        }
      >
        <SheltersPage onNavigate={handleNavigate} />
      </Suspense>
    );
  } else if (route.path === "/resources") {
    page = (
      <Suspense
        fallback={
          <div className="rq-page">
            <StatePanel
              kind="loading"
              compact
              title="Loading Emergency Resources"
              message="Loading resource catalog, storage inventory, requests, and movement audit."
            />
          </div>
        }
      >
        <ResourcesPage onNavigate={handleNavigate} />
      </Suspense>
    );
  } else if (route.path === "/satellite") {
    page = (
      <Suspense
        fallback={
          <div className="rq-page">
            <StatePanel
              kind="loading"
              compact
              title="Loading the satellite intelligence workspace"
              message="Loading the AOI workflow and processing components."
            />
          </div>
        }
      >
        <SatellitePage />
      </Suspense>
    );
  } else if (
    route.path === "/weather" ||
    route.path === "/earthquake" ||
    route.path === "/cyclone" ||
    route.path === "/wildfire"
  ) {
    page = (
      <Suspense
        fallback={
          <div className="rq-page">
            <StatePanel
              kind="loading"
              compact
              title="Loading the intelligence workspace"
              message="The map renderer and shared event components are loading."
            />
          </div>
        }
      >
        {route.path === "/weather" ? (
          <WeatherPage
            query={route.query}
            selectedEventId={selectedEventId}
            onNavigate={handleNavigate}
          />
        ) : (
          <HazardMonitoringPage
            key={hazardModuleForPath(route.path)}
            moduleId={hazardModuleForPath(route.path)}
            selectedEventId={selectedEventId}
            onEventSelect={handleEventSelect}
          />
        )}
      </Suspense>
    );
  } else {
    page = (
      <OverviewPage
        selectedEventId={selectedEventId}
        onEventSelect={handleEventSelect}
        onNavigate={handleNavigate}
        onModuleUnavailable={handleModuleUnavailable}
        operatorSignedIn={operator.signedIn}
        operatorPath={operatorHref}
        showcase={data.mode === "showcase"}
      />
    );
  }

  return (
    <AppShell
      route={known ? route.path : ""}
      immersive={route.path === "/overview"}
      connection={data.connection}
      lastCheckedAt={data.lastCheckedAt}
      freshnessLabel={freshnessLabel}
      freshnessDetail={freshnessDetail}
      searchValue={searchValue}
      showcase={data.mode === "showcase"}
      refreshing={data.isRefreshing}
      refreshJob={data.refreshJob}
      refreshActive={data.refreshJobActive}
      refreshCooldownSeconds={data.refreshCooldownSeconds}
      operatorSignedIn={operator.signedIn}
      operatorEmail={operator.user?.email ?? null}
      operatorHref={operatorHref}
      operatorActive={route.path === OPERATOR_PATH}
      navOpen={navOpen}
      notice={notice}
      onNavigate={handleNavigate}
      onSearch={handleSearch}
      onRefresh={() => data.startRefresh()}
      onOpenNav={() => setNavOpen(true)}
      onCloseNav={() => setNavOpen(false)}
      onModuleUnavailable={handleModuleUnavailable}
      onDismissNotice={handleDismissNotice}
    >
      {page}
    </AppShell>
  );
}

export default function RootApp() {
  return (
    <OperatorSessionProvider>
      <AppDataProvider>
        <WebsiteShell />
      </AppDataProvider>
    </OperatorSessionProvider>
  );
}
