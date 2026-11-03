import { useState } from "react";

import { HazardChip } from "./Badges";
import Icon from "./Icon";

export interface MapLegendHazard {
  id: string;
  label: string;
}

/**
 * Compact map legend. It starts collapsed so the map surface stays clear, and
 * expands only on demand. It is anchored outside the map overlay grid so it
 * can never drift into the middle of the viewport or under the detail drawer.
 */
export default function MapLegend({
  hazards,
  keyboardNote = "Keyboard: Tab to a marker or cluster, then press Enter or Space.",
}: {
  hazards: MapLegendHazard[];
  /** Renderer-specific keyboard behaviour; the default describes Leaflet. */
  keyboardNote?: string;
}) {
  const [open, setOpen] = useState(false);

  return (
    <div
      className="rq-map-legend"
      data-open={open ? "true" : "false"}
      role="group"
      aria-label="Map legend"
    >
      <button
        type="button"
        className="rq-map-legend-toggle"
        aria-expanded={open}
        aria-controls="rq-map-legend-body"
        onClick={() => setOpen((current) => !current)}
      >
        <Icon name="info" size={13} />
        <span>Map legend</span>
        <Icon name="chevron" size={13} />
      </button>
      <div className="rq-map-legend-body" id="rq-map-legend-body">
        <span className="rq-map-legend-title">Hazards in scope</span>
        {hazards.length === 0 ? (
          <span className="rq-muted-note">
            No mappable events in this scope.
          </span>
        ) : (
          <ul>
            {hazards.map((hazard) => (
              <li key={hazard.id}>
                <HazardChip hazard={hazard.id} label={hazard.label} />
              </li>
            ))}
          </ul>
        )}
        <span className="rq-map-legend-title">Marker key</span>
        <ul className="rq-map-legend-keys">
          <li>
            <span className="rq-legend-dot" /> Current
          </li>
          <li>
            <span className="rq-legend-dot is-stale" /> Stale / unknown
          </li>
          <li>
            <span className="rq-legend-dot is-nearby" /> Nearby loaded record
          </li>
          <li>
            <span className="rq-legend-dot is-context" /> Selected outside
            filters
          </li>
          <li>
            <span className="rq-legend-cluster">12</span> Cluster count
          </li>
          <li>
            <span className="rq-legend-severity" /> Provider severity reported
          </li>
        </ul>
        <span className="rq-map-legend-note">
          Marker shape and colour identify hazard category. Provider severity is
          shown in the tooltip and detail only and is never inferred from the
          hazard or encoded as marker colour. Clusters total the plotted
          records; select one to zoom in. {keyboardNote} Points are event
          locations, not hazard footprints.
        </span>
      </div>
    </div>
  );
}
