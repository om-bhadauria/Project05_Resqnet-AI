import { useEffect, useRef, useState } from "react";

import { MODULE_UNAVAILABLE_MESSAGE, NAV_GROUPS } from "../lib/nav";
import { toHref } from "../lib/router";
import { describeConnection, type ConnectionMode } from "../lib/showcase";
import Icon from "./Icon";

const COLLAPSE_KEY = "resqnet.sidebar.collapsed";

export default function Sidebar({
  route,
  connection,
  showcase,
  operatorSignedIn,
  operatorHref,
  navOpen,
  onNavigate,
  onModuleUnavailable,
  onClose,
}: {
  route: string;
  connection: ConnectionMode;
  showcase: boolean;
  operatorSignedIn: boolean;
  operatorHref: string;
  navOpen: boolean;
  onNavigate: (path: string) => void;
  onModuleUnavailable: (label: string, detail?: string) => void;
  onClose: () => void;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const closeRef = useRef<HTMLButtonElement | null>(null);
  const returnFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!navOpen || typeof window === "undefined" || window.innerWidth > 960) {
      return;
    }

    returnFocusRef.current =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    closeRef.current?.focus();

    const handleKeyDown = (keyEvent: KeyboardEvent) => {
      if (keyEvent.key !== "Tab") {
        return;
      }
      const container = document.getElementById("rq-sidebar");
      if (!container) {
        return;
      }
      const focusable = Array.from(
        container.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((element) => element.getClientRects().length > 0);
      if (focusable.length === 0) {
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (keyEvent.shiftKey && document.activeElement === first) {
        keyEvent.preventDefault();
        last.focus();
      } else if (!keyEvent.shiftKey && document.activeElement === last) {
        keyEvent.preventDefault();
        first.focus();
      }
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      returnFocusRef.current?.focus();
    };
  }, [navOpen]);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    try {
      setCollapsed(window.localStorage.getItem(COLLAPSE_KEY) === "true");
    } catch {
      // Storage can be unavailable in private or restricted contexts.
    }
  }, []);

  const toggleCollapsed = () => {
    setCollapsed((current) => {
      const next = !current;
      try {
        window.localStorage.setItem(COLLAPSE_KEY, String(next));
      } catch {
        // Ignore storage failures; the toggle still works for this session.
      }
      return next;
    });
  };

  const status = describeConnection(connection);

  return (
    <aside
      id="rq-sidebar"
      className="rq-sidebar"
      data-open={navOpen ? "true" : "false"}
      data-collapsed={collapsed ? "true" : "false"}
      aria-label="Primary navigation"
    >
      <div className="rq-sidebar-top">
        <a
          className="rq-brand"
          href={toHref("/overview")}
          onClick={(clickEvent) => {
            clickEvent.preventDefault();
            onNavigate("/overview");
            onClose();
          }}
          aria-label="RESQNET-AI overview"
        >
          <span className="rq-brand-mark" aria-hidden="true">
            R
          </span>
          <span className="rq-brand-text">
            <strong>
              RESQNET<span>-AI</span>
            </strong>
            <small>Global disaster intelligence</small>
          </span>
        </a>
        <button
          ref={closeRef}
          type="button"
          className="rq-icon-button rq-sidebar-close"
          onClick={onClose}
          aria-label="Close navigation"
        >
          <Icon name="close" size={16} />
        </button>
      </div>

      <nav className="rq-nav" aria-label="Modules">
        {NAV_GROUPS.map((group) => (
          <div className="rq-nav-group" key={group.id}>
            <p className="rq-nav-group-label">{group.label}</p>
            <ul className="rq-nav-list">
              {group.items.map((item) => {
                const active = item.enabled && route === item.path;
                const badgeText = item.statusLabel;
                const content = (
                  <>
                    <span className="rq-nav-icon" aria-hidden="true">
                      <Icon name={item.icon} size={17} />
                    </span>
                    <span className="rq-nav-text">{item.label}</span>
                    {badgeText ? (
                      <span
                        className={`rq-nav-state rq-nav-state--${item.status}`}
                      >
                        {badgeText}
                      </span>
                    ) : null}
                  </>
                );
                return (
                  <li key={item.id}>
                    {item.enabled ? (
                      <a
                        className="rq-nav-item"
                        href={toHref(item.path)}
                        aria-current={active ? "page" : undefined}
                        title={item.label}
                        onClick={(clickEvent) => {
                          clickEvent.preventDefault();
                          onNavigate(item.path);
                          onClose();
                        }}
                      >
                        {content}
                      </a>
                    ) : item.externalUrl ? (
                      <a
                        className="rq-nav-item rq-nav-item--external"
                        href={item.externalUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        title={`${item.label} — ${item.description}`}
                        onClick={() => onClose()}
                      >
                        {content}
                      </a>
                    ) : (
                      <button
                        type="button"
                        className="rq-nav-item rq-nav-item--button"
                        aria-disabled="true"
                        data-disabled="true"
                        title={`${item.label} — ${
                          item.status === "partial"
                            ? item.description
                            : MODULE_UNAVAILABLE_MESSAGE
                        }`}
                        onClick={() =>
                          onModuleUnavailable(
                            item.label,
                            item.status === "partial"
                              ? item.description
                              : undefined,
                          )
                        }
                      >
                        {content}
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      <div className="rq-sidebar-foot">
        <div className={`rq-side-status rq-tone-${status.tone}`}>
          <span className="rq-dot" aria-hidden="true" />
          <span className="rq-side-status-text">
            <strong>{status.label}</strong>
            <small>{status.mode === "online" ? "Live API" : "API status"}</small>
          </span>
        </div>
        {!showcase ? (
          <a
            className="rq-side-operator"
            href={toHref(operatorHref)}
            title={
              operatorSignedIn
                ? "Operator session active — manage or end it"
                : "Operator access — sign in to refresh provider feeds"
            }
            aria-current={route === "/operator" ? "page" : undefined}
            onClick={(clickEvent) => {
              clickEvent.preventDefault();
              onNavigate(operatorHref);
              onClose();
            }}
          >
            <Icon name="key" size={15} />
            <span className="rq-side-operator-text">
              {operatorSignedIn ? "Operator session" : "Operator access"}
            </span>
            {operatorSignedIn ? (
              <span className="rq-operator-entry-dot" aria-hidden="true" />
            ) : null}
          </a>
        ) : null}
        <div className="rq-side-foot-row">
          <span className="rq-version">Phase 1C.1</span>
          <button
            type="button"
            className="rq-icon-button"
            onClick={toggleCollapsed}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-expanded={!collapsed}
          >
            <Icon name="panel-left" size={16} />
          </button>
        </div>
      </div>
    </aside>
  );
}
