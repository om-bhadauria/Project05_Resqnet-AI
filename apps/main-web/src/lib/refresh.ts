/**
 * Manual live-refresh helpers and controller.
 *
 * The backend owns the job. The browser only creates one job per explicit
 * click, polls its status, and reloads the datasets once. Nothing here polls
 * providers, schedules work, or falls back to sample data.
 */

import { ApiError, errorMessage, isAbortError } from "./api";
import {
  OPERATOR_FORBIDDEN_MESSAGE,
  OPERATOR_SESSION_EXPIRED_MESSAGE,
  OPERATOR_SIGN_IN_REQUIRED_MESSAGE,
} from "./operatorSession";
import type {
  Envelope,
  RefreshJob,
  RefreshJobStatus,
  RefreshProviderProgress,
  RefreshStatusData,
  RefreshTotals,
} from "./types";

export const REFRESH_POLL_INTERVAL_MS = 1500;
export const REFRESH_MAX_WAIT_MS = 240_000;

export const SHOWCASE_REFRESH_MESSAGE =
  "Live refresh is unavailable in offline showcase mode. This build never contacts providers or the ingestion API.";

const PROVIDER_NAMES: Record<string, string> = {
  gdacs: "GDACS",
  eonet: "NASA EONET",
  usgs: "USGS",
};

export function providerDisplayName(providerId: string): string {
  return PROVIDER_NAMES[providerId] ?? providerId.toUpperCase();
}

export function isTerminalRefreshStatus(
  status: RefreshJobStatus | null | undefined,
): boolean {
  return (
    status === "succeeded" ||
    status === "partial" ||
    status === "failed" ||
    status === "interrupted" ||
    status === "cancelled"
  );
}

export function isRefreshJobActive(job: RefreshJob | null | undefined): boolean {
  return job?.status === "queued" || job?.status === "running";
}

export function refreshStatusLabel(job: RefreshJob | null): string {
  if (!job) {
    return "No refresh requested";
  }
  switch (job.status) {
    case "queued":
      return "Refresh queued";
    case "running": {
      const completed = job.totals.providers_completed;
      const total = job.totals.providers_total;
      return total > 0
        ? `Refreshing ${completed}/${total} providers`
        : "Refreshing providers";
    }
    case "succeeded":
      return "Refresh complete";
    case "partial":
      return "Refresh finished with provider errors";
    case "failed":
      return "Refresh failed";
    case "interrupted":
      return "Refresh interrupted by a server restart";
    case "cancelled":
      return "Refresh cancelled";
    default:
      return "Refresh status unknown";
  }
}

export function refreshProviderLabel(
  progress: RefreshProviderProgress,
): string {
  switch (progress.status) {
    case "pending":
      return "Queued";
    case "running":
      return "Running";
    case "succeeded":
      return "Succeeded";
    case "partial":
      return "Partially succeeded";
    case "failed":
      return "Failed";
    default:
      return "Unknown";
  }
}

export interface RefreshCounts {
  newCount: number;
  updatedCount: number;
  duplicateCount: number;
  rejectedCount: number;
  failedProviders: number;
}

export function refreshCounts(totals: RefreshTotals): RefreshCounts {
  return {
    newCount: totals.inserted,
    updatedCount: totals.updated,
    duplicateCount: totals.duplicates,
    rejectedCount: totals.rejected,
    failedProviders: totals.providers_failed,
  };
}

/** One-line progress/summary for the header. */
export function refreshHint(job: RefreshJob | null): string {
  if (!job) {
    return "";
  }
  if (isRefreshJobActive(job)) {
    return job.totals.providers_total > 0
      ? `${job.totals.providers_completed}/${job.totals.providers_total} providers`
      : "Starting";
  }
  const counts = refreshCounts(job.totals);
  const parts = [`${counts.newCount} new`, `${counts.updatedCount} updated`];
  if (counts.failedProviders > 0) {
    parts.push(`${counts.failedProviders} failed`);
  }
  return parts.join(" · ");
}

