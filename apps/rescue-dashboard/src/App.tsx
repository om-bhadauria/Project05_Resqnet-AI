import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  ApiError,
  apiBaseUrl,
  assignTask,
  changeTaskStatus,
  createDemoSession,
  createTask,
  loadAllEvents,
  loadQueue as fetchQueue,
  loadRefreshStatus,
  loadSatelliteExtents,
  loadSources,
  loadTasks as fetchTasks,
  loadTeams as fetchTeams,
  loadTimeline as fetchTimeline,
  login,
  transitionVerification,
} from "./api";
import {
  MISSING_PRODUCTION_API_MESSAGE,
  REVIEW_ROLES,
  SESSION_EXPIRY_SKEW_MS,
  VERIFICATION_TRANSITIONS,
  activeTaskForIncident,
  buildKpis,
  computeSessionExpiresAt,
  displayLabel,
  isRescueEligible,
  isRescueSessionExpired,
  prioritizeIncidents,
  shortId,
} from "./rescueState";
import {
  EMPTY_FILTERS,
  buildFilterOptions,
  filterEvents,
} from "./disasterEvents";
import type { EventFilters } from "./disasterEvents";
import { formatCoordinates, formatTime } from "./format";
import { Icon } from "./components/Icon";
import { DemoBootScreen } from "./components/DemoBootScreen";
import { GlobalEventFeed } from "./components/GlobalEventFeed";
import { Intelligence } from "./components/Intelligence";
import { KpiGrid, type ExecutiveMetrics } from "./components/KpiGrid";
import { OfficialEventDetail } from "./components/OfficialEventDetail";
import { LoginScreen } from "./components/LoginScreen";
import { OfficialEventPanel } from "./components/OfficialEventPanel";
import { OperationsView } from "./components/OperationsView";
import { RescueMap } from "./components/RescueMap";
import { SelectedIncidentDrawerCard } from "./components/SelectedIncidentDrawerCard";
import type {
  DataSource,
  DisasterEvent,
  Incident,
  LoginData,
  RefreshStatus,
  RescueTask,
  SatelliteExtentFeature,
  Team,
  TimelineEvent,
  User,
  VerificationAction,
  ViewId,
} from "./types";

type DemoState = "checking" | "idle" | "disabled";

const DISABLE_AUTO_LOGIN =
  import.meta.env.PROD ||
  import.meta.env.VITE_DISABLE_DEMO_AUTOLOGIN === "true";
const PRODUCTION_BUILD = import.meta.env.PROD;

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

