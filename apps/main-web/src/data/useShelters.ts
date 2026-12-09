import { useCallback, useEffect, useState } from "react";
import { useAppData } from "./AppDataContext";
import { useOperatorSession } from "./OperatorSessionContext";
import { classifyApiError, errorMessage, isAbortError, type ClassifiedApiError } from "../lib/api";
import type { Envelope, PaginatedEnvelope } from "../lib/types";
import type {
  CapabilityState,
  CapacityVerificationStatus,
  LocationKind,
  ShelterCapacityObservation,
  ShelterFacilityType,
  ShelterFloodRiskDetail,
  ShelterOperationalStatus,
  ShelterProvenanceSource,
  ShelterRecord,
  ShelterSummary,
  ShelterVerificationStatus,
} from "../lib/shelters";

export interface ShelterProximityQuery {
  lat?: number;
  lon?: number;
  radiusKm?: number;
}

export function useShelters(proximity: ShelterProximityQuery = {}) {
  const app = useAppData();
  const operator = useOperatorSession();
  const token = operator.getToken() ?? undefined;

  const [shelters, setShelters] = useState<ShelterRecord[]>([]);
  const [summary, setSummary] = useState<ShelterSummary | null>(null);
  const [hasLoaded, setHasLoaded] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [isMutating, setIsMutating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [errorInfo, setErrorInfo] = useState<ClassifiedApiError | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      if (app.mode === "showcase") {
        setShelters([]);
        setSummary(null);
        setHasLoaded(false);
        setErrorInfo(null);
        return;
      }
      setIsLoading(true);
      setError(null);
      setErrorInfo(null);
      try {
        const query: Record<string, string | number | undefined> = {
          limit: 100,
          lat: proximity.lat,
          lon: proximity.lon,
          radius_km: proximity.radiusKm,
        };
        const [listRes, summaryRes] = await Promise.all([
          app.client.getList<ShelterRecord>("/shelters", {
            query,
            token,
            signal,
          }),
          app.client.get<Envelope<ShelterSummary>>("/shelters/summary", {
            token,
            signal,
          }),
        ]);
        setShelters(listRes.data);
        setSummary(summaryRes.data);
        setHasLoaded(true);
      } catch (err) {
        if (!isAbortError(err)) {
          setHasLoaded(false);
          setError(errorMessage(err));
          setErrorInfo(classifyApiError(err));
        }
      } finally {
        setIsLoading(false);
      }
    },
    [app.client, app.mode, proximity.lat, proximity.lon, proximity.radiusKm, token],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const registerShelter = useCallback(
    async (payload: {
      location_kind: LocationKind;
      facility_type: ShelterFacilityType;
      name: string;
      description?: string;
      address_line?: string;
      city?: string;
      latitude: number;
      longitude: number;
      public_contact?: string;
      operational_status: ShelterOperationalStatus;
      essential_capabilities: Record<string, CapabilityState>;
      provenance_source: ShelterProvenanceSource;
      source_name?: string;
      submit_for_verification: boolean;
      is_demo: boolean;
      reason: string;
    }): Promise<ShelterRecord | null> => {
      if (!token) {
        setError("Operator sign-in required to register shelters or safe zones.");
        return null;
      }
      setIsMutating(true);
      setError(null);
      setActionMessage(null);
      try {
        const res = await app.client.post<Envelope<ShelterRecord>>("/shelters", {
          body: payload,
          token,
        });
        setActionMessage(
          `Registered "${res.data.name}" (${res.data.verification_status}).`,
        );
        await load();
        return res.data;
      } catch (err) {
        setError(errorMessage(err));
        return null;
      } finally {
        setIsMutating(false);
      }
    },
    [app.client, load, token],
  );

  const updateStatus = useCallback(
    async (
      shelterId: string,
      payload: { operational_status: ShelterOperationalStatus; reason: string },
    ): Promise<ShelterRecord | null> => {
      if (!token) {
        setError("Operator sign-in required.");
        return null;
      }
      setIsMutating(true);
      setError(null);
      setActionMessage(null);
      try {
        const res = await app.client.patch<Envelope<ShelterRecord>>(
          `/shelters/${shelterId}/status`,
          { body: payload, token },
        );
        setActionMessage(`Updated status for "${res.data.name}".`);
        await load();
        return res.data;
      } catch (err) {
        setError(errorMessage(err));
        return null;
      } finally {
        setIsMutating(false);
      }
    },
    [app.client, load, token],
  );

  const updateCapabilities = useCallback(
    async (
      shelterId: string,
      payload: {
        essential_capabilities: Record<string, CapabilityState>;
        reason: string;
      },
    ): Promise<ShelterRecord | null> => {
      if (!token) {
        setError("Operator sign-in required.");
        return null;
      }
      setIsMutating(true);
      setError(null);
      setActionMessage(null);
      try {
        const res = await app.client.patch<Envelope<ShelterRecord>>(
          `/shelters/${shelterId}/capabilities`,
          { body: payload, token },
        );
        setActionMessage(`Updated capabilities for "${res.data.name}".`);
        await load();
        return res.data;
      } catch (err) {
        setError(errorMessage(err));
        return null;
      } finally {
        setIsMutating(false);
      }
    },
    [app.client, load, token],
  );

  const recordCapacity = useCallback(
    async (
      shelterId: string,
      payload: {
        total_capacity: number | null;
        current_occupancy: number | null;
        available_capacity: number | null;
        operational_status_snapshot: ShelterOperationalStatus;
        notes?: string;
        reason: string;
      },
    ): Promise<ShelterCapacityObservation | null> => {
      if (!token) {
        setError("Operator sign-in required.");
        return null;
      }
      setIsMutating(true);
      setError(null);
      setActionMessage(null);
      try {
        const res = await app.client.post<Envelope<ShelterCapacityObservation>>(
          `/shelters/${shelterId}/capacity`,
          { body: payload, token },
        );
        setActionMessage("Recorded new unverified occupancy snapshot.");
        await load();
        return res.data;
      } catch (err) {
        setError(errorMessage(err));
        return null;
      } finally {
        setIsMutating(false);
      }
    },
    [app.client, load, token],
  );

  const verifyShelter = useCallback(
    async (
      shelterId: string,
      payload: {
        verification_status: ShelterVerificationStatus;
        verification_notes?: string;
        physical_safety_assessed?: boolean;
        physical_safety_note?: string;
        reason: string;
      },
    ): Promise<ShelterRecord | null> => {
      if (!token) {
        setError("Verifier sign-in required.");
        return null;
      }
      setIsMutating(true);
      setError(null);
      setActionMessage(null);
      try {
        const res = await app.client.patch<Envelope<ShelterRecord>>(
          `/shelters/${shelterId}/verification`,
          { body: payload, token },
        );
        setActionMessage(
          `Updated location verification to "${res.data.verification_status}".`,
        );
        await load();
        return res.data;
      } catch (err) {
        setError(errorMessage(err));
        return null;
      } finally {
        setIsMutating(false);
      }
    },
    [app.client, load, token],
  );

  const verifyCapacity = useCallback(
    async (
      shelterId: string,
      observationId: string,
      payload: {
        capacity_verification_status: CapacityVerificationStatus;
        verification_notes?: string;
        reason: string;
      },
    ): Promise<ShelterCapacityObservation | null> => {
      if (!token) {
        setError("Verifier sign-in required.");
        return null;
      }
      setIsMutating(true);
      setError(null);
      setActionMessage(null);
      try {
        const res = await app.client.patch<Envelope<ShelterCapacityObservation>>(
          `/shelters/${shelterId}/capacity/${observationId}/verification`,
          { body: payload, token },
        );
        setActionMessage(
          `Updated capacity verification to "${res.data.capacity_verification_status}".`,
        );
        await load();
        return res.data;
      } catch (err) {
        setError(errorMessage(err));
        return null;
      } finally {
        setIsMutating(false);
      }
    },
    [app.client, load, token],
  );

  const fetchCapacityHistory = useCallback(
    async (shelterId: string): Promise<ShelterCapacityObservation[]> => {
      if (app.mode === "showcase") return [];
      const res: PaginatedEnvelope<ShelterCapacityObservation> =
        await app.client.getList<ShelterCapacityObservation>(
          `/shelters/${shelterId}/capacity-history`,
          { query: { limit: 10 }, token },
        );
      return res.data;
    },
    [app.client, app.mode, token],
  );

  const fetchFloodRiskDetail = useCallback(
    async (shelterId: string): Promise<ShelterFloodRiskDetail | null> => {
      if (app.mode === "showcase") return null;
      const res = await app.client.get<Envelope<ShelterFloodRiskDetail>>(
        `/shelters/${shelterId}/flood-risk`,
        { token },
      );
      return res.data;
    },
    [app.client, app.mode, token],
  );

  return {
    shelters,
    summary,
    hasLoaded,
    isShowcase: app.mode === "showcase",
    isOffline: app.connection === "offline",
    offlineDetail: app.connectionDetail,
    isLoading,
    isMutating,
    error,
    errorInfo,
    actionMessage,
    operatorRole: operator.user?.role ?? null,
    organizationId: operator.user?.organization_id ?? null,
    signedIn: operator.signedIn,
    refresh: load,
    registerShelter,
    updateStatus,
    updateCapabilities,
    recordCapacity,
    verifyShelter,
    verifyCapacity,
    fetchCapacityHistory,
    fetchFloodRiskDetail,
  };
}
