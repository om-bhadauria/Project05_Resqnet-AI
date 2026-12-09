/**
 * One bounded, typed HTTP layer for every page.
 *
 * Responsibilities:
 * - resolve the API base URL once (no localhost assumptions in components),
 * - build query strings (bbox/hazard/pagination),
 * - enforce a per-request timeout,
 * - retry transient failures a small, fixed number of times,
 * - classify errors so the UI can be honest about what failed,
 * - collapse concurrent identical GETs into one request,
 * - reject malformed envelopes instead of rendering undefined.
 */

import type { Envelope, PaginatedEnvelope, PaginatedMeta } from "./types";

export const DEFAULT_API_BASE_URL = "http://localhost:8000/api/v1";
export const DEFAULT_TIMEOUT_MS = 12_000;
export const DEFAULT_RETRIES = 2;

export type ApiErrorCode =
  | "aborted"
  | "network"
  | "timeout"
  | "http"
  | "malformed_response"
  | "configuration";

export class ApiError extends Error {
  readonly code: ApiErrorCode;
  readonly status: number | null;
  readonly retriable: boolean;
  readonly retryAfterSeconds: number | null;

  constructor(
    code: ApiErrorCode,
    message: string,
    options: {
      status?: number | null;
      retriable?: boolean;
      retryAfterSeconds?: number | null;
    } = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = options.status ?? null;
    this.retriable = options.retriable ?? false;
    this.retryAfterSeconds = options.retryAfterSeconds ?? null;
  }
}

export type FetchLike = (
  input: string,
  init?: RequestInit,
) => Promise<Response>;

export type QueryValue = string | number | boolean | null | undefined;

export interface RequestOptions {
  query?: Record<string, QueryValue>;
  signal?: AbortSignal;
  /**
   * Bearer token for an authorization-scoped read. A tokenized request is
   * never coalesced with another request, even for the same URL, so one
   * account's response cannot be served to another account.
   */
  token?: string;
}

export interface MutationOptions {
  body?: unknown;
  signal?: AbortSignal;
  token?: string;
  /**
   * POST/PATCH retries default to zero: a lost response must not silently
   * create a second server-side record. Callers must opt in explicitly.
   */
  retries?: number;
}

export interface ApiClientConfig {
  baseUrl: string;
  /**
   * When true, constructing the client with an empty base URL succeeds instead
   * of throwing synchronously during React render; requests reject with an
   * ApiError("configuration", ...) so UI boundaries stay mounted.
   */
  allowUnconfigured?: boolean;
  fetchImpl?: FetchLike;
  timeoutMs?: number;
  retries?: number;
  backoffMs?: number;
  sleep?: (ms: number) => Promise<void>;
}

export const MISSING_API_CONFIG_MESSAGE =
  "Live API connection is not configured: set VITE_API_BASE_URL for this production build.";

const IS_PRODUCTION_BUILD = import.meta.env.PROD === true;

export function resolveApiBaseUrl(
  env: unknown,
  options: { isProd?: boolean } = {},
): string {
  const raw =
    env && typeof env === "object"
      ? (env as Record<string, unknown>).VITE_API_BASE_URL
      : undefined;
  if (typeof raw === "string" && raw.trim()) {
    return raw.trim().replace(/\/+$/, "");
  }
  // A production bundle must never fall back to a developer loopback URL.
  // Returning an empty value makes ApiClient fail closed with a configuration
  // error instead of silently pointing a deployed site at localhost.
  if (IS_PRODUCTION_BUILD || options.isProd === true) {
    return "";
  }
  return DEFAULT_API_BASE_URL;
}

/**
 * Create a browser ApiClient without throwing synchronously during React render
 * when VITE_API_BASE_URL is absent in production. Any request issued by an
 * unconfigured client still rejects cleanly with ApiError("configuration").
 */
export function createConfiguredApiClient(
  env: unknown = import.meta.env,
  options: { isProd?: boolean; baseUrlOverride?: string } = {},
): ApiClient {
  const baseUrl =
    typeof options.baseUrlOverride === "string"
      ? options.baseUrlOverride
      : resolveApiBaseUrl(env, { isProd: options.isProd });
  return new ApiClient({ baseUrl, allowUnconfigured: true });
}

export function buildQueryString(
  query: Record<string, QueryValue> | undefined,
): string {
  if (!query) {
    return "";
  }
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === "") {
      continue;
    }
    params.set(key, String(value));
  }
  const serialized = params.toString();
  return serialized ? `?${serialized}` : "";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function serverMessage(payload: unknown): string | null {
  if (!isRecord(payload) || !isRecord(payload.error)) {
    return null;
  }
  const message = payload.error.message;
  return typeof message === "string" && message.trim() ? message : null;
}

/** Validate the envelope every read route returns. */
export function assertEnvelope(value: unknown): Envelope<unknown> {
  if (!isRecord(value) || !("data" in value) || !isRecord(value.meta)) {
    throw new ApiError(
      "malformed_response",
      "The API returned a response without the expected data envelope.",
    );
  }
  return value as unknown as Envelope<unknown>;
}

