import { useCallback, useEffect, useRef, useState } from "react";

import { isAbortError } from "../lib/api";
import type { DisasterEvent, LoadState } from "../lib/types";
import { describeApiError, useAppData } from "./AppDataContext";

const HAZARD_PAGE_SIZE = 200;
/**
 * Bounded like the shared snapshot: three pages per hazard, and the UI states
 * exactly how many provider records were loaded versus the reported total.
 */
const HAZARD_MAX_PAGES = 3;

export interface HazardEventsResult {
  events: DisasterEvent[];
  total: number;
  truncated: boolean;
  state: LoadState;
  error: string | null;
  refresh: () => void;
}

/**
 * Load records for one hazard module directly from the existing events
 * endpoint. This avoids filtering the shared 600-record snapshot down to a
 * hazard that may sit outside it, while still using the same API client,
 * pagination contract, and freshness fields as every other page.
 */
export function useHazardEvents(
  hazardIds: string[],
  enabled: boolean,
): HazardEventsResult {
  const { client, mode } = useAppData();
  const [events, setEvents] = useState<DisasterEvent[]>([]);
  const [total, setTotal] = useState(0);
  const [truncated, setTruncated] = useState(false);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [retryToken, setRetryToken] = useState(0);
  const controllerRef = useRef<AbortController | null>(null);
  const hazardKey = hazardIds.join(",");

  useEffect(() => {
    controllerRef.current?.abort();
    if (!enabled || mode === "showcase") {
      setState("idle");
      setError(null);
      return;
    }
    if (!hazardKey) {
      setState("idle");
      setEvents([]);
      setTotal(0);
      setTruncated(false);
      return;
    }

    const controller = new AbortController();
    controllerRef.current = controller;
    setState("loading");
    setError(null);

    void (async () => {
      try {
        const hazardValues = hazardKey.split(",");
        const loaded: DisasterEvent[] = [];
        let reportedTotal = 0;
        for (const hazard of hazardValues) {
          let hazardCount = 0;
          for (let page = 0; page < HAZARD_MAX_PAGES; page += 1) {
            const envelope = await client.getList<DisasterEvent>("events", {
              query: {
                hazard,
                limit: HAZARD_PAGE_SIZE,
                offset: page * HAZARD_PAGE_SIZE,
              },
              signal: controller.signal,
            });
            hazardCount = envelope.meta.total;
            loaded.push(...envelope.data);
            if (
              envelope.data.length === 0 ||
              page + 1 >= HAZARD_MAX_PAGES ||
              (page + 1) * HAZARD_PAGE_SIZE >= envelope.meta.total
            ) {
              break;
            }
          }
          reportedTotal += hazardCount;
        }
        if (controller.signal.aborted) {
          return;
        }
        const seen = new Set<string>();
        const unique = loaded.filter((event) => {
          if (seen.has(event.id)) {
            return false;
          }
          seen.add(event.id);
          return true;
        });
        setEvents(unique);
        setTotal(reportedTotal);
        setTruncated(unique.length < reportedTotal);
        setState("ready");
      } catch (caught) {
        if (isAbortError(caught) || controller.signal.aborted) {
          return;
        }
        setState("error");
        setError(describeApiError(caught));
      }
    })();

    return () => controller.abort();
  }, [client, enabled, hazardKey, mode, retryToken]);

  const refresh = useCallback(() => {
    setRetryToken((token) => token + 1);
  }, []);

  return { events, total, truncated, state, error, refresh };
}
