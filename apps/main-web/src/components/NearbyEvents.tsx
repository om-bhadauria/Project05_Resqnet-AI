import { formatDistanceKm, type NearbyLoadedEvent } from "../lib/mapSearch";
import { hasCoordinates } from "../lib/format";
import type { DisasterEvent } from "../lib/types";
import { FreshnessBadge, HazardChip } from "./Badges";
import Icon from "./Icon";

export const NEARBY_DISPLAY_LIMIT = 8;
export const NEARBY_RADII = [50, 100, 250, 500] as const;

export type NearbyDisplayRow = NearbyLoadedEvent & { plotted: boolean };

/**
 * Nearby records are computed from the loaded scope only. The wording and the
 * empty state must never imply that the absence of a nearby record makes an
 * area safe or that this list is a complete local search.
 */
export default function NearbyEvents({
  selectedEvent,
  rows,
  radiusKm,
  onRadiusChange,
  onSelect,
}: {
  selectedEvent: DisasterEvent;
  rows: NearbyDisplayRow[];
  radiusKm: number;
  onRadiusChange: (radiusKm: number) => void;
  onSelect: (eventId: string) => void;
}) {
  const hasUsableSelection = hasCoordinates(
    selectedEvent.location.latitude,
    selectedEvent.location.longitude,
  );
  const visible = rows.slice(0, NEARBY_DISPLAY_LIMIT);

  return (
    <section className="rq-nearby" aria-labelledby="rq-nearby-title">
      <header className="rq-nearby-head">
        <div>
          <h3 id="rq-nearby-title">Nearby loaded records</h3>
          <p>
            Straight-line distance from the selected event point. Loaded records
            only — not a complete local or global search.
          </p>
        </div>
        <label className="rq-nearby-radius">
          <span>Radius</span>
          <select
            value={radiusKm}
            onChange={(event) => onRadiusChange(Number(event.target.value))}
          >
            {NEARBY_RADII.map((radius) => (
              <option key={radius} value={radius}>
                {radius} km
              </option>
            ))}
          </select>
        </label>
      </header>

      {!hasUsableSelection ? (
        <p className="rq-nearby-empty" role="status">
          This event has no usable coordinates, so nearby distances cannot be
          calculated. No nearby records are invented.
        </p>
      ) : rows.length === 0 ? (
        <p className="rq-nearby-empty" role="status">
          No other loaded record with usable coordinates is within {radiusKm} km
          of this event. This is not evidence that the surrounding area is safe.
        </p>
      ) : (
        <>
          <ul className="rq-nearby-list">
            {visible.map((row) => (
              <li key={row.event.id}>
                <button
                  type="button"
                  className="rq-nearby-row"
                  onClick={() => onSelect(row.event.id)}
                >
                  <span className="rq-nearby-distance">
                    <Icon name="pin" size={12} />
                    {formatDistanceKm(row.distanceKm)}
                  </span>
                  <span className="rq-nearby-title">{row.event.title}</span>
                  <span className="rq-nearby-meta">
                    <HazardChip
                      hazard={row.event.hazard}
                      label={row.event.hazard_label}
                    />
                    <FreshnessBadge value={row.event.freshness} />
                    {row.plotted ? null : (
                      <span className="rq-nearby-hidden">
                        Not in current filters
                      </span>
                    )}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {rows.length > NEARBY_DISPLAY_LIMIT ? (
            <p className="rq-nearby-more">
              Showing the {NEARBY_DISPLAY_LIMIT} closest of {rows.length} loaded
              records within {radiusKm} km.
            </p>
          ) : (
            <p className="rq-nearby-more">
              {rows.length} loaded record{rows.length === 1 ? "" : "s"} within{" "}
              {radiusKm} km.
            </p>
          )}
        </>
      )}

      <p className="rq-nearby-scope">
        Distances are WGS84 great-circle approximations between event points,
        not routes or hazard footprints. The list only covers records already
        loaded in this map scope.
      </p>
    </section>
  );
}
