import {
  FRESHNESS_EXPLANATIONS,
  FRESHNESS_LABELS,
  SOURCE_STATUS_EXPLANATIONS,
  SOURCE_STATUS_LABELS,
  VERIFICATION_LABELS,
  displayLabel,
} from "../lib/format";
import { hazardIcon, hazardTone } from "../lib/hazards";
import type {
  SourceAvailabilityStatus,
  SourceFreshness,
  VerificationStatus,
} from "../lib/types";
import Icon from "./Icon";

const AVAILABILITY_TONES: Record<SourceAvailabilityStatus, string> = {
  healthy: "good",
  degraded: "warn",
  unavailable: "bad",
  disabled: "neutral",
  unknown: "neutral",
};

export function AvailabilityBadge({
  status,
}: {
  status: SourceAvailabilityStatus;
}) {
  return (
    <span
      className={`rq-badge rq-badge--${AVAILABILITY_TONES[status]}`}
      title={SOURCE_STATUS_EXPLANATIONS[status]}
    >
      {SOURCE_STATUS_LABELS[status]}
    </span>
  );
}

export function FreshnessBadge({
  value,
  label,
}: {
  value: SourceFreshness;
  label?: string;
}) {
  return (
    <span
      className={`rq-badge rq-freshness rq-freshness--${value}`}
      title={FRESHNESS_EXPLANATIONS[value]}
    >
      <span className="rq-dot" aria-hidden="true" />
      {FRESHNESS_LABELS[value]}
      {label ? <span className="rq-badge-suffix">{label}</span> : null}
    </span>
  );
}

export function HazardChip({
  hazard,
  label,
  count,
}: {
  hazard: string;
  label: string;
  count?: number;
}) {
  return (
    <span className={`rq-hazard rq-hazard--${hazardTone(hazard)}`}>
      <Icon name={hazardIcon(hazard)} size={13} />
      <span>{label || displayLabel(hazard)}</span>
      {typeof count === "number" ? (
        <span className="rq-hazard-count">{count}</span>
      ) : null}
    </span>
  );
}

export function SeverityBadge({ severity }: { severity: string }) {
  return (
    <span
      className="rq-badge rq-badge--severity"
      title="Provider-reported severity or alert level. This is not a RESQNET risk score."
    >
      <Icon name="alert" size={12} />
      {severity}
    </span>
  );
}

const VERIFICATION_TONES: Record<VerificationStatus, string> = {
  verified: "good",
  corroborated: "good",
  under_review: "warn",
  unverified: "neutral",
  rejected: "bad",
  unknown: "neutral",
};

export function VerificationBadge({ status }: { status: VerificationStatus }) {
  return (
    <span
      className={`rq-badge rq-badge--verify rq-badge--${VERIFICATION_TONES[status]}`}
      title="RESQNET review state. An ingested source record starts unverified and is not a citizen incident."
    >
      {VERIFICATION_LABELS[status]}
    </span>
  );
}

export function DuplicateBadge({
  status,
  reason,
}: {
  status: "none" | "suspected" | "confirmed";
  reason: string | null;
}) {
  if (status === "none") {
    return null;
  }
  return (
    <span
      className="rq-badge rq-badge--duplicate"
      title={reason ?? "Cross-provider duplicate candidate; records were not merged."}
    >
      {status === "confirmed" ? "Confirmed duplicate" : "Suspected duplicate"}
    </span>
  );
}
