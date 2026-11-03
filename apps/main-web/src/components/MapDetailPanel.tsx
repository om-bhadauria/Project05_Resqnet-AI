import type { DisasterEvent } from "../lib/types";
import EventDetail from "./EventDetail";
import EventUnavailable from "./EventUnavailable";
import NearbyEvents, { type NearbyDisplayRow } from "./NearbyEvents";
import StatePanel from "./StatePanel";

/**
 * Map-specific detail surface. The shared EventDetail is reused unchanged so
 * Stage 2 identity, provider, timeline, official-link, Google, and share
 * actions stay identical on the map.
 */
export default function MapDetailPanel({
  selectedEventId,
  event,
  detailState,
  detailError,
  onRetry,
  onClose,
  nearbyRows,
  nearbyRadiusKm,
  onNearbyRadiusChange,
  onNearbySelect,
}: {
  selectedEventId: string | null;
  event: DisasterEvent | null;
  detailState: "idle" | "loading" | "error";
  detailError: string | null;
  onRetry: () => void;
  onClose: () => void;
  nearbyRows: NearbyDisplayRow[];
  nearbyRadiusKm: number;
  onNearbyRadiusChange: (radiusKm: number) => void;
  onNearbySelect: (eventId: string) => void;
}) {
  return (
    <aside className="rq-map-detail" aria-label="Selected event detail">
      {event ? (
        <>
          <EventDetail
            event={event}
            onClose={onClose}
            detailState={detailState}
            detailError={detailError}
            onRetry={onRetry}
          />
          <NearbyEvents
            selectedEvent={event}
            rows={nearbyRows}
            radiusKm={nearbyRadiusKm}
            onRadiusChange={onNearbyRadiusChange}
            onSelect={onNearbySelect}
          />
        </>
      ) : selectedEventId ? (
        detailState === "error" ? (
          <EventUnavailable
            eventId={selectedEventId}
            message={detailError}
            onClear={onClose}
          />
        ) : (
          <StatePanel
            kind="loading"
            compact
            title="Loading selected event"
            message="Reading this record from the backend. Markers in the current scope stay available."
          />
        )
      ) : null}
    </aside>
  );
}
