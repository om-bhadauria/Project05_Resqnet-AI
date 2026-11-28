/**
 * Standalone entry for the renderer-only globe module. It renders the globe
 * and, when embedded by a host (Flutter JavaScript channel or a trusted parent
 * frame), exchanges validated public-data messages only. There is no API
 * client, router, session state, or credential handling here.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";

import GlobeModule from "../src/globe-module/GlobeModule";
import { createGlobeBridge, type GlobeBridge } from "../src/globe-module/bridge";
import type {
  GlobeErrorPayload,
  GlobeEvent,
  GlobeIncident,
  GlobeReadyPayload,
  HostToModuleMessage,
  ModuleToHostMessage,
  PublicEventsSnapshotMessage,
  SelectLocationPayload,
} from "../src/globe-module/contract";
import type { GlobeTransport } from "../src/globe-module/bridge";
import { createWindowTransport } from "../src/globe-module/windowTransport";

declare global {
  interface Window {
    __resqnetGlobeReceiveV1?: (raw: unknown) => boolean;
  }
}

interface GlobeViewState {
  events: GlobeEvent[];
  incidents: GlobeIncident[];
  revision: number;
  selectedEventId: string | null;
  selectedIncidentId: string | null;
}

const INITIAL_STATE: GlobeViewState = {
  events: [],
  incidents: [],
  revision: 0,
  selectedEventId: null,
  selectedIncidentId: null,
};

function message(
  type: ModuleToHostMessage["type"],
  payload:
    | GlobeReadyPayload
    | GlobeErrorPayload
    | { reason: "ready" | "refresh" }
    | { eventId: string }
    | { incidentId: string }
    | SelectLocationPayload,
): ModuleToHostMessage {
  return {
    type,
    protocolVersion: 1,
    payload,
  } as ModuleToHostMessage;
}

function parseInbound(raw: unknown): unknown {
  if (typeof raw !== "string") {
    return raw;
  }
  try {
    return JSON.parse(raw) as unknown;
  } catch {
    return raw;
  }
}

function GlobeApp({ transport }: { transport: GlobeTransport | null }) {
  const [view, setView] = useState<GlobeViewState>(INITIAL_STATE);
  const applyHostMessage = useRef<(message: HostToModuleMessage) => void>(
    () => undefined,
  );
  const [bridge] = useState<GlobeBridge | null>(() => {
    if (!transport) {
      return null;
    }
    return createGlobeBridge({
      transport,
      onHostMessage: (hostMessage) => applyHostMessage.current(hostMessage),
      onRejected: (contractIssue) => {
        // Only the code and path are logged; rejected payload content may
        // contain untrusted text and is never echoed.
        console.warn(
          `[globe] rejected message (${contractIssue.code}) at ${contractIssue.path}`,
        );
      },
    });
  });

  applyHostMessage.current = (hostMessage) => {
    if (hostMessage.type !== "public_events_snapshot") {
      return;
    }
    const snapshot: PublicEventsSnapshotMessage = hostMessage;
    setView((current) => {
      if (snapshot.payload.revision <= current.revision) {
        return current;
      }
      return {
        ...current,
        revision: snapshot.payload.revision,
        events: snapshot.payload.events,
        incidents: snapshot.payload.incidents,
      };
    });
  };

  useEffect(() => {
    if (!bridge) {
      return;
    }
    window.__resqnetGlobeReceiveV1 = (raw: unknown) =>
      bridge.receive(parseInbound(raw)) !== null;
    return () => {
      delete window.__resqnetGlobeReceiveV1;
      bridge.dispose();
    };
  }, [bridge]);

  const emit = useCallback(
    (value: ModuleToHostMessage) => {
      bridge?.emit(value);
    },
    [bridge],
  );

  return (
    <GlobeModule
      events={view.events}
      incidents={view.incidents}
      selectedEventId={view.selectedEventId}
      selectedIncidentId={view.selectedIncidentId}
      onReady={(payload) => emit(message("globe_ready", payload))}
      onError={(payload) => emit(message("globe_error", payload))}
      onRequestPublicEvents={(payload) =>
        emit(message("request_public_events", payload))
      }
      onSelectEvent={(eventId) => {
        setView((current) => ({ ...current, selectedEventId: eventId }));
        emit(message("select_event", { eventId }));
      }}
      onSelectIncident={(incidentId) => {
        setView((current) => ({ ...current, selectedIncidentId: incidentId }));
        emit(message("select_incident", { incidentId }));
      }}
      onSelectLocation={(payload) => emit(message("select_location", payload))}
    />
  );
}

function setupGlobalErrorTraps(transport: GlobeTransport | null) {
  const reportError = (messageStr: string) => {
    try {
      transport?.send(
        JSON.stringify({
          type: "globe_error",
          protocolVersion: 1,
          payload: {
            code: "renderer_failure",
            message: messageStr.slice(0, 180),
          },
        }),
      );
    } catch {
      // Channel send failed
    }
  };

  window.addEventListener("error", (event) => {
    const msg = event.error instanceof Error ? event.error.message : event.message;
    console.error("[Globe Uncaught Error]", msg);
    reportError(msg || "Uncaught script error");
  });

  window.addEventListener("unhandledrejection", (event) => {
    const reason =
      event.reason instanceof Error ? event.reason.message : String(event.reason);
    console.error("[Globe Unhandled Rejection]", reason);
    reportError(reason || "Unhandled promise rejection");
  });
}

function boot() {
  const root = document.getElementById("root");
  if (!root) {
    throw new Error("Globe root element is missing.");
  }
  const hostOrigin = new URLSearchParams(window.location.search).get(
    "hostOrigin",
  );
  const transport = createWindowTransport(window, hostOrigin);
  setupGlobalErrorTraps(transport);
  createRoot(root).render(<GlobeApp transport={transport} />);
}

boot();
