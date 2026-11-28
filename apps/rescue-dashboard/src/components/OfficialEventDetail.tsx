import { displayLabel } from "../rescueState";
import { formatTimestamp } from "../format";
import {
  eventTime,
  primarySource,
  severityFor,
} from "../disasterEvents";
import type { DisasterEvent, EventSource } from "../types";
import { Icon } from "./Icon";

interface OfficialEventDetailProps {
  event: DisasterEvent;
  onClose: () => void;
  onInspectMap?: (event: DisasterEvent) => void;
}

function timestamp(value: string | null | undefined): string {
  if (!value) return "Not provided";
  const parsed = Date.parse(value);
  if (Number.isNaN(parsed)) return "Not provided";
  return formatTimestamp(value);
}

function externalUrl(value: string | null | undefined): string | null {
  if (!value) return null;
  try {
    const parsed = new URL(value);
    return parsed.protocol === "http:" || parsed.protocol === "https:"
      ? parsed.href
      : null;
  } catch {
    return null;
  }
}

function attributeValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "Not provided";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return String(value);
}

function sourceAttributes(source: EventSource): [string, string][] {
  if (!source.attributes) return [];
  return Object.entries(source.attributes)
    .filter(([, value]) => value !== null && value !== "")
    .slice(0, 20)
    .map(([key, value]) => [displayLabel(key), attributeValue(value)]);
}

function SourceBlock({ source }: { source: EventSource }) {
  const sourceUrl = externalUrl(source.source_url) ?? externalUrl(source.raw_reference);
  const licenseUrl = externalUrl(source.license_url);
  const attributes = sourceAttributes(source);
  return (
    <div className="official-source">
      <div className="official-source-heading">
        <div>
          <strong>{source.provider_name}</strong>
          <span className="mono">{source.external_event_id}</span>
        </div>
        <div className="official-source-links">
          {sourceUrl && (
            <a href={sourceUrl} target="_blank" rel="noreferrer noopener">
              Source record <Icon name="external" size={13} />
            </a>
          )}
          {licenseUrl && (
            <a href={licenseUrl} target="_blank" rel="noreferrer noopener">
              License <Icon name="external" size={13} />
            </a>
          )}
        </div>
      </div>
      <div className="official-source-tags">
        {source.is_primary && <span className="state-chip neutral">PRIMARY</span>}
        <span className="state-chip neutral">
          Provider status: {source.source_status ?? "not provided"}
        </span>
        <span className="state-chip neutral">
          Source severity: {source.source_severity ?? "not provided"}
        </span>
      </div>
      {source.attribution && (
        <p className="official-attribution">{source.attribution}</p>
      )}
      {attributes.length > 0 ? (
        <details className="official-attributes">
          <summary>Provider attributes ({attributes.length})</summary>
          <dl>
            {attributes.map(([key, value]) => (
              <div key={key}>
                <dt>{key}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        </details>
      ) : (
        <p className="hint">No additional provider attributes were returned.</p>
      )}
      <span className="official-source-times">
        Retrieved {timestamp(source.retrieved_at)} · source updated{" "}
        {timestamp(source.source_updated_at)} · ingested{" "}
        {timestamp(source.ingested_at)}
      </span>
    </div>
  );
}

export function OfficialEventDetail({
  event,
  onClose,
  onInspectMap,
}: OfficialEventDetailProps) {
  const severity = severityFor(event);
  const primary = primarySource(event);
  const hasCoordinates =
    event.location.latitude !== null && event.location.longitude !== null;
  const duplicate = event.duplicate;
  const duplicateNoted =
    duplicate && duplicate.status && duplicate.status !== "none";

  return (
    <article className="official-detail" aria-label="Official event details">
      <div className="official-detail-heading">
        <div>
          <p className="eyebrow">SELECTED OFFICIAL SOURCE EVENT</p>
          <h3>{event.title}</h3>
        </div>
        <div className="official-detail-heading-actions">
          {onInspectMap && (
            <button
              type="button"
              className="icon-text-button official-map-action"
              onClick={() => onInspectMap(event)}
              title="Locate and focus this event on the Command Map"
            >
              <Icon name="map" size={13} />
              <span>Inspect on Map</span>
            </button>
          )}
          <button
            type="button"
            className="official-detail-close"
            aria-label="Close official event details"
            onClick={onClose}
          >
            <Icon name="close" size={15} />
          </button>
        </div>
      </div>

      <div className="official-detail-tags">
        <span className={"sev-chip " + severity.band}>{severity.label}</span>
        <span className="state-chip neutral">{event.hazard_label}</span>
        <span className="state-chip unverified">Unverified provider event</span>
        <span className={"freshness-chip " + event.freshness}>
          {displayLabel(event.freshness)}
        </span>
        {duplicateNoted && (
          <span className="state-chip duplicate">
            Duplicate {displayLabel(duplicate.status)}
          </span>
        )}
      </div>

      {event.description && (
        <p className="official-detail-description">{event.description}</p>
      )}

      <p className="official-detail-disclaimer">
        Official provider event. This is a source-reported observation or alert,
        not a RESQNET operational incident. It has not been verified by RESQNET
        staff and does not create a rescue task or dispatch a team.
      </p>

      <dl className="official-detail-grid">
        <div>
          <dt>Provider</dt>
          <dd>{primary?.provider_name ?? "Provider not listed"}</dd>
        </div>
        <div>
          <dt>Original event ID</dt>
          <dd className="mono">{primary?.external_event_id ?? "Not provided"}</dd>
        </div>
        <div>
          <dt>Hazard</dt>
          <dd>{event.hazard_label}</dd>
        </div>
        <div>
          <dt>Location</dt>
          <dd>{event.location.label ?? "Location label not provided"}</dd>
        </div>
        <div>
          <dt>Coordinates</dt>
          <dd className="mono">
            {hasCoordinates
              ? event.location.latitude!.toFixed(6) +
                ", " +
                event.location.longitude!.toFixed(6) +
                " (WGS84)"
              : "Coordinates not provided"}
          </dd>
        </div>
        <div>
          <dt>Event time</dt>
          <dd>{timestamp(eventTime(event))}</dd>
        </div>
        <div>
          <dt>First detected</dt>
          <dd>{timestamp(event.first_detected_at)}</dd>
        </div>
        <div>
          <dt>Provider updated</dt>
          <dd>{timestamp(event.last_updated_at)}</dd>
        </div>
        <div>
          <dt>Severity basis</dt>
          <dd>{severity.basis}</dd>
        </div>
        <div>
          <dt>Provider severity/status</dt>
          <dd>
            {event.source_severity ?? "Not provided"} /{" "}
            {event.source_status ?? "Not provided"}
          </dd>
        </div>
      </dl>

      <div className="official-detail-sources">
        <p className="eyebrow">SOURCE RECORDS ({event.sources.length})</p>
        {event.sources.length === 0 ? (
          <p className="hint">
            No source record was returned with this event. It is not treated as
            verified or operational.
          </p>
        ) : (
          event.sources.map((source, index) => (
            <SourceBlock
              key={source.provider_id + "-" + source.external_event_id + "-" + index}
              source={source}
            />
          ))
        )}
      </div>

      {duplicateNoted && (
        <div className="inline-notice warning">
          <Icon name="warning" size={15} />
          <span>
            Provider duplicate status: {displayLabel(duplicate.status)}.
            {duplicate.reason ? " " + duplicate.reason : ""} The event remains
            listed and was not merged into an operational incident.
          </span>
        </div>
      )}
    </article>
  );
}
