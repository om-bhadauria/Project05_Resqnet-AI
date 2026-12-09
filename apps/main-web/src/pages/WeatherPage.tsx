import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import "../styles/intelligence.css";
import { useAppData } from "../data/AppDataContext";
import { useEventDetail } from "../data/useEventDetail";
import { useWeatherContext } from "../data/useWeatherContext";
import { withEventQuery } from "../lib/eventDetail";
import {
  formatCoordinate,
  formatRelativeTime,
  formatTimestamp,
  hasCoordinates,
} from "../lib/format";
import { focusBounds } from "../lib/mapSearch";
import { describeConnection } from "../lib/showcase";
import type { GeoBounds } from "../lib/regions";
import {
  weatherCacheSummary,
  weatherCurrentRows,
  weatherCurrentTimestamp,
  weatherForecastRows,
  weatherFreshnessExplanation,
  weatherStatusLabel,
  weatherTargetFromQuery,
  weatherTargetLabel,
  weatherTargetPrecise,
  describeWeatherUnavailable,
  formatRetryDuration,
  withWeatherTarget,
  type WeatherRow,
  type WeatherTarget,
} from "../lib/weather";
import { buildMarkers } from "../lib/viewModel";
import ConnectionPanel from "../components/ConnectionPanel";
import { SharedMap } from "@resqnet/web-geospatial";
import Icon from "../components/Icon";
import StatePanel from "../components/StatePanel";

const EMPTY_NEARBY = new Map<string, number>();
const NOOP = () => {};

interface MapFocus {
  bounds: GeoBounds;
  token: number;
}

function MetricGrid({ rows }: { rows: WeatherRow[] }) {
  return (
    <dl className="rq-intel-metrics">
      {rows.map((row) => (
        <div
          key={row.key}
          className={`rq-intel-metric${row.available ? "" : " is-missing"}`}
        >
          <dt>{row.label}</dt>
          <dd>{row.value}</dd>
          {row.note ? <dd className="rq-intel-metric-note">{row.note}</dd> : null}
        </div>
      ))}
    </dl>
  );
}

