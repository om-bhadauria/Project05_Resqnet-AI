/**
 * Operator authentication helpers.
 *
 * The website reuses the existing backend login contract and bearer token.
 * Nothing here persists a token: the session lives in React state only, so a
 * reload, a new tab, or a closed browser starts anonymous again.
 */

import { ApiError, errorMessage } from "./api";
import { isPagePath } from "./nav";

export const OPERATOR_PATH = "/operator";
export const OPERATOR_ROLE = "rescue_operator";
export const OPERATOR_DEFAULT_RETURN_PATH = "/sources";

/**
 * Stop using a token slightly before the server would reject it, so a request
 * cannot be sent with a token that expires while it is in flight.
 */
export const OPERATOR_EXPIRY_SKEW_MS = 5_000;

export const OPERATOR_SIGN_IN_REQUIRED_MESSAGE =
  "Operator sign-in is required to refresh provider feeds.";

export const OPERATOR_SESSION_EXPIRED_MESSAGE =
  "Your operator session expired or was rejected. Sign in again to refresh provider feeds.";

export const OPERATOR_ROLE_MESSAGE =
  "This account is not authorized for operator access. An existing rescue_operator account is required.";

export const OPERATOR_FORBIDDEN_MESSAGE =
  "This operator account is not authorized to refresh provider feeds.";

export type OperatorAccessErrorReason = "role" | "invalid_response";

export class OperatorAccessError extends Error {
  readonly reason: OperatorAccessErrorReason;

  constructor(reason: OperatorAccessErrorReason, message: string) {
    super(message);
    this.name = "OperatorAccessError";
    this.reason = reason;
  }
}

export interface OperatorUser {
  id: string;
  organization_id: string;
  email: string;
  role: string;
}

export interface OperatorSession {
  token: string;
  /** Epoch milliseconds derived from the server's `expires_in`. */
  expiresAt: number;
  user: OperatorUser;
}

export interface OperatorCredentials {
  email: string;
  password: string;
}

export interface OperatorAuthApi {
  post<T>(
    path: string,
    options?: { body?: unknown; signal?: AbortSignal; retries?: number },
  ): Promise<T>;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function nonEmptyString(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value : null;
}

/**
 * Accept only a known public page, never the operator page itself, so the
 * post-login destination cannot become a loop or an arbitrary URL.
 */
export function sanitizeReturnTo(
  value: string | null | undefined,
  fallback: string = OPERATOR_DEFAULT_RETURN_PATH,
): string {
  if (typeof value !== "string") {
    return fallback;
  }
  const raw = value.trim().replace(/^#/, "");
  if (!raw || raw.length > 512) {
    return fallback;
  }
  const fragmentIndex = raw.indexOf("#");
  const withoutFragment =
    fragmentIndex >= 0 ? raw.slice(0, fragmentIndex) : raw;
  const queryIndex = withoutFragment.indexOf("?");
  const path =
    queryIndex >= 0 ? withoutFragment.slice(0, queryIndex) : withoutFragment;
  const query =
    queryIndex >= 0 ? withoutFragment.slice(queryIndex + 1) : "";
  if (!path.startsWith("/") || !isPagePath(path) || path === OPERATOR_PATH) {
    return fallback;
  }
  return query ? `${path}?${query}` : path;
}

/** Build the discreet entry link for a public page. */
export function operatorEntryPath(returnTo?: string | null): string {
  const target = sanitizeReturnTo(returnTo);
  return `${OPERATOR_PATH}?returnTo=${encodeURIComponent(target)}`;
}

/**
 * Read the existing login response without inventing fields. A non-operator
 * account is rejected client-side; its token is never stored.
 */
export function parseOperatorLogin(
  payload: unknown,
  nowMs: number = Date.now(),
): OperatorSession {
  if (!isRecord(payload)) {
    throw new OperatorAccessError(
      "invalid_response",
      "The login service returned an unexpected response.",
    );
  }
  const token = nonEmptyString(payload.access_token);
  const tokenType = nonEmptyString(payload.token_type);
  const expiresIn = payload.expires_in;
  const user = payload.user;
  if (
    !token ||
    !tokenType ||
    tokenType.toLowerCase() !== "bearer" ||
    typeof expiresIn !== "number" ||
    !Number.isFinite(expiresIn) ||
    expiresIn <= 0 ||
    !isRecord(user)
  ) {
    throw new OperatorAccessError(
      "invalid_response",
      "The login service returned an unexpected response.",
    );
  }
  const id = nonEmptyString(user.id);
  const organizationId = nonEmptyString(user.organization_id);
  const email = nonEmptyString(user.email);
  const role = nonEmptyString(user.role);
  if (!id || !organizationId || !email || !role) {
    throw new OperatorAccessError(
      "invalid_response",
      "The login service returned an unexpected account record.",
    );
  }
  if (role !== OPERATOR_ROLE) {
    throw new OperatorAccessError("role", OPERATOR_ROLE_MESSAGE);
  }
  return {
    token,
    expiresAt: nowMs + expiresIn * 1000,
    user: { id, organization_id: organizationId, email, role },
  };
}

export async function loginOperator(
  api: OperatorAuthApi,
  credentials: OperatorCredentials,
  nowMs: number = Date.now(),
): Promise<OperatorSession> {
  const envelope = await api.post<{ data: unknown }>("auth/login", {
    body: {
      email: credentials.email.trim(),
      password: credentials.password,
    },
    retries: 0,
  });
  return parseOperatorLogin(envelope.data, nowMs);
}

export function sessionIsExpired(
  session: OperatorSession | null,
  nowMs: number = Date.now(),
): boolean {
  if (!session) {
    return true;
  }
  return nowMs >= session.expiresAt - OPERATOR_EXPIRY_SKEW_MS;
}

export function usableToken(
  session: OperatorSession | null,
  nowMs: number = Date.now(),
): string | null {
  if (!session || sessionIsExpired(session, nowMs)) {
    return null;
  }
  return session.token;
}

export function describeOperatorError(error: unknown): string {
  if (error instanceof OperatorAccessError) {
    return error.message;
  }
  if (error instanceof ApiError) {
    if (error.status === 401) {
      return "Invalid email or password.";
    }
    if (error.status === 403) {
      return OPERATOR_ROLE_MESSAGE;
    }
    if (error.status === 429) {
      return "Too many sign-in attempts. Wait briefly and try again.";
    }
    if (error.code === "timeout") {
      return "The sign-in request timed out. Check the API and try again.";
    }
    if (error.code === "network") {
      return "The backend could not be reached. Check the API URL and that the server is running.";
    }
    return error.message;
  }
  return errorMessage(error);
}
