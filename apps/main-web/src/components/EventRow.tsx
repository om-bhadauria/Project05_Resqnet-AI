import { formatShortTimestamp } from "../lib/format";
import { isProviderSignalled } from "../lib/viewModel";
import type { DisasterEvent } from "../lib/types";
import { FreshnessBadge, HazardChip, SeverityBadge } from "./Badges";
import Icon from "./Icon";

export default function EventRow({
  event,
  selected,
  onSelect,
  metricLine = null,
}: {
  event: DisasterEvent;
  selected: boolean;
  onSelect: (eventId: string) => void;
  /** Provider metric summary shown by hazard-specific workspaces. */
  metricLine?: string | null;
}) {
  const primary = event.sources.find((source) => source.is_primary) ?? event.sources[0];
  const extraSources = Math.max(0, event.sources.length - 1);
  const timeLabel = event.occurrence_at
    ? formatShortTimestamp(event.occurrence_at)
    : "Event time not supplied";
  const severity = event.source_severity ?? primary?.source_severity ?? null;

  return (
    <button
      type="button"
      className={`rq-event-row${selected ? " is-selected" : ""}`}
      data-hazard={event.hazard}
      aria-pressed={selected}
      onClick={() => onSelect(event.id)}
    >
      <span className="rq-event-row-top">
        <HazardChip hazard={event.hazard} label={event.hazard_label} />
        <FreshnessBadge value={event.freshness} />
      </span>
      <span className="rq-event-title">{event.title}</span>
      {metricLine ? (
        <span className="rq-event-metric">{metricLine}</span>
      ) : null}
      <span className="rq-event-meta">
        <Icon name="pin" size={13} />
        <span>{event.location.label ?? "Location not supplied"}</span>
        <span className="rq-sep" aria-hidden="true">
          ·
        </span>
        <Icon name="clock" size={13} />
        <span>{timeLabel}</span>
      </span>
      <span className="rq-event-foot">
        <span className="rq-provider">
          {primary?.provider_name ?? "Provider not supplied"}
          {extraSources > 0 ? ` +${extraSources}` : ""}
        </span>
        {isProviderSignalled(event) && severity ? (
          <SeverityBadge severity={severity} />
        ) : null}
      </span>
    </button>
  );
}
