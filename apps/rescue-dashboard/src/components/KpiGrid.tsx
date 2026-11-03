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

export function KpiGrid({
  cards,
  onAction,
}: {
  cards: KpiCard[];
  onAction: (id: string) => void;
}) {
  return (
    <section className="kpi-grid" aria-label="Operational indicators">
      {cards.map((card) => (
        <button
          type="button"
          key={card.id}
          className={"kpi-card tone-" + card.tone}
          onClick={() => onAction(card.id)}
          title={card.available ? "Open the supporting module" : "Open the unavailable-data explanation"}
        >
          <span className="kpi-label">
            <span className="kpi-icon">
              <Icon name={ICONS[card.id] ?? "pulse"} size={16} />
            </span>
            {card.label}
          </span>
          <strong className="kpi-value">{card.value}</strong>
          <span className="kpi-detail">{card.detail}</span>
          <span className="kpi-source">{card.source}</span>
          {!card.available && <span className="kpi-unavailable">UNAVAILABLE</span>}
        </button>
      ))}
    </section>
  );
}
