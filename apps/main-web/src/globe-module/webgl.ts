/**
 * WebGL detection for the globe module. A flat map is never substituted for a
 * failed globe: the caller shows an explicit unavailable state instead.
 */

export type WebglContextKind = "webgl2" | "webgl";

export interface WebglSupport {
  supported: boolean;
  context: WebglContextKind | null;
  reason: string | null;
}

export interface CanvasLike {
  getContext(type: string): unknown;
}

export function detectWebglSupport(
  createCanvas: () => CanvasLike | null,
): WebglSupport {
  let canvas: CanvasLike | null;
  try {
    canvas = createCanvas();
  } catch {
    return {
      supported: false,
      context: null,
      reason: "The browser blocked canvas creation.",
    };
  }
  if (!canvas) {
    return {
      supported: false,
      context: null,
      reason: "No canvas element is available.",
    };
  }
  const attempts: WebglContextKind[] = ["webgl2", "webgl"];
  for (const kind of attempts) {
    try {
      if (canvas.getContext(kind)) {
        return { supported: true, context: kind, reason: null };
      }
    } catch {
      // A blocked context is a hard failure for this WebView, not a reason to
      // try a different rendering path.
    }
  }
  return {
    supported: false,
    context: null,
    reason: "This device or WebView does not expose WebGL.",
  };
}

export function detectBrowserWebglSupport(
  documentRef: Document | undefined = typeof document === "undefined"
    ? undefined
    : document,
): WebglSupport {
  if (!documentRef) {
    return {
      supported: false,
      context: null,
      reason: "WebGL detection requires a browser document.",
    };
  }
  return detectWebglSupport(() => documentRef.createElement("canvas"));
}