/** Validate a paginated list envelope and its bounded counters. */
export function assertListEnvelope(value: unknown): PaginatedEnvelope<unknown> {
  const envelope = assertEnvelope(value);
  if (!Array.isArray(envelope.data)) {
    throw new ApiError(
      "malformed_response",
      "The API returned a list endpoint without a data array.",
    );
  }
  const meta = envelope.meta as Partial<PaginatedMeta>;
  if (
    typeof meta.limit !== "number" ||
    typeof meta.offset !== "number" ||
    typeof meta.count !== "number" ||
    typeof meta.total !== "number"
  ) {
    throw new ApiError(
      "malformed_response",
      "The API returned a list endpoint without pagination metadata.",
    );
  }
  return envelope as PaginatedEnvelope<unknown>;
}

const defaultSleep = (ms: number) =>
  new Promise<void>((resolve) => {
    setTimeout(resolve, ms);
  });

export class ApiClient {
  readonly baseUrl: string;
  readonly isConfigured: boolean;
  private readonly fetchImpl: FetchLike;
  private readonly timeoutMs: number;
  private readonly retries: number;
  private readonly backoffMs: number;
  private readonly sleep: (ms: number) => Promise<void>;
  private readonly inflight = new Map<string, Promise<unknown>>();

  constructor(config: ApiClientConfig) {
    const baseUrl = config.baseUrl.trim().replace(/\/+$/, "");
    if (!baseUrl && !config.allowUnconfigured) {
      throw new ApiError(
        "configuration",
        "An API base URL is required to load disaster data.",
      );
    }
    this.baseUrl = baseUrl;
    this.isConfigured = baseUrl.length > 0;
    this.fetchImpl = config.fetchImpl ?? ((input, init) => fetch(input, init));
    this.timeoutMs = config.timeoutMs ?? DEFAULT_TIMEOUT_MS;
    this.retries = config.retries ?? DEFAULT_RETRIES;
    this.backoffMs = config.backoffMs ?? 400;
    this.sleep = config.sleep ?? defaultSleep;
  }

  private assertConfigured(): void {
    if (!this.isConfigured) {
      throw new ApiError("configuration", MISSING_API_CONFIG_MESSAGE);
    }
  }

  url(path: string, query?: Record<string, QueryValue>): string {
    const normalizedPath = path.startsWith("/") ? path : `/${path}`;
    return `${this.baseUrl}${normalizedPath}${buildQueryString(query)}`;
  }

  /**
   * GET a single-resource envelope. Concurrent identical GETs share one
   * request so mounting two components does not double the traffic.
   * Requests with a caller signal are never shared, because one caller
   * aborting must not cancel another caller's work.
   */
  async get<T>(path: string, options: RequestOptions = {}): Promise<T> {
    this.assertConfigured();
    const url = this.url(path, options.query);
    if (options.signal || options.token) {
      return (await this.request(url, options.signal, {
        token: options.token,
      })) as T;
    }
    const existing = this.inflight.get(url);
    if (existing) {
      return existing as Promise<T>;
    }
    const pending = this.request(url, undefined).finally(() => {
      if (this.inflight.get(url) === pending) {
        this.inflight.delete(url);
      }
    });
    this.inflight.set(url, pending);
    return pending as Promise<T>;
  }

  /** GET a bounded list envelope, validated at the boundary. */
  async getList<T>(
    path: string,
    options: RequestOptions = {},
  ): Promise<PaginatedEnvelope<T>> {
    this.assertConfigured();
    const url = this.url(path, options.query);
    if (options.signal || options.token) {
      const payload = await this.request(url, options.signal, {
        token: options.token,
      });
      return assertListEnvelope(payload) as PaginatedEnvelope<T>;
    }
    const existing = this.inflight.get(url);
    if (existing) {
      return (await existing) as PaginatedEnvelope<T>;
    }
    const pending = this.request(url, undefined).finally(() => {
      if (this.inflight.get(url) === pending) {
        this.inflight.delete(url);
      }
    });
    this.inflight.set(url, pending);
    return assertListEnvelope(await pending) as PaginatedEnvelope<T>;
  }

  /**
   * POST a JSON body and validate the response envelope.
   *
   * This never shares or retries by default. A refresh trigger is a
   * non-idempotent-enough operation that a blind retry could create a second
   * job; the server's single-flight guard is the final backstop.
   */
  async post<T>(path: string, options: MutationOptions = {}): Promise<T> {
    const url = this.url(path);
    return (await this.request(url, options.signal, {
      method: "POST",
      body: options.body,
      token: options.token,
      retries: options.retries ?? 0,
    })) as T;
  }

  /** PATCH a JSON body; like POST it never retries by default. */
  async patch<T>(path: string, options: MutationOptions = {}): Promise<T> {
    const url = this.url(path);
    return (await this.request(url, options.signal, {
      method: "PATCH",
      body: options.body,
      token: options.token,
      retries: options.retries ?? 0,
    })) as T;
  }

