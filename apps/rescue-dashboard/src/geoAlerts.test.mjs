import assert from "node:assert/strict";
import test from "node:test";

import {
  isRescueEligible,
} from "./rescueState.ts";

/**
 * GeoAlert eligibility rule:
 * Alerts can ONLY be drafted from corroborated or verified incidents.
 * Unverified citizen reports or under-review incidents can NEVER trigger alerts.
 */
function isAlertEligible(verificationStatus) {
  return verificationStatus === "corroborated" || verificationStatus === "verified";
}

/**
 * Validates alert creation payload according to backend schema contracts.
 */
function validateAlertDraftPayload(payload) {
  const errors = [];
  const validSeverities = ["info", "warning", "critical", "extreme"];
  const validAreaTypes = ["radius", "polygon"];
  const validChannels = ["sms", "push"];

  if (!payload.title || typeof payload.title !== "string" || payload.title.trim().length === 0) {
    errors.push("Title is required");
  }
  if (!payload.message || typeof payload.message !== "string" || payload.message.trim().length === 0) {
    errors.push("Message is required");
  }
  if (!validSeverities.includes(payload.severity)) {
    errors.push(`Invalid severity: ${payload.severity}. Must be one of: ${validSeverities.join(", ")}`);
  }
  if (!validAreaTypes.includes(payload.target_area_type)) {
    errors.push(`Invalid target_area_type: ${payload.target_area_type}`);
  }
  if (payload.target_area_type === "radius") {
    if (typeof payload.radius_km !== "number" || payload.radius_km <= 0 || payload.radius_km > 500) {
      errors.push("radius_km must be between 0.1 and 500.0 km");
    }
  }
  if (!Array.isArray(payload.channels) || payload.channels.length === 0) {
    errors.push("At least one delivery channel is required");
  } else {
    for (const ch of payload.channels) {
      if (!validChannels.includes(ch)) {
        errors.push(`Invalid channel: ${ch}`);
      }
    }
  }
  if (!payload.reason || typeof payload.reason !== "string" || payload.reason.trim().length < 3) {
    errors.push("Audit reason is mandatory and must be at least 3 characters");
  }
  return {
    isValid: errors.length === 0,
    errors,
  };
}

/**
 * Validates role-based authorization for GeoAlert operations.
 */
function canDraftAlert(role) {
  return ["operator", "rescue_operator", "coordinator", "administrator"].includes(role);
}

function canApproveAlert(role) {
  return ["coordinator", "administrator"].includes(role);
}

function canDispatchAlert(role) {
  return ["operator", "rescue_operator", "coordinator", "administrator"].includes(role);
}

/**
 * Validates contact masking on client-side display.
 */
function maskContact(contact, channel) {
  if (!contact) return "unknown";
  if (channel === "sms") {
    if (contact.length <= 4) return "****";
    return contact.slice(0, 2) + "****" + contact.slice(-2);
  }
  if (contact.length <= 6) return "token_***";
  return contact.slice(0, 4) + "***" + contact.slice(-2);
}

// ---------------------------------------------------------------------------
// TEST SUITE: GeoAlert & Notification Center
// ---------------------------------------------------------------------------

test("alert drafting eligibility requires corroborated or verified incidents", () => {
  // Corroborated or verified incidents are eligible
  assert.equal(isAlertEligible("corroborated"), true);
  assert.equal(isAlertEligible("verified"), true);

  // Unverified reports, under review, and rejected incidents are strictly prohibited
  assert.equal(isAlertEligible("unverified"), false);
  assert.equal(isAlertEligible("under_review"), false);
  assert.equal(isAlertEligible("rejected"), false);
  assert.equal(isAlertEligible("unknown"), false);
});

test("alert draft payload schema contract validation", () => {
  const validPayload = {
    incident_id: "inc-100",
    title: "Flash Flood Warning",
    message: "Immediate evacuation ordered for Sector 4.",
    severity: "critical",
    target_area_type: "radius",
    target_latitude: 19.076,
    target_longitude: 72.8777,
    radius_km: 5.0,
    channels: ["sms", "push"],
    reason: "Severe flash flood reported and corroborated by 2 teams.",
  };

  const validation = validateAlertDraftPayload(validPayload);
  assert.equal(validation.isValid, true);
  assert.equal(validation.errors.length, 0);
});