export default function App() {
  const [demoState, setDemoState] = useState<DemoState>(
    DISABLE_AUTO_LOGIN ? "disabled" : "checking",
  );
  const [autoLoginNote, setAutoLoginNote] = useState<string | null>(null);
  const autoLoginStarted = useRef(false);

  const [token, setToken] = useState<string | null>(null);
  const [sessionExpiresAt, setSessionExpiresAt] = useState<number | null>(null);
  const [sessionUser, setSessionUser] = useState<User | null>(null);
  const [demoSession, setDemoSession] = useState(false);
  const [password, setPassword] = useState("");
  const [isAuthenticating, setIsAuthenticating] = useState(false);
  const [authFeedback, setAuthFeedback] = useState<string | null>(
    !apiBaseUrl
      ? MISSING_PRODUCTION_API_MESSAGE
      : DISABLE_AUTO_LOGIN
        ? "Manual authentication is enabled for this build."
        : "A local demo operator session opens automatically when the backend permits it.",
  );
  const [view, setView] = useState<ViewId>("command");

  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [queueError, setQueueError] = useState<string | null>(null);

  const [teams, setTeams] = useState<Team[]>([]);
  const [tasks, setTasks] = useState<RescueTask[]>([]);
  const [teamsLoaded, setTeamsLoaded] = useState(false);
  const [tasksLoaded, setTasksLoaded] = useState(false);
  const [operationsError, setOperationsError] = useState<string | null>(null);
  const [isMutating, setIsMutating] = useState(false);
  const [operationFeedback, setOperationFeedback] = useState(
    `Team assignment records a coordination task and team in the ${PRODUCTION_BUILD ? "backend" : "local backend"}. No real team is dispatched.`,
  );

  const [timeline, setTimeline] = useState<TimelineEvent[]>([]);
  const [timelineError, setTimelineError] = useState<string | null>(null);
  const [isTimelineLoading, setIsTimelineLoading] = useState(false);

  const [reviewReason, setReviewReason] = useState("");
  const [verificationFeedback, setVerificationFeedback] = useState<
    string | null
  >(null);
  const [isVerifying, setIsVerifying] = useState(false);

  const [events, setEvents] = useState<DisasterEvent[]>([]);
  const [eventsTotal, setEventsTotal] = useState(0);
  const [eventsState, setEventsState] = useState<
    "idle" | "loading" | "loaded" | "error"
  >("idle");
  const [eventsError, setEventsError] = useState<string | null>(null);
  const [eventsWarning, setEventsWarning] = useState<string | null>(null);
  const [eventsLoadedAt, setEventsLoadedAt] = useState<string | null>(null);
  const [eventFilters, setEventFilters] = useState<EventFilters>(EMPTY_FILTERS);
  const [visibleEventCount, setVisibleEventCount] = useState(40);
  const [selectedEventId, setSelectedEventId] = useState<string | null>(null);
  const [sources, setSources] = useState<DataSource[]>([]);
  const [sourcesError, setSourcesError] = useState<string | null>(null);
  const [refreshStatus, setRefreshStatus] = useState<RefreshStatus | null>(null);
  const [refreshStatusError, setRefreshStatusError] = useState<string | null>(
    null,
  );
  const [visibleLayers, setVisibleLayers] = useState({
    incidents: true,
    events: true,
    satellite: true,
  });
  const [satelliteExtents, setSatelliteExtents] = useState<SatelliteExtentFeature[]>([]);

  useEffect(() => {
    loadSatelliteExtents()
      .then((data) => setSatelliteExtents(data))
      .catch(() => {});
  }, []);
  const [isDrawerOpen, setIsDrawerOpen] = useState(true);
  const [activeDrawerTab, setActiveDrawerTab] = useState<"context" | "feed">("context");

  const selectedIncident =
    incidents.find((incident) => incident.id === selectedId) ?? null;
  const isVerifier = sessionUser?.role === "verifier";
  const isOperator = sessionUser?.role === "rescue_operator";
  const allowedActions = selectedIncident
    ? VERIFICATION_TRANSITIONS[selectedIncident.verification_status] ?? []
    : [];
  const kpis = buildKpis({
    incidents,
    teams,
    tasks,
    teamsLoaded,
    tasksLoaded,
  });
  const demoCount = incidents.filter((incident) => incident.is_demo).length;
  const operationalCount = incidents.length - demoCount;
  const filteredEvents = useMemo(
    () => filterEvents(events, eventFilters),
    [events, eventFilters],
  );
  const filterOptions = useMemo(() => buildFilterOptions(events), [events]);
  const selectedEvent =
    events.find((event) => event.id === selectedEventId) ?? null;
  const verifiedCount = incidents.filter(
    (incident) => incident.verification_status === "verified",
  ).length;
  const assignedTaskCount = tasks.filter(
    (task) =>
      task.assigned_team_id !== null &&
      (task.status === "assigned" || task.status === "in_progress"),
  ).length;

  const verifiedOrCorroboratedCount = useMemo(
    () =>
      incidents.filter(
        (incident) =>
          incident.verification_status === "verified" ||
          incident.verification_status === "corroborated",
      ).length,
    [incidents],
  );

  const pendingVerificationCount = useMemo(
    () =>
      incidents.filter(
        (incident) =>
          incident.verification_status === "under_review" ||
          incident.verification_status === "unverified",
      ).length,
    [incidents],
  );

  const activeIncidentsCount = useMemo(
    () =>
      incidents.filter(
        (incident) =>
          incident.observed_status === "active" &&
          incident.verification_status !== "rejected",
      ).length,
    [incidents],
  );

  const executiveMetrics: ExecutiveMetrics = useMemo(
    () => ({
      activeIncidents: activeIncidentsCount,
      verifiedIncidents: verifiedOrCorroboratedCount,
      pendingIncidents: pendingVerificationCount,
      activeTasks: tasksLoaded ? assignedTaskCount : null,
      availableTeams: teamsLoaded
        ? teams.filter((t) => t.availability === "available").length
        : null,
      connectionStatus:
        eventsState === "loading"
          ? "FEED SYNCING"
          : eventsState === "error"
            ? "FEED DEGRADED"
            : PRODUCTION_BUILD
              ? "API CONNECTED"
              : "LOCAL API CONNECTED",
      lastRefreshTime: eventsLoadedAt ? formatTime(eventsLoadedAt) : null,
      isDemoSession: demoSession,
    }),
    [
      activeIncidentsCount,
      verifiedOrCorroboratedCount,
      pendingVerificationCount,
      tasksLoaded,
      assignedTaskCount,
      teamsLoaded,
      teams,
      eventsState,
      eventsLoadedAt,
      demoSession,
    ],
  );

  const endSession = useCallback((message: string | null) => {
    setToken(null);
    setSessionExpiresAt(null);
    setSessionUser(null);
    setDemoSession(false);
    setDemoState("idle");
    setIncidents([]);
    setSelectedId(null);
    setTimeline([]);
    setTeams([]);
    setTasks([]);
    setTeamsLoaded(false);
    setTasksLoaded(false);
    setQueueError(null);
    setOperationsError(null);
    setTimelineError(null);
    setReviewReason("");
    setVerificationFeedback(null);
    setOperationFeedback(
      `Team assignment records a coordination task and team in the ${PRODUCTION_BUILD ? "backend" : "local backend"}. No real team is dispatched.`,
    );
    setAuthFeedback(message);
  }, []);

  const applySession = useCallback((data: LoginData, isDemo: boolean) => {
    setToken(data.access_token);
    setSessionExpiresAt(computeSessionExpiresAt(data.expires_in));
    setSessionUser(data.user);
    setDemoSession(isDemo);
    setDemoState("idle");
    setAutoLoginNote(null);
    setPassword("");
    setAuthFeedback(
      isDemo
        ? "Local demo operator session established from the seeded account. No password was entered or stored by the client."
        : data.user.role === "verifier"
          ? `${PRODUCTION_BUILD ? "" : "Local "}verifier session established. Verification actions are recorded in the audit timeline.`
          : `${PRODUCTION_BUILD ? "" : "Local "}rescue operator session established. Task actions are recorded in the audit timeline; no dispatch or notification service is connected.`,
    );
  }, []);

  const attemptDemoSession = useCallback(
    async (auto: boolean) => {
      if (auto) {
        setDemoState("checking");
        setAutoLoginNote(null);
      }
      setIsAuthenticating(true);
      try {
        const data = await createDemoSession();
        applySession(data, true);
        setView("command");
      } catch (caughtError) {
        const message =
          caughtError instanceof Error
            ? caughtError.message
            : "The local demo session could not be established.";
        setDemoState("idle");
        setAutoLoginNote(
          auto
            ? message +
                " Retry after the local API is available. Authorization was not bypassed."
            : message,
        );
        setAuthFeedback(null);
      } finally {
        setIsAuthenticating(false);
      }
    },
    [applySession],
  );

  useEffect(() => {
    if (autoLoginStarted.current) return;
    autoLoginStarted.current = true;
    if (DISABLE_AUTO_LOGIN) return;
    void attemptDemoSession(true);
  }, [attemptDemoSession]);

  const refreshOfficial = useCallback(async () => {
    setEventsState("loading");
    setEventsError(null);
    setEventsWarning(null);
    setSourcesError(null);
    setRefreshStatusError(null);

    const [feedResult, sourceResult, refreshResult] = await Promise.allSettled([
      loadAllEvents(),
      loadSources(),
      loadRefreshStatus(),
    ]);

    if (feedResult.status === "fulfilled") {
      const feed = feedResult.value;
      setEvents(feed.events);
      setEventsTotal(feed.total);
      setEventsLoadedAt(new Date().toISOString());
      setEventsState("loaded");
      const warnings: string[] = [];
      if (feed.failedPages > 0) {
        warnings.push(
          feed.failedPages +
            " of " +
            feed.requestedPages +
            " event pages failed. Showing " +
            feed.events.length +
            " of " +
            feed.total +
            " server-reported events.",
        );
      }
      if (feed.truncated) {
        warnings.push(
          "The feed is bounded to the first " +
            feed.requestedPages * 200 +
            " events; use provider, category, severity or date filters to narrow it.",
        );
      }
      setEventsWarning(warnings.length > 0 ? warnings.join(" ") : null);
    } else {
      setEventsState("error");
      setEventsError(
        errorMessage(
          feedResult.reason,
          "The official event feed could not be loaded.",
        ),
      );
    }

    if (sourceResult.status === "fulfilled") {
      setSources(sourceResult.value);
    } else {
      setSourcesError(
        errorMessage(
          sourceResult.reason,
          "Provider health could not be loaded.",
        ),
      );
    }

    if (refreshResult.status === "fulfilled") {
      setRefreshStatus(refreshResult.value);
    } else {
      setRefreshStatusError(
        errorMessage(
          refreshResult.reason,
          "Ingestion refresh status could not be loaded.",
        ),
      );
    }
  }, []);

  useEffect(() => {
    void refreshOfficial();
  }, [refreshOfficial]);

  useEffect(() => {
    setVisibleEventCount(40);
  }, [eventFilters]);

  useEffect(() => {
    if (
      selectedEventId &&
      !filteredEvents.some((event) => event.id === selectedEventId)
    ) {
      setSelectedEventId(null);
    }
  }, [filteredEvents, selectedEventId]);

  const selectOfficialEvent = useCallback((event: DisasterEvent) => {
    setSelectedEventId(event.id);
    setActiveDrawerTab("context");
    setIsDrawerOpen(true);
  }, []);

  const inspectOfficialEventOnMap = useCallback((event: DisasterEvent) => {
    setSelectedEventId(event.id);
    setActiveDrawerTab("context");
    setIsDrawerOpen(true);
    document
      .getElementById("geospatial-command")
      ?.scrollIntoView({ behavior: "smooth" });
  }, []);

  const selectIncident = useCallback((id: string) => {
    setSelectedId(id);
    setActiveDrawerTab("context");
    setIsDrawerOpen(true);
  }, []);

  const closeOfficialEvent = useCallback(() => {
    setSelectedEventId(null);
  }, []);

  const resetEventFilters = useCallback(() => {
    setEventFilters(EMPTY_FILTERS);
  }, []);

  const loadQueue = useCallback(
    async (accessToken: string) => {
      setIsLoading(true);
      setQueueError(null);
      try {
        const data = await fetchQueue(accessToken);
        setIncidents(data);
        setSelectedId((currentId) =>
          currentId && data.some((incident) => incident.id === currentId)
            ? currentId
            : data[0]?.id ?? null,
        );
      } catch (caughtError) {
        const message =
          caughtError instanceof Error
            ? caughtError.message
            : "The organization review queue could not be loaded.";
        setIncidents([]);
        setSelectedId(null);
        if (caughtError instanceof ApiError && caughtError.status === 401) {
          endSession(message);
          return;
        }
        setQueueError(message);
      } finally {
        setIsLoading(false);
      }
    },
    [endSession],
  );

  const loadOperations = useCallback(
    async (accessToken: string) => {
      setOperationsError(null);
      try {
        const [teamData, taskData] = await Promise.all([
          fetchTeams(accessToken),
          fetchTasks(accessToken),
        ]);
        setTeams(teamData);
        setTasks(taskData);
        setTeamsLoaded(true);
        setTasksLoaded(true);
      } catch (caughtError) {
        const message =
          caughtError instanceof Error
            ? caughtError.message
            : "Protected rescue operations could not be loaded.";
        setTeamsLoaded(false);
        setTasksLoaded(false);
        if (caughtError instanceof ApiError && caughtError.status === 401) {
          endSession(message);
          return;
        }
        setOperationsError(message);
      }
    },
    [endSession],
  );

  const loadTimelineFor = useCallback(
    async (accessToken: string, incidentId: string) => {
      setIsTimelineLoading(true);
      setTimelineError(null);
      try {
        const data = await fetchTimeline(accessToken, incidentId);
        setTimeline(data);
      } catch (caughtError) {
        setTimeline([]);
        const message =
          caughtError instanceof Error
            ? caughtError.message
            : "The incident timeline could not be loaded.";
        if (caughtError instanceof ApiError && caughtError.status === 401) {
          endSession(message);
          return;
        }
        setTimelineError(message);
      } finally {
        setIsTimelineLoading(false);
      }
    },
    [endSession],
  );

  useEffect(() => {
    if (!token || sessionExpiresAt === null) {
      return;
    }
    if (isRescueSessionExpired(sessionExpiresAt)) {
      endSession("Your operator session expired. Sign in again to continue.");
      return;
    }
    const remaining = sessionExpiresAt - SESSION_EXPIRY_SKEW_MS - Date.now();
    const timer = window.setTimeout(() => {
      endSession("Your operator session expired. Sign in again to continue.");
    }, Math.min(remaining, 2_147_000_000));
    return () => window.clearTimeout(timer);
  }, [token, sessionExpiresAt, endSession]);

  useEffect(() => {
    if (!token || !sessionUser || !REVIEW_ROLES.includes(sessionUser.role)) {
      return;
    }
    void loadQueue(token);
    if (sessionUser.role === "rescue_operator") {
      void loadOperations(token);
    }
  }, [token, sessionUser, loadQueue, loadOperations]);

  useEffect(() => {
    setReviewReason("");
    setVerificationFeedback(null);
  }, [selectedId]);

  useEffect(() => {
    if (!token || !selectedId) {
      setTimeline([]);
      setTimelineError(null);
      return;
    }
    void loadTimelineFor(token, selectedId);
  }, [token, selectedId, loadTimelineFor]);

  const refreshAll = useCallback(async () => {
    await refreshOfficial();
    if (!token) return;
    await loadQueue(token);
    if (sessionUser?.role === "rescue_operator") {
      await loadOperations(token);
    }
    if (selectedId) {
      await loadTimelineFor(token, selectedId);
    }
  }, [
    token,
    sessionUser,
    selectedId,
    loadQueue,
    loadOperations,
    loadTimelineFor,
    refreshOfficial,
  ]);

  async function signIn(email: string, submittedPassword: string) {
    setIsAuthenticating(true);
    setAuthFeedback(null);
    setAutoLoginNote(null);
    try {
      const data = await login(email, submittedPassword);
      if (!REVIEW_ROLES.includes(data.user.role)) {
        throw new Error(
          "This account is not authorized for verification or rescue coordination.",
        );
      }
      applySession(data, false);
      setView("command");
    } catch (caughtError) {
      setAuthFeedback(
        caughtError instanceof Error ? caughtError.message : "Unable to sign in.",
      );
    } finally {
      setIsAuthenticating(false);
    }
  }

  function signOut() {
    endSession(
      !apiBaseUrl
        ? MISSING_PRODUCTION_API_MESSAGE
        : PRODUCTION_BUILD
          ? "Session ended. Sign in with an authorized account to reopen operations."
          : DISABLE_AUTO_LOGIN
            ? "Local session ended. Sign in with an existing account to reopen operations."
            : "Local demo session ended. Reopen the demo session to continue.",
    );
    setAutoLoginNote(
      DISABLE_AUTO_LOGIN
        ? null
        : "The local demo session was closed from the command center.",
    );
  }

  async function applyVerification(action: VerificationAction) {
    if (!token || !selectedIncident) return;
    const reason = reviewReason.trim();
    if (reason.length < 3) {
      setVerificationFeedback("Enter a review note of at least 3 characters.");
      return;
    }
    setIsVerifying(true);
    setVerificationFeedback(null);
    try {
      const updated = await transitionVerification(
        token,
        selectedIncident.id,
        action.status,
        reason,
      );
      setIncidents((current) =>
        current.map((incident) =>
          incident.id === updated.id ? updated : incident,
        ),
      );
      setReviewReason("");
      setVerificationFeedback(
        "Recorded " +
          displayLabel(updated.verification_status) +
          ". The backend audit timeline has been refreshed.",
      );
      await loadTimelineFor(token, selectedIncident.id);
    } catch (caughtError) {
      const message =
        caughtError instanceof Error
          ? caughtError.message
          : "The verification action could not be saved.";
      if (caughtError instanceof ApiError && caughtError.status === 401) {
        endSession(message);
        return;
      }
      setVerificationFeedback(
        message + " The queue and timeline were refreshed to the recorded state.",
      );
      await loadQueue(token);
      await loadTimelineFor(token, selectedIncident.id);
    } finally {
      setIsVerifying(false);
    }
  }

  async function createOrAssignTask(team: Team) {
    if (!token || !selectedIncident) {
      setOperationFeedback(
        "Select an incident and sign in before assigning a team.",
      );
      return;
    }
    if (!isRescueEligible(selectedIncident.verification_status)) {
      setOperationFeedback(
        "Only corroborated or verified incidents can be converted into a rescue task. This record is " +
          displayLabel(selectedIncident.verification_status) +
          ".",
      );
      return;
    }
    const existingTask = activeTaskForIncident(tasks, selectedIncident.id);
    setIsMutating(true);
    try {
      let task = existingTask;
      if (!task) {
        task = await createTask(
          token,
          selectedIncident.id,
          "Coordination: " + selectedIncident.location.label,
          selectedIncident.estimated_risk === "high" ? "high" : "medium",
          "Create a rescue coordination task from the authorized command center.",
        );
      }
      await assignTask(
        token,
        task.id,
        team.id,
        existingTask
          ? "Reassign the coordination task from the authorized command center."
          : "Assign a rescue team to this coordination task.",
      );
      await loadOperations(token);
      await loadTimelineFor(token, selectedIncident.id);
      setOperationFeedback(
        (selectedIncident.is_demo ? "Demo fixture: " : "Operational record: ") +
          team.name +
          (existingTask ? " reassigned" : " assigned") +
          " for " +
          selectedIncident.location.label +
          ". The " +
          (PRODUCTION_BUILD ? "backend" : "local backend") +
          " recorded the change. No real team was dispatched and no notification was sent.",
      );
    } catch (caughtError) {
      const message =
        caughtError instanceof Error
          ? caughtError.message
          : "The assignment could not be saved.";
      if (caughtError instanceof ApiError && caughtError.status === 401) {
        endSession(message);
        return;
      }
      setOperationFeedback(message);
    } finally {
      setIsMutating(false);
    }
  }

  async function updateTaskStatus(
    taskId: string,
    status: string,
    reason: string,
  ) {
    if (!token) return;
    setIsMutating(true);
    try {
      await changeTaskStatus(token, taskId, status, reason);
      await loadOperations(token);
      if (selectedId) {
        await loadTimelineFor(token, selectedId);
      }
      setOperationFeedback(
        "Task status updated to " +
          displayLabel(status) +
          ". Team availability and audit history refreshed.",
      );
    } catch (caughtError) {
      const message =
        caughtError instanceof Error
          ? caughtError.message
          : "Could not update task status.";
      if (caughtError instanceof ApiError && caughtError.status === 401) {
        endSession(message);
        return;
      }
      setOperationFeedback(message);
    } finally {
      setIsMutating(false);
    }
  }

  function focusKpi(id: string) {
    if (id === "assigned-tasks") {
      setView("operations");
      return;
    }
    if (id === "high-risk") {
      const highRisk = prioritizeIncidents(incidents).find(
        (incident) =>
          incident.estimated_risk === "high" &&
          incident.verification_status !== "rejected",
      );
      if (highRisk) {
        setSelectedId(highRisk.id);
      }
    }
    const target =
      id === "active-incidents" || id === "high-risk"
        ? "command-map"
        : id === "available-teams"
          ? "intel-teams"
          : id === "hospitals"
            ? "intel-hospitals"
            : id === "shelters"
              ? "intel-shelters"
              : "command-map";
    document
      .getElementById(target)
      ?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  if (!sessionUser || !token) {
    if (!DISABLE_AUTO_LOGIN) {
      return (
        <DemoBootScreen
          checking={demoState === "checking"}
          error={autoLoginNote}
          isRetrying={isAuthenticating}
          onRetry={() => void attemptDemoSession(false)}
        />
      );
    }
    return (
      <LoginScreen
        password={password}
        feedback={authFeedback}
        isAuthenticating={isAuthenticating}
        showDemoAccounts={!PRODUCTION_BUILD}
        apiConfigured={Boolean(apiBaseUrl)}
        onPasswordChange={setPassword}
        onSubmit={(email, submittedPassword) =>
          void signIn(email, submittedPassword)
        }
      />
    );
  }

  return (
    <main className="command-shell">
      <header className="command-header">
        <div className="brand-lockup command-brand">
          <span className="brand-mark">
            <Icon name="pulse" size={24} />
          </span>
          <div>
            <p className="eyebrow">
              RESQNET AI · {PRODUCTION_BUILD ? "OPERATIONS" : "LOCAL OPERATIONS"}
            </p>
            <h1>
              Rescue <span>command center</span>
            </h1>
          </div>
        </div>

        <nav className="view-nav" aria-label="Command center views">
          <button
            type="button"
            className={view === "command" ? "active" : ""}
            aria-current={view === "command" ? "page" : undefined}
            onClick={() => setView("command")}
          >
            <Icon name="map" size={16} /> Command center
          </button>
          <button
            type="button"
            className={view === "operations" ? "active" : ""}
            aria-current={view === "operations" ? "page" : undefined}
            onClick={() => setView("operations")}
          >
            <Icon name="shield" size={16} /> Incident operations
          </button>
        </nav>

        <div className="header-status">
          {demoSession ? (
            <span className="demo-badge">
              <span className="demo-pulse" /> DEMO MODE
            </span>
          ) : (
            <span className="session-badge">
              {displayLabel(sessionUser.role).toUpperCase()} SESSION
            </span>
          )}
          <span className="session-badge">
            {displayLabel(sessionUser.role)} ·{" "}
            {shortId(sessionUser.organization_id)}
          </span>
          <button
            type="button"
            className="icon-text-button"
            onClick={() => void refreshAll()}
            disabled={isLoading || isMutating}
          >
            <Icon name="refresh" size={15} /> Refresh
          </button>
          <button type="button" className="icon-text-button" onClick={signOut}>
            <Icon name="logout" size={15} /> Sign out
          </button>
        </div>
      </header>

      {view === "command" ? (
        <>
          <section className="data-boundary" aria-label="Data boundary">
            <div>
              <strong>
                {PRODUCTION_BUILD
                  ? "Prototype boundary"
                  : "Local prototype boundary"}
              </strong>
              <span>
                Authenticated {PRODUCTION_BUILD ? "API" : "local API"} only.
                Official provider events are public source reports and remain
                separate from RESQNET operational incidents. No dispatch, SMS,
                external emergency service or AI model is connected.
              </span>
            </div>
            <div className="boundary-chips">
              <span className="record-chip operational">
                {events.length} official events
              </span>
              <span className="record-chip operational">
                {filterOptions.providers.length} providers
              </span>
              <span className="record-chip demo">
                {demoCount} demo fixtures
              </span>
              <span className="record-chip operational">
                {operationalCount} operational
              </span>
              {demoSession && (
                <span className="record-chip demo">DEMO SESSION</span>
              )}
            </div>
          </section>

          {/* Region A: Executive Operations HUD */}
          <KpiGrid
            cards={kpis}
            onAction={focusKpi}
            executiveMetrics={executiveMetrics}
          />

          {queueError && (
            <div className="inline-notice error">
              <Icon name="warning" size={16} />
              <span>{queueError}</span>
              <button type="button" onClick={() => void loadQueue(token)}>
                Retry queue
              </button>
            </div>
          )}

          {/* Region B: Geospatial Command Map & Contextual Intelligence Drawer */}
          <section className="geospatial-command-stage" id="command-map">
            <div
              className={`map-workspace-wrapper ${
                isDrawerOpen ? "drawer-open" : "drawer-collapsed"
              }`}
            >
              <div className="map-primary-stage">
                <div className="map-stage-header">
                  <div className="map-title-row">
                    <span className="eyebrow">
                      <span className="hud-live-dot" /> GEOSPATIAL COMMAND MAP
                    </span>
                    <h2>Official Events &amp; Operational Incidents</h2>
                  </div>
                  <div className="map-stage-actions">
                    <span className="map-status-pill">
                      <span className="status-dot" />{" "}
                      {eventsState === "loading"
                        ? "LOADING EVENT FEED"
                        : eventsState === "error"
                          ? "EVENT FEED DEGRADED"
                          : PRODUCTION_BUILD
                            ? "API CONNECTED"
                            : "LOCAL API CONNECTED"}
                    </span>
                    <button
                      type="button"
                      className="drawer-toggle-btn"
                      onClick={() => setIsDrawerOpen((open) => !open)}
                      title={
                        isDrawerOpen
                          ? "Collapse drawer (Expand map to full width)"
                          : "Expand contextual intelligence drawer"
                      }
                    >
                      <Icon
                        name={isDrawerOpen ? "chevron" : "sidebar"}
                        size={14}
                      />
                      <span>
                        {isDrawerOpen ? "Collapse Drawer" : "Context Drawer"}
                      </span>
                    </button>
                  </div>
                </div>

                <RescueMap
                  incidents={incidents}
                  events={filteredEvents}
                  satelliteExtents={satelliteExtents}
                  selectedIncidentId={selectedId}
                  selectedEventId={selectedEventId}
                  eventsState={eventsState}
                  eventsError={eventsError}
                  visibleLayers={visibleLayers}
                  onToggleLayer={(layer) =>
                    setVisibleLayers((current) => ({
                      ...current,
                      [layer]: !current[layer],
                    }))
                  }
                  onSelectIncident={selectIncident}
                  onSelectEvent={selectOfficialEvent}
                  isDrawerOpen={isDrawerOpen}
                  onToggleDrawer={() => setIsDrawerOpen((open) => !open)}
                />
              </div>

              {isDrawerOpen && (
                <aside
                  className="contextual-side-drawer"
                  id="contextual-drawer"
                  aria-label="Contextual intelligence drawer"
                >
                  <div className="drawer-header">
                    <div className="drawer-tabs">
                      <button
                        type="button"
                        className={`drawer-tab ${
                          activeDrawerTab === "context" ? "active" : ""
                        }`}
                        onClick={() => setActiveDrawerTab("context")}
                        title="View details for selected incident or event"
                      >
                        <Icon name="target" size={13} />
                        <span>
                          {selectedIncident
                            ? "Incident Detail"
                            : selectedEvent
                              ? "Event Detail"
                              : "Selection Detail"}
                        </span>
                      </button>
                      <button
                        type="button"
                        className={`drawer-tab ${
                          activeDrawerTab === "feed" ? "active" : ""
                        }`}
                        onClick={() => setActiveDrawerTab("feed")}
                        title="View official provider intelligence feed"
                      >
                        <Icon name="radio" size={13} />
                        <span>Provider Feed</span>
                      </button>
                    </div>
                    <button
                      type="button"
                      className="drawer-close-btn"
                      onClick={() => setIsDrawerOpen(false)}
                      aria-label="Close intelligence drawer"
                      title="Collapse drawer to expand map to full width"
                    >
                      <Icon name="close" size={14} />
                    </button>
                  </div>

                  <div className="drawer-content">
                    {activeDrawerTab === "context" && selectedIncident ? (
                      <SelectedIncidentDrawerCard
                        incident={selectedIncident}
                        token={token}
                        onOpenOperations={() => setView("operations")}
                        onDeselect={() => setSelectedId(null)}
                      />
                    ) : activeDrawerTab === "context" && selectedEvent ? (
                      <OfficialEventDetail
                        event={selectedEvent}
                        onClose={() => {
                          closeOfficialEvent();
                          setActiveDrawerTab("feed");
                        }}
                        onInspectMap={inspectOfficialEventOnMap}
                      />
                    ) : (
                      <OfficialEventPanel
                        allEvents={events}
                        filteredEvents={filteredEvents}
                        selectedEvent={selectedEvent}
                        sources={sources}
                        sourcesError={sourcesError}
                        refreshStatus={refreshStatus}
                        refreshStatusError={refreshStatusError}
                        loading={eventsState === "loading"}
                        error={eventsError}
                        total={eventsTotal}
                        loadedAt={eventsLoadedAt}
                        onSelectEvent={(event) => {
                          selectOfficialEvent(event);
                          setActiveDrawerTab("context");
                        }}
                        onCloseEvent={() => {
                          closeOfficialEvent();
                          setActiveDrawerTab("feed");
                        }}
                        onRefresh={() => void refreshOfficial()}
                        onRetrySources={() => void refreshOfficial()}
                      />
                    )}
                  </div>
                </aside>
              )}
            </div>
          </section>

          {/* Region C: Operational Incident Intelligence & Situational Awareness */}
          <section className="operational-section" id="operational-summary">
            <div className="module-heading operational-heading">
              <div>
                <p className="eyebrow">OPERATIONAL INCIDENT INTELLIGENCE</p>
                <h2>Situational Awareness &amp; Priority Triage</h2>
                <p className="module-lede">
                  Organization-scoped incident records with independent
                  verification, rescue-task and audit lifecycles. Official
                  provider events are public references and remain distinct from
                  verified operational incidents.
                </p>
              </div>
              <span className="state-chip neutral">
                {incidents.length} organization records
              </span>
            </div>

            <section className="command-grid operations-grid">
              <Intelligence
                incidents={incidents}
                selectedIncident={selectedIncident}
                teams={teams}
                teamsLoaded={teamsLoaded}
                operationsError={operationsError}
                isOperator={Boolean(isOperator)}
                onSelectIncident={selectIncident}
                onOpenOperations={() => setView("operations")}
              />

              <aside
                className="ops-access-panel"
                aria-label="Incident operations access"
              >
                <article
                  className="surface intel-card ops-access-card"
                  id="operations-access"
                >
                  <div className="intel-heading">
                    <span className="intel-icon">
                      <Icon name="shield" size={16} />
                    </span>
                    <h3>Incident operations</h3>
                    <span className="state-chip live">AUTHORIZED</span>
                  </div>
                  <p>
                    Review verification transitions, assign a rescue team,
                    update coordination-task status and inspect the recorded
                    audit timeline for the selected incident.
                  </p>
                  <dl className="ops-access-stats">
                    <div>
                      <dt>Organization incidents</dt>
                      <dd>{incidents.length}</dd>
                    </div>
                    <div>
                      <dt>Verified records</dt>
                      <dd>{verifiedCount}</dd>
                    </div>
                    <div>
                      <dt>Assigned or in-progress tasks</dt>
                      <dd>{tasksLoaded ? assignedTaskCount : "—"}</dd>
                    </div>
                    <div>
                      <dt>Selected incident</dt>
                      <dd>
                        {selectedIncident
                          ? selectedIncident.location.label
                          : "None selected"}
                      </dd>
                    </div>
                  </dl>
                  <button
                    type="button"
                    className="intel-action"
                    onClick={() => setView("operations")}
                  >
                    Open incident operations <Icon name="chevron" size={14} />
                  </button>
                  <span className="intel-requirement">
                    Server authorization and audit logging remain required for
                    verification and rescue coordination. The client role is{" "}
                    {displayLabel(sessionUser.role)}.
                  </span>
                </article>

                <article className="surface intel-card ops-access-card">
                  <div className="intel-heading">
                    <span className="intel-icon">
                      <Icon name="radio" size={16} />
                    </span>
                    <h3>Official vs operational</h3>
                  </div>
                  <p>
                    An official event is a provider-reported observation or
                    alert. An operational incident is a RESQNET record with
                    verification, response and audit history. This dashboard
                    never marks an official event verified or assigns it a
                    rescue team automatically.
                  </p>
                  <span className="intel-requirement">
                    Official events stay unverified unless a separate,
                    authorized operational incident is created through the
                    backend lifecycle.
                  </span>
                </article>
              </aside>
            </section>
          </section>

          {/* Region E: Global Official Disaster Intelligence & Discovery Workspace */}
          <GlobalEventFeed
            allEvents={events}
            filteredEvents={filteredEvents}
            options={filterOptions}
            filters={eventFilters}
            state={eventsState}
            error={eventsError}
            warning={eventsWarning}
            total={eventsTotal}
            loadedAt={eventsLoadedAt}
            selectedEventId={selectedEventId}
            visibleCount={visibleEventCount}
            sources={sources}
            onFiltersChange={setEventFilters}
            onResetFilters={() => setEventFilters(EMPTY_FILTERS)}
            onRefresh={() => void refreshOfficial()}
            onSelectEvent={selectOfficialEvent}
            onLoadMore={() => setVisibleEventCount((count) => count + 40)}
            onInspectOnMap={inspectOfficialEventOnMap}
          />

          <section className="command-footnotes">
            <div>
              <Icon name="warning" size={15} />
              <span>
                Hospital, shelter, safe-zone, evacuation-route and blocked-road
                data are unavailable in the current contract. They are shown as
                unavailable, never as zero or fabricated positions.
              </span>
            </div>
            <div>
              <Icon name="shield" size={15} />
              <span>
                Estimated risk, observed status and verification remain separate.
                Lower assessed risk is not a safety guarantee.
              </span>
            </div>
            <div>
              <Icon name="radio" size={15} />
              <span>
                Official events retain provider attribution and original IDs.
                Severity is the provider value or a disclosed derived band;
                stale, missing and failed fields stay visible.
              </span>
            </div>
            <div>
              <Icon name="map" size={15} />
              <span>
                Event coordinates come only from the provider record. Events
                without coordinates remain in the feed but are not plotted.
              </span>
            </div>
          </section>
        </>
      ) : (
        <OperationsView
          sessionUser={sessionUser}
          token={token}
          demoSession={demoSession}
          incidents={incidents}
          selectedIncident={selectedIncident}
          selectedId={selectedId}
          isLoading={isLoading}
          queueError={queueError}
          teams={teams}
          tasks={tasks}
          teamsLoaded={teamsLoaded}
          tasksLoaded={tasksLoaded}
          operationsError={operationsError}
          timeline={timeline}
          timelineError={timelineError}
          isTimelineLoading={isTimelineLoading}
          reviewReason={reviewReason}
          verificationFeedback={verificationFeedback}
          isVerifying={isVerifying}
          isMutating={isMutating}
          operationFeedback={operationFeedback}
          authFeedback={authFeedback}
          isVerifier={Boolean(isVerifier)}
          isOperator={Boolean(isOperator)}
          allowedActions={allowedActions}
          onSelectIncident={setSelectedId}
          onRetryQueue={() => void loadQueue(token)}
          onRetryTimeline={() =>
            selectedId ? void loadTimelineFor(token, selectedId) : undefined
          }
          onReviewReasonChange={setReviewReason}
          onApplyVerification={(action) => void applyVerification(action)}
          onAssignTeam={(team) => void createOrAssignTask(team)}
          onUpdateTaskStatus={(taskId, status, reason) =>
            void updateTaskStatus(taskId, status, reason)
          }
          onRefresh={() => void refreshAll()}
          onSignOut={signOut}
          onReturnToCommandMap={() => setView("command")}
        />
      )}
    </main>
  );
}