  private async request(
    url: string,
    callerSignal: AbortSignal | undefined,
    options: {
      method?: "GET" | "POST" | "PATCH";
      body?: unknown;
      token?: string;
      retries?: number;
    } = {},
  ): Promise<unknown> {
    this.assertConfigured();
    if (callerSignal?.aborted) {
      throw new ApiError("aborted", "The request was cancelled.");
    }

    const method = options.method ?? "GET";
    const retries = options.retries ?? this.retries;
    const hasBody = options.body !== undefined;
    const body = hasBody ? JSON.stringify(options.body) : undefined;

    for (let attempt = 0; attempt <= retries; attempt += 1) {
      const controller = new AbortController();
      let timedOut = false;
      let abortedByCaller = false;

      const timer = setTimeout(() => {
        timedOut = true;
        controller.abort();
      }, this.timeoutMs);

      const onCallerAbort = () => {
        abortedByCaller = true;
        controller.abort();
      };
      callerSignal?.addEventListener("abort", onCallerAbort, { once: true });

      try {
        const response = await this.fetchImpl(url, {
          method,
          headers: {
            Accept: "application/json",
            ...(hasBody ? { "Content-Type": "application/json" } : {}),
            ...(options.token
              ? { Authorization: `Bearer ${options.token}` }
              : {}),
          },
          body,
          signal: controller.signal,
          cache: "no-store",
        });

        if (!response.ok) {
          const responseBody = await response.json().catch(() => null);
          const retriable = response.status === 429 || response.status >= 500;
          if (retriable && attempt < retries) {
            await this.sleep(this.backoffMs * 2 ** attempt);
            continue;
          }
          const retryAfter = Number.parseInt(
            response.headers.get("Retry-After") ?? "",
            10,
          );
          const message =
            serverMessage(responseBody) ??
            `The API rejected the request (HTTP ${response.status}).`;
          throw new ApiError("http", message, {
            status: response.status,
            retriable,
            retryAfterSeconds: Number.isFinite(retryAfter) ? retryAfter : null,
          });
        }

        const text = await response.text();
        let payload: unknown;
        try {
          payload = JSON.parse(text);
        } catch {
          throw new ApiError(
            "malformed_response",
            "The API returned a body that is not valid JSON.",
          );
        }
        assertEnvelope(payload);
        return payload;
      } catch (error) {
        if (error instanceof ApiError) {
          if (error.code === "malformed_response") {
            throw error;
          }
          if (error.code === "http") {
            throw error;
          }
          throw error;
        }
        if (abortedByCaller) {
          throw new ApiError("aborted", "The request was cancelled.");
        }
        if (timedOut) {
          if (attempt < retries) {
            await this.sleep(this.backoffMs * 2 ** attempt);
            continue;
          }
          throw new ApiError(
            "timeout",
            "The API did not respond before the timeout.",
            { retriable: true },
          );
        }
        if (attempt < retries) {
          await this.sleep(this.backoffMs * 2 ** attempt);
          continue;
        }
        throw new ApiError(
          "network",
          "The API could not be reached. Check that the backend is running.",
          { retriable: true },
        );
      } finally {
        clearTimeout(timer);
        callerSignal?.removeEventListener("abort", onCallerAbort);
      }
    }

    throw new ApiError("network", "The API could not be reached.");
  }
}

export function isAbortError(error: unknown): boolean {
  return error instanceof ApiError && error.code === "aborted";
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return "An unexpected error occurred.";
}

export type ClassifiedApiErrorKind =
  | "auth"
  | "permission"
  | "organization"
  | "rate_limited"
  | "network"
  | "error";

export interface ClassifiedApiError {
  kind: ClassifiedApiErrorKind;
  title: string;
  message: string;
  retryAfterSeconds: number | null;
}

/**
 * Distinguish authentication, authorization, organization scope, rate-limit,
 * and network/transport failures cleanly for operator and public UI states.
 */
export function classifyApiError(error: unknown): ClassifiedApiError {
  const message = errorMessage(error);
  const lower = message.toLowerCase();
  if (error instanceof ApiError) {
    if (error.status === 401) {
      return {
        kind: "auth",
        title: "Authentication required",
        message,
        retryAfterSeconds: null,
      };
    }
    if (error.status === 403) {
      return {
        kind: "permission",
        title: "Permission denied for current role",
        message,
        retryAfterSeconds: null,
      };
    }
    if (error.status === 429) {
      return {
        kind: "rate_limited",
        title: "Provider or API rate limit reached",
        message,
        retryAfterSeconds: error.retryAfterSeconds ?? 60,
      };
    }
    if (
      lower.includes("organization") &&
      (lower.includes("missing") || lower.includes("required") || lower.includes("context"))
    ) {
      return {
        kind: "organization",
        title: "Missing organization context",
        message,
        retryAfterSeconds: null,
      };
    }
    if (
      error.code === "network" ||
      error.code === "timeout" ||
      error.code === "configuration"
    ) {
      return {
        kind: "network",
        title: "API or network connection unavailable",
        message,
        retryAfterSeconds: null,
      };
    }
    return {
      kind: "error",
      title: "API request failed",
      message,
      retryAfterSeconds: error.retryAfterSeconds,
    };
  }
  return {
    kind: "error",
    title: "Request failed",
    message,
    retryAfterSeconds: null,
  };
}
