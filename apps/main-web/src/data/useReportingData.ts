import { useCallback, useEffect, useRef, useState } from "react";

import { isAbortError } from "../lib/api";
import type { PublicIncident } from "../lib/publicIncidents";
import type { DisasterEvent, Envelope, LoadState } from "../lib/types";
import { describeApiError, useAppData } from "./AppDataContext";

const EVENTS_PAGE_SIZE = 200;
/**
 * Analytics and reports read a bounded snapshot from the existing events
 * endpoint. Five pages keep the loaded set large enough for the current
 * dataset without turning the page into an unbounded archive query; the UI
 * states the loaded count and reports truncation explicitly.
 */
const EVENTS_MAX_PAGES = 5;

export interface ReportingData {
  events: DisasterEvent[];
  eventsTotal: number;
  eventsTruncated: boolean;
  eventsState: LoadState;
  eventsError: string | null;
  incidents: PublicIncident[];
  incidentsState: LoadState;
  incidentsError: string | null;
  refresh: () => void;
}

async function loadEvents(
  client: ReturnType<typeof useAppData>["client"],
  signal: AbortSignal,
): Promise<{
  events: DisasterEvent[];
  total: number;
  truncated: boolean;
}> {
  const loaded: DisasterEvent[] = [];
  let total = 0;
  for (let page = 0; page < EVENTS_MAX_PAGES; page += 1) {
    const envelope = await client.getList<DisasterEvent>("events", {
      query: {
        limit: EVENTS_PAGE_SIZE,
        offset: page * EVENTS_PAGE_SIZE,
      },
      signal,
    });
    total = envelope.meta.total;
    loaded.push(...envelope.data);
    if (envelope.data.length === 0 || loaded.length >= total) {
      break;
    }
  }
  const seen = new Set<string>();
  const events = loaded.filter((event) => {
    if (seen.has(event.id)) {
      return false;
    }
    seen.add(event.id);
    return true;
  });
  return { events, total, truncated: events.length < total };
}

/**
 * Load official events and the privacy-reduced public incident feed through the
 * existing endpoints. The two datasets stay separate in every consumer.
 */
export function useReportingData(enabled: boolean): ReportingData {
  const { client, mode } = useAppData();
  const [events, setEvents] = useState<DisasterEvent[]>([]);
  const [eventsTotal, setEventsTotal] = useState(0);
  const [eventsTruncated, setEventsTruncated] = useState(false);
  const [eventsState, setEventsState] = useState<LoadState>("idle");
  const [eventsError, setEventsError] = useState<string | null>(null);

  const [incidents, setIncidents] = useState<PublicIncident[]>([]);
  const [incidentsState, setIncidentsState] = useState<LoadState>("idle");
  const [incidentsError, setIncidentsError] = useState<string | null>(null);
  const [retryToken, setRetryToken] = useState(0);
  const eventsController = useRef<AbortController | null>(null);
  const incidentsController = useRef<AbortController | null>(null);

  useEffect(() => {
    eventsController.current?.abort();
    if (!enabled || mode === "showcase") {
      setEventsState("idle");
      setEventsError(null);
      return;
    }
    const controller = new AbortController();
    eventsController.current = controller;
    setEventsState("loading");
    setEventsError(null);

    void (async () => {
      try {
        const snapshot = await loadEvents(client, controller.signal);
        if (controller.signal.aborted) {
          return;
        }
        setEvents(snapshot.events);
        setEventsTotal(snapshot.total);
        setEventsTruncated(snapshot.truncated);
        setEventsState("ready");
      } catch (caught) {
        if (isAbortError(caught) || controller.signal.aborted) {
          return;
        }
        setEventsState("error");
        setEventsError(describeApiError(caught));
      }
    })();

    return () => controller.abort();
  }, [client, enabled, mode, retryToken]);

  useEffect(() => {
    incidentsController.current?.abort();
    if (!enabled || mode === "showcase") {
      setIncidentsState("idle");
      setIncidentsError(null);
      return;
    }
    const controller = new AbortController();
    incidentsController.current = controller;
    setIncidentsState("loading");
    setIncidentsError(null);

    void (async () => {
      try {
        const envelope = await client.get<Envelope<PublicIncident[]>>(
          "/incidents",
          { signal: controller.signal },
        );
        if (controller.signal.aborted) {
          return;
        }
        setIncidents(envelope.data);
        setIncidentsState("ready");
      } catch (caught) {
        if (isAbortError(caught) || controller.signal.aborted) {
          return;
        }
        setIncidentsState("error");
        setIncidentsError(describeApiError(caught));
      }
    })();

    return () => controller.abort();
  }, [client, enabled, mode, retryToken]);

  const refresh = useCallback(() => {
    setRetryToken((token) => token + 1);
  }, []);

  return {
    events,
    eventsTotal,
    eventsTruncated,
    eventsState,
    eventsError,
    incidents,
    incidentsState,
    incidentsError,
    refresh,
  };
}
