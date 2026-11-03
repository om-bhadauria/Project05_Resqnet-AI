/**
 * Pure helpers for public incident detail loading and feed/selection
 * reconciliation. Kept free of React so they can be exercised directly.
 */

export type DetailOutcome<T> =
  | { kind: "ok"; incident: T }
  | { kind: "hidden" }
  | { kind: "error"; message: string };

export const DETAIL_UNAVAILABLE_MESSAGE = "Incident details are unavailable.";

type Identified = { id: string };
type Mappable = {
  location: { latitude: number | null; longitude: number | null };
};

/**
 * Load a public incident detail.
 *
 * A 404 means the record is no longer part of the public projection (for
 * example, a rejected report), which is a normal outcome rather than a
 * backend outage. Other failures are reported as errors.
 */
export async function loadIncidentDetail<T>(
  url: string,
  fetcher: (input: string) => Promise<Response> = fetch,
): Promise<DetailOutcome<T>> {
  try {
    const response = await fetcher(url);
    if (response.status === 404) {
      return { kind: "hidden" };
    }
    if (!response.ok) {
      return { kind: "error", message: DETAIL_UNAVAILABLE_MESSAGE };
    }
    const payload = (await response.json()) as { data: T };
    return { kind: "ok", incident: payload.data };
  } catch {
    return { kind: "error", message: DETAIL_UNAVAILABLE_MESSAGE };
  }
}

/**
 * Error banner state for a detail outcome. A 404 proves the backend answered,
 * so it clears any previous outage message just like a successful fetch.
 */
export function errorAfterDetailOutcome(
  outcome: DetailOutcome<unknown>,
): string | null {
  return outcome.kind === "error" ? outcome.message : null;
}

/**
 * A failed feed load clears the visible records, so the old selection can no
 * longer be matched to a detail record.
 */
export function selectionAfterFeedFailure<T>(): {
  selectedId: null;
  selectedIncident: T | null;
} {
  return { selectedId: null, selectedIncident: null };
}

/** Keep a still-public selection; clear it when the record disappeared. */
export function nextSelectedIdAfterRefresh<T extends Identified>(
  incidents: readonly T[],
  currentId: string | null,
): string | null {
  if (currentId) {
    return incidents.some((incident) => incident.id === currentId)
      ? currentId
      : null;
  }
  return incidents[0]?.id ?? null;
}

/** Drop the cached detail if its record is gone; otherwise refresh its copy. */
export function nextSelectedIncidentAfterRefresh<T extends Identified>(
  incidents: readonly T[],
  current: T | null,
): T | null {
  if (!current) {
    return null;
  }
  return incidents.find((incident) => incident.id === current.id) ?? null;
}

/** Remove a record that is no longer public from feed/map state. */
export function removeIncidentById<T extends Identified>(
  incidents: readonly T[],
  id: string,
): T[] {
  return incidents.filter((incident) => incident.id !== id);
}

/** A click on a feed row or map marker either changes selection or retries. */
export type DetailRequestPlan =
  | { kind: "select"; id: string }
  | { kind: "retry"; id: string; attempt: number };

/**
 * Re-selecting the current incident is an explicit retry: it must issue a new
 * detail request even though the selected id has not changed. This lets the
 * user revalidate a rejected/hidden record or recover from a transient failure
 * without selecting a different incident.
 */
export function planDetailRequest(
  selectedId: string | null,
  requestedId: string,
  currentAttempt: number,
): DetailRequestPlan {
  if (selectedId === requestedId) {
    return { kind: "retry", id: requestedId, attempt: currentAttempt + 1 };
  }
  return { kind: "select", id: requestedId };
}

/**
 * Apply the session's hidden-record set to a list response. This stops a list
 * request that started before a detail 404 from reinserting the hidden record.
 */
export function excludeHiddenIncidents<T extends Identified>(
  incidents: readonly T[],
  hiddenIds: ReadonlySet<string>,
): T[] {
  if (hiddenIds.size === 0) {
    return [...incidents];
  }
  return incidents.filter((incident) => !hiddenIds.has(incident.id));
}

/** Map pins require public coordinates; records without them stay feed-only. */
export function mappableIncidents<T extends Mappable>(
  incidents: readonly T[],
): T[] {
  return incidents.filter(
    (incident) =>
      typeof incident.location.latitude === "number" &&
      typeof incident.location.longitude === "number",
  );
}
