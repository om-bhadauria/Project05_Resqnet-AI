import {
  FRESHNESS_EXPLANATIONS,
  FRESHNESS_LABELS,
  VERIFICATION_EXPLANATION,
  VERIFICATION_LABELS,
  displayLabel,
  formatCoordinate,
  formatCoordinatesPrecise,
  formatLocalTimestamp,
  formatShortTimestamp,
  formatTimestamp,
} from "../lib/format";
import {
  buildEventTimeline,
  impactRows,
  mergedAttributes,
  officialSourceLinks,
  primarySource,
  providerLastUpdatedAt,
  resqnetLastIngestedAt,
  safeHttpsUrl,
} from "../lib/eventDetail";
import type { DisasterEvent, ProviderAttributeValue } from "../lib/types";
import {
  DuplicateBadge,
  FreshnessBadge,
  HazardChip,
  SeverityBadge,
  VerificationBadge,
} from "./Badges";
import EventDetailActions from "./EventDetailActions";
import Icon from "./Icon";

function attributeText(value: ProviderAttributeValue): string {
  if (value === null) {
    return "—";
  }
  if (typeof value === "boolean") {
    return value ? "Yes" : "No";
  }
  return String(value);
}

function AttributeList({ event }: { event: DisasterEvent }) {
  const merged = mergedAttributes(event);
  const entries = Object.entries(merged).sort(([left], [right]) =>
    left.localeCompare(right),
  );
  if (entries.length === 0) {
    return null;
  }
  const visible = entries.slice(0, 14);
  return (
    <section className="rq-detail-section" aria-label="Provider attributes">
      <h4>Provider attributes</h4>
      <dl className="rq-attrs">
        {visible.map(([key, value]) => (
          <div key={key}>
            <dt>{displayLabel(key)}</dt>
            <dd>{attributeText(value)}</dd>
          </div>
        ))}
      </dl>
      {entries.length > visible.length ? (
        <p className="rq-muted-note">
          {entries.length - visible.length} further provider attributes are
          retained by the backend and not shown here.
        </p>
      ) : null}
    </section>
  );
}