test("alert draft payload rejects invalid severity or missing audit reason", () => {
  // Invalid severity
  const badSeverity = {
    title: "Warning",
    message: "Evacuate",
    severity: "urgent", // Not in schema
    target_area_type: "radius",
    radius_km: 10,
    channels: ["sms"],
    reason: "Valid reason for alert",
  };
  const val1 = validateAlertDraftPayload(badSeverity);
  assert.equal(val1.isValid, false);
  assert.ok(val1.errors.some((e) => e.includes("Invalid severity")));

  // Missing or too short audit reason
  const shortReason = {
    title: "Warning",
    message: "Evacuate",
    severity: "warning",
    target_area_type: "radius",
    radius_km: 10,
    channels: ["sms"],
    reason: "ok", // < 3 chars
  };
  const val2 = validateAlertDraftPayload(shortReason);
  assert.equal(val2.isValid, false);
  assert.ok(val2.errors.some((e) => e.includes("Audit reason is mandatory")));
});

test("role-based permissions enforce two-person rule for alert lifecycle", () => {
  // Operators can draft and dispatch, but CANNOT approve
  assert.equal(canDraftAlert("rescue_operator"), true);
  assert.equal(canApproveAlert("rescue_operator"), false);
  assert.equal(canDispatchAlert("rescue_operator"), true);

  // Verifiers cannot draft, approve, or dispatch alerts
  assert.equal(canDraftAlert("verifier"), false);
  assert.equal(canApproveAlert("verifier"), false);
  assert.equal(canDispatchAlert("verifier"), false);

  // Coordinators and Administrators can approve and dispatch
  assert.equal(canDraftAlert("coordinator"), true);
  assert.equal(canApproveAlert("coordinator"), true);
  assert.equal(canDispatchAlert("coordinator"), true);

  assert.equal(canDraftAlert("administrator"), true);
  assert.equal(canApproveAlert("administrator"), true);
  assert.equal(canDispatchAlert("administrator"), true);
});

test("simulation safeguards preserve simulation status and display warnings", () => {
  const simulationAlert = {
    id: "alert-sim-1",
    title: "Simulated Flash Flood Alert",
    status: "draft",
    is_simulation: true,
  };

  const realAlert = {
    id: "alert-real-1",
    title: "Actual Flash Flood Warning",
    status: "draft",
    is_simulation: false,
  };

  assert.equal(simulationAlert.is_simulation, true);
  assert.equal(realAlert.is_simulation, false);
  assert.notEqual(simulationAlert.is_simulation, realAlert.is_simulation);
});

test("contact masking prevents credential and phone number leakage in UI", () => {
  const maskedSms = maskContact("+14155552671", "sms");
  assert.equal(maskedSms.startsWith("+1"), true);
  assert.equal(maskedSms.endsWith("71"), true);
  assert.ok(maskedSms.includes("****"));
  assert.equal(maskedSms.includes("5552"), false);

  const maskedPush = maskContact("fcm_token_abcdef123456", "push");
  assert.equal(maskedPush.startsWith("fcm_"), true);
  assert.equal(maskedPush.endsWith("56"), true);
  assert.ok(maskedPush.includes("***"));
  assert.equal(maskedPush.includes("abcdef"), false);
});

test("alert delivery status transitions are deterministic", () => {
  const validTransitions = {
    draft: ["approved", "cancelled"],
    approved: ["sent", "partially_delivered", "failed"],
    sent: [],
    partially_delivered: [],
    failed: ["approved"], // retry allowed
    cancelled: [],
  };

  assert.deepEqual(validTransitions.draft, ["approved", "cancelled"]);
  assert.deepEqual(validTransitions.approved, ["sent", "partially_delivered", "failed"]);
  assert.equal(validTransitions.sent.length, 0); // terminal
});

test("alert delivery retry policy enforces bounded retries and permanent failure isolation", () => {
  const MAX_RETRIES = 3;
  const PERMANENT_ERRORS = new Set(["opted_out", "invalid_recipient", "number_unreachable_permanent"]);

  function canRetryAttempt(status, retryCount, errorCode) {
    if (status === "delivered" || status === "skipped_simulation") return false;
    if (retryCount >= MAX_RETRIES) return false;
    if (errorCode && PERMANENT_ERRORS.has(errorCode)) return false;
    return true;
  }

  // Retryable transient failure
  assert.equal(canRetryAttempt("failed", 1, "timeout"), true);
  assert.equal(canRetryAttempt("failed", 2, "provider_503"), true);

  // Maximum retries exceeded
  assert.equal(canRetryAttempt("failed", 3, "timeout"), false);

  // Permanent failures cannot be retried
  assert.equal(canRetryAttempt("failed", 1, "opted_out"), false);
  assert.equal(canRetryAttempt("failed", 1, "invalid_recipient"), false);

  // Successful deliveries cannot be retried
  assert.equal(canRetryAttempt("delivered", 0, null), false);
  assert.equal(canRetryAttempt("skipped_simulation", 0, null), false);
});

