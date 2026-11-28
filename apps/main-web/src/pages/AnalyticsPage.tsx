import { useMemo, useState } from "react";

import "../styles/analytics.css";
import { useAppData } from "../data/AppDataContext";
import { useReportingData } from "../data/useReportingData";
import {
  ANALYTICS_DEFINITIONS,
  NO_PROVIDER_KEY,
  buildEventTrend,
  eventProviders,
  eventVerificationDistribution,
  filterAnalyticsEvents,
  filterAnalyticsIncidents,
  freshnessDistribution,
  hazardDistribution,
  incidentCategoryDistribution,
  incidentModeDistribution,
  incidentObservedDistribution,
  incidentRiskDistribution,
  incidentVerificationDistribution,
  providerDistribution,
  quadrantDistribution,
  resolveTimeWindow,
  severityDistribution,
  summarizeAnalyticsEvents,
  summarizeAnalyticsIncidents,
  type AnalyticsRangePreset,
} from "../lib/analytics";
import { FRESHNESS_LABELS, formatRelativeTime, formatTimestamp } from "../lib/format";
import { describeConnection } from "../lib/showcase";
import { buildMarkers } from "../lib/viewModel";
import DistributionChart from "../components/charts/DistributionChart";
import TrendChart from "../components/charts/TrendChart";
import ConnectionPanel from "../components/ConnectionPanel";
import { SharedMap } from "@resqnet/web-geospatial";
import Icon from "../components/Icon";
import StatePanel from "../components/StatePanel";
import TimeWindowControls from "../components/TimeWindowControls";

const EMPTY_NEARBY = new Map<string, number>();
const NOOP = () => {};

function formatCount(value: number): string {
  return value.toLocaleString();
}

interface FilterOption {
  value: string;
  label: string;
  count: number;
}

