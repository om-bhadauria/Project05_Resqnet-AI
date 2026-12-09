import { useMemo, useState } from "react";
import "../styles/intelligence.css";
import { useAppData } from "../data/AppDataContext";
import { useResources } from "../data/useResources";
import StatePanel from "../components/StatePanel";
import { resolveDirectoryState } from "../lib/pageStates";
import { formatTimestamp } from "../lib/format";
import {
  EMPTY_RESOURCE_FILTERS,
  canApproveOrAllocateResources,
  canOperateResources,
  canVerifyResources,
  canViewOrgResources,
  filterInventoryItems,
  formatResourceQuantity,
  validateStockObservationInputs,
  type ResourceCategory,
  type ResourceCriticality,
  type ResourceFilters,
  type StorageLocationType,
  type UnitOfMeasurement,
} from "../lib/resources";

export default function ResourcesPage({
  onNavigate,
}: {
  onNavigate?: (path: string) => void;
}) {
  const app = useAppData();
  const api = useResources();

  const [filters, setFilters] = useState<ResourceFilters>(EMPTY_RESOURCE_FILTERS);
  const [formError, setFormError] = useState<string | null>(null);

  // Catalog form
  const [resName, setResName] = useState("");
  const [resCat, setResCat] = useState<ResourceCategory>("drinking_water");
  const [resUnit, setResUnit] = useState<UnitOfMeasurement>("litres");
  const [resCrit, setResCrit] = useState<ResourceCriticality>("high");
  const [resExpApp, setResExpApp] = useState(true);
  const [resReason, setResReason] = useState("");

  // Observation form
  const [obsResId, setObsResId] = useState("");
  const [obsLocId, setObsLocId] = useState("");
  const [obsBatch, setObsBatch] = useState("");
  const [obsExpDate, setObsExpDate] = useState("");
  const [obsTotal, setObsTotal] = useState("");
  const [obsAvail, setObsAvail] = useState("");
  const [obsDamaged, setObsDamaged] = useState("0");
  const [obsExpired, setObsExpired] = useState("0");
  const [obsReason, setObsReason] = useState("");

  // Request form
  const [reqResId, setReqResId] = useState("");
  const [reqQty, setReqQty] = useState("50");
  const [reqOrigin, setReqOrigin] = useState("shelter");
  const [reqJust, setReqJust] = useState("");

  // Storage form
  const [locName, setLocName] = useState("");
  const [locType, setLocType] = useState<StorageLocationType>("central_warehouse");
  const [locReason, setLocReason] = useState("");

  const [actionReason, setActionReason] = useState("Verified logistics workflow transition.");

  const filteredInventory = useMemo(
    () => filterInventoryItems(api.inventory, filters),
    [api.inventory, filters],
  );

  if (app.mode === "showcase") {
    return (
      <div className="rq-page">
        <header className="rq-page-head">
          <div>
            <p className="rq-eyebrow">RESPONSE &amp; COORDINATION</p>
            <h1>Emergency Resources</h1>
          </div>
        </header>
        <StatePanel
          kind="info"
          title="Emergency Resources requires an authorized live session"
          message="Offline showcase mode never exposes internal warehouse inventories or fabricates available stock."
        />
      </div>
    );
  }

  if (!api.authorized) {
    const authDescriptor = resolveDirectoryState({
      entityPlural: "organization emergency resources",
      isLoading: false,
      totalCount: 0,
      visibleCount: 0,
      error: null,
      requiresAuth: true,
      signedIn: api.signedIn,
      hasOrganization: Boolean(api.organizationId),
      authorizedRole: canViewOrgResources(api.role),
      emptyRecordsMessage: "",
    });
    return (
      <div className="rq-page">
        <header className="rq-page-head">
          <div>
            <p className="rq-eyebrow">RESPONSE &amp; COORDINATION</p>
            <h1>Emergency Resources</h1>
          </div>
        </header>
        <StatePanel
          kind={authDescriptor?.panelKind ?? "info"}
          title={authDescriptor?.title ?? "Authorized organization credentials required"}
          message={
            authDescriptor?.message ??
            "Inventory quantities, storage facilities, requests, and dispatch logs are protected per organization and never exposed to public or citizen views."
          }
          detail={authDescriptor?.detail}
          action={
            onNavigate ? (
              <button
                type="button"
                className="rq-button"
                onClick={() => onNavigate("/operator?returnTo=/resources")}
              >
                Open Operator Access
              </button>
            ) : undefined
          }
        />
      </div>
    );
  }

  const canOperate = canOperateResources(api.role);
  const canApprove = canApproveOrAllocateResources(api.role);
  const canVerify = canVerifyResources(api.role);

  async function submitResource(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    if (resName.trim().length < 2 || resReason.trim().length < 3) {
      setFormError("Provide a resource name and 3+ char audit reason.");
      return;
    }
    const created = await api.registerResource({
      name: resName.trim(),
      category: resCat,
      unit_of_measurement: resUnit,
      criticality: resCrit,
      expiry_applicable: resExpApp,
      reason: resReason.trim(),
    });
    if (created) {
      setResName("");
      setResReason("");
    }
  }

  async function submitStorage(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    if (locName.trim().length < 2 || locReason.trim().length < 3) {
      setFormError("Provide storage location name and audit reason.");
      return;
    }
    const created = await api.registerStorageLocation({
      name: locName.trim(),
      location_type: locType,
      operational_status: "operational",
      reason: locReason.trim(),
    });
    if (created) {
      setLocName("");
      setLocReason("");
    }
  }

  async function submitObservation(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    const chosenRes =
      api.resources.find((r) => r.id === (obsResId || api.resources[0]?.id)) ?? null;
    const chosenLoc =
      api.storages.find((s) => s.id === (obsLocId || api.storages[0]?.id)) ?? null;
    if (!chosenRes || !chosenLoc) {
      setFormError("Select a resource and storage location.");
      return;
    }
    const check = validateStockObservationInputs({
      totalRecordedQuantity: obsTotal,
      availableQuantity: obsAvail,
      damagedQuantity: obsDamaged,
      expiredQuantity: obsExpired,
      expiryApplicable: chosenRes.expiry_applicable,
      expiryDate: obsExpDate,
      reason: obsReason,
    });
    if (!check.valid || !check.values) {
      setFormError(check.error ?? "Invalid stock observation.");
      return;
    }
    const saved = await api.recordObservation({
      resource_id: chosenRes.id,
      storage_location_id: chosenLoc.id,
      batch_lot_number: obsBatch.trim() || undefined,
      ...check.values,
    });
    if (saved) {
      setObsReason("");
      setObsTotal("");
      setObsAvail("");
      setObsExpDate("");
    }
  }

  async function submitRequest(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    const targetResId = reqResId || api.resources[0]?.id;
    const qty = Number(reqQty);
    if (!targetResId || !Number.isFinite(qty) || qty <= 0 || reqJust.trim().length < 3) {
      setFormError("Select a resource, quantity > 0, and justification (3+ chars).");
      return;
    }
    const created = await api.createRequest({
      origin_type: reqOrigin,
      priority: "high",
      justification: reqJust.trim(),
      items: [{ resource_id: targetResId, requested_quantity: qty }],
    });
    if (created) {
      setReqJust("");
    }
  }

  return (
    <div className="rq-page rq-page--flood">
      <header className="rq-page-head">
        <div>
          <p className="rq-eyebrow">RESPONSE &amp; COORDINATION</p>
          <h1>Emergency Resources Management</h1>
          <p className="rq-lede">
            Track disaster supplies, warehouses, physical stock verification, expiry &amp;
            low-stock alerts, and strictly separated Request → Approval → Allocation →
            Dispatch → Delivery → Verification workflows. Unknown stock stays Unknown.
          </p>
        </div>
        <button
          type="button"
          className="rq-button rq-button--ghost"
          onClick={() => void api.refresh()}
          disabled={api.isLoading}
        >
          {api.isLoading ? "Refreshing…" : "Refresh Inventory"}
        </button>
      </header>

      {(api.error || formError) && (
        <StatePanel
          kind="error"
          compact
          title="Resource operation notice"
          message={formError ?? api.error ?? ""}
        />
      )}
      {api.actionMessage && (
        <div className="rq-card" style={{ marginBottom: 12, borderColor: "#0ea5e9" }}>
          <strong>Recorded:</strong> {api.actionMessage}
        </div>
      )}

      {/* Monitoring Summary Cards */}
      {api.monitoring && (
        <section
          className="rq-card"
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(145px, 1fr))",
            gap: 10,
            marginBottom: 16,
          }}
        >
          <div>
            <div className="rq-field-label">Resources / Warehouses</div>
            <strong>
              {api.monitoring.total_catalog_resources} / {api.monitoring.total_storage_locations}
            </strong>
          </div>
          <div>
            <div className="rq-field-label">Low Stock Lots</div>
            <strong>{api.monitoring.low_stock_lots}</strong>
          </div>
          <div>
            <div className="rq-field-label">Unknown Stock Lots</div>
            <strong>{api.monitoring.unknown_stock_lots}</strong>
          </div>
          <div>
            <div className="rq-field-label">Unverified Lots</div>
            <strong>{api.monitoring.unverified_stock_lots}</strong>
          </div>
          <div>
            <div className="rq-field-label">Expiring / Expired</div>
            <strong>
              {api.monitoring.expiring_soon_lots} / {api.monitoring.expired_lots}
            </strong>
          </div>
          <div>
            <div className="rq-field-label">Pending Disp / Verif</div>
            <strong>
              {api.monitoring.pending_dispatches} / {api.monitoring.unverified_deliveries}
            </strong>
          </div>
        </section>
      )}

      {/* Filters */}
      <section className="rq-card" style={{ marginBottom: 16 }}>
        <div className="rq-filter-grid">
          <label className="rq-field">
            <span className="rq-field-label">Search Inventory</span>
            <input
              placeholder="Resource, warehouse, lot…"
              value={filters.q}
              onChange={(e) => setFilters((f) => ({ ...f, q: e.target.value }))}
            />
          </label>
          <label className="rq-field">
            <span className="rq-field-label">Category</span>
            <select
              value={filters.category}
              onChange={(e) => setFilters((f) => ({ ...f, category: e.target.value }))}
            >
              <option value="">All Categories</option>
              <option value="drinking_water">Drinking Water</option>
              <option value="food_rations">Food &amp; Rations</option>
              <option value="medicines">Medicines</option>
              <option value="first_aid_supplies">First-Aid Supplies</option>
              <option value="rescue_equipment">Rescue Equipment</option>
              <option value="shelter_supplies">Shelter Supplies</option>
            </select>
          </label>
          <label className="rq-field">
            <span className="rq-field-label">Verification Status</span>
            <select
              value={filters.verificationFilter}
              onChange={(e) =>
                setFilters((f) => ({
                  ...f,
                  verificationFilter: e.target.value as ResourceFilters["verificationFilter"],
                }))
              }
            >
              <option value="">All States</option>
              <option value="verified">Verified Stock</option>
              <option value="unverified">Unverified</option>
              <option value="stale">Stale</option>
              <option value="unavailable">Unavailable</option>
            </select>
          </label>
          <label className="rq-field">
            <span className="rq-field-label">Risk / Expiry Filter</span>
            <select
              value={filters.expiryFilter}
              onChange={(e) =>
                setFilters((f) => ({
                  ...f,
                  expiryFilter: e.target.value as ResourceFilters["expiryFilter"],
                }))
              }
            >
              <option value="">All Lots</option>
              <option value="low_stock">Low Stock</option>
              <option value="unknown_stock">Unknown Quantity</option>
              <option value="expiring_soon">Expiring (&lt;=30d)</option>
              <option value="expired">Expired</option>
            </select>
          </label>
        </div>
      </section>

      <div className="rq-split-grid rq-split-grid--resources">
        {/* Left: Inventory Lots & Requests */}
        <section style={{ display: "flex", flexDirection: "column", gap: 16, minWidth: 0 }}>
          <div className="rq-card">
            <h3>Inventory Lots ({filteredInventory.length})</h3>
            {(() => {
              const verifiedLots = api.inventory.filter(
                (item) => item.verification_status === "verified",
              ).length;
              const invDescriptor = resolveDirectoryState({
                entityPlural: "inventory lots",
                isLoading: api.isLoading,
                totalCount: api.inventory.length,
                visibleCount: filteredInventory.length,
                verifiedCount: verifiedLots,
                error: api.errorInfo,
                showcase: api.isShowcase,
                offline: api.isOffline,
                hasLoaded: api.hasLoaded,
                offlineDetail: api.offlineDetail,
                emptyRecordsMessage:
                  "No inventory lots are recorded for this organization yet. An empty inventory differs from an Unknown stock observation on a recorded lot (null quantities remain Unknown, never zero).",
                noVerifiedMessage:
                  "Inventory lots exist, but none currently hold verified physical stock counts or match active filters.",
                emptyFilteredMessage:
                  "No inventory lots match the current search, category, verification, or expiry filters.",
              });
              if (invDescriptor) {
                return (
                  <StatePanel
                    kind={invDescriptor.panelKind}
                    compact
                    title={invDescriptor.title}
                    message={invDescriptor.message}
                    detail={invDescriptor.detail}
                    action={
                      invDescriptor.kind === "empty_filtered" ||
                      invDescriptor.kind === "no_verified" ? (
                        <button
                          type="button"
                          className="rq-button rq-button--ghost"
                          onClick={() => setFilters(EMPTY_RESOURCE_FILTERS)}
                        >
                          Clear Filters
                        </button>
                      ) : invDescriptor.kind !== "loading" ? (
                        <button
                          type="button"
                          className="rq-button rq-button--ghost"
                          onClick={() => void api.refresh()}
                        >
                          Retry
                        </button>
                      ) : undefined
                    }
                  />
                );
              }
              return null;
            })()}
            {filteredInventory.length > 0 && (
              <div style={{ display: "grid", gap: 10 }}>
                {filteredInventory.map((item) => (
                  <div
                    key={item.id}
                    style={{
                      padding: 10,
                      border: "1px solid var(--rq-line)",
                      borderRadius: 6,
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                      <strong>
                        {item.resource_name} {item.is_demo && <span className="rq-badge rq-badge--warn">DEMO</span>}
                      </strong>
                      <span className="rq-badge rq-badge--neutral">
                        {item.verification_status} · {item.freshness}
                      </span>
                    </div>
                    <p className="rq-muted" style={{ margin: "4px 0" }}>
                      {item.storage_location_name} ({item.storage_location_type.replaceAll("_", " ")})
                      {item.batch_lot_number ? ` · Lot ${item.batch_lot_number}` : ""}
                      {item.expiry_date ? ` · Expires ${formatTimestamp(item.expiry_date)}` : ""}
                    </p>
                    <p style={{ margin: "4px 0", fontSize: "0.85rem" }}>
                      Available: <strong>{formatResourceQuantity(item.available_quantity, item.unit_of_measurement)}</strong>{" "}
                      · Reserved: <strong>{item.reserved_quantity}</strong> · Dispatched:{" "}
                      <strong>{item.dispatched_quantity}</strong> · Delivered:{" "}
                      <strong>{item.delivered_quantity}</strong> · Damaged/Expired:{" "}
                      <strong>
                        {item.damaged_quantity} / {item.expired_quantity}
                      </strong>
                    </p>
                    <p className="rq-muted" style={{ margin: 0, fontSize: "0.8rem" }}>
                      {item.stock_disclosure}
                    </p>
                    {canVerify && item.verification_status !== "verified" && (
                      <button
                        type="button"
                        className="rq-button rq-button--ghost"
                        style={{ marginTop: 6 }}
                        disabled={api.isMutating}
                        onClick={() =>
                          void api.verifyInventory(item.id, {
                            verification_status: "verified",
                            reason: actionReason,
                          })
                        }
                      >
                        Verify Physical Count
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rq-card">
            <h3>Resource Requests &amp; Fulfillment Lifecycle ({api.requests.length})</h3>
            <p className="rq-muted">
              Request → Approval → Allocation → Dispatch → Delivery → Physical Verification.
              Only Coordinator/Administrator accounts may approve or allocate stock. Only Verifier accounts may verify final deliveries.
            </p>
            {api.requests.length === 0 && !api.isLoading && !api.errorInfo && (
              <StatePanel
                kind="empty"
                compact
                title="No resource requests yet"
                message="Authorized operators can submit requests linking a rescue task, hospital, or shelter without skipping approval or physical delivery verification."
              />
            )}
            <div style={{ display: "grid", gap: 10 }}>
              {api.requests.map((req) => (
                <div
                  key={req.id}
                  style={{
                    padding: 10,
                    border: "1px solid var(--rq-line)",
                    borderRadius: 6,
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                    <strong>
                      {req.origin_type.replaceAll("_", " ")} request · {req.priority}
                    </strong>
                    <span className="rq-badge rq-badge--neutral">{req.status}</span>
                  </div>
                  <p className="rq-muted" style={{ margin: "4px 0" }}>
                    {req.justification}
                  </p>
                  {req.items.map((it) => (
                    <div key={it.id} style={{ fontSize: "0.84rem", marginTop: 4 }}>
                      • {it.resource_name}: Req {it.requested_quantity} {it.unit_of_measurement} · Approved{" "}
                      {it.approved_quantity ?? "—"} · Allocated {it.allocated_quantity} · Dispatched{" "}
                      {it.dispatched_quantity} · Delivered {it.delivered_quantity} · Verified{" "}
                      {it.verified_delivered_quantity}
                      {canApprove &&
                        (req.status === "approved" || req.status === "partially_approved") &&
                        (it.approved_quantity ?? 0) > it.allocated_quantity &&
                        api.inventory.some((inv) => inv.resource_id === it.resource_id && (inv.available_quantity ?? 0) > 0) && (
                          <button
                            type="button"
                            className="rq-button rq-button--ghost"
                            style={{ marginLeft: 8 }}
                            disabled={api.isMutating}
                            onClick={() => {
                              const inv = api.inventory.find(
                                (x) => x.resource_id === it.resource_id && (x.available_quantity ?? 0) > 0,
                              );
                              if (!inv || inv.available_quantity === null) return;
                              const qty = Math.min(
                                (it.approved_quantity ?? 0) - it.allocated_quantity,
                                inv.available_quantity,
                              );
                              void api.allocateToRequest(req.id, {
                                request_item_id: it.id,
                                inventory_item_id: inv.id,
                                quantity: qty,
                                expected_inventory_version: inv.version,
                                reason: actionReason,
                              });
                            }}
                          >
                            Allocate Usable Stock
                          </button>
                        )}
                    </div>
                  ))}
                  {canApprove && (req.status === "submitted" || req.status === "under_review") && (
                    <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
                      <button
                        type="button"
                        className="rq-button rq-button--ghost"
                        disabled={api.isMutating}
                        onClick={() =>
                          void api.reviewRequest(req.id, {
                            decision: "approved",
                            expected_version: req.version,
                            reason: actionReason,
                          })
                        }
                      >
                        Approve Full Request
                      </button>
                      <button
                        type="button"
                        className="rq-button rq-button--ghost"
                        disabled={api.isMutating}
                        onClick={() =>
                          void api.reviewRequest(req.id, {
                            decision: "rejected",
                            expected_version: req.version,
                            reason: actionReason,
                          })
                        }
                      >
                        Reject
                      </button>
                    </div>
                  )}
                  {req.allocations
                    .filter((a) => a.dispatched_quantity < a.allocated_quantity && a.status !== "cancelled")
                    .map((alloc) => (
                      <div key={alloc.id} style={{ marginTop: 6 }}>
                        {canOperate && (
                          <button
                            type="button"
                            className="rq-button rq-button--ghost"
                            disabled={api.isMutating}
                            onClick={() =>
                              void api.dispatchAllocation(alloc.id, {
                                quantity: alloc.allocated_quantity - alloc.dispatched_quantity,
                                destination_kind: req.shelter_id
                                  ? "shelter"
                                  : req.facility_id
                                    ? "hospital"
                                    : "rescue_task",
                                destination_label: `${req.origin_type} target`,
                                reason: actionReason,
                              })
                            }
                          >
                            Record Dispatch ({alloc.allocated_quantity - alloc.dispatched_quantity})
                          </button>
                        )}
                      </div>
                    ))}
                  {req.dispatches.map((disp) => (
                    <div key={disp.id} style={{ fontSize: "0.82rem", marginTop: 6 }}>
                      Dispatch {disp.dispatched_quantity} → {disp.destination_label} ({disp.status})
                      {canOperate &&
                        (disp.status === "dispatched" || disp.status === "in_transit") && (
                          <button
                            type="button"
                            className="rq-button rq-button--ghost"
                            style={{ marginLeft: 8 }}
                            disabled={api.isMutating}
                            onClick={() =>
                              void api.confirmDelivery(disp.id, {
                                delivered_quantity: disp.dispatched_quantity,
                                damaged_in_transit_quantity: 0,
                                reason: actionReason,
                              })
                            }
                          >
                            Confirm Delivery
                          </button>
                        )}
                      {canVerify && disp.status === "delivered" && (
                        <button
                          type="button"
                          className="rq-button rq-button--ghost"
                          style={{ marginLeft: 8 }}
                          disabled={api.isMutating}
                          onClick={() =>
                            void api.verifyDelivery(disp.id, { reason: actionReason })
                          }
                        >
                          Verify Delivery Receipt
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Right: Storage Locations, Forms & Movements */}
        <section style={{ display: "flex", flexDirection: "column", gap: 16, minWidth: 0 }}>
          <div className="rq-card">
            <h3>Storage Locations ({api.storages.length})</h3>
            {api.storages.map((loc) => (
              <div key={loc.id} style={{ padding: "6px 0", borderBottom: "1px solid var(--rq-line)" }}>
                <strong>{loc.name}</strong> ({loc.location_type.replaceAll("_", " ")}) ·{" "}
                <span>{loc.verification_status}</span> · <span>{loc.operational_status}</span>
                {canVerify && loc.verification_status !== "verified" && (
                  <button
                    type="button"
                    className="rq-button rq-button--ghost"
                    style={{ marginLeft: 8 }}
                    disabled={api.isMutating}
                    onClick={() =>
                      void api.verifyStorageLocation(loc.id, {
                        verification_status: "verified",
                        reason: actionReason,
                      })
                    }
                  >
                    Verify Warehouse
                  </button>
                )}
              </div>
            ))}
          </div>

          {canOperate && (
            <>
              <form className="rq-card" onSubmit={(e) => void submitObservation(e)} style={{ display: "grid", gap: 8 }}>
                <h3>Record Stock Observation</h3>
                <select value={obsResId} onChange={(e) => setObsResId(e.target.value)}>
                  <option value="">Select resource…</option>
                  {api.resources.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name} ({r.unit_of_measurement})
                    </option>
                  ))}
                </select>
                <select value={obsLocId} onChange={(e) => setObsLocId(e.target.value)}>
                  <option value="">Select storage location…</option>
                  {api.storages.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
                <div className="rq-form-grid-2">
                  <input placeholder="Total qty (blank=Unknown)" value={obsTotal} onChange={(e) => setObsTotal(e.target.value)} />
                  <input placeholder="Usable qty (blank=Unknown)" value={obsAvail} onChange={(e) => setObsAvail(e.target.value)} />
                </div>
                <div className="rq-form-grid-2">
                  <input placeholder="Batch / Lot #" value={obsBatch} onChange={(e) => setObsBatch(e.target.value)} />
                  <input placeholder="Expiry ISO (optional)" value={obsExpDate} onChange={(e) => setObsExpDate(e.target.value)} />
                </div>
                <div className="rq-form-grid-2">
                  <input placeholder="Damaged qty" value={obsDamaged} onChange={(e) => setObsDamaged(e.target.value)} />
                  <input placeholder="Expired qty" value={obsExpired} onChange={(e) => setObsExpired(e.target.value)} />
                </div>
                <input placeholder="Observation audit reason…" value={obsReason} onChange={(e) => setObsReason(e.target.value)} />
                <button type="submit" className="rq-button" disabled={api.isMutating}>
                  Submit Observation
                </button>
              </form>

              <form className="rq-card" onSubmit={(e) => void submitRequest(e)} style={{ display: "grid", gap: 8 }}>
                <h3>Submit Resource Request</h3>
                <select value={reqResId} onChange={(e) => setReqResId(e.target.value)}>
                  <option value="">Select resource…</option>
                  {api.resources.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name} ({r.unit_of_measurement})
                    </option>
                  ))}
                </select>
                <div className="rq-form-grid-2">
                  <select value={reqOrigin} onChange={(e) => setReqOrigin(e.target.value)}>
                    <option value="shelter">Shelter</option>
                    <option value="hospital">Hospital</option>
                    <option value="rescue_task">Rescue Task</option>
                    <option value="rescue_team">Rescue Team</option>
                    <option value="coordination_centre">Coordination Centre</option>
                  </select>
                  <input placeholder="Requested qty" value={reqQty} onChange={(e) => setReqQty(e.target.value)} />
                </div>
                <input placeholder="Request justification…" value={reqJust} onChange={(e) => setReqJust(e.target.value)} />
                <button type="submit" className="rq-button" disabled={api.isMutating}>
                  Create Request
                </button>
              </form>

              <form className="rq-card" onSubmit={(e) => void submitResource(e)} style={{ display: "grid", gap: 8 }}>
                <h3>Register Resource / Storage</h3>
                <input placeholder="Resource name…" value={resName} onChange={(e) => setResName(e.target.value)} />
                <div className="rq-form-grid-2">
                  <select value={resCat} onChange={(e) => setResCat(e.target.value as ResourceCategory)}>
                    <option value="drinking_water">Drinking Water</option>
                    <option value="food_rations">Food Rations</option>
                    <option value="medicines">Medicines</option>
                    <option value="medical_equipment">Medical Equipment</option>
                    <option value="rescue_equipment">Rescue Equipment</option>
                    <option value="shelter_supplies">Shelter Supplies</option>
                  </select>
                  <select value={resUnit} onChange={(e) => setResUnit(e.target.value as UnitOfMeasurement)}>
                    <option value="litres">Litres</option>
                    <option value="units">Units</option>
                    <option value="boxes">Boxes</option>
                    <option value="kilograms">Kilograms</option>
                    <option value="packs">Packs</option>
                    <option value="kits">Kits</option>
                  </select>
                </div>
                <div className="rq-form-grid-2">
                  <select value={resCrit} onChange={(e) => setResCrit(e.target.value as ResourceCriticality)}>
                    <option value="critical">Critical</option>
                    <option value="high">High</option>
                    <option value="medium">Medium</option>
                    <option value="low">Low</option>
                  </select>
                  <label style={{ display: "flex", gap: 6, alignItems: "center", fontSize: "0.84rem" }}>
                    <input type="checkbox" checked={resExpApp} onChange={(e) => setResExpApp(e.target.checked)} />
                    Expiry applicable
                  </label>
                </div>
                <input placeholder="Audit reason…" value={resReason} onChange={(e) => setResReason(e.target.value)} />
                <button type="submit" className="rq-button rq-button--ghost" disabled={api.isMutating}>
                  Add Resource to Catalog
                </button>
              </form>

              <form className="rq-card" onSubmit={(e) => void submitStorage(e)} style={{ display: "grid", gap: 8 }}>
                <input placeholder="New warehouse / storage name…" value={locName} onChange={(e) => setLocName(e.target.value)} />
                <select value={locType} onChange={(e) => setLocType(e.target.value as StorageLocationType)}>
                  <option value="central_warehouse">Central Warehouse</option>
                  <option value="regional_warehouse">Regional Warehouse</option>
                  <option value="hospital_storage">Hospital Storage</option>
                  <option value="shelter_storage">Shelter Storage</option>
                  <option value="relief_distribution_centre">Relief Distribution Centre</option>
                  <option value="temporary_emergency_storage">Temporary Emergency Storage</option>
                </select>
                <input placeholder="Audit reason…" value={locReason} onChange={(e) => setLocReason(e.target.value)} />
                <button type="submit" className="rq-button rq-button--ghost" disabled={api.isMutating}>
                  Register Storage Location
                </button>
              </form>
            </>
          )}

          <div className="rq-card">
            <h3>Action Audit Note &amp; Recent Stock Movements ({api.movements.length})</h3>
            <input
              aria-label="Audit reason for lifecycle actions"
              value={actionReason}
              onChange={(e) => setActionReason(e.target.value)}
              style={{ marginBottom: 8 }}
            />
            {api.movements.slice(0, 8).map((mov) => (
              <div key={mov.id} className="rq-muted" style={{ fontSize: "0.8rem", padding: "4px 0" }}>
                <strong>{mov.movement_type}</strong> (delta {mov.quantity_delta ?? "Unknown"}) · avail{" "}
                {mov.quantity_after_available ?? "Unknown"} · res {mov.quantity_after_reserved} · disp{" "}
                {mov.quantity_after_dispatched} — {mov.reason} ({formatTimestamp(mov.created_at)})
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