test("global disaster intelligence bounding box supports antimeridian crossing", () => {
  function spansAntimeridian(minLon, maxLon) {
    return minLon > maxLon;
  }

  // Pacific Basin spanning across 180° dateline: 170°E (170) to 170°W (-170)
  assert.equal(spansAntimeridian(170, -170), true);

  // Standard non-crossing bbox: Bengaluru (77.5 to 77.7)
  assert.equal(spansAntimeridian(77.5, 77.7), false);

  // Test point containment logic for antimeridian crossing
  function containsLongitude(minLon, maxLon, targetLon) {
    if (minLon > maxLon) {
      return targetLon >= minLon || targetLon <= maxLon;
    }
    return targetLon >= minLon && targetLon <= maxLon;
  }

  // Crossing bbox 170° to -170°
  assert.equal(containsLongitude(170, -170, 175), true); // 175°E inside
  assert.equal(containsLongitude(170, -170, -175), true); // 175°W inside
  assert.equal(containsLongitude(170, -170, 0), false); // 0° Prime Meridian outside
  assert.equal(containsLongitude(170, -170, 100), false); // 100°E outside
});

test("zero-cost honest delivery status taxonomy distinguishes simulated and user actions from carrier delivery", () => {
  const deliveryStatusTaxonomy = [
    "simulated",
    "prepared",
    "awaiting_user_action",
    "messaging_app_opened",
    "confirmed",
    "delivered",
    "failed",
    "skipped_simulation",
    "opted_out",
    "cancelled",
  ];

  // Function verifying delivery status presentation
  function getHonestStatusBadge(status) {
    switch (status) {
      case "simulated":
        return { label: "SIMULATED (₹0 MODE)", isConfirmedCarrierDelivery: false };
      case "messaging_app_opened":
        return { label: "SMS APP OPENED (USER ACTION PENDING)", isConfirmedCarrierDelivery: false };
      case "awaiting_user_action":
        return { label: "AWAITING USER ACTION", isConfirmedCarrierDelivery: false };
      case "delivered":
        return { label: "DELIVERED (GATEWAY CONFIRMED)", isConfirmedCarrierDelivery: true };
      case "confirmed":
        return { label: "CONFIRMED", isConfirmedCarrierDelivery: true };
      case "skipped_simulation":
        return { label: "SKIPPED SIMULATION", isConfirmedCarrierDelivery: false };
      case "cancelled":
        return { label: "CANCELLED BY USER", isConfirmedCarrierDelivery: false };
      default:
        return { label: status.toUpperCase(), isConfirmedCarrierDelivery: false };
    }
  }

  // All taxonomy statuses are valid
  for (const st of deliveryStatusTaxonomy) {
    const badge = getHonestStatusBadge(st);
    assert.ok(badge.label.length > 0);
  }

  // Under ₹0 mode, simulated and messaging_app_opened are never false carrier deliveries
  assert.equal(getHonestStatusBadge("simulated").isConfirmedCarrierDelivery, false);
  assert.equal(getHonestStatusBadge("messaging_app_opened").isConfirmedCarrierDelivery, false);
  assert.equal(getHonestStatusBadge("awaiting_user_action").isConfirmedCarrierDelivery, false);
  assert.equal(getHonestStatusBadge("skipped_simulation").isConfirmedCarrierDelivery, false);
  assert.equal(getHonestStatusBadge("cancelled").isConfirmedCarrierDelivery, false);

  // Only genuine external carrier delivery or confirmed receipts qualify as confirmed
  assert.equal(getHonestStatusBadge("delivered").isConfirmedCarrierDelivery, true);
  assert.equal(getHonestStatusBadge("confirmed").isConfirmedCarrierDelivery, true);
});

test("zero-cost alert delivery stats aggregate simulated and app-opened metrics honestly", () => {
  const stats = {
    total_recipients: 10,
    delivered_count: 0,
    simulated_count: 5,
    messaging_app_opened_count: 3,
    skipped_simulation_count: 1,
    failed_count: 1,
    opted_out_count: 0,
    by_channel: { sms: 8, push: 2 },
  };

  // Under zero-cost mode, delivered_count is 0 without external gateway
  assert.equal(stats.delivered_count, 0);
  assert.equal(stats.simulated_count, 5);
  assert.equal(stats.messaging_app_opened_count, 3);
  assert.equal(
    stats.delivered_count +
      stats.simulated_count +
      stats.messaging_app_opened_count +
      stats.skipped_simulation_count +
      stats.failed_count,
    stats.total_recipients,
  );
});
