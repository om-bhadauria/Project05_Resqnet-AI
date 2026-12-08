import { useCallback, useEffect, useMemo, useState } from "react";
import {
  allocateResourceStock,
  confirmDispatchDelivery,
  createResourceRequest,
  dispatchAllocation,
  linkResourceRequestToTask,
  loadInventory,
  loadResourceMonitoring,
  loadResourceMovements,
  loadResourceRequests,
  loadResources,
  loadStorageLocations,
  reviewResourceRequest,
  verifyDispatchDelivery,
} from "../api";
import { formatTimestamp } from "../format";
import {
  canApproveResourceRequests,
  filterResourceRequestsForTask,
  formatResourceStockValue,
} from "../rescueState";
import type {
  Incident,
  InventoryLot,
  MedicalFacility,
  RescueTask,
  ResourceCatalogItem,
  ResourceCriticality,
  ResourceMonitoring,
  ResourceRequestRecord,
  ShelterRecord,
  StockMovementRecord,
  StorageLocation,
  Team,
} from "../types";

interface ResourceOperationsPanelProps {
  token: string | null;
  userRole: string;
  selectedIncident: Incident | null;
  activeTask: RescueTask | null;
  teams: Team[];
  hospitals: MedicalFacility[];
  shelters: ShelterRecord[];
  isOperator: boolean;
  isVerifier: boolean;
}