export default function AnalyticsPage() {
  const data = useAppData();
  const offline = data.connection === "offline";
  const showcase = data.mode === "showcase";
  const reporting = useReportingData(!offline && !showcase);

  const [preset, setPreset] = useState<AnalyticsRangePreset>("all");
  const [customFrom, setCustomFrom] = useState("");
  const [customTo, setCustomTo] = useState("");
  const [hazard, setHazard] = useState("all");
  const [provider, setProvider] = useState("all");
  const [nowMs, setNowMs] = useState(() => Date.now());

  const window = useMemo(
    () => resolveTimeWindow(preset, customFrom, customTo, nowMs),
    [preset, customFrom, customTo, nowMs],
  );

  const hazardOptions = useMemo<FilterOption[]>(
    () =>
      hazardDistribution(reporting.events).map((entry) => ({
        value: entry.key,
        label: entry.label,
        count: entry.count,
      })),
    [reporting.events],
  );

  const providerOptions = useMemo<FilterOption[]>(() => {
    const counts = new Map<string, { label: string; count: number }>();
    for (const event of reporting.events) {
      const providers = eventProviders(event);
      if (providers.length === 0) {
        const row = counts.get(NO_PROVIDER_KEY) ?? {
          label: "Provider not supplied",
          count: 0,
        };
        row.count += 1;
        counts.set(NO_PROVIDER_KEY, row);
        continue;
      }
      for (const entry of providers) {
        const row = counts.get(entry.id) ?? { label: entry.label, count: 0 };
        row.count += 1;
        counts.set(entry.id, row);
      }
    }
    return [...counts.entries()]
      .map(([value, row]) => ({
        value,
        label: row.label,
        count: row.count,
      }))
      .sort(
        (left, right) =>
          right.count - left.count || left.label.localeCompare(right.label),
      );
  }, [reporting.events]);

  const filteredEvents = useMemo(
    () =>
      filterAnalyticsEvents(reporting.events, { window, hazard, provider }),
    [reporting.events, window, hazard, provider],
  );

  const filteredIncidents = useMemo(
    () => filterAnalyticsIncidents(reporting.incidents, window),
    [reporting.incidents, window],
  );

  const eventSummary = useMemo(
    () => summarizeAnalyticsEvents(filteredEvents),
    [filteredEvents],
  );
  const incidentSummary = useMemo(
    () => summarizeAnalyticsIncidents(filteredIncidents),
    [filteredIncidents],
  );
  const trend = useMemo(
    () => buildEventTrend(filteredEvents, window),
    [filteredEvents, window],
  );
  const markers = useMemo(() => buildMarkers(filteredEvents), [filteredEvents]);

  const filtersActive =
    hazard !== "all" || provider !== "all" || preset !== "all";

  function clearFilters() {
    setHazard("all");
    setProvider("all");
    setPreset("all");
    setCustomFrom("");
    setCustomTo("");
  }

  function reload() {
    setNowMs(Date.now());
    reporting.refresh();
  }

  if (offline || showcase) {
    const connection = describeConnection(
      showcase ? "offline" : data.connection,
      data.connectionDetail,
    );
    return (
      <div className="rq-page rq-page--analytics">
        <header className="rq-page-head">
          <div>
            <p className="rq-eyebrow">ANALYTICS &amp; SYSTEM</p>
            <h1>Analytics &amp; insights</h1>
            <p className="rq-lede">
              Analytics are calculated from loaded backend records. No totals or
              historical trends are generated when the backend is unavailable.
            </p>
          </div>
        </header>
        <ConnectionPanel
          mode={data.mode}
          connection={data.connection}
          detail={data.connectionDetail}
          onRetry={data.refresh}
        />
        <StatePanel
          kind="offline"
          title="Analytics are not calculated offline"
          message="The dashboard needs the existing events and public-incident endpoints. No sample totals or trends are substituted."
          detail={connection.label}
        />
      </div>
    );
  }

  const eventsUnavailable =
    reporting.eventsState === "error" && reporting.events.length === 0;
  const eventsLoading =
    (reporting.eventsState === "loading" || reporting.eventsState === "idle") &&
    reporting.events.length === 0;
  const incidentsUnavailable =
    reporting.incidentsState === "error" && reporting.incidents.length === 0;
  const incidentsLoading =
    (reporting.incidentsState === "loading" ||
      reporting.incidentsState === "idle") &&
    reporting.incidents.length === 0;

  return (
    <div className="rq-page rq-page--analytics">
      <header className="rq-page-head">
        <div>
          <p className="rq-eyebrow">ANALYTICS &amp; SYSTEM</p>
          <h1>Analytics &amp; insights</h1>
          <p className="rq-lede">
            Counts, distributions, and time buckets computed only from records
            this page loaded from the existing API. Official events and public
            incidents stay in separate charts and are never combined.
          </p>
        </div>
        <div className="rq-page-scope">
          <Icon name="analytics" size={15} />
          <span>
            {formatCount(filteredEvents.length)} events ·{" "}
            {formatCount(filteredIncidents.length)} incidents in scope
          </span>
        </div>
      </header>

      <section className="rq-intel-scope" aria-label="Analytics scope">
        <Icon name="info" size={16} />
        <div>
          <p>
            Loaded snapshot: {formatCount(reporting.events.length)} of{" "}
            {formatCount(reporting.eventsTotal)} official events and{" "}
            {formatCount(reporting.incidents.length)} public incident
            {reporting.incidents.length === 1 ? "" : "s"}.
            {reporting.eventsTruncated
              ? " The event load is bounded, so charts describe this snapshot, not the full archive."
              : " The event load covers every record the backend reports."}
          </p>
          <p className="rq-intel-scope-note">
            The public incident feed has no hazard or provider filter. Hazard
            and provider filters apply to official events only; the date range
            applies to both record classes.
          </p>
        </div>
      </section>

      <section className="rq-filter-bar" aria-label="Analytics filters">
        <TimeWindowControls
          preset={preset}
          customFrom={customFrom}
          customTo={customTo}
          invalid={window.invalid}
          onPresetChange={setPreset}
          onFromChange={setCustomFrom}
          onToChange={setCustomTo}
        />
        <label className="rq-field">
          <span className="rq-field-label">Hazard (official events)</span>
          <select
            value={hazard}
            onChange={(event) => setHazard(event.target.value)}
          >
            <option value="all">All loaded hazards</option>
            {hazardOptions.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label} ({option.count})
              </option>
            ))}
          </select>
        </label>
        <label className="rq-field">
          <span className="rq-field-label">Provider (official events)</span>
          <select
            value={provider}
            onChange={(event) => setProvider(event.target.value)}
          >
            <option value="all">All loaded providers</option>
            {providerOptions.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label} ({option.count})
              </option>
            ))}
          </select>
        </label>
        <div className="rq-filter-actions">
          {filtersActive ? (
            <button
              type="button"
              className="rq-button rq-button--ghost"
              onClick={clearFilters}
            >
              Clear filters
            </button>
          ) : null}
          <button
            type="button"
            className="rq-text-button"
            onClick={reload}
            disabled={reporting.eventsState === "loading"}
          >
            {reporting.eventsState === "loading" ? "Reloading…" : "Reload snapshot"}
          </button>
        </div>
      </section>
      <p className="rq-snapshot-note">
        Active window: {window.label}. Every number below is a count or share of
        the records in that window. Missing values remain in a “not reported”
        row and are never treated as zero.
      </p>

      <section className="rq-metrics" aria-label="Filtered official events">
        <div className="rq-metric">
          <span className="rq-metric-label">Official events</span>
          <strong className="rq-metric-value">
            {formatCount(eventSummary.total)}
          </strong>
          <span className="rq-metric-note">Matching the active filters</span>
        </div>
        <div className="rq-metric">
          <span className="rq-metric-label">With coordinates</span>
          <strong className="rq-metric-value">
            {formatCount(eventSummary.withCoordinates)}
          </strong>
          <span className="rq-metric-note">
            {formatCount(eventSummary.withoutCoordinates)} without coordinates
          </span>
        </div>
        <div className="rq-metric">
          <span className="rq-metric-label">Providers</span>
          <strong className="rq-metric-value">
            {formatCount(eventSummary.providerCount)}
          </strong>
          <span className="rq-metric-note">Distinct providers attached</span>
        </div>
        <div className="rq-metric">
          <span className="rq-metric-label">Hazards</span>
          <strong className="rq-metric-value">
            {formatCount(eventSummary.hazardCount)}
          </strong>
          <span className="rq-metric-note">Backend hazard categories</span>
        </div>
        <div className="rq-metric">
          <span className="rq-metric-label">Public incidents</span>
          <strong className="rq-metric-value">
            {formatCount(incidentSummary.total)}
          </strong>
          <span className="rq-metric-note">
            {incidentSummary.operational} operational · {incidentSummary.demo}{" "}
            demo
          </span>
        </div>
      </section>

      {eventsUnavailable ? (
        <StatePanel
          kind="error"
          title="Official events are unavailable"
          message={
            reporting.eventsError ?? "The events request did not complete."
          }
          detail="No totals, charts, or trends are substituted when the event endpoint fails."
          action={
            <button type="button" className="rq-button" onClick={reload}>
              Retry data load
            </button>
          }
        />
      ) : eventsLoading ? (
        <StatePanel
          kind="loading"
          title="Loading official events"
          message="Reading the bounded event snapshot from the existing events endpoint."
        />
      ) : filteredEvents.length === 0 ? (
        <StatePanel
          kind="empty"
          title="No official events match this scope"
          message={
            reporting.events.length === 0
              ? "The backend reports no official events. An empty event list is not evidence that no hazard exists."
              : "The loaded snapshot has events, but none match the active date, hazard, or provider filters."
          }
          action={
            filtersActive ? (
              <button
                type="button"
                className="rq-button"
                onClick={clearFilters}
              >
                Clear filters
              </button>
            ) : undefined
          }
        />
      ) : (
        <>
          <section
            className="rq-panel rq-intel-map-panel"
            aria-label="Official event map"
          >
            <div className="rq-panel-head">
              <div>
                <h2>Official event locations</h2>
                <p className="rq-panel-sub">
                  {formatCount(markers.length)} of{" "}
                  {formatCount(filteredEvents.length)} matching official events
                  carry coordinates. Records without coordinates are not
                  plotted.
                </p>
              </div>
              <span className="rq-count-pill">
                {formatCount(filteredEvents.length)} in scope
              </span>
            </div>
            <div className="rq-intel-map">
              <SharedMap
                basemap="default"
                markers={markers}
                selectedId={null}
                nearby={EMPTY_NEARBY}
                contextMarker={null}
                focus={null}
                resetToken={0}
                aoi={null}
                aoiCommand={null}
                projection="mercator"
                initialCenter={[18, 8]}
                initialZoom={1.6}
                markerMinZoom={1}
                showBuiltinControls={true}
                incidents={[]}
                selectedIncidentId={null}
                riskZones={[]}
                onSelect={NOOP}
                onSelectIncident={NOOP}
                onLocationPick={NOOP}
                onReady={NOOP}
                onFailure={NOOP}
                onViewport={NOOP}
                onCursor={NOOP}
                onAoiChange={NOOP}
                onAoiError={NOOP}
                onAoiModeChange={NOOP}
                onBasemapError={NOOP}
                ariaLabel="Official event distribution map"
              />
            </div>
            <p className="rq-map-attribution">
              Basemap ©{" "}
              <a
                href="https://www.openstreetmap.org/copyright"
                target="_blank"
                rel="noopener noreferrer"
              >
                OpenStreetMap contributors
              </a>
              . Each marker is a provider event point, not a footprint or an
              affected-area estimate.
            </p>
          </section>

          <TrendChart
            title="Official events over time"
            description="Bucketed by provider occurrence time, falling back to RESQNET first-detection time only when occurrence time is absent. Columns are exact counts; no trend line is inferred."
            buckets={trend.buckets}
            granularity={trend.granularity}
            undated={trend.undated}
            emptyMessage="No matching official event carries a usable time inside this window."
          />

          <section className="rq-analytics-block" aria-label="Official event distributions">
            <div className="rq-section-heading">
              <div>
                <p className="rq-eyebrow">OFFICIAL EVENTS</p>
                <h2>Event distributions</h2>
                <p>
                  Denominator: {formatCount(filteredEvents.length)} filtered
                  official event
                  {filteredEvents.length === 1 ? "" : "s"}. Provider rows can
                  exceed this number because one event may cite multiple
                  providers.
                </p>
              </div>
            </div>
            <div className="rq-chart-grid">
              <DistributionChart
                title="Events by hazard"
                description="Each official event counted once by its backend hazard category."
                entries={hazardDistribution(filteredEvents)}
                emptyMessage="No official event in scope."
                denominatorLabel={`Denominator: ${formatCount(
                  filteredEvents.length,
                )} official events`}
              />
              <DistributionChart
                title="Events by provider"
                description="One count per event per distinct provider attached to it."
                entries={providerDistribution(filteredEvents)}
                emptyMessage="No provider attribution on the records in scope."
                denominatorLabel={`Denominator: ${formatCount(
                  filteredEvents.length,
                )} official events; rows may sum above 100% when providers overlap.`}
              />
              <DistributionChart
                title="Provider severity"
                description="Event-level severity first, then the primary source. Case variants are merged."
                entries={severityDistribution(filteredEvents)}
                emptyMessage="No provider severity is recorded."
                denominatorLabel="Missing severity stays in the “Not reported” row."
              />
              <DistributionChart
                title="Coordinates by quadrant"
                description="Split at the equator and prime meridian. Quadrants are coordinate groupings, not regions or footprints."
                entries={quadrantDistribution(filteredEvents)}
                emptyMessage="No coordinates on the records in scope."
                denominatorLabel="Records without usable coordinates are counted separately."
              />
              <DistributionChart
                title="Official event freshness"
                description="Backend freshness field for each loaded record."
                entries={freshnessDistribution(filteredEvents)}
                emptyMessage="No official event in scope."
                denominatorLabel="Freshness is not an activity or safety claim."
              />
              <DistributionChart
                title="Review state"
                description="RESQNET review state stored on each official event."
                entries={eventVerificationDistribution(filteredEvents)}
                emptyMessage="No official event in scope."
                denominatorLabel="Source-reported existence is not verification."
              />
            </div>
          </section>
        </>
      )}

      <section className="rq-analytics-block" aria-label="Public incident distributions">
        <div className="rq-section-heading">
          <div>
            <p className="rq-eyebrow">PUBLIC INCIDENTS</p>
            <h2>Operational incident distributions</h2>
            <p>
              Privacy-reduced public projection. These records are counted
              separately from official events and filtered only by observed
              time.
            </p>
          </div>
        </div>
        {incidentsUnavailable ? (
          <StatePanel
            kind="error"
            title="Public incident feed is unavailable"
            message={
              reporting.incidentsError ??
              "The public incident request did not complete."
            }
            detail="No incident totals or charts are substituted."
            action={
              <button type="button" className="rq-button" onClick={reload}>
                Retry data load
              </button>
            }
          />
        ) : incidentsLoading ? (
          <StatePanel
            kind="loading"
            compact
            title="Loading public incidents"
            message="Reading the privacy-reduced public feed."
          />
        ) : reporting.incidents.length === 0 ? (
          <StatePanel
            kind="empty"
            title="No public incidents"
            message="The public feed returned no records. An empty feed is not a safety signal."
          />
        ) : filteredIncidents.length === 0 ? (
          <StatePanel
            kind="empty"
            title="No public incidents in this date range"
            message={`The loaded feed has ${formatCount(
              reporting.incidents.length,
            )} record${
              reporting.incidents.length === 1 ? "" : "s"
            } outside the active window.`}
          />
        ) : (
          <>
            <p className="rq-analytics-denominator">
              Denominator: {formatCount(filteredIncidents.length)} public
              incident
              {filteredIncidents.length === 1 ? "" : "s"} in the active date
              window. Rejected records are excluded by the public API.
            </p>
            <div className="rq-chart-grid">
              <DistributionChart
                title="Incidents by category"
                description="Backend incident category of each public record."
                entries={incidentCategoryDistribution(filteredIncidents)}
                emptyMessage="No public incident in scope."
                denominatorLabel="Official events are never included in this chart."
              />
              <DistributionChart
                title="Incidents by review state"
                description="Public verification state of each incident."
                entries={incidentVerificationDistribution(filteredIncidents)}
                emptyMessage="No public incident in scope."
                denominatorLabel="Rejected records are not part of the public projection."
              />
              <DistributionChart
                title="Incidents by estimated risk"
                description="Incident-level estimated-risk label."
                entries={incidentRiskDistribution(filteredIncidents)}
                emptyMessage="No public incident in scope."
                denominatorLabel="This is not a RESQNET flood score or a safety statement."
              />
              <DistributionChart
                title="Incidents by observed status"
                description="Operational status recorded for each incident."
                entries={incidentObservedDistribution(filteredIncidents)}
                emptyMessage="No public incident in scope."
                denominatorLabel="A resolved record stays historical, never current."
              />
              <DistributionChart
                title="Operational vs demo records"
                description="Data classification supplied by the backend."
                entries={incidentModeDistribution(filteredIncidents)}
                emptyMessage="No public incident in scope."
                denominatorLabel="Demo fixtures are practice records and stay labelled as such."
              />
            </div>
          </>
        )}
      </section>

      <section
        className="rq-panel rq-source-coverage"
        aria-label="Provider coverage and freshness"
      >
        <div className="rq-panel-head">
          <div>
            <h2>Provider coverage and freshness</h2>
            <p className="rq-panel-sub">
              Registry values as returned by the backend. A provider that has
              never completed ingestion is shown honestly rather than treated
              as healthy.
            </p>
          </div>
          <span className="rq-count-pill">
            {formatCount(data.sources.length)} registered
          </span>
        </div>
        {data.sources.length === 0 ? (
          <p className="rq-muted-note">
            {data.sourcesState === "loading"
              ? "The provider registry is loading."
              : "No providers are registered in the backend."}
          </p>
        ) : (
          <ul className="rq-source-coverage-list">
            {data.sources.map((source) => (
              <li key={source.id}>
                <div className="rq-source-coverage-name">
                  <strong>{source.name}</strong>
                  <span>
                    {source.enabled ? "Enabled" : "Disabled"} ·{" "}
                    {FRESHNESS_LABELS[source.freshness]}
                  </span>
                </div>
                <div className="rq-source-coverage-meta">
                  <span>
                    Last successful ingestion:{" "}
                    {source.last_successful_ingestion_at
                      ? `${formatTimestamp(
                          source.last_successful_ingestion_at,
                        )} (${formatRelativeTime(
                          source.last_successful_ingestion_at,
                          nowMs,
                        )})`
                      : "None recorded"}
                  </span>
                  <span>
                    Expected interval:{" "}
                    {source.expected_update_interval_minutes === null
                      ? "Not configured"
                      : `${source.expected_update_interval_minutes} min`}
                  </span>
                  <span>
                    Last load: {source.last_accepted_records ?? "—"} accepted ·{" "}
                    {source.last_rejected_records ?? "—"} rejected
                  </span>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <details className="rq-analytics-definitions">
        <summary>How each chart is calculated</summary>
        <dl>
          {ANALYTICS_DEFINITIONS.map((definition) => (
            <div key={definition.id}>
              <dt>{definition.label}</dt>
              <dd>{definition.definition}</dd>
            </div>
          ))}
        </dl>
      </details>

      <p className="rq-page-footnote">
        All values on this page are derived from the {formatCount(
          reporting.events.length,
        )} loaded official events and {formatCount(
          reporting.incidents.length,
        )} loaded public incidents. Empty results are not safety signals, and a
        lower or missing value is never presented as a guarantee.
      </p>
    </div>
  );
}
