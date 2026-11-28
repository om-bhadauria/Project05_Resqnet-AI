import { useState, useEffect, useCallback } from "react";
import { Icon } from "./Icon";
import {
  loadAlerts,
  createAlertDraft,
  approveAlert,
  dispatchAlert,
  loadAlertDeliveries,
  retryAlertDeliveries,
} from "../api";
import type {
  AlertCreatePayload,
  AlertDeliveriesData,
  AlertSeverity,
  GeoAlertItem,
  Incident,
  User,
} from "../types";

interface AlertOperationsPanelProps {
  sessionUser: User;
  token: string | null;
  selectedIncident: Incident | null;
  onRefreshIncidents?: () => void;
}

export function AlertOperationsPanel({
  sessionUser,
  token,
  selectedIncident,
}: AlertOperationsPanelProps) {
  const [alerts, setAlerts] = useState<GeoAlertItem[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actionFeedback, setActionFeedback] = useState<string | null>(null);

  // Draft form state
  const [showDraftForm, setShowDraftForm] = useState(false);
  const [title, setTitle] = useState("");
  const [message, setMessage] = useState("");
  const [severity, setSeverity] = useState<AlertSeverity>("warning");
  const [radiusKm, setRadiusKm] = useState(5.0);
  const [targetZone, setTargetZone] = useState("");
  const [channels, setChannels] = useState<string[]>(["sms", "push"]);
  const [draftReason, setDraftReason] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Delivery details inspection
  const [activeAlertDeliveries, setActiveAlertDeliveries] = useState<{
    alertId: string;
    data: AlertDeliveriesData;
  } | null>(null);
  const [loadingDeliveriesId, setLoadingDeliveriesId] = useState<string | null>(
    null,
  );

  const isCoordinator =
    sessionUser.role === "coordinator" || sessionUser.role === "administrator";
  const isOperatorOrCoordinator =
    isCoordinator || sessionUser.role === "rescue_operator";

  const fetchAlerts = useCallback(async () => {
    if (!token) return;
    setIsLoading(true);
    setError(null);
    try {
      const items = await loadAlerts(token);
      setAlerts(items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load alerts.");
    } finally {
      setIsLoading(false);
    }
  }, [token]);

  useEffect(() => {
    fetchAlerts();
  }, [fetchAlerts]);

  // Pre-fill form when selected incident changes
  useEffect(() => {
    if (selectedIncident) {
      const eligible =
        selectedIncident.verification_status === "corroborated" ||
        selectedIncident.verification_status === "verified";
      if (eligible) {
        setTitle(
          `Disaster Advisory: ${selectedIncident.category.replace(/_/g, " ").toUpperCase()}`,
        );
        setMessage(selectedIncident.description);
        setTargetZone(selectedIncident.location.label || "Affected Area");
        setDraftReason(
          `Emergency advisory drafted for verified incident ${selectedIncident.id.slice(0, 8)}.`,
        );
      }
    }
  }, [selectedIncident]);

  const handleCreateDraft = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token) return;
    if (draftReason.trim().length < 3) {
      setError("Audit reason must be at least 3 characters.");
      return;
    }

    setIsSubmitting(true);
    setError(null);
    try {
      const payload: AlertCreatePayload = {
        supporting_incident_id: selectedIncident?.id,
        title: title.trim(),
        message: message.trim(),
        severity,
        target_area_type: "radius",
        center_latitude: selectedIncident?.location.latitude ?? 12.9716,
        center_longitude: selectedIncident?.location.longitude ?? 77.5946,
        radius_km: radiusKm,
        target_zone: targetZone.trim(),
        channels,
        is_simulation: selectedIncident?.is_demo ?? true,
        reason: draftReason.trim(),
      };

      await createAlertDraft(payload, token);
      setActionFeedback("Emergency alert draft created successfully.");
      setShowDraftForm(false);
      await fetchAlerts();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to create alert draft.",
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleApprove = async (alertId: string) => {
    if (!token) return;
    const reason = window.prompt(
      "Enter commander approval justification (min 3 characters):",
      "Approved for immediate geographic dissemination by incident commander.",
    );
    if (!reason || reason.trim().length < 3) return;

    setIsSubmitting(true);
    try {
      await approveAlert(alertId, reason.trim(), token);
      setActionFeedback(`Alert ${alertId.slice(0, 8)} approved.`);
      await fetchAlerts();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to approve alert.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleDispatch = async (alertId: string) => {
    if (!token) return;
    const reason = window.prompt(
      "Confirm dispatch: enter dispatch audit reason (min 3 characters):",
      "Dispatched to all verified residents in target radius.",
    );
    if (!reason || reason.trim().length < 3) return;

    setIsSubmitting(true);
    try {
      const result = await dispatchAlert(alertId, reason.trim(), token);
      setActionFeedback(
        `Alert dispatched. Targeted: ${result.stats.total_recipients}, Delivered/Simulated: ${result.stats.delivered_count + result.stats.skipped_simulation_count}.`,
      );
      await fetchAlerts();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to dispatch alert.",
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleToggleDeliveries = async (alertId: string) => {
    if (activeAlertDeliveries?.alertId === alertId) {
      setActiveAlertDeliveries(null);
      return;
    }
    if (!token) return;

    setLoadingDeliveriesId(alertId);
    try {
      const data = await loadAlertDeliveries(alertId, token);
      setActiveAlertDeliveries({ alertId, data });
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Failed to load delivery attempts.",
      );
    } finally {
      setLoadingDeliveriesId(null);
    }
  };

  const handleRetryDeliveries = async (alertId: string) => {
    if (!token) return;
    setIsSubmitting(true);
    setActionFeedback(null);
    try {
      const data = await retryAlertDeliveries(
        token,
        alertId,
        "Operational retry for failed deliveries",
      );
      setActionFeedback("Retry requested. Updated delivery intelligence refreshed.");
      setActiveAlertDeliveries({ alertId, data });
      await fetchAlerts();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to retry deliveries.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const isSelectedIncidentEligible =
    selectedIncident &&
    (selectedIncident.verification_status === "corroborated" ||
      selectedIncident.verification_status === "verified");

  return (
    <div
      className="alert-operations-panel rounded-xl border border-slate-800 bg-slate-900/90 p-5 shadow-2xl backdrop-blur-sm"
      data-testid="alert-operations-panel"
    >
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-4">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-red-500/10 text-red-400 border border-red-500/20">
            <Icon name="activity" className="h-5 w-5" />
          </div>
          <div>
            <h3 className="text-base font-bold tracking-tight text-white flex items-center gap-2">
              GeoAlert & Public Notification Center
              <span className="rounded bg-slate-800 px-2 py-0.5 text-xs font-mono font-medium text-slate-300">
                {alerts.length} Total
              </span>
            </h3>
            <p className="text-xs text-slate-400">
              Targeted SMS and Push dissemination for corroborated disaster
              zones.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {isOperatorOrCoordinator && (
            <button
              type="button"
              onClick={() => setShowDraftForm(!showDraftForm)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500/10 border border-emerald-500/30 px-3 py-1.5 text-xs font-semibold text-emerald-300 hover:bg-emerald-500/20 transition-all"
              data-testid="btn-toggle-draft-form"
            >
              <Icon name="plus" className="h-3.5 w-3.5" />
              {showDraftForm ? "Cancel Draft" : "Draft New Alert"}
            </button>
          )}

          <button
            type="button"
            onClick={fetchAlerts}
            disabled={isLoading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-300 hover:bg-slate-700 transition-all"
            title="Refresh alerts list"
          >
            <Icon
              name="refresh"
              className={`h-3.5 w-3.5 ${isLoading ? "animate-spin" : ""}`}
            />
            Refresh
          </button>
        </div>
      </div>

      {/* Safety Safeguard Banner */}
      <div className="mt-3.5 flex items-start gap-2.5 rounded-lg border border-cyan-950/60 bg-cyan-950/30 p-2.5 text-xs text-cyan-300">
        <Icon name="shield" className="h-4 w-4 shrink-0 mt-0.5 text-cyan-400" />
        <div>
          <span className="font-semibold">Safety & Simulation Protocol: </span>
          Unverified reports can never trigger alerts. Alerts marked as
          simulation are locked server-side to prevent real SMS/Push dispatch.
        </div>
      </div>

      {/* ₹0 Zero-Cost Notification Mode & Honesty Protocol Banner */}
      <div className="mt-2 flex items-start gap-2.5 rounded-lg border border-amber-950/60 bg-amber-950/20 p-2.5 text-xs text-amber-300">
        <Icon name="activity" className="h-4 w-4 shrink-0 mt-0.5 text-amber-400" />
        <div>
          <span className="font-semibold">₹0 Zero-Cost Notification Mode: </span>
          No paid SMS or push gateway active. Local Android notifications and user-initiated SMS intents enabled. Deliveries are never reported as "Delivered" without external provider confirmation.
        </div>
      </div>

      {/* Feedback & Error */}
      {actionFeedback && (
        <div className="mt-3 rounded-lg border border-emerald-500/30 bg-emerald-950/40 p-2.5 text-xs text-emerald-300 flex items-center justify-between">
          <span>{actionFeedback}</span>
          <button
            type="button"
            onClick={() => setActionFeedback(null)}
            className="text-emerald-400 hover:text-emerald-200"
          >
            ✕
          </button>
        </div>
      )}
      {error && (
        <div className="mt-3 rounded-lg border border-rose-500/30 bg-rose-950/40 p-2.5 text-xs text-rose-300 flex items-center justify-between">
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setError(null)}
            className="text-rose-400 hover:text-rose-200"
          >
            ✕
          </button>
        </div>
      )}

      {/* Draft Form */}
      {showDraftForm && (
        <form
          onSubmit={handleCreateDraft}
          className="mt-4 rounded-xl border border-slate-700 bg-slate-950/70 p-4 space-y-3"
          data-testid="alert-draft-form"
        >
          <div className="flex items-center justify-between border-b border-slate-800 pb-2">
            <h4 className="text-sm font-bold text-white flex items-center gap-2">
              <Icon name="activity" className="h-4 w-4 text-emerald-400" />
              Draft Public Disaster Alert
            </h4>
            {selectedIncident && (
              <span
                className={`rounded px-2 py-0.5 text-[11px] font-mono font-medium ${
                  isSelectedIncidentEligible
                    ? "bg-emerald-500/10 text-emerald-400 border border-emerald-500/30"
                    : "bg-rose-500/10 text-rose-400 border border-rose-500/30"
                }`}
              >
                Supporting Incident: {selectedIncident.id.slice(0, 8)} (
                {selectedIncident.verification_status})
              </span>
            )}
          </div>

          {!isSelectedIncidentEligible && selectedIncident && (
            <p className="text-xs text-rose-400">
              Warning: Selected incident is not verified or corroborated. Server
              will reject drafting alerts for uncorroborated reports.
            </p>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1">
                Alert Title
              </label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                required
                minLength={5}
                placeholder="e.g. Severe Flash Flood Evacuation Advisory"
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1">
                Severity Level
              </label>
              <select
                value={severity}
                onChange={(e) => setSeverity(e.target.value as AlertSeverity)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white focus:border-cyan-500 focus:outline-none"
              >
                <option value="info">Info (Informational Advisory)</option>
                <option value="warning">Warning (Elevated Risk)</option>
                <option value="critical">Critical (Severe Emergency)</option>
                <option value="extreme">
                  Extreme (Life-Threatening Evacuation)
                </option>
              </select>
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-300 mb-1">
              Public Advisory Message
            </label>
            <textarea
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              required
              minLength={10}
              rows={2}
              placeholder="Actionable, clear guidance for the public in the affected area..."
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1">
                Target Zone / Ward
              </label>
              <input
                type="text"
                value={targetZone}
                onChange={(e) => setTargetZone(e.target.value)}
                placeholder="e.g. Riverside Ward 4"
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1">
                Coverage Radius (km)
              </label>
              <input
                type="number"
                step="0.5"
                min="0.5"
                max="100"
                value={radiusKm}
                onChange={(e) => setRadiusKm(parseFloat(e.target.value) || 5.0)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white focus:border-cyan-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1">
                Delivery Channels
              </label>
              <div className="flex items-center gap-3 pt-1 text-xs text-slate-300">
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={channels.includes("sms")}
                    onChange={(e) => {
                      if (e.target.checked) setChannels([...channels, "sms"]);
                      else
                        setChannels(channels.filter((c) => c !== "sms"));
                    }}
                    className="rounded border-slate-700 text-cyan-600 focus:ring-0"
                  />
                  SMS
                </label>
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={channels.includes("push")}
                    onChange={(e) => {
                      if (e.target.checked) setChannels([...channels, "push"]);
                      else
                        setChannels(channels.filter((c) => c !== "push"));
                    }}
                    className="rounded border-slate-700 text-cyan-600 focus:ring-0"
                  />
                  Push
                </label>
              </div>
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-300 mb-1">
              Audit Reason (Mandatory justification)
            </label>
            <input
              type="text"
              value={draftReason}
              onChange={(e) => setDraftReason(e.target.value)}
              required
              minLength={3}
              placeholder="Operational justification recorded in immutable audit log..."
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setShowDraftForm(false)}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-400 hover:bg-slate-800"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-1.5 text-xs font-bold text-white hover:bg-emerald-500 disabled:opacity-50"
              data-testid="btn-submit-alert-draft"
            >
              {isSubmitting ? "Creating Draft..." : "Create Alert Draft"}
            </button>
          </div>
        </form>
      )}

      {/* Alert Queue */}
      <div className="mt-4 space-y-2.5">
        {alerts.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-800 p-8 text-center text-xs text-slate-500">
            No active or draft emergency alerts found for this response
            jurisdiction.
          </div>
        ) : (
          alerts.map((alert) => {
            const isCritical =
              alert.severity === "critical" || alert.severity === "extreme";
            const isApproved = alert.status === "approved";
            const isDraft =
              alert.status === "draft" || alert.status === "pending_approval";
            const isSent =
              alert.status === "sent" || alert.status === "partially_delivered";

            const borderClass = isCritical
              ? "border-rose-500/40 bg-rose-950/20"
              : alert.severity === "warning"
                ? "border-amber-500/30 bg-amber-950/20"
                : "border-cyan-500/30 bg-cyan-950/20";

            return (
              <div
                key={alert.id}
                className={`rounded-xl border p-4 transition-all ${borderClass}`}
                data-testid={`alert-card-${alert.id}`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded px-2 py-0.5 text-[11px] font-black uppercase tracking-wider ${
                        isCritical
                          ? "bg-rose-500/20 text-rose-300 border border-rose-500/30"
                          : alert.severity === "warning"
                            ? "bg-amber-500/20 text-amber-300 border border-amber-500/30"
                            : "bg-cyan-500/20 text-cyan-300 border border-cyan-500/30"
                      }`}
                    >
                      {alert.severity}
                    </span>

                    <span
                      className={`rounded px-2 py-0.5 text-[11px] font-mono font-medium ${
                        isSent
                          ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/30"
                          : isApproved
                            ? "bg-blue-500/20 text-blue-300 border border-blue-500/30"
                            : "bg-slate-700/60 text-slate-300 border border-slate-600"
                      }`}
                    >
                      {alert.status.toUpperCase()}
                    </span>

                    {alert.is_simulation && (
                      <span className="rounded bg-amber-500/10 px-2 py-0.5 text-[10px] font-bold text-amber-400 border border-amber-500/30">
                        SIMULATION TEST
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-2 text-xs">
                    {/* Actions */}
                    {isDraft && isCoordinator && (
                      <button
                        type="button"
                        onClick={() => handleApprove(alert.id)}
                        disabled={isSubmitting}
                        className="rounded bg-blue-600/80 hover:bg-blue-600 px-2.5 py-1 text-xs font-semibold text-white shadow-sm transition-all"
                        data-testid={`btn-approve-alert-${alert.id}`}
                      >
                        Approve Alert
                      </button>
                    )}

                    {isApproved && isOperatorOrCoordinator && (
                      <button
                        type="button"
                        onClick={() => handleDispatch(alert.id)}
                        disabled={isSubmitting}
                        className="rounded bg-emerald-600 hover:bg-emerald-500 px-2.5 py-1 text-xs font-bold text-white shadow-sm transition-all"
                        data-testid={`btn-dispatch-alert-${alert.id}`}
                      >
                        Dispatch Alert
                      </button>
                    )}

                    {(isSent || isApproved) && (
                      <button
                        type="button"
                        onClick={() => handleToggleDeliveries(alert.id)}
                        className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs font-medium text-slate-300 hover:bg-slate-700"
                        data-testid={`btn-deliveries-alert-${alert.id}`}
                      >
                        {loadingDeliveriesId === alert.id
                          ? "Loading..."
                          : activeAlertDeliveries?.alertId === alert.id
                            ? "Hide Deliveries"
                            : "Delivery Stats"}
                      </button>
                    )}

                    {(alert.status === "partially_delivered" ||
                      alert.status === "failed") &&
                      isOperatorOrCoordinator && (
                        <button
                          type="button"
                          onClick={() => handleRetryDeliveries(alert.id)}
                          disabled={isSubmitting}
                          className="rounded bg-amber-600/80 hover:bg-amber-600 px-2.5 py-1 text-xs font-semibold text-white shadow-sm transition-all"
                          data-testid={`btn-retry-deliveries-${alert.id}`}
                        >
                          Retry Failed
                        </button>
                      )}
                  </div>
                </div>

                <div className="mt-2.5">
                  <h4 className="text-sm font-bold text-white">{alert.title}</h4>
                  <p className="mt-1 text-xs text-slate-300 leading-relaxed">
                    {alert.message}
                  </p>
                </div>

                <div className="mt-3 flex flex-wrap items-center gap-3 text-[11px] font-mono text-slate-400 border-t border-slate-800/80 pt-2.5">
                  {alert.target_zone && (
                    <span className="flex items-center gap-1">
                      <Icon name="map-pin" className="h-3 w-3 text-cyan-400" />
                      Zone: {alert.target_zone}
                    </span>
                  )}
                  {alert.radius_km && (
                    <span>Radius: {alert.radius_km.toFixed(1)} km</span>
                  )}
                  <span>Channels: {alert.channels.join(", ").toUpperCase()}</span>
                  <span className="ml-auto text-slate-500">
                    ID: {alert.id.slice(0, 8)}
                  </span>
                </div>

                {/* Deliveries Breakdown */}
                {activeAlertDeliveries?.alertId === alert.id && (
                  <div
                    className="mt-3 rounded-lg border border-slate-800 bg-slate-950/80 p-3 space-y-2 text-xs"
                    data-testid={`deliveries-panel-${alert.id}`}
                  >
                    <div className="flex flex-wrap items-center justify-between font-semibold text-slate-200">
                      <div className="flex items-center gap-2">
                        <span>Delivery Intelligence</span>
                        <span className="text-[10px] font-normal text-slate-400">
                          (Honest Delivery Protocol)
                        </span>
                      </div>
                      <div className="flex flex-wrap gap-1.5 text-[11px]">
                        <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-300">
                          Targeted:{" "}
                          {activeAlertDeliveries.data.stats.total_recipients}
                        </span>
                        {(activeAlertDeliveries.data.stats.simulated_count ?? 0) > 0 && (
                          <span className="rounded bg-purple-950/80 text-purple-300 border border-purple-500/30 px-2 py-0.5">
                            Simulated:{" "}
                            {activeAlertDeliveries.data.stats.simulated_count}
                          </span>
                        )}
                        {(activeAlertDeliveries.data.stats.messaging_app_opened_count ?? 0) > 0 && (
                          <span className="rounded bg-blue-950/80 text-blue-300 border border-blue-500/30 px-2 py-0.5">
                            App Opened:{" "}
                            {activeAlertDeliveries.data.stats.messaging_app_opened_count}
                          </span>
                        )}
                        <span className="rounded bg-emerald-950/80 text-emerald-400 border border-emerald-500/20 px-2 py-0.5">
                          Delivered:{" "}
                          {activeAlertDeliveries.data.stats.delivered_count}
                        </span>
                        <span className="rounded bg-amber-950/80 text-amber-400 border border-amber-500/20 px-2 py-0.5">
                          Sim Skipped:{" "}
                          {
                            activeAlertDeliveries.data.stats
                              .skipped_simulation_count
                          }
                        </span>
                        <span className="rounded bg-rose-950/80 text-rose-400 border border-rose-500/20 px-2 py-0.5">
                          Failed:{" "}
                          {activeAlertDeliveries.data.stats.failed_count}
                        </span>
                      </div>
                    </div>

                    {activeAlertDeliveries.data.attempts.length > 0 ? (
                      <div className="max-h-48 overflow-y-auto space-y-1 font-mono text-[11px] pt-1">
                        {activeAlertDeliveries.data.attempts.map((att) => {
                          const statusBadges: Record<string, { label: string; style: string }> = {
                            simulated: {
                              label: "SIMULATED (₹0 MODE)",
                              style: "bg-purple-950/80 text-purple-300 border border-purple-500/30",
                            },
                            prepared: {
                              label: "PREPARED",
                              style: "bg-slate-800 text-slate-300 border border-slate-700",
                            },
                            awaiting_user_action: {
                              label: "AWAITING USER ACTION",
                              style: "bg-amber-950/80 text-amber-300 border border-amber-500/30",
                            },
                            messaging_app_opened: {
                              label: "SMS APP OPENED (USER ACTION PENDING)",
                              style: "bg-blue-950/80 text-blue-300 border border-blue-500/30",
                            },
                            confirmed: {
                              label: "CONFIRMED",
                              style: "bg-emerald-950/80 text-emerald-300 border border-emerald-500/30",
                            },
                            delivered: {
                              label: "DELIVERED (GATEWAY CONFIRMED)",
                              style: "bg-emerald-950/80 text-emerald-400 border border-emerald-500/20",
                            },
                            skipped_simulation: {
                              label: "SKIPPED SIMULATION",
                              style: "bg-amber-950/80 text-amber-400 border border-amber-500/20",
                            },
                            cancelled: {
                              label: "CANCELLED BY USER",
                              style: "bg-slate-800 text-slate-400 border border-slate-700",
                            },
                            opted_out: {
                              label: "OPTED OUT",
                              style: "bg-slate-800 text-slate-400 border border-slate-700",
                            },
                            failed: {
                              label: `FAILED: ${att.error_code || "UNKNOWN"}`,
                              style: "bg-rose-950/80 text-rose-400 border border-rose-500/30",
                            },
                          };

                          const badge = statusBadges[att.status] || {
                            label: att.status.toUpperCase(),
                            style: "bg-slate-800 text-slate-400 border border-slate-700",
                          };

                          return (
                            <div
                              key={att.id}
                              className="flex flex-wrap items-center justify-between gap-1 rounded bg-slate-900/60 px-2 py-1 text-slate-400"
                            >
                              <div className="flex items-center gap-1.5">
                                <span className="font-semibold text-slate-300">
                                  {att.channel.toUpperCase()}
                                </span>
                                <span>·</span>
                                <span>{att.recipient_contact}</span>
                                <span className="text-[10px] text-slate-500">
                                  [{att.provider}]
                                </span>
                              </div>
                              <span
                                className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${badge.style}`}
                                title={att.error_detail || undefined}
                              >
                                {badge.label}
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    ) : (
                      <p className="text-slate-500 text-[11px]">
                        No individual delivery logs recorded.
                      </p>
                    )}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
