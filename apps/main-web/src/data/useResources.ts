import { useCallback, useEffect, useState } from "react";
import { useAppData } from "./AppDataContext";
import { useOperatorSession } from "./OperatorSessionContext";
import { classifyApiError, errorMessage, isAbortError, type ClassifiedApiError } from "../lib/api";
import type { Envelope } from "../lib/types";
import {
  canViewOrgResources,
  type InventoryItemRecord,
  type ResourceCatalogRecord,
  type ResourceCategory,
  type ResourceCriticality,
  type ResourceMonitoringSummary,
  type ResourceRequestRecord,
  type StockMovementRecord,
  type StockVerificationStatus,
  type StorageLocationRecord,
  type StorageLocationType,
  type UnitOfMeasurement,
  type VerificationState,
} from "../lib/resources";

export function useResources() {
  const app = useAppData();
  const operator = useOperatorSession();
  const token = operator.getToken() ?? undefined;
  const role = operator.user?.role ?? null;
  const organizationId = operator.user?.organization_id ?? null;
  const authorized = Boolean(token && organizationId && canViewOrgResources(role));

  const [resources, setResources] = useState<ResourceCatalogRecord[]>([]);
  const [storages, setStorages] = useState<StorageLocationRecord[]>([]);
  const [inventory, setInventory] = useState<InventoryItemRecord[]>([]);
  const [requests, setRequests] = useState<ResourceRequestRecord[]>([]);
  const [movements, setMovements] = useState<StockMovementRecord[]>([]);
  const [monitoring, setMonitoring] = useState<ResourceMonitoringSummary | null>(null);
  const [hasLoaded, setHasLoaded] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [isMutating, setIsMutating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [errorInfo, setErrorInfo] = useState<ClassifiedApiError | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      if (app.mode === "showcase" || !authorized || !token) {
        setResources([]);
        setStorages([]);
        setInventory([]);
        setRequests([]);
        setMovements([]);
        setMonitoring(null);
        setHasLoaded(false);
        setErrorInfo(null);
        return;
      }
      setIsLoading(true);
      setError(null);
      setErrorInfo(null);
      try {
        const [resList, storList, invList, reqList, movList, monRes] = await Promise.all([
          app.client.getList<ResourceCatalogRecord>("/resources", { query: { limit: 100 }, token, signal }),
          app.client.getList<StorageLocationRecord>("/resources/storage-locations", { query: { limit: 100 }, token, signal }),
          app.client.getList<InventoryItemRecord>("/resources/inventory", { query: { limit: 100 }, token, signal }),
          app.client.getList<ResourceRequestRecord>("/resources/requests", { query: { limit: 50 }, token, signal }),
          app.client.getList<StockMovementRecord>("/resources/movements", { query: { limit: 50 }, token, signal }),
          app.client.get<Envelope<ResourceMonitoringSummary>>("/resources/monitoring", { token, signal }),
        ]);
        setResources(resList.data);
        setStorages(storList.data);
        setInventory(invList.data);
        setRequests(reqList.data);
        setMovements(movList.data);
        setMonitoring(monRes.data);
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
    [app.client, app.mode, authorized, token],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const mutate = useCallback(
    async <T>(fn: () => Promise<T>, message: string): Promise<T | null> => {
      if (!token) {
        setError("Sign in with an authorized account to modify resources.");
        return null;
      }
      setIsMutating(true);
      setError(null);
      setActionMessage(null);
      try {
        const result = await fn();
        setActionMessage(message);
        await load();
        return result;
      } catch (err) {
        setError(errorMessage(err));
        return null;
      } finally {
        setIsMutating(false);
      }
    },
    [load, token],
  );

  const registerResource = useCallback(
    (payload: {
      name: string;
      category: ResourceCategory;
      unit_of_measurement: UnitOfMeasurement;
      criticality: ResourceCriticality;
      expiry_applicable: boolean;
      low_stock_threshold?: number;
      sku_or_reference?: string;
      reason: string;
    }) =>
      mutate(
        async () =>
          (await app.client.post<Envelope<ResourceCatalogRecord>>("/resources", { body: payload, token })).data,
        "Resource registered in organization catalog.",
      ),
    [app.client, mutate, token],
  );

  const registerStorageLocation = useCallback(
    (payload: {
      name: string;
      location_type: StorageLocationType;
      city?: string;
      operational_status: string;
      reason: string;
    }) =>
      mutate(
        async () =>
          (
            await app.client.post<Envelope<StorageLocationRecord>>("/resources/storage-locations", {
              body: payload,
              token,
            })
          ).data,
        "Storage location registered pending verification.",
      ),
    [app.client, mutate, token],
  );

  const verifyStorageLocation = useCallback(
    (locationId: string, payload: { verification_status: VerificationState; reason: string }) =>
      mutate(
        async () =>
          (
            await app.client.patch<Envelope<StorageLocationRecord>>(
              `/resources/storage-locations/${encodeURIComponent(locationId)}/verification`,
              { body: payload, token },
            )
          ).data,
        `Storage location marked ${payload.verification_status}.`,
      ),
    [app.client, mutate, token],
  );

  const recordObservation = useCallback(
    (payload: {
      resource_id: string;
      storage_location_id: string;
      batch_lot_number?: string;
      expiry_date?: string | null;
      total_recorded_quantity: number | null;
      available_quantity: number | null;
      damaged_quantity: number;
      expired_quantity: number;
      reason: string;
    }) =>
      mutate(
        async () =>
          (
            await app.client.post<Envelope<InventoryItemRecord>>("/resources/inventory/observations", {
              body: payload,
              token,
            })
          ).data,
        "Stock observation recorded as unverified until physical verification.",
      ),
    [app.client, mutate, token],
  );

  const verifyInventory = useCallback(
    (itemId: string, payload: { verification_status: StockVerificationStatus; reason: string }) =>
      mutate(
        async () =>
          (
            await app.client.patch<Envelope<InventoryItemRecord>>(
              `/resources/inventory/${encodeURIComponent(itemId)}/verification`,
              { body: payload, token },
            )
          ).data,
        `Inventory stock marked ${payload.verification_status}.`,
      ),
    [app.client, mutate, token],
  );

  const createRequest = useCallback(
    (payload: {
      origin_type: string;
      priority: ResourceCriticality;
      justification: string;
      items: Array<{ resource_id: string; requested_quantity: number }>;
    }) =>
      mutate(
        async () =>
          (await app.client.post<Envelope<ResourceRequestRecord>>("/resources/requests", { body: payload, token }))
            .data,
        "Emergency resource request submitted.",
      ),
    [app.client, mutate, token],
  );

  const reviewRequest = useCallback(
    (
      requestId: string,
      payload: { decision: string; expected_version?: number; reason: string },
    ) =>
      mutate(
        async () =>
          (
            await app.client.post<Envelope<ResourceRequestRecord>>(
              `/resources/requests/${encodeURIComponent(requestId)}/review`,
              { body: payload, token },
            )
          ).data,
        `Request transitioned to ${payload.decision}.`,
      ),
    [app.client, mutate, token],
  );

  const allocateToRequest = useCallback(
    (
      requestId: string,
      payload: {
        request_item_id: string;
        inventory_item_id: string;
        quantity: number;
        expected_inventory_version?: number;
        reason: string;
      },
    ) =>
      mutate(
        async () =>
          (
            await app.client.post<Envelope<unknown>>(
              `/resources/requests/${encodeURIComponent(requestId)}/allocations`,
              { body: payload, token },
            )
          ).data,
        "Stock reserved under transactional allocation (not yet dispatched).",
      ),
    [app.client, mutate, token],
  );

  const dispatchAllocation = useCallback(
    (
      allocationId: string,
      payload: { quantity: number; destination_kind: string; destination_label: string; reason: string },
    ) =>
      mutate(
        async () =>
          (
            await app.client.post<Envelope<unknown>>(
              `/resources/allocations/${encodeURIComponent(allocationId)}/dispatch`,
              { body: payload, token },
            )
          ).data,
        "Dispatch recorded (delivery still pending confirmation and verification).",
      ),
    [app.client, mutate, token],
  );

  const confirmDelivery = useCallback(
    (
      dispatchId: string,
      payload: { delivered_quantity: number; damaged_in_transit_quantity: number; reason: string },
    ) =>
      mutate(
        async () =>
          (
            await app.client.patch<Envelope<unknown>>(
              `/resources/dispatches/${encodeURIComponent(dispatchId)}/deliver`,
              { body: payload, token },
            )
          ).data,
        "Delivery logged; awaiting verifier receipt confirmation.",
      ),
    [app.client, mutate, token],
  );

  const verifyDelivery = useCallback(
    (dispatchId: string, payload: { reason: string }) =>
      mutate(
        async () =>
          (
            await app.client.patch<Envelope<unknown>>(
              `/resources/dispatches/${encodeURIComponent(dispatchId)}/verify-delivery`,
              { body: payload, token },
            )
          ).data,
        "Delivery receipt verified.",
      ),
    [app.client, mutate, token],
  );

  return {
    authorized,
    signedIn: operator.signedIn,
    role,
    organizationId,
    hasLoaded,
    isShowcase: app.mode === "showcase",
    isOffline: app.connection === "offline",
    offlineDetail: app.connectionDetail,
    resources,
    storages,
    inventory,
    requests,
    movements,
    monitoring,
    isLoading,
    isMutating,
    error,
    errorInfo,
    actionMessage,
    refresh: load,
    registerResource,
    registerStorageLocation,
    verifyStorageLocation,
    recordObservation,
    verifyInventory,
    createRequest,
    reviewRequest,
    allocateToRequest,
    dispatchAllocation,
    confirmDelivery,
    verifyDelivery,
  };
}
