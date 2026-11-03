import type { ReactNode } from "react";

import Icon from "./Icon";
import type { IconName } from "../lib/nav";

export type StateKind = "loading" | "empty" | "error" | "offline" | "info";

const ICONS: Record<StateKind, IconName> = {
  loading: "clock",
  empty: "layers",
  error: "alert",
  offline: "alert",
  info: "check",
};

export default function StatePanel({
  kind,
  title,
  message,
  detail,
  action,
  compact = false,
}: {
  kind: StateKind;
  title: string;
  message?: string;
  detail?: string;
  action?: ReactNode;
  compact?: boolean;
}) {
  return (
    <div
      className={`rq-state rq-state--${kind}${compact ? " rq-state--compact" : ""}`}
      role={kind === "loading" ? "status" : kind === "empty" ? "status" : "alert"}
      aria-live={kind === "loading" ? "polite" : undefined}
    >
      <span className={`rq-state-icon rq-state-icon--${kind}`} aria-hidden="true">
        {kind === "loading" ? (
          <span className="rq-spinner" />
        ) : (
          <Icon name={ICONS[kind]} size={20} />
        )}
      </span>
      <div className="rq-state-body">
        <strong>{title}</strong>
        {message ? <p>{message}</p> : null}
        {detail ? <p className="rq-state-detail">{detail}</p> : null}
        {action ? <div className="rq-state-action">{action}</div> : null}
      </div>
    </div>
  );
}
