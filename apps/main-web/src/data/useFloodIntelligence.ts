import { useCallback, useEffect, useRef, useState } from "react";

import { describeApiError, useAppData } from "./AppDataContext";
import { ApiError, isAbortError } from "../lib/api";
import {
  extractFloodWeatherUnavailable,
  type FloodAlertEvaluation,
  type FloodOverviewSummary,
  type FloodRiskAssessment,
  type FloodRiskLevel,
  type FloodSourceStatusItem,
  type FloodZoneItem,
} from "../lib/floodIntelligence";
import { formatRetryDuration } from "../lib/weather";
import type { Envelope, LoadState, PaginatedEnvelope } from "../lib/types";

export interface FloodIntelligenceState {
  overview: FloodOverviewSummary | null;
  zones: FloodZoneItem[];
  sources: FloodSourceStatusItem[];
  listState: LoadState;
  listError: string | null;
  assessment: FloodRiskAssessment | null;
  assessState: LoadState;
  assessError: string | null;
  history: FloodRiskAssessment[];
  historyState: LoadState;
  historyError: string | null;
  alertEval: FloodAlertEvaluation | null;
  actionPending: boolean;
  actionError: string | null;
  actionNotice: string | null;
  cooldownSeconds: number;
  reload: () => void;
  assessArea: (
    latitude: number,
    longitude: number,
    areaName?: string | null,
  ) => void;
  persistAssessment: (token: string) => Promise<void>;
  evaluateAlertThreshold: (
    token: string,
    payload: {
      createDraft: boolean;
      supportingIncidentId?: string | null;
      reason: string;
    },
  ) => Promise<void>;
}