export function formatRefreshDuration(
  job: RefreshJob | null,
  nowMs: number,
): string {
  if (!job || !job.started_at) {
    return "Not started";
  }
  const startMs = Date.parse(job.started_at);
  if (!Number.isFinite(startMs)) {
    return "Not started";
  }
  const endMs = job.finished_at ? Date.parse(job.finished_at) : nowMs;
  if (!Number.isFinite(endMs)) {
    return "Unknown";
  }
  const seconds = Math.max(0, Math.round((endMs - startMs) / 1000));
  if (seconds < 1) {
    return "<1s";
  }
  if (seconds < 60) {
    return `${seconds}s`;
  }
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  return `${minutes}m ${String(remainder).padStart(2, "0")}s`;
}

export function refreshCooldownRemaining(
  job: RefreshJob | null,
  nowMs: number,
): number {
  if (!job?.cooldown_until) {
    return 0;
  }
  const until = Date.parse(job.cooldown_until);
  if (!Number.isFinite(until)) {
    return 0;
  }
  return Math.max(0, Math.ceil((until - nowMs) / 1000));
}

export interface RefreshAvailabilityInput {
  mode: "live" | "showcase";
  job: RefreshJob | null;
  cooldownSeconds: number;
  dataLoading?: boolean;
}

export function canTriggerRefresh(input: RefreshAvailabilityInput): boolean {
  return refreshDisabledReason(input) === null;
}

export function refreshDisabledReason(
  input: RefreshAvailabilityInput,
): string | null {
  if (input.mode === "showcase") {
    return SHOWCASE_REFRESH_MESSAGE;
  }
  if (input.dataLoading) {
    return "The dashboard data is still loading.";
  }
  if (isRefreshJobActive(input.job)) {
    return "A live refresh is already running.";
  }
  if (input.cooldownSeconds > 0) {
    return `Refresh available in ${input.cooldownSeconds}s.`;
  }
  return null;
}

export function describeRefreshError(error: unknown): string {
  if (error instanceof RefreshAuthRequiredError) {
    return error.message;
  }
  if (error instanceof ApiError) {
    if (error.status === 401) {
      return OPERATOR_SESSION_EXPIRED_MESSAGE;
    }
    if (error.status === 403) {
      return OPERATOR_FORBIDDEN_MESSAGE;
    }
    if (error.status === 409) {
      return "A live refresh is already running. Wait for it to finish.";
    }
    if (error.status === 429) {
      return error.retryAfterSeconds
        ? `Refresh rate limit or cooldown is active. Try again in ${error.retryAfterSeconds} seconds.`
        : "Refresh rate limit or cooldown is active. Try again shortly.";
    }
    if (error.status === 503) {
      return "Manual refresh is unavailable on this server.";
    }
    if (error.status !== null && error.status >= 500) {
      return `The server returned an error (HTTP ${error.status}) while processing refresh. Try again shortly.`;
    }
    if (error.status === 422) {
      return "The server rejected this provider selection.";
    }
    if (error.code === "timeout") {
      return "The refresh status request timed out. The server job may still be running; reload to check.";
    }
    return error.message;
  }
  return errorMessage(error);
}

export interface RefreshApi {
  post<T>(
    path: string,
    options?: {
      body?: unknown;
      signal?: AbortSignal;
      retries?: number;
      token?: string;
    },
  ): Promise<T>;
  get<T>(
    path: string,
    options?: { signal?: AbortSignal; token?: string },
  ): Promise<T>;
}

/**
 * Raised before any request when the browser has no usable operator token.
 * The refresh API is never called anonymously, so the server sees no 401 for
 * a public visitor.
 */
export class RefreshAuthRequiredError extends Error {
  constructor(message: string = OPERATOR_SIGN_IN_REQUIRED_MESSAGE) {
    super(message);
    this.name = "RefreshAuthRequiredError";
  }
}

export interface RefreshRunOptions {
  providers?: string[] | null;
  signal?: AbortSignal;
  pollIntervalMs?: number;
  maxWaitMs?: number;
  now?: () => number;
  sleep?: (ms: number, signal?: AbortSignal) => Promise<void>;
  /**
   * Read the current token per request so polling cannot keep using a token
   * that expired or was cleared after the job started.
   */
  getToken?: () => string | null;
  onJob?: (job: RefreshJob) => void;
  onComplete?: (job: RefreshJob) => void;
}

