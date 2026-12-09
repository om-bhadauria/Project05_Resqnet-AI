import { useCallback, useEffect, useState } from "react";
import { useAppData } from "./AppDataContext";
import { useOperatorSession } from "./OperatorSessionContext";
import { classifyApiError, errorMessage, isAbortError, type ClassifiedApiError } from "../lib/api";
import type { Envelope, PaginatedEnvelope } from "../lib/types";
import type {
  AmbulanceDiversionStatus,
  CapacityObservation,
  CapacityVerificationStatus,
  EmergencyDepartmentStatus,
  FacilityProvenanceSource,
  FacilitySummary,
  FacilityType,
  FacilityVerificationStatus,
  MedicalFacility,
  OperationalStatus,
} from "../lib/hospitals";

export interface ProximityQuery {
  lat?: number;
  lon?: number;
  radiusKm?: number;
}

export function useHospitals(proximity: ProximityQuery = {}) {
  const app = useAppData();
  const operator = useOperatorSession();
  const token = operator.getToken() ?? undefined;

  const [facilities, setFacilities] = useState<MedicalFacility[]>([]);
  const [summary, setSummary] = useState<FacilitySummary | null>(null);
  const [hasLoaded, setHasLoaded] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [isMutating, setIsMutating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [errorInfo, setErrorInfo] = useState<ClassifiedApiError | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      if (app.mode === "showcase") {
        setFacilities([]);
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
          app.client.getList<MedicalFacility>("/hospitals", {
            query,
            token,
            signal,
          }),
          app.client.get<Envelope<FacilitySummary>>("/hospitals/summary", {
            token,
            signal,
          }),
        ]);
        setFacilities(listRes.data);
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

  const registerFacility = useCallback(
    async (payload: {
      name: string;
      facility_type: FacilityType;
      address_line?: string;
      city?: string;
      region_or_state?: string;
      latitude: number;
      longitude: number;
      operational_status: OperationalStatus;
      emergency_department_status: EmergencyDepartmentStatus;
      services_capabilities: string[];
      public_contact?: string;
      provenance_source: FacilityProvenanceSource;
      source_name?: string;
      submit_for_verification: boolean;
      is_demo: boolean;
      reason: string;
    }): Promise<MedicalFacility | null> => {
      if (!token) {
        setError("Sign in with an authorized operator account to register facilities.");
        return null;
      }
      setIsMutating(true);
      setError(null);
      setActionMessage(null);
      try {
        const res = await app.client.post<Envelope<MedicalFacility>>("/hospitals", {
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
      facilityId: string,
      payload: {
        operational_status?: OperationalStatus;
        emergency_department_status?: EmergencyDepartmentStatus;
        reason: string;
      },
    ): Promise<MedicalFacility | null> => {
      if (!token) {
        setError("Operator sign-in required to update facility operational status.");
        return null;
      }
      setIsMutating(true);
      setError(null);
      setActionMessage(null);
      try {
        const res = await app.client.patch<Envelope<MedicalFacility>>(
          `/hospitals/${facilityId}/status`,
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

  const recordCapacity = useCallback(
    async (
      facilityId: string,
      payload: {
        total_beds: number | null;
        available_beds: number | null;
        icu_beds: number | null;
        available_icu_beds: number | null;
        ambulance_diversion_status: AmbulanceDiversionStatus;
        emergency_department_status: EmergencyDepartmentStatus;
        notes?: string;
        reason: string;
      },
    ): Promise<CapacityObservation | null> => {
      if (!token) {
        setError("Operator sign-in required to record capacity observations.");
        return null;
      }
      setIsMutating(true);
      setError(null);
      setActionMessage(null);
      try {
        const res = await app.client.post<Envelope<CapacityObservation>>(
          `/hospitals/${facilityId}/capacity`,
          { body: payload, token },
        );
        setActionMessage("Recorded new unverified capacity observation.");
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

  const verifyFacility = useCallback(
    async (
      facilityId: string,
      payload: {
        verification_status: FacilityVerificationStatus;
        verification_notes?: string;
        reason: string;
      },
    ): Promise<MedicalFacility | null> => {
      if (!token) {
        setError("Verifier sign-in required.");
        return null;
      }
      setIsMutating(true);
      setError(null);
      setActionMessage(null);
      try {
        const res = await app.client.patch<Envelope<MedicalFacility>>(
          `/hospitals/${facilityId}/verification`,
          { body: payload, token },
        );
        setActionMessage(
          `Updated verification state to "${res.data.verification_status}".`,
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
      facilityId: string,
      observationId: string,
      payload: {
        capacity_verification_status: CapacityVerificationStatus;
        verification_notes?: string;
        reason: string;
      },
    ): Promise<CapacityObservation | null> => {
      if (!token) {
        setError("Verifier sign-in required.");
        return null;
      }
      setIsMutating(true);
      setError(null);
      setActionMessage(null);
      try {
        const res = await app.client.patch<Envelope<CapacityObservation>>(
          `/hospitals/${facilityId}/capacity/${observationId}/verification`,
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
    async (facilityId: string): Promise<CapacityObservation[]> => {
      if (app.mode === "showcase") return [];
      const res: PaginatedEnvelope<CapacityObservation> =
        await app.client.getList<CapacityObservation>(
          `/hospitals/${facilityId}/capacity-history`,
          { query: { limit: 10 }, token },
        );
      return res.data;
    },
    [app.client, app.mode, token],
  );

  return {
    facilities,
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
    registerFacility,
    updateStatus,
    recordCapacity,
    verifyFacility,
    verifyCapacity,
    fetchCapacityHistory,
  };
}
