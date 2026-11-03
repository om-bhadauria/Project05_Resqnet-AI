/**
 * Showcase / offline behaviour.
 *
 * The shell never substitutes sample events. If the backend is unreachable,
 * or the build explicitly requests offline showcase mode, pages explain the
 * outage and keep every module name visible. Live mode uses the same code.
 */

export type ConnectionMode = "checking" | "online" | "degraded" | "offline";

export const OFFLINE_NOTICE =
  "Live disaster data is unavailable because the RESQNET backend cannot be reached. This offline showcase does not substitute sample events, statistics, or map markers.";

export const OFFLINE_SHORT_LABEL = "Offline showcase";

export const SHOWCASE_BANNER =
  "Offline showcase mode — the backend is disabled by build configuration. No event data is loaded or simulated.";

export function isShowcaseRequested(env: unknown): boolean {
  const raw =
    env && typeof env === "object"
      ? (env as Record<string, unknown>).VITE_SHOWCASE_MODE
      : undefined;
  return typeof raw === "string" && raw.trim().toLowerCase() === "true";
}

export interface ConnectionDescriptor {
  mode: ConnectionMode;
  label: string;
  detail: string;
  tone: "neutral" | "good" | "warn" | "bad";
}

export function describeConnection(
  mode: ConnectionMode,
  detail?: string | null,
): ConnectionDescriptor {
  switch (mode) {
    case "online":
      return {
        mode,
        label: "Connected",
        detail: detail ?? "The backend health probe answered.",
        tone: "good",
      };
    case "degraded":
      return {
        mode,
        label: "Degraded",
        detail:
          detail ??
          "The backend answered, but one or more datasets could not be loaded.",
        tone: "warn",
      };
    case "offline":
      return {
        mode,
        label: "Offline",
        detail: detail ?? OFFLINE_NOTICE,
        tone: "bad",
      };
    default:
      return {
        mode: "checking",
        label: "Checking",
        detail: "Contacting the backend health endpoint.",
        tone: "neutral",
      };
  }
}

/** Health + per-dataset failures collapse into one honest connection state. */
export function deriveConnectionMode(input: {
  showcaseRequested: boolean;
  healthOk: boolean;
  datasetFailures: number;
}): ConnectionMode {
  if (input.showcaseRequested) {
    return "offline";
  }
  if (!input.healthOk) {
    return "offline";
  }
  return input.datasetFailures > 0 ? "degraded" : "online";
}
