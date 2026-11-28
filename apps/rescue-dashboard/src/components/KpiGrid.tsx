import { Icon } from "./Icon";
import type { KpiCard } from "../rescueState";

const ICONS: Record<string, string> = {
  "active-incidents": "alert",
  "high-risk": "warning",
  "available-teams": "team",
  "assigned-tasks": "task",
  hospitals: "hospital",
  shelters: "shelter",
};

export interface ExecutiveMetrics {
  activeIncidents: number;
  verifiedIncidents: number;
  pendingIncidents: number;
  activeTasks: number | null;
  availableTeams: number | null;
  connectionStatus: string;
  lastRefreshTime: string | null;
  isDemoSession?: boolean;
}

interface KpiGridProps {
  cards: KpiCard[];
  onAction: (id: string) => void;
  executiveMetrics?: ExecutiveMetrics;
}

export function KpiGrid({ cards, onAction, executiveMetrics }: KpiGridProps) {
  return (
    <section className="executive-hud-section" aria-label="Executive Operations HUD">
      {executiveMetrics && (
        <div className="executive-hud-bar">
          <div className="hud-title-block">
            <span className="eyebrow">
              <span className="hud-live-dot" /> EXECUTIVE OPERATIONS HUD
            </span>
            <h2 className="hud-heading">Control Room Operational Telemetry</h2>
          </div>

          <div className="hud-telemetry-strip" aria-label="High-level operational indicators">
            <span className="hud-chip verified" title="Incidents verified or corroborated by emergency coordinators">
              <span className="chip-dot" />
              <strong>{executiveMetrics.verifiedIncidents}</strong> VERIFIED
            </span>

            <span className="hud-chip pending" title="Incidents under review or unverified awaiting triage">
              <span className="chip-dot" />
              <strong>{executiveMetrics.pendingIncidents}</strong> PENDING REVIEW
            </span>

            <span className="hud-chip tasks" title="Active or in-progress rescue coordination tasks">
              <Icon name="task" size={13} />
              <strong>{executiveMetrics.activeTasks !== null ? executiveMetrics.activeTasks : "—"}</strong> ACTIVE TASKS
            </span>

            <span className="hud-chip teams" title="Available rescue teams in the organization roster">
              <Icon name="team" size={13} />
              <strong>{executiveMetrics.availableTeams !== null ? executiveMetrics.availableTeams : "—"}</strong>{" "}
              {executiveMetrics.availableTeams !== null ? "TEAMS READY" : "ROSTER RESTRICTED"}
            </span>

            <span className="hud-chip connection" title="Connection and data freshness">
              <span className="pulse-beacon" />
              <span>{executiveMetrics.connectionStatus}</span>
              {executiveMetrics.lastRefreshTime && (
                <span className="hud-refresh-time">· {executiveMetrics.lastRefreshTime}</span>
              )}
            </span>
          </div>
        </div>
      )}

      <div className="kpi-grid" aria-label="Operational indicator cards">
        {cards.map((card) => (
          <button
            type="button"
            key={card.id}
            className={"kpi-card tone-" + card.tone}
            onClick={() => onAction(card.id)}
            title={
              card.available
                ? "Focus " + card.label + " module"
                : "Open data boundary disclosure: " + card.label + " dataset unavailable"
            }
          >
            <div className="kpi-card-header">
              <span className="kpi-label">
                <span className="kpi-icon">
                  <Icon name={ICONS[card.id] ?? "pulse"} size={15} />
                </span>
                {card.label}
              </span>
              {!card.available && <span className="kpi-unavailable">UNAVAILABLE</span>}
            </div>

            <strong className="kpi-value">{card.value}</strong>
            <span className="kpi-detail">{card.detail}</span>
            <span className="kpi-source">{card.source}</span>
          </button>
        ))}
      </div>
    </section>
  );
}
