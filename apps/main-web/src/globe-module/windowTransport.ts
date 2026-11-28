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
  const getNativePost = () => {
    const channel = (
      windowRef as unknown as Record<string, unknown>
    )[NATIVE_CHANNEL_NAME] as NativeChannel | undefined;
    return typeof channel?.postMessage === "function"
      ? channel.postMessage.bind(channel)
      : null;
  };

  const origin = parseHostOrigin(hostOrigin);
  const isIframe = Boolean(origin && windowRef.parent !== windowRef);
  const isGlobeHostOrigin =
    typeof windowRef.location?.origin === "string" &&
    windowRef.location.origin === "https://appassets.androidplatform.net";

  if (!getNativePost() && !isIframe && !isGlobeHostOrigin) {
    return null;
  }

  const parent = isIframe ? windowRef.parent : null;

  return {
    send: (raw) => {
      const nativePost = getNativePost();
      if (nativePost) {
        nativePost(raw);
        return;
      }
      if (parent && origin) {
        parent.postMessage(raw, origin);
      }
    },
    subscribe: (handler) => {
      if (!parent || !origin) {
        return () => undefined;
      }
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