export function ResourceOperationsPanel({
  token,
  userRole,
  selectedIncident,
  activeTask,
  teams,
  hospitals,
  shelters,
  isOperator,
  isVerifier,
}: ResourceOperationsPanelProps) {
  const canApproveOrAllocate = canApproveResourceRequests(userRole);

  const [catalog, setCatalog] = useState<ResourceCatalogItem[]>([]);
  const [locations, setLocations] = useState<StorageLocation[]>([]);
  const [inventory, setInventory] = useState<InventoryLot[]>([]);
  const [requests, setRequests] = useState<ResourceRequestRecord[]>([]);
  const [movements, setMovements] = useState<StockMovementRecord[]>([]);
  const [monitoring, setMonitoring] = useState<ResourceMonitoring | null>(null);
  const [loading, setLoading] = useState(false);
  const [mutating, setMutating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [categoryFilter, setCategoryFilter] = useState("");
  const [verificationFilter, setVerificationFilter] = useState("");
  const [flagFilter, setFlagFilter] = useState<"" | "expiring" | "unknown" | "low">("");
  const [searchQuery, setSearchQuery] = useState("");

  // Request creation form
  const [reqResourceId, setReqResourceId] = useState("");
  const [reqQty, setReqQty] = useState("10");
  const [reqPriority, setReqPriority] = useState<ResourceCriticality>("high");
  const [reqJustification, setReqJustification] = useState("");
  const [reqFacilityId, setReqFacilityId] = useState("");
  const [reqShelterId, setReqShelterId] = useState("");
  const [reqTeamId, setReqTeamId] = useState("");
  const [linkActiveTask, setLinkActiveTask] = useState(true);

  const [actionReason, setActionReason] = useState(
    "Operational logistics workflow update under RBAC.",
  );

  const refreshResources = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const [cat, locs, inv, reqs, mon, movs] = await Promise.all([
        loadResources(token),
        loadStorageLocations(token),
        loadInventory(token),
        loadResourceRequests(token),
        loadResourceMonitoring(token),
        loadResourceMovements(token, 20),
      ]);
      setCatalog(cat);
      setLocations(locs);
      setInventory(inv);
      setRequests(reqs);
      setMonitoring(mon);
      setMovements(movs);
      if (cat.length > 0) {
        setReqResourceId((prev) => prev || cat[0].id);
      }
    } catch (caught) {
      setError(
        caught instanceof Error
          ? caught.message
          : "Protected resource inventory could not be loaded.",
      );
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void refreshResources();
  }, [refreshResources]);

  const filteredInventory = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return inventory.filter((lot) => {
      if (categoryFilter && lot.resource_category !== categoryFilter) return false;
      if (verificationFilter && lot.verification_status !== verificationFilter) return false;
      if (flagFilter === "expiring" && !lot.is_expiring_soon && !lot.is_expired) {
        return false;
      }
      if (flagFilter === "unknown" && lot.available_quantity !== null) return false;
      if (flagFilter === "low" && !lot.is_low_stock) return false;
      if (q) {
        const hay = [
          lot.resource_name,
          lot.storage_location_name,
          lot.batch_lot_number,
          lot.stock_disclosure,
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [inventory, categoryFilter, verificationFilter, flagFilter, searchQuery]);

  const orderedRequests = useMemo(
    () => filterResourceRequestsForTask(requests, activeTask?.id),
    [requests, activeTask?.id],
  );

  async function handleSubmitRequest(e: React.FormEvent) {
    e.preventDefault();
    if (!token || !reqResourceId) return;
    const qty = Number(reqQty);
    if (!Number.isFinite(qty) || qty <= 0) {
      setError("Requested quantity must be greater than zero.");
      return;
    }
    if (reqJustification.trim().length < 3) {
      setError("Provide a short logistics justification (at least 3 characters).");
      return;
    }
    setMutating(true);
    setError(null);
    setFeedback(null);
    try {
      const originType =
        linkActiveTask && activeTask
          ? "rescue_task"
          : reqFacilityId
            ? "hospital"
            : reqShelterId
              ? "shelter"
              : reqTeamId
                ? "rescue_team"
                : "coordination_centre";
      const created = await createResourceRequest(
        token,
        {
          origin_type: originType,
          rescue_task_id: linkActiveTask && activeTask ? activeTask.id : null,
          facility_id: reqFacilityId || activeTask?.destination_facility_id || null,
          shelter_id: reqShelterId || activeTask?.destination_shelter_id || null,
          rescue_team_id: reqTeamId || activeTask?.assigned_team_id || null,
          priority: reqPriority,
          justification: reqJustification.trim(),
          submit_immediately: true,
          items: [{ resource_id: reqResourceId, requested_quantity: qty }],
        },
        `dash-req-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      );
      setReqJustification("");
      setFeedback(`Submitted resource request ${created.id.slice(0, 8)}…`);
      await refreshResources();
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "Failed to create resource request.",
      );
    } finally {
      setMutating(false);
    }
  }

  async function runAction(label: string, fn: () => Promise<unknown>) {
    setMutating(true);
    setError(null);
    setFeedback(null);
    try {
      await fn();
      setFeedback(label);
      await refreshResources();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : `${label} failed.`);
    } finally {
      setMutating(false);
    }
  }

  return (
    <article className="ops-panel-card" style={{ marginTop: 18 }}>
      <div className="ops-panel-header">
        <div>
          <span className="ops-panel-eyebrow">EMERGENCY RESOURCES &amp; LOGISTICS</span>
          <h3 className="ops-panel-title">
            Inventory Visibility, Supply Requests &amp; Verified Delivery Chain
          </h3>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <span className="state-chip neutral">
            {monitoring
              ? `${monitoring.total_inventory_lots} lots · ${monitoring.open_requests} open req`
              : loading
                ? "Loading…"
                : "Ready"}
          </span>
          <button
            type="button"
            className="secondary-btn"
            disabled={loading || mutating || !token}
            onClick={() => void refreshResources()}
          >
            Refresh
          </button>
        </div>
      </div>

      <p className="ops-panel-note">
        Recorded inventory and verifier-confirmed stock remain strictly separate.
        Missing stock displays Unknown (never 0). Allocated, dispatched,
        delivered, and delivery-verified states do not trigger external warehouse
        contacts or rescue auto-dispatch.
      </p>

      {monitoring && (
        <div
          style={{
            display: "flex",
            gap: 8,
            flexWrap: "wrap",
            marginBottom: 12,
          }}
        >
          <span className="mini-badge">Low stock: {monitoring.low_stock_lots}</span>
          <span className="mini-badge">Zero stock: {monitoring.out_of_stock_lots}</span>
          <span className="mini-badge">Unknown: {monitoring.unknown_stock_lots}</span>
          <span className="mini-badge">Stale: {monitoring.stale_stock_lots}</span>
          <span className="mini-badge">Expiring soon: {monitoring.expiring_soon_lots}</span>
          <span className="mini-badge">Damaged lots: {monitoring.damaged_lots}</span>
          <span className="mini-badge">Pending dispatch: {monitoring.pending_dispatches}</span>
          <span className="mini-badge">
            Unverified deliveries: {monitoring.unverified_deliveries}
          </span>
        </div>
      )}

      {error && (
        <p className="ops-panel-note" style={{ color: "#fca5a5" }}>
          {error}
        </p>
      )}
      {feedback && (
        <p className="ops-panel-note" style={{ color: "#86efac" }}>
          {feedback}
        </p>
      )}

      {/* Inventory Filter Bar */}
      <div className="coord-form-row" style={{ marginBottom: 12 }}>
        <label className="coord-field">
          <span>Search inventory</span>
          <input
            placeholder="Item, depot, lot number…"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
        </label>
        <label className="coord-field">
          <span>Category</span>
          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
          >
            <option value="">All 13 categories</option>
            <option value="drinking_water">Drinking Water</option>
            <option value="food_rations">Food Rations</option>
            <option value="medicines">Medicines</option>
            <option value="medical_equipment">Medical Equipment</option>
            <option value="first_aid_supplies">First Aid Supplies</option>
            <option value="rescue_equipment">Rescue Equipment</option>
            <option value="power_lighting_equipment">Power &amp; Lighting</option>
            <option value="shelter_supplies">Shelter Supplies</option>
            <option value="sanitation_supplies">Sanitation Supplies</option>
            <option value="communication_equipment">Communications</option>
            <option value="protective_equipment">Protective Equipment</option>
            <option value="transportation_resources">Transport Resources</option>
            <option value="other_emergency_resources">Other</option>
          </select>
        </label>
        <label className="coord-field">
          <span>Verification</span>
          <select
            value={verificationFilter}
            onChange={(e) => setVerificationFilter(e.target.value)}
          >
            <option value="">Any stock verification</option>
            <option value="verified">Verified</option>
            <option value="unverified">Unverified</option>
            <option value="stale">Stale</option>
            <option value="unavailable">Unavailable</option>
          </select>
        </label>
        <label className="coord-field">
          <span>Alert flag</span>
          <select
            value={flagFilter}
            onChange={(e) =>
              setFlagFilter(e.target.value as "" | "expiring" | "unknown" | "low")
            }
          >
            <option value="">All lots</option>
            <option value="low">Low stock</option>
            <option value="expiring">Expiring / Expired</option>
            <option value="unknown">Unknown stock</option>
          </select>
        </label>
      </div>

      {/* Inventory Lots Summary */}
      <div
        style={{
          display: "grid",
          gap: 8,
          maxHeight: 230,
          overflowY: "auto",
          marginBottom: 14,
        }}
      >
        {filteredInventory.length === 0 ? (
          <p className="ops-panel-note">
            No organization inventory lots match the current filters.
          </p>
        ) : (
          filteredInventory.map((lot) => (
            <div
              key={lot.id}
              style={{
                border: "1px solid rgba(148,163,184,0.22)",
                borderRadius: 10,
                padding: 10,
                background: "rgba(15,23,42,0.45)",
              }}
            >
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  gap: 8,
                  flexWrap: "wrap",
                }}
              >
                <strong>
                  {lot.resource_name} · {lot.storage_location_name}
                </strong>
                <span className="mini-badge">
                  Avail: {formatResourceStockValue(lot.available_quantity, lot.unit_of_measurement)}
                </span>
              </div>
              <div
                style={{
                  display: "flex",
                  gap: 6,
                  flexWrap: "wrap",
                  marginTop: 4,
                  fontSize: "0.78rem",
                  opacity: 0.9,
                }}
              >
                <span>Ver: {lot.verification_status}</span>
                <span>· Freshness: {lot.freshness}</span>
                <span>· Reserved: {lot.reserved_quantity}</span>
                <span>· Dispatched: {lot.dispatched_quantity}</span>
                <span>· Delivered: {lot.delivered_quantity}</span>
                {lot.damaged_quantity > 0 && <span>· Damaged: {lot.damaged_quantity}</span>}
                {lot.expiry_date && (
                  <span>
                    · Expiry: {formatTimestamp(lot.expiry_date)}
                    {lot.is_expired ? " [EXPIRED]" : lot.is_expiring_soon ? " [SOON]" : ""}
                  </span>
                )}
                {lot.is_demo && <span>· DEMO</span>}
              </div>
              <div style={{ fontSize: "0.76rem", opacity: 0.75, marginTop: 3 }}>
                {lot.stock_disclosure}
              </div>
            </div>
          ))
        )}
      </div>

      {/* Create Request Form (Operators / Coordinators / Admins only) */}
      {isOperator ? (
        <form
          onSubmit={(e) => void handleSubmitRequest(e)}
          style={{
            borderTop: "1px solid rgba(148,163,184,0.2)",
            paddingTop: 12,
            marginBottom: 14,
          }}
        >
          <div style={{ fontWeight: 600, fontSize: "0.86rem", marginBottom: 8 }}>
            Submit Resource Request
            {activeTask
              ? ` (Task ${activeTask.id.slice(0, 8)}…)`
              : selectedIncident
                ? ` (${selectedIncident.category} · ${selectedIncident.location.label})`
                : ""}
          </div>
          <div className="coord-form-row">
            <label className="coord-field">
              <span>Catalog resource</span>
              <select
                value={reqResourceId}
                onChange={(e) => setReqResourceId(e.target.value)}
              >
                {catalog.map((res) => (
                  <option key={res.id} value={res.id}>
                    {res.name} ({res.unit_of_measurement})
                  </option>
                ))}
              </select>
            </label>
            <label className="coord-field">
              <span>Quantity</span>
              <input
                type="number"
                min="0.1"
                step="any"
                value={reqQty}
                onChange={(e) => setReqQty(e.target.value)}
              />
            </label>
            <label className="coord-field">
              <span>Priority</span>
              <select
                value={reqPriority}
                onChange={(e) => setReqPriority(e.target.value as ResourceCriticality)}
              >
                <option value="critical">Critical</option>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
              </select>
            </label>
          </div>
          <div className="coord-form-row" style={{ marginTop: 8 }}>
            <label className="coord-field">
              <span>Hospital link (optional)</span>
              <select
                value={reqFacilityId}
                onChange={(e) => setReqFacilityId(e.target.value)}
              >
                <option value="">None / Task default</option>
                {hospitals.map((h) => (
                  <option key={h.id} value={h.id}>
                    {h.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="coord-field">
              <span>Shelter / Safe Zone (optional)</span>
              <select
                value={reqShelterId}
                onChange={(e) => setReqShelterId(e.target.value)}
              >
                <option value="">None / Task default</option>
                {shelters.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="coord-field">
              <span>Team (optional)</span>
              <select
                value={reqTeamId}
                onChange={(e) => setReqTeamId(e.target.value)}
              >
                <option value="">None / Task default</option>
                {teams.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="coord-form-row" style={{ marginTop: 8 }}>
            <label className="coord-field" style={{ flex: 2 }}>
              <span>Justification</span>
              <input
                placeholder="Reasonable operational justification…"
                value={reqJustification}
                onChange={(e) => setReqJustification(e.target.value)}
              />
            </label>
            {activeTask && (
              <label
                style={{
                  display: "inline-flex",
                  gap: 6,
                  alignItems: "center",
                  fontSize: "0.82rem",
                  marginTop: 16,
                }}
              >
                <input
                  type="checkbox"
                  checked={linkActiveTask}
                  onChange={(e) => setLinkActiveTask(e.target.checked)}
                />
                Link to active rescue task
              </label>
            )}
            <button
              type="submit"
              className="secondary-btn"
              disabled={mutating || !token || catalog.length === 0}
              style={{ alignSelf: "flex-end" }}
            >
              Submit Request
            </button>
          </div>
        </form>
      ) : (
        <p className="ops-panel-note">
          Current role ({userRole}) has read-only supply visibility and delivery verification controls where authorized.
        </p>
      )}

      {/* Requests & Dispatches Queue */}
      <div style={{ borderTop: "1px solid rgba(148,163,184,0.2)", paddingTop: 12 }}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: 8,
            flexWrap: "wrap",
            marginBottom: 8,
          }}
        >
          <strong style={{ fontSize: "0.86rem" }}>
            Resource Requests &amp; Fulfillment ({orderedRequests.length})
          </strong>
          <input
            style={{ fontSize: "0.78rem", minWidth: 240 }}
            placeholder="Audit reason for action…"
            value={actionReason}
            onChange={(e) => setActionReason(e.target.value)}
          />
        </div>

        <div style={{ display: "grid", gap: 8, maxHeight: 280, overflowY: "auto" }}>
          {orderedRequests.length === 0 ? (
            <p className="ops-panel-note">No resource requests recorded.</p>
          ) : (
            orderedRequests.map((req) => {
              const firstItem = req.items[0];
              const matchingLot = firstItem
                ? inventory.find(
                    (lot) =>
                      lot.resource_id === firstItem.resource_id &&
                      (lot.available_quantity ?? 0) > 0,
                  )
                : undefined;

              return (
                <div
                  key={req.id}
                  style={{
                    border: "1px solid rgba(148,163,184,0.22)",
                    borderRadius: 10,
                    padding: 10,
                    background:
                      activeTask && req.rescue_task_id === activeTask.id
                        ? "rgba(30,58,138,0.22)"
                        : "rgba(15,23,42,0.45)",
                  }}
                >
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      gap: 8,
                      flexWrap: "wrap",
                    }}
                  >
                    <strong>
                      [{req.priority.toUpperCase()}] {req.status.toUpperCase()} ·{" "}
                      {req.items
                        .map(
                          (it) =>
                            `${it.resource_name}: ${it.requested_quantity} ${it.unit_of_measurement}`,
                        )
                        .join(", ")}
                    </strong>
                    <span className="mini-badge">
                      {req.rescue_task_id
                        ? `Task ${req.rescue_task_id.slice(0, 8)}…`
                        : req.origin_type}
                    </span>
                  </div>
                  <div style={{ fontSize: "0.78rem", opacity: 0.85, marginTop: 4 }}>
                    {req.justification}
                  </div>
                  {firstItem && (
                    <div style={{ fontSize: "0.76rem", opacity: 0.8, marginTop: 4 }}>
                      Approved: {firstItem.approved_quantity ?? "—"} · Allocated:{" "}
                      {firstItem.allocated_quantity} · Dispatched:{" "}
                      {firstItem.dispatched_quantity} · Delivered:{" "}
                      {firstItem.delivered_quantity} · Verified:{" "}
                      {firstItem.verified_delivered_quantity} · Shortage:{" "}
                      {firstItem.shortage_quantity}
                    </div>
                  )}

                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 8 }}>
                    {isOperator && activeTask && req.rescue_task_id !== activeTask.id && (
                      <button
                        type="button"
                        className="secondary-btn"
                        disabled={mutating || !token}
                        onClick={() =>
                          void runAction("Linked request to active task", () =>
                            linkResourceRequestToTask(token!, req.id, {
                              rescue_task_id: activeTask.id,
                              expected_version: req.version,
                              reason: actionReason,
                            }),
                          )
                        }
                      >
                        Link Active Task
                      </button>
                    )}

                    {canApproveOrAllocate &&
                      ["submitted", "under_review"].includes(req.status) && (
                        <>
                          <button
                            type="button"
                            className="secondary-btn"
                            disabled={mutating || !token}
                            onClick={() =>
                              void runAction("Approved resource request", () =>
                                reviewResourceRequest(token!, req.id, {
                                  decision: "approved",
                                  expected_version: req.version,
                                  reason: actionReason,
                                }),
                              )
                            }
                          >
                            Approve All
                          </button>
                          <button
                            type="button"
                            className="secondary-btn"
                            disabled={mutating || !token}
                            onClick={() =>
                              void runAction("Rejected resource request", () =>
                                reviewResourceRequest(token!, req.id, {
                                  decision: "rejected",
                                  expected_version: req.version,
                                  reason: actionReason,
                                }),
                              )
                            }
                          >
                            Reject
                          </button>
                        </>
                      )}

                    {canApproveOrAllocate &&
                      ["approved", "partially_approved"].includes(req.status) &&
                      firstItem &&
                      matchingLot &&
                      (firstItem.approved_quantity ?? firstItem.requested_quantity) >
                        firstItem.allocated_quantity && (
                        <button
                          type="button"
                          className="secondary-btn"
                          disabled={mutating || !token}
                          onClick={() => {
                            const remaining =
                              (firstItem.approved_quantity ??
                                firstItem.requested_quantity) -
                              firstItem.allocated_quantity;
                            const qty = Math.min(
                              remaining,
                              matchingLot.available_quantity ?? 0,
                            );
                            if (qty <= 0) return;
                            void runAction("Allocated stock atomically", () =>
                              allocateResourceStock(
                                token!,
                                req.id,
                                {
                                  request_item_id: firstItem.id,
                                  inventory_item_id: matchingLot.id,
                                  quantity: qty,
                                  expected_inventory_version: matchingLot.version,
                                  reason: actionReason,
                                },
                                `dash-alloc-${req.id}-${matchingLot.id}-${Date.now()}`,
                              ),
                            );
                          }}
                        >
                          Allocate ({matchingLot.storage_location_name})
                        </button>
                      )}

                    {isOperator &&
                      req.allocations
                        .filter(
                          (a) =>
                            a.status !== "cancelled" &&
                            a.status !== "returned" &&
                            a.allocated_quantity > a.dispatched_quantity,
                        )
                        .map((alloc) => (
                          <button
                            key={alloc.id}
                            type="button"
                            className="secondary-btn"
                            disabled={mutating || !token}
                            onClick={() =>
                              void runAction("Dispatched allocation", () =>
                                dispatchAllocation(token!, alloc.id, {
                                  quantity:
                                    alloc.allocated_quantity -
                                    alloc.dispatched_quantity,
                                  destination_kind: req.rescue_task_id
                                    ? "rescue_task"
                                    : req.shelter_id
                                      ? "shelter"
                                      : req.facility_id
                                        ? "hospital"
                                        : "other_approved",
                                  destination_task_id: req.rescue_task_id,
                                  destination_shelter_id: req.shelter_id,
                                  destination_facility_id: req.facility_id,
                                  destination_label:
                                    req.rescue_task_id
                                      ? `Rescue Task ${req.rescue_task_id.slice(0, 8)}`
                                      : "Authorized destination",
                                  reason: actionReason,
                                }),
                              )
                            }
                          >
                            Dispatch {alloc.allocated_quantity - alloc.dispatched_quantity}
                          </button>
                        ))}

                    {isOperator &&
                      req.dispatches
                        .filter((d) => d.status === "dispatched" || d.status === "in_transit")
                        .map((d) => (
                          <button
                            key={d.id}
                            type="button"
                            className="secondary-btn"
                            disabled={mutating || !token}
                            onClick={() =>
                              void runAction("Confirmed delivery", () =>
                                confirmDispatchDelivery(token!, d.id, {
                                  delivered_quantity: d.dispatched_quantity,
                                  damaged_in_transit_quantity: 0,
                                  reason: actionReason,
                                }),
                              )
                            }
                          >
                            Confirm Delivery ({d.dispatched_quantity})
                          </button>
                        ))}

                    {isVerifier &&
                      req.dispatches
                        .filter((d) => d.status === "delivered")
                        .map((d) => (
                          <button
                            key={d.id}
                            type="button"
                            className="secondary-btn"
                            disabled={mutating || !token}
                            onClick={() =>
                              void runAction("Verified delivery receipt", () =>
                                verifyDispatchDelivery(token!, d.id, {
                                  reason: actionReason,
                                }),
                              )
                            }
                          >
                            Verify Receipt ({d.delivered_quantity ?? d.dispatched_quantity})
                          </button>
                        ))}
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>

      {/* Recent Stock Movements & Locations */}
      <div
        style={{
          borderTop: "1px solid rgba(148,163,184,0.2)",
          paddingTop: 10,
          marginTop: 12,
          fontSize: "0.78rem",
          opacity: 0.85,
        }}
      >
        Storage locations: {locations.length} · Recent ledger movements:{" "}
        {movements.length}
        {movements.slice(0, 3).map((m) => (
          <div key={m.id} style={{ marginTop: 3 }}>
            {m.movement_type} · {m.reason} ({formatTimestamp(m.observed_at)})
          </div>
        ))}
      </div>
    </article>
  );
}
