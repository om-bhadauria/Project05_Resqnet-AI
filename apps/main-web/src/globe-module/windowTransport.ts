/**
 * Browser transport for the globe module, used only by the embedded page.
 * The native Flutter host injects `ResqnetGlobeHost.postMessage`; a plain
 * iframe host uses `window.parent.postMessage`. Both require a concrete
 * trusted host: wildcard, opaque (`null`), and non-HTTPS origins are refused.
 */

import type { GlobeTransport } from "./bridge";

const NATIVE_CHANNEL_NAME = "ResqnetGlobeHost";

interface NativeChannel {
  postMessage?: (value: string) => void;
}

export function parseHostOrigin(value: string | null | undefined): string | null {
  if (!value) {
    return null;
  }
  try {
    const url = new URL(value);
    if (url.protocol !== "https:" || url.origin === "null") {
      return null;
    }
    return url.origin;
  } catch {
    return null;
  }
}

export function createWindowTransport(
  windowRef: Window,
  hostOrigin: string | null | undefined,
): GlobeTransport | null {
  const nativeChannel = (
    windowRef as unknown as Record<string, unknown>
  )[NATIVE_CHANNEL_NAME] as NativeChannel | undefined;
  if (typeof nativeChannel?.postMessage === "function") {
    const post = nativeChannel.postMessage.bind(nativeChannel);
    return {
      send: (raw) => post(raw),
      subscribe: () => () => undefined,
    };
  }

  const origin = parseHostOrigin(hostOrigin);
  if (!origin || windowRef.parent === windowRef) {
    return null;
  }
  const parent = windowRef.parent;

  return {
    send: (raw) => parent.postMessage(raw, origin),
    subscribe: (handler) => {
      const listener = (event: MessageEvent) => {
        if (event.source !== parent || event.origin !== origin) {
          return;
        }
        handler(event.data);
      };
      windowRef.addEventListener("message", listener);
      return () => windowRef.removeEventListener("message", listener);
    },
  };
}
