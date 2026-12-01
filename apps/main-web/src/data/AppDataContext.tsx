import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { ReactNode } from "react";

import {
  ApiClient,
  ApiError,
  MISSING_API_CONFIG_MESSAGE,
  createConfiguredApiClient,
  errorMessage,
  isAbortError,
} from "../lib/api";
import { RefreshController } from "../lib/refresh";
import {
  OPERATOR_SESSION_EXPIRED_MESSAGE,
  OPERATOR_SIGN_IN_REQUIRED_MESSAGE,
} from "../lib/operatorSession";
import { useOperatorSession } from "./OperatorSessionContext";
import {
  deriveConnectionMode,
  isShowcaseRequested,
  type ConnectionMode,
} from "../lib/showcase";
import type {
  DataSourceRecord,
  DisasterEvent,
  Envelope,
  HealthData,
  HazardTaxonomy,
  LoadState,
  RefreshJob,
  RefreshStatusData,
} from "../lib/types";

const EVENTS_PAGE_SIZE = 200;
const EVENTS_MAX_PAGES = 3;

export interface AppDataValue {
  mode: "live" | "showcase";
  connection: ConnectionMode;
  connectionDetail: string | null;
  lastCheckedAt: string | null;
  client: ApiClient;
  health: HealthData | null;
  hazards: HazardTaxonomy | null;
  hazardsState: LoadState;
  hazardsError: string | null;
  sources: DataSourceRecord[];
  sourcesState: LoadState;
  sourcesError: string | null;
  sourcesTotal: number;
  events: DisasterEvent[];
  eventsState: LoadState;
  eventsError: string | null;
  eventsTotal: number;
  eventsTruncated: boolean;
  isRefreshing: boolean;
  refresh: () => void;
  /** Server-reported manual refresh state; null when the endpoint is unavailable. */
  refreshStatus: RefreshStatusData | null;
  /** Job the user started or an active job adopted from the server. */
  refreshJob: RefreshJob | null;
  refreshJobActive: boolean;
  refreshError: string | null;
  refreshCooldownSeconds: number;
  /** Start one manual ingestion job, for every provider or the given subset. */
  startRefresh: (providers?: string[]) => void;
  clearRefreshError: () => void;
}

const AppDataContext = createContext<AppDataValue | null>(null);

interface EventSnapshot {
  events: DisasterEvent[];
  total: number;
  truncated: boolean;
}

async function loadEventSnapshot(
  client: ApiClient,
  signal: AbortSignal,
): Promise<EventSnapshot> {
  const events: DisasterEvent[] = [];
  let total = 0;
  for (let page = 0; page < EVENTS_MAX_PAGES; page += 1) {
    const envelope = await client.getList<DisasterEvent>("events", {
      query: { limit: EVENTS_PAGE_SIZE, offset: page * EVENTS_PAGE_SIZE },
      signal,
    });
    total = envelope.meta.total;
    events.push(...envelope.data);
    if (envelope.data.length === 0 || events.length >= total) {
      break;
    }
  }
  return { events, total, truncated: events.length < total };
}