export default function EventDetail({
  event,
  onClose,
  detailState = "idle",
  detailError = null,
  onRetry,
  onNavigate,
}: {
  event: DisasterEvent;
  onClose?: () => void;
  detailState?: "idle" | "loading" | "error";
  detailError?: string | null;
  onRetry?: () => void;
  onNavigate?: (path: string) => void;
}) {
  const primary = primarySource(event);
  const severity = event.source_severity ?? primary?.source_severity ?? null;
  const status = event.source_status ?? primary?.source_status ?? null;
  const attributes = mergedAttributes(event);
  const providerUpdated = providerLastUpdatedAt(event);
  const lastIngested = resqnetLastIngestedAt(event);
  const impact = impactRows(event);
  const timeline = buildEventTimeline(event);
  // `country` is the only attribute documented as a country/region value.
  // A provider `place` string duplicates the location description and must not
  // be relabelled as a country.
  const region =
    typeof attributes.country === "string" && attributes.country.trim()
      ? attributes.country
      : null;
  const regionCode =
    typeof attributes.iso3 === "string" && attributes.iso3.trim()
      ? attributes.iso3
      : null;

  return (
    <article className="rq-detail" aria-label="Selected disaster event">
      <header className="rq-detail-head">
        <div className="rq-detail-badges">
          <HazardChip hazard={event.hazard} label={event.hazard_label} />
          <FreshnessBadge value={event.freshness} />
          <VerificationBadge status={event.verification_status} />
          <DuplicateBadge
            status={event.duplicate.status}
            reason={event.duplicate.reason}
          />
        </div>
        {onClose ? (
          <button
            type="button"
            className="rq-icon-button"
            onClick={onClose}
            aria-label="Close event detail"
          >
            <Icon name="close" size={16} />
          </button>
        ) : null}
      </header>

      <h3 className="rq-detail-title">{event.title}</h3>
      <p className="rq-detail-description">
        {event.description?.trim()
          ? event.description
          : "The provider did not supply a description for this event."}
      </p>

      {detailState === "loading" ? (
        <p className="rq-inline-note" role="status">
          Refreshing this record from the event detail endpoint…
        </p>
      ) : null}
      {detailState === "error" ? (
        <div className="rq-inline-note rq-inline-note--warn" role="status">
          <span>
            Showing the list snapshot. The detail refresh failed
            {detailError ? `: ${detailError}` : "."}
          </span>
          {onRetry ? (
            <button type="button" className="rq-text-button" onClick={onRetry}>
              Retry detail
            </button>
          ) : null}
        </div>
      ) : null}

      {onNavigate && event.location.latitude !== null && event.location.longitude !== null ? (
        <div className="rq-detail-nav-action">
          <button
            type="button"
            className="rq-detail-globe-btn"
            onClick={() => onNavigate(`/?event=${encodeURIComponent(event.id)}`)}
          >
            <Icon name="map" size={14} />
            <span>Focus on 3D Globe</span>
          </button>
        </div>
      ) : null}

      <EventDetailActions event={event} />

      {event.duplicate.status !== "none" && event.duplicate.reason ? (
        <p className="rq-detail-note">{event.duplicate.reason}</p>
      ) : null}

      <section className="rq-detail-section" aria-label="Event identity">
        <h4>Event identity</h4>
        <dl className="rq-kv rq-kv--identity">
          <div>
            <dt>Event ID</dt>
            <dd>
              <code>{event.id}</code>
              <span className="rq-kv-sub">
                Stable identifier used by report links.
              </span>
            </dd>
          </div>
          <div>
            <dt>Hazard category</dt>
            <dd>{event.hazard_label || displayLabel(event.hazard)}</dd>
          </div>
          <div>
            <dt>Provider status</dt>
            <dd>
              {status ?? "Not reported by provider"}
              <span className="rq-kv-sub">
                Supplied by the provider; not a RESQNET activity claim.
              </span>
            </dd>
          </div>
          <div>
            <dt>Provider severity</dt>
            <dd>
              {severity ?? "Not reported by provider"}
              <span className="rq-kv-sub">
                Provider label only — not a RESQNET risk score.
              </span>
            </dd>
          </div>
          <div>
            <dt>RESQNET review state</dt>
            <dd>
              {VERIFICATION_LABELS[event.verification_status]}
              <span className="rq-kv-sub">
                Source-reported existence is not verification.
              </span>
            </dd>
          </div>
        </dl>
      </section>

      <section className="rq-detail-section" aria-label="Location">
        <h4>Location</h4>
        <dl className="rq-kv">
          <div>
            <dt>Location description</dt>
            <dd>{event.location.label ?? "Not supplied by provider"}</dd>
          </div>
          {region ? (
            <div>
              <dt>Country / region</dt>
              <dd>
                {region}
                {regionCode ? (
                  <span className="rq-kv-sub">ISO3 {regionCode}</span>
                ) : null}
              </dd>
            </div>
          ) : null}
          <div>
            <dt>Coordinates</dt>
            <dd>
              {formatCoordinate(
                event.location.latitude,
                event.location.longitude,
              )}
              <span className="rq-kv-sub">
                {formatCoordinatesPrecise(
                  event.location.latitude,
                  event.location.longitude,
                )}
              </span>
              <span className="rq-kv-sub">
                Event point only, not an affected-area footprint.
              </span>
            </dd>
          </div>
        </dl>
      </section>

      <section className="rq-detail-section" aria-label="Event information">
        <h4>Event information</h4>
        <dl className="rq-kv">
          <div>
            <dt>Occurrence</dt>
            <dd>
              {event.occurrence_at
                ? formatTimestamp(event.occurrence_at)
                : "Not reported by provider"}
            </dd>
          </div>
          <div>
            <dt>Provider last update</dt>
            <dd>
              {providerUpdated
                ? formatTimestamp(providerUpdated)
                : "Not reported by provider"}
              <span className="rq-kv-sub">
                The provider&apos;s own update timestamp, not RESQNET retrieval
                time.
              </span>
            </dd>
          </div>
          <div>
            <dt>RESQNET first ingested</dt>
            <dd>{formatTimestamp(event.created_at)}</dd>
          </div>
          <div>
            <dt>RESQNET last ingested</dt>
            <dd>
              {lastIngested
                ? formatTimestamp(lastIngested)
                : "Not available for this record"}
            </dd>
          </div>
          <div>
            <dt>Freshness</dt>
            <dd>
              {FRESHNESS_LABELS[event.freshness]}
              <span className="rq-kv-sub">
                {FRESHNESS_EXPLANATIONS[event.freshness]}
              </span>
            </dd>
          </div>
          <div>
            <dt>Primary provider</dt>
            <dd>
              {primary?.provider_name ?? "Not supplied"}
              <span className="rq-kv-sub">
                External ID <code>{primary?.external_event_id ?? "—"}</code>
              </span>
            </dd>
          </div>
          {primary?.attribution ? (
            <div className="rq-kv-wide">
              <dt>Attribution</dt>
              <dd>{primary.attribution}</dd>
            </div>
          ) : null}
        </dl>
      </section>

      <section className="rq-detail-section" aria-label="Provider-reported impact">
        <h4>Provider-reported impact</h4>
        {impact.length > 0 ? (
          <dl className="rq-kv rq-kv--impact">
            {impact.map((row) => (
              <div key={row.key}>
                <dt>{row.label}</dt>
                <dd>
                  {row.value}
                  {row.note ? (
                    <span className="rq-kv-sub">{row.note}</span>
                  ) : null}
                </dd>
              </div>
            ))}
          </dl>
        ) : (
          <p className="rq-muted-note">
            No hazard-specific impact values were reported by this provider.
            Missing values are not shown as zero.
          </p>
        )}
        <p className="rq-detail-footnote">
          Impact values are provider-supplied. RESQNET does not estimate
          casualties, damage, or affected population.
        </p>
      </section>

      <section className="rq-detail-section" aria-label="Event timeline">
        <h4>Event timeline</h4>
        <p className="rq-detail-footnote">
          All primary times are UTC; local time is shown underneath. Missing
          timestamps are marked, never inferred.
        </p>
        <ol className="rq-detail-timeline">
          {timeline.map((entry) => (
            <li
              key={entry.key}
              data-missing={entry.at ? undefined : "true"}
              className={entry.at ? undefined : "is-missing"}
            >
              <span className="rq-detail-timeline-label">{entry.label}</span>
              <span className="rq-detail-timeline-value">
                {entry.at ? formatTimestamp(entry.at) : "Not available"}
              </span>
              {entry.at ? (
                <span className="rq-detail-timeline-local">
                  Local: {formatLocalTimestamp(entry.at)}
                </span>
              ) : null}
              {entry.detail ? (
                <span className="rq-detail-timeline-note">{entry.detail}</span>
              ) : null}
            </li>
          ))}
        </ol>
      </section>

      <section className="rq-detail-section" aria-label="Source records">
        <h4>Provenance</h4>
        <ul className="rq-source-list">
          {event.sources.map((source) => {
            const { links, rejected } = officialSourceLinks(source);
            const licenseUrl = safeHttpsUrl(source.license_url);
            return (
              <li key={`${source.provider_id}:${source.external_event_id}`}>
                <div className="rq-source-head">
                  <strong>{source.provider_name}</strong>
                  {source.is_primary ? (
                    <span className="rq-badge rq-badge--subtle">Primary</span>
                  ) : null}
                </div>
                <div className="rq-source-meta">
                  <span>
                    External ID <code>{source.external_event_id}</code>
                  </span>
                  <span>
                    Updated {formatShortTimestamp(source.source_updated_at)}
                  </span>
                  <span>
                    Retrieved {formatShortTimestamp(source.retrieved_at)}
                  </span>
                  <span>
                    RESQNET ingested {formatShortTimestamp(source.ingested_at)}
                  </span>
                </div>
                {links.length > 0 ? (
                  <div className="rq-source-links">
                    {links.map((link) => (
                      <a
                        key={link.key}
                        className="rq-source-link"
                        href={link.url}
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        {link.label}
                        <Icon name="external" size={13} />
                      </a>
                    ))}
                  </div>
                ) : rejected ? (
                  <span className="rq-muted-note">
                    Stored source URL rejected: only HTTPS official
                    destinations are linked.
                  </span>
                ) : (
                  <span className="rq-muted-note">No source URL supplied.</span>
                )}
                {source.attribution ? (
                  <p className="rq-attribution">{source.attribution}</p>
                ) : null}
                <p className="rq-attribution">
                  {licenseUrl ? (
                    <a
                      href={licenseUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      Licence and reuse terms
                    </a>
                  ) : source.license_url ? (
                    <span className="rq-muted-note">
                      Stored licence URL rejected: only HTTPS destinations are
                      linked. Do not assume reuse rights.
                    </span>
                  ) : (
                    <span className="rq-muted-note">
                      No licence URL is recorded for this provider. Do not assume
                      reuse rights.
                    </span>
                  )}
                </p>
              </li>
            );
          })}
        </ul>
      </section>

      <AttributeList event={event} />

      <footer className="rq-detail-footer">
        <p>
          {VERIFICATION_EXPLANATION} Provider coordinates mark an event point,
          not an affected-area footprint or a safety guarantee.
        </p>
      </footer>
    </article>
  );
}
