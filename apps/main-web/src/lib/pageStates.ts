/**
 * Shared state classification and presentation helpers for Phase 1–8 operational
 * directory and coordination views (`IncidentsPage`, `HospitalsPage`,
 * `SheltersPage`, `ResourcesPage`).
 *
 * Ensures every screen cleanly separates:
 * - Loading
 * - Authentication failure (401 / sign-in required)
 * - Permission denied (403 / insufficient role)
 * - Missing organization context
 * - API / network failure
 * - Empty API collection (`[]`, working normally)
 * - No verified records available
 * - Empty search/filter results
 * - Loaded records
 */

import type { ClassifiedApiError } from "./api";

export type DirectoryStateKind =
  | "loading"
  | "auth"
  | "permission"
  | "organization"
  | "rate_limited"
  | "network"
  | "showcase"
  | "error"
  | "empty_records"
  | "no_verified"
  | "empty_filtered"
  | "ready";

export interface DirectoryStateDescriptor {
  kind: DirectoryStateKind;
  panelKind: "loading" | "error" | "offline" | "info" | "empty";
  title: string;
  message: string;
  detail?: string;
}

export interface DirectoryStateInput {
  entityPlural: string;
  isLoading: boolean;
  totalCount: number;
  visibleCount: number;
  verifiedCount?: number | null;
  error: ClassifiedApiError | null;
  offline?: boolean;
  showcase?: boolean;
  hasLoaded?: boolean;
  offlineDetail?: string | null;
  requiresAuth?: boolean;
  signedIn?: boolean;
  hasOrganization?: boolean;
  authorizedRole?: boolean;
  emptyRecordsMessage: string;
  noVerifiedMessage?: string;
  emptyFilteredMessage?: string;
}

export function resolveDirectoryState(
  input: DirectoryStateInput,
): DirectoryStateDescriptor | null {
  if (input.requiresAuth && !input.signedIn) {
    return {
      kind: "auth",
      panelKind: "info",
      title: "Authorized sign-in required",
      message: `Sign in with an organization account to access ${input.entityPlural}.`,
      detail:
        "Protected operational records are isolated per organization and never exposed to public views.",
    };
  }

  if (input.requiresAuth && input.signedIn && input.hasOrganization === false) {
    return {
      kind: "organization",
      panelKind: "error",
      title: "Missing organization context",
      message: `Your account session does not include an active organization scope for ${input.entityPlural}.`,
      detail:
        "Contact an administrator or sign in with an organization-scoped account.",
    };
  }

  if (input.requiresAuth && input.signedIn && input.authorizedRole === false) {
    return {
      kind: "permission",
      panelKind: "error",
      title: "Permission denied",
      message: `Your active role is not authorized to view or manage ${input.entityPlural}.`,
      detail:
        "Access is restricted by server-enforced RBAC roles within your organization.",
    };
  }

  if (input.showcase && input.totalCount === 0) {
    return {
      kind: "showcase",
      panelKind: "offline",
      title: `Live ${input.entityPlural} unavailable in showcase mode`,
      message: `Backend requests are disabled in offline showcase mode, so ${input.entityPlural} could not be queried.`,
      detail:
        "No placeholder or fabricated records are substituted when backend requests are disabled.",
    };
  }

  if (input.isLoading && input.totalCount === 0) {
    return {
      kind: "loading",
      panelKind: "loading",
      title: `Loading ${input.entityPlural}`,
      message: `Fetching the latest ${input.entityPlural} snapshot from the backend.`,
    };
  }

  if (input.error && input.totalCount === 0) {
    if (input.error.kind === "auth") {
      return {
        kind: "auth",
        panelKind: "info",
        title: "Authentication required",
        message: input.error.message,
        detail: "Sign in through Operator Access and reload.",
      };
    }
    if (input.error.kind === "permission") {
      return {
        kind: "permission",
        panelKind: "error",
        title: "Permission denied",
        message: input.error.message,
        detail: "This endpoint requires a higher operational role.",
      };
    }
    if (input.error.kind === "organization") {
      return {
        kind: "organization",
        panelKind: "error",
        title: "Missing organization context",
        message: input.error.message,
      };
    }
    return {
      kind: input.error.kind === "network" ? "network" : input.error.kind === "rate_limited" ? "rate_limited" : "error",
      panelKind: input.error.kind === "network" ? "offline" : "error",
      title: input.error.title,
      message: input.error.message,
      detail: "No placeholder or fabricated records are shown when the API is unavailable.",
    };
  }

  if (input.offline && !input.hasLoaded && input.totalCount === 0) {
    return {
      kind: "network",
      panelKind: "offline",
      title: "API or network connection unavailable",
      message:
        input.offlineDetail ||
        `The backend could not be reached to load ${input.entityPlural}.`,
      detail:
        "No placeholder or fabricated records are shown when the API is unavailable.",
    };
  }

  if (input.hasLoaded === false && input.totalCount === 0) {
    return {
      kind: "network",
      panelKind: "offline",
      title: `Backend ${input.entityPlural} snapshot unavailable`,
      message: `A successful API response for ${input.entityPlural} has not completed yet.`,
      detail:
        "Absence of a loaded response is not treated as an empty database collection.",
    };
  }

  if (input.totalCount === 0) {
    return {
      kind: "empty_records",
      panelKind: "empty",
      title: `No ${input.entityPlural} available`,
      message: input.emptyRecordsMessage,
      detail:
        "The backend responded normally with an empty collection; absence of records does not imply safety or operational availability.",
    };
  }

  if (
    typeof input.verifiedCount === "number" &&
    input.verifiedCount === 0 &&
    input.visibleCount === 0
  ) {
    return {
      kind: "no_verified",
      panelKind: "empty",
      title: `No verified ${input.entityPlural} available`,
      message:
        input.noVerifiedMessage ??
        `Records exist in the organization queue, but none are currently verified or match active filters.`,
    };
  }

  if (input.visibleCount === 0) {
    return {
      kind: "empty_filtered",
      panelKind: "empty",
      title: `No matching ${input.entityPlural}`,
      message:
        input.emptyFilteredMessage ??
        `No loaded ${input.entityPlural} match the active search or filter criteria.`,
    };
  }

  return null;
}