export function AppDataProvider({
  children,
  apiClient,
  env,
  isProd,
}: {
  children: ReactNode;
  apiClient?: ApiClient;
  env?: unknown;
  isProd?: boolean;
}) {
  const effectiveEnv = env ?? import.meta.env;
  const showcaseRequested = useMemo(
    () => isShowcaseRequested(effectiveEnv),
    [effectiveEnv],
  );
  const [client] = useState(
    () => apiClient ?? createConfiguredApiClient(effectiveEnv, { isProd }),
  );
  const unconfigured = !showcaseRequested && !client.isConfigured;
  const operator = useOperatorSession();
  const getOperatorToken = operator.getToken;
  const expireOperator = operator.expire;
  const operatorSignedIn = operator.session !== null;

  const [connection, setConnection] = useState<ConnectionMode>(
    showcaseRequested || unconfigured ? "offline" : "checking",
  );
  const [connectionDetail, setConnectionDetail] = useState<string | null>(
    unconfigured ? MISSING_API_CONFIG_MESSAGE : null,
  );
  const [lastCheckedAt, setLastCheckedAt] = useState<string | null>(null);
  const [health, setHealth] = useState<HealthData | null>(null);

  const [hazards, setHazards] = useState<HazardTaxonomy | null>(null);
  const [hazardsState, setHazardsState] = useState<LoadState>(
    showcaseRequested ? "idle" : unconfigured ? "error" : "loading",
  );
  const [hazardsError, setHazardsError] = useState<string | null>(
    unconfigured ? MISSING_API_CONFIG_MESSAGE : null,
  );

  const [sources, setSources] = useState<DataSourceRecord[]>([]);
  const [sourcesState, setSourcesState] = useState<LoadState>(
    showcaseRequested ? "idle" : unconfigured ? "error" : "loading",
  );
  const [sourcesError, setSourcesError] = useState<string | null>(
    unconfigured ? MISSING_API_CONFIG_MESSAGE : null,
  );
  const [sourcesTotal, setSourcesTotal] = useState(0);

  const [events, setEvents] = useState<DisasterEvent[]>([]);
  const [eventsState, setEventsState] = useState<LoadState>(
    showcaseRequested ? "idle" : unconfigured ? "error" : "loading",
  );
  const [eventsError, setEventsError] = useState<string | null>(
    unconfigured ? MISSING_API_CONFIG_MESSAGE : null,
  );
  const [eventsTotal, setEventsTotal] = useState(0);
  const [eventsTruncated, setEventsTruncated] = useState(false);

  const [isRefreshing, setIsRefreshing] = useState(false);
  const [refreshStatus, setRefreshStatus] = useState<RefreshStatusData | null>(
    null,
  );
  const [refreshJob, setRefreshJob] = useState<RefreshJob | null>(null);
  const [refreshJobActive, setRefreshJobActive] = useState(false);
  const [refreshError, setRefreshError] = useState<string | null>(null);
  const [refreshCooldownSeconds, setRefreshCooldownSeconds] = useState(0);
  const controllerRef = useRef<AbortController | null>(null);
  const refreshControllerRef = useRef<RefreshController | null>(null);

  const applyRefreshStatus = useCallback((status: RefreshStatusData | null) => {
    if (!status) {
      setRefreshStatus(null);
      return;
    }
    setRefreshStatus(status);
    const refreshController = refreshControllerRef.current;
    if (
      status.active_job &&
      refreshController &&
      !refreshController.isActive()
    ) {
      // Another tab or a previous page load started this job. Follow it
      // instead of creating a second one. The controller refuses to poll
      // without an operator token.
      void refreshController.track(status.active_job);
    } else if (!status.active_job && status.latest_job) {
      setRefreshJob(status.latest_job);
    }
    if (!refreshController?.isActive()) {
      setRefreshCooldownSeconds(
        status.cooldown_active ? status.cooldown_retry_after_seconds : 0,
      );
    }
  }, []);

  /**
   * Refresh state is operator-scoped. Anonymous visitors never call the
   * protected status endpoint, so a public page load produces no 401 noise.
   */
  const syncRefreshStatus = useCallback(
    async (signal?: AbortSignal) => {
      if (showcaseRequested) {
        setRefreshStatus(null);
        return;
      }
      const token = getOperatorToken();
      if (!token) {
        setRefreshStatus(null);
        setRefreshJob(null);
        setRefreshJobActive(false);
        setRefreshCooldownSeconds(0);
        return;
      }
      try {
        const envelope = await client.get<Envelope<RefreshStatusData>>(
          "ingestion/refresh/status",
          { signal, token },
        );
        if (signal?.aborted) {
          return;
        }
        applyRefreshStatus(envelope.data);
      } catch (error) {
        if (isAbortError(error)) {
          return;
        }
        setRefreshStatus(null);
        if (error instanceof ApiError && error.status === 401) {
          expireOperator(OPERATOR_SESSION_EXPIRED_MESSAGE);
        }
      }
    },
    [
      applyRefreshStatus,
      client,
      expireOperator,
      getOperatorToken,
      showcaseRequested,
    ],
  );

  const refresh = useCallback(() => {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    const { signal } = controller;

    if (showcaseRequested) {
      setConnection("offline");
      setConnectionDetail(
        "Offline showcase mode is enabled for this build. No backend requests are made.",
      );
      setLastCheckedAt(new Date().toISOString());
      setHazardsState("idle");
      setSourcesState("idle");
      setEventsState("idle");
      setRefreshStatus(null);
      setRefreshJob(null);
      setRefreshJobActive(false);
      setRefreshCooldownSeconds(0);
      setIsRefreshing(false);
      return;
    }

    if (!client.isConfigured) {
      setHealth(null);
      setConnection("offline");
      setConnectionDetail(MISSING_API_CONFIG_MESSAGE);
      setLastCheckedAt(new Date().toISOString());
      setHazardsState("error");
      setHazardsError(MISSING_API_CONFIG_MESSAGE);
      setSourcesState("error");
      setSourcesError(MISSING_API_CONFIG_MESSAGE);
      setEventsState("error");
      setEventsError(MISSING_API_CONFIG_MESSAGE);
      setIsRefreshing(false);
      return;
    }

    setIsRefreshing(true);
    setEventsState("loading");
    setSourcesState("loading");
    setHazardsState("loading");
    setConnection("checking");

    void (async () => {
      try {
        const healthEnvelope = await client.get<Envelope<HealthData>>("health", {
          signal,
        });
        setHealth(healthEnvelope.data);
        setConnectionDetail(null);
      } catch (error) {
        if (isAbortError(error)) {
          return;
        }
        setHealth(null);
        setConnection("offline");
        setConnectionDetail(errorMessage(error));
        setLastCheckedAt(new Date().toISOString());
        const message = errorMessage(error);
        setEventsState("error");
        setEventsError(message);
        setSourcesState("error");
        setSourcesError(message);
        setHazardsState("error");
        setHazardsError(message);
        setIsRefreshing(false);
        return;
      }

      const results = await Promise.allSettled([
        client.get<Envelope<HazardTaxonomy>>("hazards", { signal }),
        client.getList<DataSourceRecord>("sources", {
          query: { limit: 200 },
          signal,
        }),
        loadEventSnapshot(client, signal),
      ]);

      if (signal.aborted) {
        return;
      }

      let failures = 0;

      const hazardsResult = results[0];
      if (hazardsResult.status === "fulfilled") {
        setHazards(hazardsResult.value.data);
        setHazardsError(null);
        setHazardsState("ready");
      } else if (!isAbortError(hazardsResult.reason)) {
        failures += 1;
        setHazardsError(errorMessage(hazardsResult.reason));
        setHazardsState("error");
      }

      const sourcesResult = results[1];
      if (sourcesResult.status === "fulfilled") {
        setSources(sourcesResult.value.data);
        setSourcesTotal(sourcesResult.value.meta.total);
        setSourcesError(null);
        setSourcesState("ready");
      } else if (!isAbortError(sourcesResult.reason)) {
        failures += 1;
        setSourcesError(errorMessage(sourcesResult.reason));
        setSourcesState("error");
      }

      const eventsResult = results[2];
      if (eventsResult.status === "fulfilled") {
        setEvents(eventsResult.value.events);
        setEventsTotal(eventsResult.value.total);
        setEventsTruncated(eventsResult.value.truncated);
        setEventsError(null);
        setEventsState("ready");
      } else if (!isAbortError(eventsResult.reason)) {
        failures += 1;
        setEventsError(errorMessage(eventsResult.reason));
        setEventsState("error");
      }

      setConnection(
        deriveConnectionMode({
          showcaseRequested: false,
          healthOk: true,
          datasetFailures: failures,
        }),
      );
      setLastCheckedAt(new Date().toISOString());

      await syncRefreshStatus(signal);

      setIsRefreshing(false);
    })();
  }, [client, showcaseRequested, syncRefreshStatus]);

  const refreshRef = useRef(refresh);
  useEffect(() => {
    refreshRef.current = refresh;
  }, [refresh]);

  const [refreshController] = useState(
    () =>
      new RefreshController({
        client,
        mode: showcaseRequested ? "showcase" : "live",
        getToken: getOperatorToken,
        onUnauthorized: () => expireOperator(OPERATOR_SESSION_EXPIRED_MESSAGE),
        onJob: setRefreshJob,
        onActiveChange: setRefreshJobActive,
        onError: setRefreshError,
        onCooldown: setRefreshCooldownSeconds,
        onComplete: () => refreshRef.current(),
      }),
  );
  refreshControllerRef.current = refreshController;

  const startRefresh = useCallback(
    (providers?: string[]) => {
      if (providers && providers.length === 0) {
        return;
      }
      if (!getOperatorToken()) {
        setRefreshError(OPERATOR_SIGN_IN_REQUIRED_MESSAGE);
        return;
      }
      void refreshController.start(providers);
    },
    [getOperatorToken, refreshController],
  );

  const clearRefreshError = useCallback(() => setRefreshError(null), []);

  const wasOperatorSignedIn = useRef(operatorSignedIn);
  useEffect(() => {
    if (wasOperatorSignedIn.current && !operatorSignedIn) {
      refreshControllerRef.current?.cancel();
      setRefreshStatus(null);
      setRefreshJob(null);
      setRefreshJobActive(false);
      setRefreshCooldownSeconds(0);
      setRefreshError(null);
    }
    wasOperatorSignedIn.current = operatorSignedIn;
  }, [operatorSignedIn]);

  useEffect(() => {
    if (operatorSignedIn) {
      void syncRefreshStatus();
    }
  }, [operatorSignedIn, syncRefreshStatus]);

  useEffect(() => {
    if (refreshCooldownSeconds <= 0) {
      return;
    }
    const timer = setTimeout(() => {
      setRefreshCooldownSeconds((current) => Math.max(0, current - 1));
    }, 1000);
    return () => clearTimeout(timer);
  }, [refreshCooldownSeconds]);

  useEffect(() => {
    refresh();
    return () => {
      controllerRef.current?.abort();
      refreshControllerRef.current?.cancel();
    };
  }, [refresh]);

  const value = useMemo<AppDataValue>(
    () => ({
      mode: showcaseRequested ? "showcase" : "live",
      connection,
      connectionDetail,
      lastCheckedAt,
      client,
      health,
      hazards,
      hazardsState,
      hazardsError,
      sources,
      sourcesState,
      sourcesError,
      sourcesTotal,
      events,
      eventsState,
      eventsError,
      eventsTotal,
      eventsTruncated,
      isRefreshing,
      refresh,
      refreshStatus,
      refreshJob,
      refreshJobActive,
      refreshError,
      refreshCooldownSeconds,
      startRefresh,
      clearRefreshError,
    }),
    [
      showcaseRequested,
      connection,
      connectionDetail,
      lastCheckedAt,
      client,
      health,
      hazards,
      hazardsState,
      hazardsError,
      sources,
      sourcesState,
      sourcesError,
      sourcesTotal,
      events,
      eventsState,
      eventsError,
      eventsTotal,
      eventsTruncated,
      isRefreshing,
      refresh,
      refreshStatus,
      refreshJob,
      refreshJobActive,
      refreshError,
      refreshCooldownSeconds,
      startRefresh,
      clearRefreshError,
    ],
  );

  return (
    <AppDataContext.Provider value={value}>{children}</AppDataContext.Provider>
  );
}

export function useAppData(): AppDataValue {
  const value = useContext(AppDataContext);
  if (!value) {
    throw new Error("useAppData must be used inside AppDataProvider.");
  }
  return value;
}

export function describeApiError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === "timeout") {
      return "The backend did not answer before the request timed out.";
    }
    if (error.code === "network") {
      return "The backend could not be reached. Check the API URL and that the server is running.";
    }
    if (error.code === "malformed_response") {
      return "The backend returned data in an unexpected shape.";
    }
    return error.message;
  }
  return errorMessage(error);
}