export default function WeatherPage({
  query,
  selectedEventId,
  onNavigate,
}: {
  query: URLSearchParams;
  selectedEventId: string | null;
  onNavigate: (path: string) => void;
}) {
  const data = useAppData();
  const detail = useEventDetail(selectedEventId);
  const [initialTarget] = useState(() => weatherTargetFromQuery(query));
  const [target, setTarget] = useState<WeatherTarget | null>(initialTarget);
  const [targetSource, setTargetSource] = useState<string | null>(
    initialTarget ? "Coordinates from this address" : null,
  );
  const [latitudeInput, setLatitudeInput] = useState(
    initialTarget ? initialTarget.latitude.toFixed(4) : "",
  );
  const [longitudeInput, setLongitudeInput] = useState(
    initialTarget ? initialTarget.longitude.toFixed(4) : "",
  );
  const [formError, setFormError] = useState<string | null>(null);
  const [focus, setFocus] = useState<MapFocus | null>(null);
  const cursorRef = useRef<HTMLSpanElement | null>(null);
  const lastQueryKey = useRef(query.toString());

  const offline = data.connection === "offline";
  const showcase = data.mode === "showcase";
  const weather = useWeatherContext(target, !offline && !showcase);
  const selectedEvent =
    detail.event ?? data.events.find((event) => event.id === selectedEventId) ?? null;

  const applyTarget = useCallback(
    (next: WeatherTarget, source: string) => {
      setTarget(next);
      setTargetSource(source);
      setFormError(null);
      setFocus((current) => ({
        bounds: focusBounds({
          west: next.longitude,
          south: next.latitude,
          east: next.longitude,
          north: next.latitude,
        }),
        token: (current?.token ?? 0) + 1,
      }));
    },
    [],
  );

  // A shared address or a route change can carry a new point. Rounded URL
  // values are only applied when they differ from the current target.
  useEffect(() => {
    const key = query.toString();
    if (key === lastQueryKey.current) {
      return;
    }
    lastQueryKey.current = key;
    const fromQuery = weatherTargetFromQuery(query);
    if (!fromQuery) {
      return;
    }
    if (
      !target ||
      Math.abs(fromQuery.latitude - target.latitude) > 0.0001 ||
      Math.abs(fromQuery.longitude - target.longitude) > 0.0001
    ) {
      setTarget(fromQuery);
      setTargetSource("Coordinates from this address");
      setLatitudeInput(fromQuery.latitude.toFixed(4));
      setLongitudeInput(fromQuery.longitude.toFixed(4));
      setFocus((current) => ({
        bounds: focusBounds({
          west: fromQuery.longitude,
          south: fromQuery.latitude,
          east: fromQuery.longitude,
          north: fromQuery.latitude,
        }),
        token: (current?.token ?? 0) + 1,
      }));
    }
  }, [query, target]);

  // A selected event is a real provider point and is a better default than an
  // arbitrary capital-city coordinate. The event remains the source label.
  useEffect(() => {
    if (!selectedEvent || !selectedEventId) {
      return;
    }
    if (!hasCoordinates(selectedEvent.location.latitude, selectedEvent.location.longitude)) {
      return;
    }
    const latitude = selectedEvent.location.latitude as number;
    const longitude = selectedEvent.location.longitude as number;
    if (
      target &&
      Math.abs(target.latitude - latitude) < 0.0001 &&
      Math.abs(target.longitude - longitude) < 0.0001
    ) {
      return;
    }
    applyTarget(
      { latitude, longitude },
      `Loaded event · ${selectedEvent.title}`,
    );
    setLatitudeInput(latitude.toFixed(4));
    setLongitudeInput(longitude.toFixed(4));
  }, [applyTarget, selectedEvent, selectedEventId, target]);

  // With no address or selected event, use the first loaded event point and
  // say so. This never invents a location or weather values.
  useEffect(() => {
    if (target || selectedEventId) {
      return;
    }
    const candidate = data.events.find((event) =>
      hasCoordinates(event.location.latitude, event.location.longitude),
    );
    if (!candidate) {
      return;
    }
    const next = {
      latitude: candidate.location.latitude as number,
      longitude: candidate.location.longitude as number,
    };
    applyTarget(next, `Initial point from loaded event · ${candidate.title}`);
    setLatitudeInput(next.latitude.toFixed(4));
    setLongitudeInput(next.longitude.toFixed(4));
  }, [applyTarget, data.events, selectedEventId, target]);

  const markerEvents = useMemo(
    () =>
      data.events.filter((event) =>
        hasCoordinates(event.location.latitude, event.location.longitude),
      ),
    [data.events],
  );
  const markers = useMemo(() => buildMarkers(markerEvents), [markerEvents]);

  const handleCursor = useCallback(
    (position: { latitude: number; longitude: number } | null) => {
      const element = cursorRef.current;
      if (!element) {
        return;
      }
      element.textContent = position
        ? formatCoordinate(position.latitude, position.longitude)
        : "—";
    },
    [],
  );

  const handleViewport = useCallback(() => {}, []);

  const navigateToTarget = useCallback(
    (next: WeatherTarget, eventId: string | null) => {
      const params = withWeatherTarget(
        withEventQuery(query, eventId),
        next,
      );
      const serialized = params.toString();
      onNavigate(`/weather${serialized ? `?${serialized}` : ""}`);
    },
    [onNavigate, query],
  );

  const handleMapSelect = useCallback(
    (eventId: string) => {
      const event =
        detail.event?.id === eventId
          ? detail.event
          : data.events.find((entry) => entry.id === eventId);
      if (
        !event ||
        !hasCoordinates(event.location.latitude, event.location.longitude)
      ) {
        return;
      }
      const next = {
        latitude: event.location.latitude as number,
        longitude: event.location.longitude as number,
      };
      applyTarget(next, `Loaded event · ${event.title}`);
      setLatitudeInput(next.latitude.toFixed(4));
      setLongitudeInput(next.longitude.toFixed(4));
      navigateToTarget(next, eventId);
    },
    [applyTarget, data.events, detail.event, navigateToTarget],
  );

  const handleMapPick = useCallback(
    (position: { latitude: number; longitude: number }) => {
      applyTarget(position, "Map point selected");
      setLatitudeInput(position.latitude.toFixed(4));
      setLongitudeInput(position.longitude.toFixed(4));
      navigateToTarget(position, null);
    },
    [applyTarget, navigateToTarget],
  );

  const handleEventChoice = useCallback(
    (eventId: string) => {
      if (!eventId) {
        return;
      }
      const event = data.events.find((entry) => entry.id === eventId);
      if (
        !event ||
        !hasCoordinates(event.location.latitude, event.location.longitude)
      ) {
        return;
      }
      const next = {
        latitude: event.location.latitude as number,
        longitude: event.location.longitude as number,
      };
      applyTarget(next, `Loaded event · ${event.title}`);
      setLatitudeInput(next.latitude.toFixed(4));
      setLongitudeInput(next.longitude.toFixed(4));
      navigateToTarget(next, eventId);
    },
    [applyTarget, data.events, navigateToTarget],
  );

  const handleApplyManual = useCallback(() => {
    const latitude = Number(latitudeInput);
    const longitude = Number(longitudeInput);
    if (
      !latitudeInput.trim() ||
      !longitudeInput.trim() ||
      !Number.isFinite(latitude) ||
      !Number.isFinite(longitude) ||
      Math.abs(latitude) > 90 ||
      Math.abs(longitude) > 180
    ) {
      setFormError(
        "Enter a latitude between -90 and 90 and a longitude between -180 and 180.",
      );
      return;
    }
    const next = { latitude, longitude };
    applyTarget(next, "Manual coordinates");
    navigateToTarget(next, null);
  }, [
    applyTarget,
    latitudeInput,
    longitudeInput,
    navigateToTarget,
  ]);

  const connection = describeConnection(
    showcase ? "offline" : data.connection,
    data.connectionDetail,
  );

  if (offline || showcase) {
    return (
      <div className="rq-page rq-page--weather">
        <header className="rq-page-head">
          <div>
            <p className="rq-eyebrow">MONITORING &amp; INTELLIGENCE</p>
            <h1>Weather Intelligence</h1>
            <p className="rq-lede">
              Point weather context is loaded from the backend adapter. No
              weather values, forecasts, or provider names are fabricated when
              the connection is unavailable.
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
          title="Weather context is not requested offline"
          message="The map, point picker, and weather request are disabled in this state. The page does not substitute a demo forecast."
          detail={connection.label}
        />
      </div>
    );
  }

  const context = weather.context;
  const currentRows = context ? weatherCurrentRows(context) : [];
  const forecastRows = context ? weatherForecastRows(context) : [];
  const currentTimestamp = context ? weatherCurrentTimestamp(context) : null;
  const providerUrl = context?.provenance.provider_url ?? null;
  const providerIsHttps = providerUrl?.startsWith("https://") ?? false;

  return (
    <div className="rq-page rq-page--weather">
      <header className="rq-page-head">
        <div>
          <p className="rq-eyebrow">MONITORING &amp; INTELLIGENCE</p>
          <h1>Weather Intelligence</h1>
          <p className="rq-lede">
            Current conditions and any forecast window returned by the backend
            weather adapter for one point. These are provider model values, not
            rain-gauge observations, and the page never invents a forecast when
            the provider supplies none.
          </p>
        </div>
        <div className="rq-page-scope">
          <Icon name="weather" size={15} />
          <span>
            {target ? weatherTargetLabel(target) : "No point selected"}
          </span>
        </div>
      </header>

      <section className="rq-weather-target" aria-label="Weather target">
        <div className="rq-panel rq-weather-target-form">
          <div className="rq-panel-head">
            <div>
              <h2>Choose a point</h2>
              <p className="rq-panel-sub">
                Select a loaded event, click a map marker, right-click the map,
                or enter coordinates. The target is a point, not an analysed
                area.
              </p>
            </div>
            {targetSource ? (
              <span className="rq-count-pill">{targetSource}</span>
            ) : null}
          </div>

          <label className="rq-field">
            <span className="rq-field-label">Loaded event location</span>
            <select
              value={selectedEventId ?? ""}
              onChange={(event) => handleEventChoice(event.target.value)}
            >
              <option value="">Choose a loaded event</option>
              {markerEvents.map((event) => (
                <option key={event.id} value={event.id}>
                  {event.title} · {formatCoordinate(
                    event.location.latitude,
                    event.location.longitude,
                  )}
                </option>
              ))}
            </select>
          </label>

          <div className="rq-weather-coordinate-form">
            <label className="rq-field">
              <span className="rq-field-label">Latitude</span>
              <input
                type="number"
                inputMode="decimal"
                step="0.0001"
                min="-90"
                max="90"
                value={latitudeInput}
                onChange={(event) => setLatitudeInput(event.target.value)}
                placeholder="e.g. 15.1000"
              />
            </label>
            <label className="rq-field">
              <span className="rq-field-label">Longitude</span>
              <input
                type="number"
                inputMode="decimal"
                step="0.0001"
                min="-180"
                max="180"
                value={longitudeInput}
                onChange={(event) => setLongitudeInput(event.target.value)}
                placeholder="e.g. 80.5000"
              />
            </label>
            <button
              type="button"
              className="rq-button"
              onClick={handleApplyManual}
            >
              Load this point
            </button>
          </div>
          {formError ? (
            <p className="rq-intel-inline-error" role="alert">
              {formError}
            </p>
          ) : null}

          <div className="rq-weather-map">
            <SharedMap
              basemap="default"
              markers={markers}
              selectedId={selectedEventId}
              nearby={EMPTY_NEARBY}
              contextMarker={null}
              focus={focus}
              resetToken={0}
              aoi={null}
              aoiCommand={null}
              projection="mercator"
              initialCenter={
                target
                  ? ([target.longitude, target.latitude] as [number, number])
                  : [18, 8]
              }
              initialZoom={target ? 3.4 : 1.6}
              markerMinZoom={2}
              showBuiltinControls={true}
              incidents={[]}
              selectedIncidentId={null}
              riskZones={[]}
              onSelect={handleMapSelect}
              onSelectIncident={NOOP}
              onLocationPick={handleMapPick}
              onReady={NOOP}
              onFailure={NOOP}
              onViewport={handleViewport}
              onCursor={handleCursor}
              onAoiChange={NOOP}
              onAoiError={NOOP}
              onAoiModeChange={NOOP}
              onBasemapError={NOOP}
              ariaLabel="Weather target selection map"
            />
            <p className="rq-map-attribution">
              Basemap ©{" "}
              <a
                href="https://www.openstreetmap.org/copyright"
                target="_blank"
                rel="noopener noreferrer"
              >
                OpenStreetMap contributors
              </a>
              . Click a marker to use its coordinates; right-click (or
              long-press) to choose another point. The target point is not drawn
              as a forecast area.
            </p>
          </div>
          <div className="rq-weather-target-meta">
            <span>
              Cursor <span ref={cursorRef}>—</span>
            </span>
            {target ? (
              <span>
                Target <code>{weatherTargetPrecise(target)}</code>
              </span>
            ) : null}
          </div>
        </div>

        <div className="rq-panel rq-weather-context">
          <div className="rq-panel-head">
            <div>
              <h2>Weather context</h2>
              <p className="rq-panel-sub">
                Request scope: {target ? weatherTargetLabel(target) : "no point"}.
                Values are point model data.
              </p>
            </div>
            {context ? (
              <span
                className={`rq-intel-state is-${
                  context.status === "unavailable"
                    ? "bad"
                    : context.freshness === "stale"
                      ? "warn"
                      : "good"
                }`}
              >
                {weatherStatusLabel(context)}
              </span>
            ) : null}
          </div>

          {!target ? (
            <StatePanel
              kind="empty"
              title="Select a point to request weather"
              message="The page does not use a hidden default location for weather values. Choose an event point or enter coordinates."
            />
          ) : weather.state === "loading" || weather.state === "idle" ? (
            <StatePanel
              kind="loading"
              compact
              title="Loading weather context"
              message="The backend is requesting point model data from the configured provider."
            />
          ) : weather.state === "error" ? (
            <StatePanel
              kind="error"
              title="Weather request failed"
              message={weather.error ?? "The weather request did not complete."}
              detail="No weather values or forecast are substituted. Check the backend and provider configuration, then retry."
              action={
                <button
                  type="button"
                  className="rq-button"
                  disabled={weather.cooldownSeconds > 0}
                  onClick={weather.retry}
                >
                  {weather.cooldownSeconds > 0
                    ? `Retry in ${formatRetryDuration(weather.cooldownSeconds)}`
                    : "Retry weather request"}
                </button>
              }
            />
          ) : context ? (
            <>
              {(() => {
                const unavailable = describeWeatherUnavailable(
                  context,
                  weather.cooldownSeconds,
                );
                if (!unavailable) return null;
                return (
                  <StatePanel
                    kind={unavailable.isRateLimited ? "error" : "info"}
                    title={unavailable.title}
                    message={unavailable.message}
                    detail={unavailable.detail}
                    action={
                      <button
                        type="button"
                        className="rq-button"
                        disabled={weather.cooldownSeconds > 0}
                        onClick={weather.retry}
                      >
                        {weather.cooldownSeconds > 0
                          ? `Retry in ${formatRetryDuration(weather.cooldownSeconds)}`
                          : "Retry"}
                      </button>
                    }
                  />
                );
              })()}

              <section
                className="rq-detail-section"
                aria-label="Current conditions"
              >
                <h3>Current conditions</h3>
                <p className="rq-muted-note">
                  Provider current timestamp:{" "}
                  {currentTimestamp
                    ? formatTimestamp(currentTimestamp)
                    : "Not reported"}{" "}
                  · Retrieved{" "}
                  {formatTimestamp(context.retrieved_at)} (
                  {formatRelativeTime(context.retrieved_at, Date.now())}).
                </p>
                {currentRows.length > 0 ? (
                  <MetricGrid rows={currentRows} />
                ) : (
                  <p className="rq-muted-note">
                    The provider did not return current conditions. Nothing is
                    inferred from the forecast or from another point.
                  </p>
                )}
              </section>

              <section className="rq-detail-section" aria-label="Forecast">
                <h3>Available forecast window</h3>
                {forecastRows.length > 0 ? (
                  <>
                    <MetricGrid rows={forecastRows} />
                    <p className="rq-detail-footnote">
                      {context.forecast?.note ??
                        "Provider model forecast; not an observed measurement."}
                    </p>
                  </>
                ) : (
                  <StatePanel
                    kind="info"
                    compact
                    title="No forecast window returned"
                    message="The provider did not supply forecast values for this point. RESQNET does not generate, extend, or substitute a forecast."
                  />
                )}
              </section>

              <section
                className="rq-detail-section"
                aria-label="Weather freshness"
              >
                <h3>Freshness and cache</h3>
                <dl className="rq-kv">
                  <div>
                    <dt>Freshness</dt>
                    <dd>
                      {context.freshness}
                      <span className="rq-kv-sub">
                        {weatherFreshnessExplanation(context)}
                      </span>
                    </dd>
                  </div>
                  <div>
                    <dt>Stale after</dt>
                    <dd>{context.stale_after_minutes} minutes</dd>
                  </div>
                  <div>
                    <dt>Cache</dt>
                    <dd>{weatherCacheSummary(context)}</dd>
                  </div>
                  <div>
                    <dt>Response status</dt>
                    <dd>{weatherStatusLabel(context)}</dd>
                  </div>
                </dl>
              </section>

              <section className="rq-detail-section" aria-label="Weather source">
                <h3>Source and attribution</h3>
                <dl className="rq-kv">
                  <div>
                    <dt>Provider</dt>
                    <dd>
                      {providerIsHttps && providerUrl ? (
                        <a
                          href={providerUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                        >
                          {context.provenance.provider}
                          <Icon name="external" size={12} />
                        </a>
                      ) : (
                        context.provenance.provider
                      )}
                      <span className="rq-kv-sub">
                        Retrieval: {context.provenance.retrieval}
                        {context.provenance.is_demo
                          ? " · provider response marked demo"
                          : " · provider response marked live"}
                      </span>
                    </dd>
                  </div>
                  <div>
                    <dt>Attribution</dt>
                    <dd>{context.provenance.attribution}</dd>
                  </div>
                  <div>
                    <dt>Provider licence</dt>
                    <dd>{context.provenance.license}</dd>
                  </div>
                  <div>
                    <dt>Retrieved at</dt>
                    <dd>{formatTimestamp(context.retrieved_at)}</dd>
                  </div>
                </dl>
              </section>

              <section
                className="rq-detail-section"
                aria-label="Weather limitations"
              >
                <h3>Provider and model limitations</h3>
                <ul className="rq-intel-list">
                  {context.limitations.map((limitation) => (
                    <li key={limitation}>{limitation}</li>
                  ))}
                </ul>
              </section>
            </>
          ) : (
            <StatePanel
              kind="info"
              title="No weather response"
              message="The backend returned no weather context for this point."
            />
          )}
        </div>
      </section>

      <p className="rq-page-footnote">
        Weather context is informational. It does not confirm flooding, trigger
        alerts, dispatch responders, or change incident verification. Missing
        fields are shown as not reported, never as zero.
      </p>
    </div>
  );
}
