/**
 * Transport-agnostic bridge for the globe module. It validates every outbound
 * message before sending and every inbound message before dispatching, so a
 * malformed or credential-bearing message can never cross the boundary.
 * The actual transport (a Flutter JavaScript channel or a parent frame) is
 * injected by the host page.
 */

import {
  parseHostMessage,
  parseModuleMessage,
  type ContractIssue,
  type HostToModuleMessage,
  type ModuleToHostMessage,
} from "./contract";

export interface GlobeTransport {
  /** Sends an already-serialized contract message. */
  send(raw: string): void;
  /** Registers an inbound raw-message handler; returns an unsubscribe. */
  subscribe(handler: (raw: unknown) => void): () => void;
}

export interface GlobeBridge {
  emit(message: ModuleToHostMessage): boolean;
  receive(raw: unknown): HostToModuleMessage | null;
  dispose(): void;
}

export interface GlobeBridgeOptions {
  transport: GlobeTransport;
  onHostMessage: (message: HostToModuleMessage) => void;
  onRejected?: (issue: ContractIssue) => void;
}

function serialized(value: unknown): string | null {
  try {
    return JSON.stringify(value);
  } catch {
    return null;
  }
}

export function createGlobeBridge({
  transport,
  onHostMessage,
  onRejected,
}: GlobeBridgeOptions): GlobeBridge {
  let disposed = false;

  const unsubscribe = transport.subscribe((raw) => {
    if (disposed) {
      return;
    }
    const parsed = parseHostMessage(raw);
    if (!parsed.ok) {
      onRejected?.(parsed.issue);
      return;
    }
    onHostMessage(parsed.value);
  });

  return {
    emit(message) {
      if (disposed) {
        return false;
      }
      const parsed = parseModuleMessage(message);
      if (!parsed.ok) {
        onRejected?.(parsed.issue);
        return false;
      }
      const raw = serialized(parsed.value);
      if (raw === null) {
        onRejected?.({
          code: "invalid_payload",
          path: "$",
          message: "The message could not be serialized.",
        });
        return false;
      }
      transport.send(raw);
      return true;
    },
    receive(raw) {
      if (disposed) {
        return null;
      }
      const parsed = parseHostMessage(raw);
      if (!parsed.ok) {
        onRejected?.(parsed.issue);
        return null;
      }
      onHostMessage(parsed.value);
      return parsed.value;
    },
    dispose() {
      disposed = true;
      unsubscribe();
    },
  };
}