export class RefreshPollTimeoutError extends Error {
  readonly job: RefreshJob;

  constructor(job: RefreshJob) {
    super("The refresh job did not finish before the polling deadline.");
    this.name = "RefreshPollTimeoutError";
    this.job = job;
  }
}

function defaultSleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise<void>((resolve, reject) => {
    if (signal?.aborted) {
      reject(new ApiError("aborted", "The refresh status polling was cancelled."));
      return;
    }
    let timer: ReturnType<typeof setTimeout>;
    const cleanup = () => {
      clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
    };
    const onAbort = () => {
      cleanup();
      reject(new ApiError("aborted", "The refresh status polling was cancelled."));
    };
    timer = setTimeout(() => {
      cleanup();
      resolve();
    }, ms);
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

function optionalToken(options: RefreshRunOptions): string | undefined {
  const token = options.getToken?.() ?? null;
  return token || undefined;
}

/** POST one job and poll until it reaches a terminal status. */
export async function runRefreshJob(
  api: RefreshApi,
  options: RefreshRunOptions = {},
): Promise<RefreshJob> {
  const providers = options.providers ?? null;
  const envelope = await api.post<Envelope<RefreshJob>>(
    "ingestion/refresh",
    {
      body:
        providers && providers.length > 0 ? { providers } : {},
      signal: options.signal,
      token: optionalToken(options),
    },
  );
  const job = envelope.data;
  options.onJob?.(job);
  return pollRefreshJob(api, job, options);
}

/** Continue polling a job created by this browser or another tab. */
export async function pollRefreshJob(
  api: RefreshApi,
  initial: RefreshJob,
  options: RefreshRunOptions = {},
): Promise<RefreshJob> {
  let job = initial;
  if (isTerminalRefreshStatus(job.status)) {
    options.onJob?.(job);
    options.onComplete?.(job);
    return job;
  }

  const now = options.now ?? Date.now;
  const sleep = options.sleep ?? defaultSleep;
  const interval = options.pollIntervalMs ?? REFRESH_POLL_INTERVAL_MS;
  const deadline = now() + (options.maxWaitMs ?? REFRESH_MAX_WAIT_MS);

  while (!isTerminalRefreshStatus(job.status)) {
    if (options.signal?.aborted) {
      throw new ApiError("aborted", "The refresh status polling was cancelled.");
    }
    if (now() >= deadline) {
      throw new RefreshPollTimeoutError(job);
    }
    await sleep(interval, options.signal);
    const envelope = await api.get<Envelope<RefreshJob>>(
      `ingestion/refresh/${job.id}`,
      { signal: options.signal, token: optionalToken(options) },
    );
    job = envelope.data;
    options.onJob?.(job);
  }

  options.onComplete?.(job);
  return job;
}

export interface RefreshControllerDeps {
  client: RefreshApi;
  mode: "live" | "showcase";
  /** Optional bearer token for authenticated audit attribution when signed in. */
  getToken?: () => string | null;
  /** Called when the API rejects the token, so the UI can clear the session. */
  onUnauthorized?: () => void;
  onJob: (job: RefreshJob | null) => void;
  onActiveChange: (active: boolean) => void;
  onError: (message: string | null) => void;
  onCooldown: (seconds: number) => void;
  onTimeout?: (job: RefreshJob) => void;
  /** Reload sources/events/status after the job ends or fails. */
  onComplete: () => void;
  pollIntervalMs?: number;
  maxWaitMs?: number;
  now?: () => number;
  sleep?: (ms: number, signal?: AbortSignal) => Promise<void>;
}

export interface RefreshUiState {
  job: RefreshJob | null;
  active: boolean;
  isHistorical: boolean;
  history: RefreshJob[];
  sessionJobId: string | null;
}

export interface ReconciledRefreshState {
  job: RefreshJob | null;
  active: boolean;
  isHistorical: boolean;
  history: RefreshJob[];
  cooldownSeconds: number;
  jobToTrack: RefreshJob | null;
}

function jobTimestampMs(job: RefreshJob): number {
  const parsed = Date.parse(job.requested_at);
  return Number.isFinite(parsed) ? parsed : 0;
}

/** Prevent a stale cached status response from replacing a newer job in state. */
export function isNewerOrEqualJob(
  candidate: RefreshJob,
  current: RefreshJob | null,
): boolean {
  if (!current || candidate.id === current.id) {
    return true;
  }
  return jobTimestampMs(candidate) >= jobTimestampMs(current);
}

/** Merge historical refresh jobs newest-first without duplicating IDs. */
export function mergeRefreshHistory(
  existing: RefreshJob[],
  incoming: Array<RefreshJob | null | undefined>,
  limit: number = 8,
): RefreshJob[] {
  const byId = new Map<string, RefreshJob>();
  for (const item of existing) {
    byId.set(item.id, item);
  }
  for (const item of incoming) {
    if (!item) {
      continue;
    }
    const prev = byId.get(item.id);
    if (!prev || isTerminalRefreshStatus(item.status) || !isTerminalRefreshStatus(prev.status)) {
      byId.set(item.id, item);
    }
  }
  return Array.from(byId.values())
    .sort((a, b) => {
      const diff = jobTimestampMs(b) - jobTimestampMs(a);
      return diff !== 0 ? diff : b.id.localeCompare(a.id);
    })
    .slice(0, limit);
}

/**
 * Reconcile server /ingestion/refresh/status with in-browser controller state.
 *
 * Keeps terminal historical jobs out of active-refresh state, prevents stale
 * status responses from overwriting newer runs, and avoids re-entering a
 * timed-out poll loop automatically.
 */
export function reconcileRefreshStatus(
  state: RefreshUiState,
  status: RefreshStatusData | null,
  options: {
    controllerActive: boolean;
    timedOutJobId?: string | null;
    historyJobs?: RefreshJob[];
    failed?: boolean;
  },
): ReconciledRefreshState {
  if (options.failed) {
    const clearStuck = !options.controllerActive && isRefreshJobActive(state.job);
    return {
      job: clearStuck ? null : state.job,
      active: options.controllerActive,
      isHistorical: clearStuck ? false : state.isHistorical,
      history: state.history,
      cooldownSeconds: 0,
      jobToTrack: null,
    };
  }

  if (!status) {
    if (options.controllerActive) {
      return {
        job: state.job,
        active: true,
        isHistorical: false,
        history: state.history,
        cooldownSeconds: 0,
        jobToTrack: null,
      };
    }
    return {
      job: null,
      active: false,
      isHistorical: false,
      history: state.history,
      cooldownSeconds: 0,
      jobToTrack: null,
    };
  }

  const history = mergeRefreshHistory(state.history, [
    ...(options.historyJobs ?? []),
    status.latest_job,
    status.active_job && isTerminalRefreshStatus(status.active_job.status)
      ? status.active_job
      : null,
  ]);
  const cooldownSeconds =
    !options.controllerActive && status.cooldown_active
      ? status.cooldown_retry_after_seconds
      : 0;

  if (status.active_job && isRefreshJobActive(status.active_job)) {
    const canTrack =
      !options.controllerActive &&
      status.active_job.id !== (options.timedOutJobId ?? null);
    const nextJob = options.controllerActive
      ? state.job
      : isNewerOrEqualJob(status.active_job, state.job)
        ? status.active_job
        : state.job;
    return {
      job: nextJob,
      active: options.controllerActive || canTrack,
      isHistorical: false,
      history,
      cooldownSeconds,
      jobToTrack: canTrack ? status.active_job : null,
    };
  }

  if (options.controllerActive) {
    return {
      job: state.job,
      active: true,
      isHistorical: false,
      history,
      cooldownSeconds,
      jobToTrack: null,
    };
  }

  if (status.latest_job) {
    if (state.job && !isNewerOrEqualJob(status.latest_job, state.job)) {
      return {
        job: state.job,
        active: isRefreshJobActive(state.job),
        isHistorical: state.isHistorical,
        history,
        cooldownSeconds,
        jobToTrack: null,
      };
    }
    const historical =
      isTerminalRefreshStatus(status.latest_job.status) &&
      state.sessionJobId !== status.latest_job.id;
    return {
      job: status.latest_job,
      active: false,
      isHistorical: historical,
      history,
      cooldownSeconds,
      jobToTrack: null,
    };
  }

  return {
    job: null,
    active: false,
    isHistorical: false,
    history,
    cooldownSeconds,
    jobToTrack: null,
  };
}

/**
 * Owns the single in-browser refresh lifecycle. The guard runs before any
 * network call, so repeated clicks, showcase mode, and an already-running job
 * never create a second POST.
 */
export class RefreshController {
  private readonly deps: RefreshControllerDeps;
  private active = false;
  private abortController: AbortController | null = null;

  constructor(deps: RefreshControllerDeps) {
    this.deps = deps;
  }

  isActive(): boolean {
    return this.active;
  }

  async start(providers?: string[]): Promise<RefreshJob | null> {
    if (this.deps.mode !== "live") {
      this.deps.onError(SHOWCASE_REFRESH_MESSAGE);
      return null;
    }
    if (this.active) {
      return null;
    }
    this.begin();
    return this.execute(() =>
      runRefreshJob(this.deps.client, {
        providers: providers ?? null,
        signal: this.abortController?.signal,
        pollIntervalMs: this.deps.pollIntervalMs,
        maxWaitMs: this.deps.maxWaitMs,
        now: this.deps.now,
        sleep: this.deps.sleep,
        getToken: this.deps.getToken,
        onJob: this.deps.onJob,
      }),
    );
  }

  /** Adopt a job reported by the status endpoint, without POSTing again. */
  async track(job: RefreshJob): Promise<RefreshJob | null> {
    if (this.deps.mode !== "live" || this.active) {
      return null;
    }
    if (isTerminalRefreshStatus(job.status)) {
      this.deps.onActiveChange(false);
      this.deps.onJob(job);
      return job;
    }
    this.begin();
    this.deps.onJob(job);
    return this.execute(() =>
      pollRefreshJob(this.deps.client, job, {
        signal: this.abortController?.signal,
        pollIntervalMs: this.deps.pollIntervalMs,
        maxWaitMs: this.deps.maxWaitMs,
        now: this.deps.now,
        sleep: this.deps.sleep,
        getToken: this.deps.getToken,
        onJob: this.deps.onJob,
      }),
    );
  }

  cancel(): void {
    this.abortController?.abort();
  }

  private begin(): void {
    this.active = true;
    this.abortController = new AbortController();
    this.deps.onError(null);
    this.deps.onJob(null);
    this.deps.onActiveChange(true);
  }

  private async execute(
    work: () => Promise<RefreshJob>,
  ): Promise<RefreshJob | null> {
    let reload = false;
    try {
      const job = await work();
      this.applyCooldown(job);
      reload = true;
      return job;
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        // The session layer owns the user-facing message and the state reset.
        this.deps.onUnauthorized?.();
        return null;
      }
      if (error instanceof RefreshAuthRequiredError) {
        this.deps.onError(error.message);
        return null;
      }
      if (!isAbortError(error)) {
        if (error instanceof RefreshPollTimeoutError) {
          this.deps.onTimeout?.(error.job);
        }
        this.deps.onError(describeRefreshError(error));
        if (error instanceof ApiError && error.status === 429) {
          this.deps.onCooldown(error.retryAfterSeconds ?? 0);
        }
        reload = true;
      }
      return null;
    } finally {
      this.active = false;
      this.abortController = null;
      this.deps.onActiveChange(false);
      if (reload) {
        this.deps.onComplete();
      }
    }
  }

  private applyCooldown(job: RefreshJob): void {
    const now = this.deps.now ?? Date.now;
    this.deps.onCooldown(refreshCooldownRemaining(job, now()));
  }
}
