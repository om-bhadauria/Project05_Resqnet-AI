import { useCallback, useEffect, useRef, useState } from "react";

import { isAbortError } from "../lib/api";
import type { Envelope, LoadState, WeatherContext } from "../lib/types";
import { validWeatherTarget, type WeatherTarget } from "../lib/weather";
import { describeApiError, useAppData } from "./AppDataContext";

export interface WeatherContextResult {
  context: WeatherContext | null;
  state: LoadState;
  error: string | null;
  retry: () => void;
}

/**
 * Fetch one point's weather context. Every target change aborts the previous
 * request and clears the previous response so weather for one coordinate is
 * never displayed under another coordinate's label.
 */
export function useWeatherContext(
  target: WeatherTarget | null,
  enabled: boolean,
): WeatherContextResult {
  const { client, mode } = useAppData();
  const [context, setContext] = useState<WeatherContext | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [retryToken, setRetryToken] = useState(0);
  const controllerRef = useRef<AbortController | null>(null);

  const latitude = target?.latitude ?? null;
  const longitude = target?.longitude ?? null;

  useEffect(() => {
    controllerRef.current?.abort();
    if (
      !enabled ||
      mode === "showcase" ||
      !validWeatherTarget(latitude, longitude)
    ) {
      setContext(null);
      setState("idle");
      setError(null);
      return;
    }

    const controller = new AbortController();
    controllerRef.current = controller;
    setContext(null);
    setState("loading");
    setError(null);

    client
      .get<Envelope<WeatherContext>>("weather/context", {
        query: { latitude, longitude },
        signal: controller.signal,
      })
      .then((envelope) => {
        if (controller.signal.aborted) {
          return;
        }
        setContext(envelope.data);
        setState("ready");
      })
      .catch((caught) => {
        if (isAbortError(caught) || controller.signal.aborted) {
          return;
        }
        setState("error");
        setError(describeApiError(caught));
      });

    return () => controller.abort();
  }, [client, enabled, latitude, longitude, mode, retryToken]);

  const retry = useCallback(() => {
    setRetryToken((token) => token + 1);
  }, []);

  return { context, state, error, retry };
}
