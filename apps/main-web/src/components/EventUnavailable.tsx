import StatePanel from "./StatePanel";

/**
 * A shared link can outlive the record it points to. This state never
 * substitutes another event or clears the address silently.
 */
export default function EventUnavailable({
  eventId,
  message,
  onClear,
}: {
  eventId: string;
  message: string | null;
  onClear: () => void;
}) {
  return (
    <StatePanel
      kind="error"
      compact
      title="This event record is unavailable"
      message={
        message ??
        `No event with ID ${eventId} could be loaded. The link may be stale or the record may have been removed.`
      }
      detail={
        message
          ? `Requested event ID: ${eventId}. No substitute event is shown. You can return to the event list and keep browsing the loaded snapshot.`
          : "No substitute event is shown. You can return to the event list and keep browsing the loaded snapshot."
      }
      action={
        <button type="button" className="rq-button" onClick={onClear}>
          Clear selection
        </button>
      }
    />
  );
}
