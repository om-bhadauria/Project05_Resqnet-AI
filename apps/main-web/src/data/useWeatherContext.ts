import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, isAbortError } from "../lib/api";
import type { Envelope, LoadState, WeatherContext } from "../lib/types";
import { validWeatherTarget, type WeatherTarget } from "../lib/weather";
import { describeApiError, useAppData } from "./AppDataContext";

export interface WeatherContextResult {
  context: WeatherContext | null;
  state: LoadState;
  error: string | null;
  cooldownSeconds: number;
  retry: () => void;
}

/**
 * Fetch one point's weather context. Every target change aborts the previous
 * request and clears the previous response so weather for one coordinate is
 * never displayed under another coordinate's label. Respects server-reported
 * `rate_limited` retry intervals so repeated requests are avoided during backoff.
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
  const [cooldownUntilMs, setCooldownUntilMs] = useState<number | null>(null);
  const [cooldownSeconds, setCooldownSeconds] = useState(0);
  const controllerRef = useRef<AbortController | null>(null);

  const latitude = target?.latitude ?? null;
  const longitude = target?.longitude ?? null;

  useEffect(() => {
    if (cooldownUntilMs === null) {
      setCooldownSeconds(0);
      return;
    }
    const updateRemaining = () => {
      const remaining = Math.max(
        0,
        Math.ceil((cooldownUntilMs - Date.now()) / 1000),
      );
      setCooldownSeconds(remaining);
      if (remaining === 0) {
        setCooldownUntilMs(null);
      }
    };
    updateRemaining();
    const timer = window.setInterval(updateRemaining, 1000);
    return () => window.clearInterval(timer);
  }, [cooldownUntilMs]);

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

    if (cooldownUntilMs !== null && Date.now() < cooldownUntilMs) {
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
        if (
          envelope.data.status === "unavailable" &&
          envelope.data.reason === "rate_limited"
        ) {
          const waitSeconds = envelope.data.retry_after_seconds ?? 60;
          if (waitSeconds > 0) {
            setCooldownUntilMs(Date.now() + waitSeconds * 1000);
          }
        }
      })
      .catch((caught) => {
        if (isAbortError(caught) || controller.signal.aborted) {
          return;
        }
        if (caught instanceof ApiError && caught.status === 429) {
          const waitSeconds = caught.retryAfterSeconds ?? 60;
          setCooldownUntilMs(Date.now() + waitSeconds * 1000);
        }
        setState("error");
        setError(describeApiError(caught));
      });

    return () => controller.abort();
  }, [client, cooldownUntilMs, enabled, latitude, longitude, mode, retryToken]);

  const retry = useCallback(() => {
    if (cooldownUntilMs !== null && Date.now() < cooldownUntilMs) {
      return;
    }
    setRetryToken((token) => token + 1);
  }, [cooldownUntilMs]);

  return { context, state, error, cooldownSeconds, retry };
}