export function useFloodIntelligence({
  bbox,
  riskFilter,
  enabled,
}: {
  bbox: string | null;
  riskFilter: FloodRiskLevel | "all";
  enabled: boolean;
}): FloodIntelligenceState {
  const { client, mode } = useAppData();
  const [overview, setOverview] = useState<FloodOverviewSummary | null>(null);
  const [zones, setZones] = useState<FloodZoneItem[]>([]);
  const [sources, setSources] = useState<FloodSourceStatusItem[]>([]);
  const [listState, setListState] = useState<LoadState>("idle");
  const [listError, setListError] = useState<string | null>(null);

  const [assessment, setAssessment] = useState<FloodRiskAssessment | null>(null);
  const [assessState, setAssessState] = useState<LoadState>("idle");
  const [assessError, setAssessError] = useState<string | null>(null);

  const [history, setHistory] = useState<FloodRiskAssessment[]>([]);
  const [historyState, setHistoryState] = useState<LoadState>("idle");
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [alertEval, setAlertEval] = useState<FloodAlertEvaluation | null>(null);
  const [actionPending, setActionPending] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  const [reloadToken, setReloadToken] = useState(0);
  const [cooldownUntilMs, setCooldownUntilMs] = useState<number | null>(null);
  const [cooldownSeconds, setCooldownSeconds] = useState(0);
  const assessController = useRef<AbortController | null>(null);

  useEffect(() => {
    if (cooldownUntilMs === null) {
      setCooldownSeconds(0);
      return;
    }
    const tick = () => {
      const remaining = Math.max(
        0,
        Math.ceil((cooldownUntilMs - Date.now()) / 1000),
      );
      setCooldownSeconds(remaining);
      if (remaining === 0) {
        setCooldownUntilMs(null);
      }
    };
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [cooldownUntilMs]);

  useEffect(() => {
    if (!enabled || mode === "showcase") {
      setOverview(null);
      setZones([]);
      setSources([]);
      setListState("idle");
      setListError(null);
      return;
    }

    const controller = new AbortController();
    setListState("loading");
    setListError(null);

    const overviewQuery: Record<string, string | number | undefined> = {
      bbox: bbox ?? undefined,
    };
    const zonesQuery: Record<string, string | number | undefined> = {
      bbox: bbox ?? undefined,
      risk_level: riskFilter === "all" ? undefined : riskFilter,
      limit: 100,
    };

    Promise.all([
      client.get<Envelope<FloodOverviewSummary>>("flood/overview", {
        query: overviewQuery,
        signal: controller.signal,
      }),
      client.get<PaginatedEnvelope<FloodZoneItem>>("flood/zones", {
        query: zonesQuery,
        signal: controller.signal,
      }),
      client.get<Envelope<FloodSourceStatusItem[]>>("flood/sources", {
        signal: controller.signal,
      }),
    ])
      .then(([ovRes, zRes, sRes]) => {
        if (controller.signal.aborted) {
          return;
        }
        setOverview(ovRes.data);
        setZones(zRes.data);
        setSources(sRes.data);
        setListState("ready");
      })
      .catch((caught) => {
        if (isAbortError(caught) || controller.signal.aborted) {
          return;
        }
        setListState("error");
        setListError(describeApiError(caught));
      });

    return () => controller.abort();
  }, [bbox, client, enabled, mode, reloadToken, riskFilter]);

  useEffect(() => () => assessController.current?.abort(), []);

  const loadHistory = useCallback(
    (areaKey: string, signal?: AbortSignal) => {
      if (!enabled || mode === "showcase") {
        setHistory([]);
        setHistoryState("idle");
        return;
      }
      setHistoryState("loading");
      setHistoryError(null);
      client
        .get<PaginatedEnvelope<FloodRiskAssessment>>(
          `flood/assessments/${encodeURIComponent(areaKey)}/history`,
          { query: { limit: 15 }, signal },
        )
        .then((res) => {
          if (signal?.aborted) return;
          setHistory(res.data);
          setHistoryState("ready");
        })
        .catch((caught) => {
          if (isAbortError(caught) || signal?.aborted) return;
          setHistoryState("error");
          setHistoryError(describeApiError(caught));
        });
    },
    [client, enabled, mode],
  );

  useEffect(() => {
    if (!assessment?.area_key || !enabled || mode === "showcase") {
      setHistory([]);
      setHistoryState("idle");
      return;
    }
    const controller = new AbortController();
    loadHistory(assessment.area_key, controller.signal);
    return () => controller.abort();
  }, [assessment?.area_key, enabled, loadHistory, mode]);

  const assessArea = useCallback(
    (latitude: number, longitude: number, areaName?: string | null) => {
      assessController.current?.abort();
      if (!enabled || mode === "showcase") {
        return;
      }
      if (cooldownUntilMs !== null && Date.now() < cooldownUntilMs) {
        const remaining = Math.max(
          1,
          Math.ceil((cooldownUntilMs - Date.now()) / 1000),
        );
        const durationText = formatRetryDuration(remaining) ?? `${remaining} seconds`;
        setAssessError(
          `Weather or API rate limit active. Wait ${durationText} before requesting another flood assessment.`,
        );
        return;
      }
      const controller = new AbortController();
      assessController.current = controller;
      setAssessState("loading");
      setAssessError(null);
      setAlertEval(null);
      setActionError(null);
      setActionNotice(null);

      client
        .get<Envelope<FloodRiskAssessment>>("flood/assess", {
          query: {
            latitude: latitude.toFixed(5),
            longitude: longitude.toFixed(5),
            area_name: areaName?.trim() || undefined,
          },
          signal: controller.signal,
        })
        .then((res) => {
          if (controller.signal.aborted) {
            return;
          }
          setAssessment(res.data);
          setAssessState("ready");
          const weatherInfo = extractFloodWeatherUnavailable(res.data);
          if (weatherInfo?.isRateLimited) {
            const waitSeconds = weatherInfo.retryAfterSeconds ?? 60;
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
          setAssessState("error");
          setAssessError(describeApiError(caught));
        });
    },
    [client, cooldownUntilMs, enabled, mode],
  );

  const persistAssessment = useCallback(
    async (token: string) => {
      if (!assessment) return;
      setActionPending(true);
      setActionError(null);
      setActionNotice(null);
      try {
        const res = await client.post<Envelope<FloodRiskAssessment>>(
          "flood/assessments",
          {
            body: {
              latitude: assessment.latitude,
              longitude: assessment.longitude,
              area_name: assessment.area_name,
            },
            token,
          },
        );
        setAssessment(res.data);
        setActionNotice(
          `Saved immutable snapshot (${res.data.area_key}) at ${res.data.calculated_at}.`,
        );
        setReloadToken((t) => t + 1);
        loadHistory(res.data.area_key);
      } catch (caught) {
        setActionError(describeApiError(caught));
      } finally {
        setActionPending(false);
      }
    },
    [assessment, client, loadHistory],
  );

  const evaluateAlertThreshold = useCallback(
    async (
      token: string,
      payload: {
        createDraft: boolean;
        supportingIncidentId?: string | null;
        reason: string;
      },
    ) => {
      if (!assessment) return;
      setActionPending(true);
      setActionError(null);
      setActionNotice(null);
      try {
        const res = await client.post<Envelope<FloodAlertEvaluation>>(
          "flood/alerts/evaluate",
          {
            body: {
              latitude: assessment.latitude,
              longitude: assessment.longitude,
              area_name: assessment.area_name,
              supporting_incident_id: payload.supportingIncidentId || null,
              create_draft: payload.createDraft,
              reason: payload.reason,
            },
            token,
          },
        );
        setAlertEval(res.data);
        setActionNotice(
          res.data.draft_created
            ? `Advisory draft alert ${res.data.alert_id} created (auto_dispatched: false).`
            : `Threshold check recorded (${res.data.threshold_status}).`,
        );
      } catch (caught) {
        setActionError(describeApiError(caught));
      } finally {
        setActionPending(false);
      }
    },
    [assessment, client],
  );

  const reload = useCallback(() => {
    setReloadToken((t) => t + 1);
  }, []);

  return {
    overview,
    zones,
    sources,
    listState,
    listError,
    assessment,
    assessState,
    assessError,
    history,
    historyState,
    historyError,
    alertEval,
    actionPending,
    actionError,
    actionNotice,
    cooldownSeconds,
    reload,
    assessArea,
    persistAssessment,
    evaluateAlertThreshold,
  };
}
