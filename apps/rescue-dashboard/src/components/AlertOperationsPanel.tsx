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
      className="ops-panel-card alert-ops-panel"
      data-testid="alert-operations-panel"
    >
      {/* Header */}
      <div className="alert-ops-header">
        <div className="alert-ops-title-block">
          <div className="alert-ops-icon-box">
            <Icon name="activity" size={16} />
          </div>
          <div style={{ minWidth: 0 }}>
            <div className="alert-ops-title-row">
              <h3>GeoAlert &amp; Public Notification Center</h3>
              <span className="alert-ops-count-pill">
                {alerts.length} Total
              </span>
            </div>
            <p className="alert-ops-subtitle">
              Targeted SMS and Push dissemination for corroborated disaster
              zones.
            </p>
          </div>
        </div>

        <div className="alert-ops-actions">
          {isOperatorOrCoordinator && (
            <button
              type="button"
              onClick={() => setShowDraftForm(!showDraftForm)}
              className="ops-btn primary"
              data-testid="btn-toggle-draft-form"
            >
              <Icon name="plus" size={14} />
              {showDraftForm ? "Cancel Draft" : "Draft New Alert"}
            </button>
          )}

          <button
            type="button"
            onClick={fetchAlerts}
            disabled={isLoading}
            className="ops-btn secondary"
            title="Refresh alerts list"
          >
            <Icon name="refresh" size={14} />
            Refresh
          </button>
        </div>
      </div>

      {/* Safety Safeguard Banner */}
      <div className="alert-ops-banner alert-ops-banner--info">
        <div className="alert-ops-banner-main">
          <Icon name="shield" size={15} />
          <div>
            <strong>Safety &amp; Simulation Protocol: </strong>
            Unverified reports can never trigger alerts. Alerts marked as
            simulation are locked server-side to prevent real SMS/Push dispatch.
          </div>
        </div>
      </div>

      {/* ₹0 Zero-Cost Notification Mode & Honesty Protocol Banner */}
      <div className="alert-ops-banner alert-ops-banner--warn">
        <div className="alert-ops-banner-main">
          <Icon name="activity" size={15} />
          <div>
            <strong>₹0 Zero-Cost Notification Mode: </strong>
            No paid SMS or push gateway active. Local Android notifications and user-initiated SMS intents enabled. Deliveries are never reported as &quot;Delivered&quot; without external provider confirmation.
          </div>
        </div>
      </div>

      {/* Feedback & Error */}
      {actionFeedback && (
        <div className="alert-ops-banner alert-ops-banner--good">
          <span>{actionFeedback}</span>
          <button
            type="button"
            onClick={() => setActionFeedback(null)}
            className="alert-ops-dismiss"
            aria-label="Dismiss notification feedback"
          >
            ✕
          </button>
        </div>
      )}
      {error && (
        <div className="alert-ops-banner alert-ops-banner--error">
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setError(null)}
            className="alert-ops-dismiss"
            aria-label="Dismiss error"
          >
            ✕
          </button>
        </div>
      )}

      {/* Draft Form */}
      {showDraftForm && (
        <form
          onSubmit={handleCreateDraft}
          className="alert-ops-form"
          data-testid="alert-draft-form"
        >
          <div className="alert-ops-form-head">
            <h4>
              <Icon name="activity" size={15} />
              Draft Public Disaster Alert
            </h4>
            {selectedIncident && (
              <span
                className={`alert-ops-badge ${
                  isSelectedIncidentEligible
                    ? "alert-ops-badge--good"
                    : "alert-ops-badge--bad"
                }`}
              >
                Supporting Incident: {selectedIncident.id.slice(0, 8)} (
                {selectedIncident.verification_status})
              </span>
            )}
          </div>

          {!isSelectedIncidentEligible && selectedIncident && (
            <p className="alert-ops-subtitle" style={{ color: "var(--rq-bad)" }}>
              Warning: Selected incident is not verified or corroborated. Server
              will reject drafting alerts for uncorroborated reports.
            </p>
          )}

          <div className="alert-ops-grid-2">
            <div>
              <label className="alert-ops-field-label">
                Alert Title
              </label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                required
                minLength={5}
                placeholder="e.g. Severe Flash Flood Evacuation Advisory"
                className="alert-ops-input"
              />
            </div>

            <div>
              <label className="alert-ops-field-label">
                Severity Level
              </label>
              <select
                value={severity}
                onChange={(e) => setSeverity(e.target.value as AlertSeverity)}
                className="alert-ops-input"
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
            <label className="alert-ops-field-label">
              Public Advisory Message
            </label>
            <textarea
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              required
              minLength={10}
              rows={2}
              placeholder="Actionable, clear guidance for the public in the affected area..."
              className="alert-ops-input"
            />
          </div>

          <div className="alert-ops-grid-3">
            <div>
              <label className="alert-ops-field-label">
                Target Zone / Ward
              </label>
              <input
                type="text"
                value={targetZone}
                onChange={(e) => setTargetZone(e.target.value)}
                placeholder="e.g. Riverside Ward 4"
                className="alert-ops-input"
              />
            </div>

            <div>
              <label className="alert-ops-field-label">
                Coverage Radius (km)
              </label>
              <input
                type="number"
                step="0.5"
                min="0.5"
                max="100"
                value={radiusKm}
                onChange={(e) => setRadiusKm(parseFloat(e.target.value) || 5.0)}
                className="alert-ops-input"
              />
            </div>

            <div>
              <label className="alert-ops-field-label">
                Delivery Channels
              </label>
              <div className="alert-ops-channels">
                <label>
                  <input
                    type="checkbox"
                    checked={channels.includes("sms")}
                    onChange={(e) => {
                      if (e.target.checked) setChannels([...channels, "sms"]);
                      else
                        setChannels(channels.filter((c) => c !== "sms"));
                    }}
                  />
                  SMS
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={channels.includes("push")}
                    onChange={(e) => {
                      if (e.target.checked) setChannels([...channels, "push"]);
                      else
                        setChannels(channels.filter((c) => c !== "push"));
                    }}
                  />
                  Push
                </label>
              </div>
            </div>
          </div>

          <div>
            <label className="alert-ops-field-label">
              Audit Reason (Mandatory justification)
            </label>
            <input
              type="text"
              value={draftReason}
              onChange={(e) => setDraftReason(e.target.value)}
              required
              minLength={3}
              placeholder="Operational justification recorded in immutable audit log..."
              className="alert-ops-input"
            />
          </div>

          <div className="alert-ops-actions" style={{ justifyContent: "flex-end" }}>
            <button
              type="button"
              onClick={() => setShowDraftForm(false)}
              className="ops-btn secondary"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="ops-btn primary"
              data-testid="btn-submit-alert-draft"
            >
              {isSubmitting ? "Creating Draft..." : "Create Alert Draft"}
            </button>
          </div>
        </form>
      )}

      {/* Alert Queue */}
      <div className="alert-ops-queue">
        {alerts.length === 0 ? (
          <div className="alert-ops-empty">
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

            const cardClass = isCritical
              ? "alert-ops-card--critical"
              : alert.severity === "warning"
                ? "alert-ops-card--warning"
                : "alert-ops-card--info";

            return (
              <div
                key={alert.id}
                className={`alert-ops-card ${cardClass}`}
                data-testid={`alert-card-${alert.id}`}
              >
                <div className="alert-ops-card-top">
                  <div className="alert-ops-badges">
                    <span
                      className={`alert-ops-badge ${
                        isCritical
                          ? "alert-ops-badge--bad"
                          : alert.severity === "warning"
                            ? "alert-ops-badge--warn"
                            : "alert-ops-badge--info"
                      }`}
                    >
                      {alert.severity}
                    </span>

                    <span
                      className={`alert-ops-badge ${
                        isSent
                          ? "alert-ops-badge--good"
                          : isApproved
                            ? "alert-ops-badge--info"
                            : ""
                      }`}
                    >
                      {alert.status.toUpperCase()}
                    </span>

                    {alert.is_simulation && (
                      <span className="alert-ops-badge alert-ops-badge--warn">
                        SIMULATION TEST
                      </span>
                    )}
                  </div>

                  <div className="alert-ops-actions">
                    {/* Actions */}
                    {isDraft && isCoordinator && (
                      <button
                        type="button"
                        onClick={() => handleApprove(alert.id)}
                        disabled={isSubmitting}
                        className="alert-ops-btn alert-ops-btn--info"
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
                        className="alert-ops-btn alert-ops-btn--good"
                        data-testid={`btn-dispatch-alert-${alert.id}`}
                      >
                        Dispatch Alert
                      </button>
                    )}

                    {(isSent || isApproved) && (
                      <button
                        type="button"
                        onClick={() => handleToggleDeliveries(alert.id)}
                        className="alert-ops-btn"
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
                          className="alert-ops-btn alert-ops-btn--warn"
                          data-testid={`btn-retry-deliveries-${alert.id}`}
                        >
                          Retry Failed
                        </button>
                      )}
                  </div>
                </div>

                <div>
                  <h4 className="alert-ops-card-title">{alert.title}</h4>
                  <p className="alert-ops-card-message">
                    {alert.message}
                  </p>
                </div>

                <div className="alert-ops-meta">
                  {alert.target_zone && (
                    <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                      <Icon name="map-pin" size={12} />
                      Zone: {alert.target_zone}
                    </span>
                  )}
                  {alert.radius_km && (
                    <span>Radius: {alert.radius_km.toFixed(1)} km</span>
                  )}
                  <span>Channels: {alert.channels.join(", ").toUpperCase()}</span>
                  <span className="alert-ops-meta-id">
                    ID: {alert.id.slice(0, 8)}
                  </span>
                </div>

                {/* Deliveries Breakdown */}
                {activeAlertDeliveries?.alertId === alert.id && (
                  <div
                    className="alert-ops-deliveries"
                    data-testid={`deliveries-panel-${alert.id}`}
                  >
                    <div className="alert-ops-card-top">
                      <div className="alert-ops-badges">
                        <strong>Delivery Intelligence</strong>
                        <span className="alert-ops-subtitle" style={{ margin: 0 }}>
                          (Honest Delivery Protocol)
                        </span>
                      </div>
                      <div className="alert-ops-badges">
                        <span className="alert-ops-badge">
                          Targeted:{" "}
                          {activeAlertDeliveries.data.stats.total_recipients}
                        </span>
                        {(activeAlertDeliveries.data.stats.simulated_count ?? 0) > 0 && (
                          <span className="alert-ops-badge alert-ops-badge--info">
                            Simulated:{" "}
                            {activeAlertDeliveries.data.stats.simulated_count}
                          </span>
                        )}
                        {(activeAlertDeliveries.data.stats.messaging_app_opened_count ?? 0) > 0 && (
                          <span className="alert-ops-badge alert-ops-badge--info">
                            App Opened:{" "}
                            {activeAlertDeliveries.data.stats.messaging_app_opened_count}
                          </span>
                        )}
                        <span className="alert-ops-badge alert-ops-badge--good">
                          Delivered:{" "}
                          {activeAlertDeliveries.data.stats.delivered_count}
                        </span>
                        <span className="alert-ops-badge alert-ops-badge--warn">
                          Sim Skipped:{" "}
                          {
                            activeAlertDeliveries.data.stats
                              .skipped_simulation_count
                          }
                        </span>
                        <span className="alert-ops-badge alert-ops-badge--bad">
                          Failed:{" "}
                          {activeAlertDeliveries.data.stats.failed_count}
                        </span>
                      </div>
                    </div>

                    {activeAlertDeliveries.data.attempts.length > 0 ? (
                      <div className="alert-ops-attempts">
                        {activeAlertDeliveries.data.attempts.map((att) => {
                          const statusBadges: Record<string, { label: string; tone: string }> = {
                            simulated: {
                              label: "SIMULATED (₹0 MODE)",
                              tone: "alert-ops-badge--info",
                            },
                            prepared: {
                              label: "PREPARED",
                              tone: "",
                            },
                            awaiting_user_action: {
                              label: "AWAITING USER ACTION",
                              tone: "alert-ops-badge--warn",
                            },
                            messaging_app_opened: {
                              label: "SMS APP OPENED (USER ACTION PENDING)",
                              tone: "alert-ops-badge--info",
                            },
                            confirmed: {
                              label: "CONFIRMED",
                              tone: "alert-ops-badge--good",
                            },
                            delivered: {
                              label: "DELIVERED (GATEWAY CONFIRMED)",
                              tone: "alert-ops-badge--good",
                            },
                            skipped_simulation: {
                              label: "SKIPPED SIMULATION",
                              tone: "alert-ops-badge--warn",
                            },
                            cancelled: {
                              label: "CANCELLED BY USER",
                              tone: "",
                            },
                            opted_out: {
                              label: "OPTED OUT",
                              tone: "",
                            },
                            failed: {
                              label: `FAILED: ${att.error_code || "UNKNOWN"}`,
                              tone: "alert-ops-badge--bad",
                            },
                          };

                          const badge = statusBadges[att.status] || {
                            label: att.status.toUpperCase(),
                            tone: "",
                          };

                          return (
                            <div
                              key={att.id}
                              className="alert-ops-attempt-row"
                            >
                              <div className="alert-ops-badges">
                                <strong>{att.channel.toUpperCase()}</strong>
                                <span>·</span>
                                <span>{att.recipient_contact}</span>
                                <span>[{att.provider}]</span>
                              </div>
                              <span
                                className={`alert-ops-badge ${badge.tone}`}
                                title={att.error_detail || undefined}
                              >
                                {badge.label}
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    ) : (
                      <p className="alert-ops-subtitle">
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
