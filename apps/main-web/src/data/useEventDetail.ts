import { useCallback, useEffect, useRef, useState } from "react";

import { isAbortError } from "../lib/api";
import type { DisasterEvent, Envelope } from "../lib/types";
import { describeApiError, useAppData } from "./AppDataContext";

export type DetailState = "idle" | "loading" | "error";

/**
 * The list already carries a full event payload. Selecting a row renders that
 * snapshot immediately, then revalidates against GET /events/{id}. A failed
 * refresh keeps the snapshot visible and says so, rather than blanking the
 * panel or presenting stale data as fresh.
 */
export function useEventDetail(eventId: string | null): {
  event: DisasterEvent | null;
  state: DetailState;
  error: string | null;
  retry: () => void;
} {
  const { client, events, mode } = useAppData();
  const fallback = eventId
    ? (events.find((event) => event.id === eventId) ?? null)
    : null;
  const [record, setRecord] = useState<DisasterEvent | null>(fallback);
  const [state, setState] = useState<DetailState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [retryToken, setRetryToken] = useState(0);
  const controllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    setRecord(fallback);
  }, [fallback]);

  useEffect(() => {
    controllerRef.current?.abort();
    if (!eventId) {
      setState("idle");
      setError(null);
      return;
    }
    // Offline showcase builds never contact the backend. A shared link cannot
    // resolve a record that this build intentionally does not load, so say so
    // instead of substituting demo data or a fabricated detail record.
    if (mode === "showcase") {
      setState("error");
      setError(
        "Event records are not loaded in offline showcase mode. No substitute record is shown.",
      );
      return;
    }
    const controller = new AbortController();
    controllerRef.current = controller;
    setState("loading");
    setError(null);

    client
      .get<Envelope<DisasterEvent>>(`events/${eventId}`, {
        signal: controller.signal,
      })
      .then((envelope) => {
        if (controller.signal.aborted) {
          return;
        }
        setRecord(envelope.data);
        setState("idle");
      })
      .catch((caught: unknown) => {
        if (isAbortError(caught) || controller.signal.aborted) {
          return;
        }
        setState("error");
        setError(describeApiError(caught));
      });

    return () => {
      controller.abort();
    };
  }, [client, eventId, mode, retryToken]);

  const retry = useCallback(() => {
    setRetryToken((token) => token + 1);
  }, []);

  return { event: record, state, error, retry };
}
