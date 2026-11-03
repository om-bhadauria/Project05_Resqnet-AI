import { useEffect, useMemo, useState } from "react";

import { HAZARD_ORDER } from "../lib/hazards";
import type { HazardDefinition } from "../lib/types";
import type { HazardCount } from "../lib/viewModel";
import { HazardChip } from "./Badges";
import Icon from "./Icon";

function hazardRank(id: string): number {
  const index = HAZARD_ORDER.indexOf(id);
  return index === -1 ? HAZARD_ORDER.length : index;
}

/**
 * Multi-select hazard layer control. It only lists categories present in the
 * loaded scope (plus an active category that has just dropped to zero, so it
 * can be switched off). Counts ignore the layer selection itself, matching the
 * chip semantics used elsewhere.
 */
export default function MapLayers({
  hazards,
  counts,
  active,
  onToggle,
  onShowAll,
}: {
  hazards: HazardDefinition[];
  counts: HazardCount[];
  active: string[];
  onToggle: (hazard: string) => void;
  onShowAll: () => void;
}) {
  // Start collapsed and open on wide screens after mount, so a phone-sized
  // viewport never inherits a desktop-sized initial measurement.
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (
      typeof window !== "undefined" &&
      window.matchMedia("(min-width: 641px)").matches
    ) {
      setOpen(true);
    }
  }, []);
  const activeSet = useMemo(() => new Set(active), [active]);
  const options = useMemo(() => {
    const labels = new Map(hazards.map((hazard) => [hazard.id, hazard.label]));
    const byHazard = new Map(
      counts
        .filter((entry) => entry.count > 0)
        .map((entry) => [entry.hazard, entry]),
    );
    const ids = new Set<string>([...byHazard.keys(), ...active]);
    return [...ids]
      .map((id) => ({
        id,
        label: byHazard.get(id)?.label ?? labels.get(id) ?? id.replaceAll("_", " "),
        count: byHazard.get(id)?.count ?? 0,
      }))
      .sort((left, right) => {
        const rank = hazardRank(left.id) - hazardRank(right.id);
        return rank !== 0 ? rank : left.label.localeCompare(right.label);
      });
  }, [active, counts, hazards]);

  const total = options.reduce((sum, option) => sum + option.count, 0);
  const activeCount = active.length;
  const summary =
    activeCount === 0
      ? "All hazards"
      : `${activeCount} of ${options.length} layers`;

  if (options.length === 0) {
    return (
      <div className="rq-map-layers" role="group" aria-label="Hazard layers">
        <span className="rq-filter-label">Hazard layers</span>
        <span className="rq-muted-note">No hazards in this scope.</span>
      </div>
    );
  }

  return (
    <div
      className="rq-map-layers"
      role="group"
      aria-label="Hazard layers"
      data-open={open ? "true" : "false"}
    >
      <button
        type="button"
        className="rq-map-layers-summary"
        aria-expanded={open}
        aria-controls="rq-map-layers-body"
        onClick={() => setOpen((current) => !current)}
      >
        <Icon name="layers" size={13} />
        <span>Hazard layers</span>
        <span className="rq-map-layers-active">{summary}</span>
        <Icon name="chevron" size={13} />
      </button>
      <div className="rq-map-layers-body" id="rq-map-layers-body">
        <div className="rq-map-layers-actions">
          <button
            type="button"
            className={`rq-chip rq-chip--compact${activeCount === 0 ? " is-active" : ""}`}
            aria-pressed={activeCount === 0}
            onClick={onShowAll}
          >
            All hazards
            <span className="rq-chip-count">{total}</span>
          </button>
          {activeCount > 0 ? (
            <span className="rq-map-layers-note">
              Selected layers: {activeCount}. Freshness filters still apply.
            </span>
          ) : (
            <span className="rq-map-layers-note">
              All loaded hazard categories are visible.
            </span>
          )}
        </div>
        <div className="rq-map-layers-grid" role="group" aria-label="Hazard category layers">
          {options.map((option) => {
            const selected = activeSet.has(option.id);
            const unavailable = option.count === 0;
            return (
              <button
                key={option.id}
                type="button"
                className={`rq-layer-option${selected ? " is-active" : ""}${
                  unavailable ? " is-empty" : ""
                }`}
                aria-pressed={selected}
                disabled={unavailable && !selected}
                title={
                  unavailable
                    ? "No loaded records for this hazard under the current filters."
                    : `Show only ${option.label} together with other selected layers`
                }
                onClick={() => onToggle(option.id)}
              >
                <HazardChip hazard={option.id} label={option.label} />
                <span className="rq-layer-option-count">
                  {option.count}
                  {unavailable ? " · no loaded records" : ""}
                </span>
                <span className="rq-layer-option-state" aria-hidden="true">
                  {selected ? "On" : "Off"}
                </span>
              </button>
            );
          })}
        </div>
        <p className="rq-map-layers-note">
          Layers are built from records in the current scope. A category with no
          loaded records is not shown as available. Heatmaps and affected-area
          polygons are not drawn.
        </p>
      </div>
    </div>
  );
}
