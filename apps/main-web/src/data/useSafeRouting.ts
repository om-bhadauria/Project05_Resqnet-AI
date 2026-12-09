import { useCallback, useEffect, useState } from "react";
import { useAppData } from "./AppDataContext";
import { ApiError, classifyApiError, errorMessage, isAbortError, type ClassifiedApiError } from "../lib/api";
import type { Envelope } from "../lib/types";
import type {
  RoadClosureItem,
  RouteCalculationData,
  RoutePreference,
  RoutingProviderStatus,
  TravelMode,
} from "../lib/safeRouting";

export interface RouteRequestInput {
  originLat: number;
  originLon: number;
  originLabel?: string;
  destLat: number;
  destLon: number;
  destLabel?: string;
  travelMode: TravelMode;
  preference: RoutePreference;
  avoidVerifiedClosures: boolean;
  includePredictedFloodZones: boolean;
  incidentId?: string;
  destinationFacilityId?: string;
  destinationShelterId?: string;
  destinationLocationKind?: "shelter" | "safe_zone";
}

export function useSafeRouting() {
  const app = useAppData();
  const [providerStatus, setProviderStatus] = useState<RoutingProviderStatus | null>(null);
  const [closures, setClosures] = useState<RoadClosureItem[]>([]);
  const [routeResult, setRouteResult] = useState<RouteCalculationData | null>(null);
  const [isLoadingStatus, setIsLoadingStatus] = useState(false);
  const [isCalculating, setIsCalculating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [errorInfo, setErrorInfo] = useState<ClassifiedApiError | null>(null);
  const [providerUnavailableResponse, setProviderUnavailableResponse] = useState(false);

  const loadMetadata = useCallback(
    async (signal?: AbortSignal) => {
      if (app.mode === "showcase") return;
      setIsLoadingStatus(true);
      try {
        const [provRes, closRes] = await Promise.all([
          app.client.get<Envelope<RoutingProviderStatus>>("/routing/provider", { signal }),
          app.client.get<Envelope<RoadClosureItem[]>>("/routing/closures?limit=100", { signal }),
        ]);
        setProviderStatus(provRes.data);
        setClosures(closRes.data);
        setProviderUnavailableResponse(
          !provRes.data.configured || provRes.data.status !== "ready",
        );
      } catch (err) {
        if (!isAbortError(err)) {
          setError(errorMessage(err));
          setErrorInfo(classifyApiError(err));
        }
      } finally {
        setIsLoadingStatus(false);
      }
    },
    [app.client, app.mode],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadMetadata(controller.signal);
    return () => controller.abort();
  }, [loadMetadata]);

  const calculateRoute = useCallback(
    async (input: RouteRequestInput): Promise<RouteCalculationData | null> => {
      if (app.mode === "showcase") {
        setError("Safe routing requests are disabled in offline showcase builds.");
        return null;
      }
      setIsCalculating(true);
      setError(null);
      setErrorInfo(null);
      setRouteResult(null);
      try {
        const response = await app.client.post<Envelope<RouteCalculationData>>(
          "/routing/calculate",
          {
            body: {
              origin: {
                latitude: input.originLat,
                longitude: input.originLon,
                label: input.originLabel || "Selected Origin",
              },
              destination:
                input.incidentId || input.destinationFacilityId || input.destinationShelterId
                  ? undefined
                  : {
                      latitude: input.destLat,
                      longitude: input.destLon,
                      label: input.destLabel || "Selected Destination",
                    },
              incident_id: input.incidentId || undefined,
              destination_facility_id: input.destinationFacilityId || undefined,
              destination_shelter_id: input.destinationShelterId || undefined,
              destination_type: input.destinationFacilityId
                ? "hospital"
                : input.destinationShelterId
                  ? (input.destinationLocationKind ?? "shelter")
                  : input.incidentId
                    ? "incident"
                    : "custom",
              travel_mode: input.travelMode,
              preference: input.preference,
              avoid_verified_closures: input.avoidVerifiedClosures,
              include_predicted_flood_zones: input.includePredictedFloodZones,
              alternatives: true,
              persist_assessment: true,
            },
          },
        );
        setRouteResult(response.data);
        setProviderUnavailableResponse(false);
        return response.data;
      } catch (err) {
        setRouteResult(null);
        setError(errorMessage(err));
        setErrorInfo(classifyApiError(err));
        if (err instanceof ApiError && err.status === 503) {
          setProviderUnavailableResponse(true);
        }
        return null;
      } finally {
        setIsCalculating(false);
      }
    },
    [app.client, app.mode],
  );

  return {
    providerStatus,
    closures,
    routeResult,
    isLoadingStatus,
    isCalculating,
    error,
    errorInfo,
    providerUnavailableResponse,
    calculateRoute,
    refreshMetadata: loadMetadata,
  };
}
