import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { describeApiError, useAppData } from "../data/AppDataContext";
import { useEventDetail } from "../data/useEventDetail";
import { isAbortError } from "../lib/api";
import { FRESHNESS_LABELS } from "../lib/format";
import {
  nearbyLoadedEvents,
  type NearbyLoadedEvent,
} from "../lib/mapSearch";
import {
  bboxParam,
  parseBounds,
  regionById,
  regionSummary,
  REGIONS,
  type GeoBounds,
} from "../lib/regions";
import type { DisasterEvent, EventFreshness } from "../lib/types";
import {
  buildMarkers,
  describeExcludedFreshness,
  facetCounts,
  filterEvents,
  summarizeFreshness,
  summarizeMapScope,
} from "../lib/viewModel";
import ConnectionPanel from "../components/ConnectionPanel";
import Icon from "../components/Icon";
import MapCanvas from "../components/MapCanvas";
import MapDetailPanel from "../components/MapDetailPanel";
import MapLayers from "../components/MapLayers";
import MapLegend from "../components/MapLegend";
import MapSearch from "../components/MapSearch";
import type { NearbyDisplayRow } from "../components/NearbyEvents";
import StatePanel from "../components/StatePanel";

const REGION_QUERY_LIMIT = 200;

type FreshnessFilter = EventFreshness | "all";

interface RegionScope {
  regionId: string;
  events: DisasterEvent[];
  total: number;
  truncated: boolean;
}

interface MapFocus {
  bounds: GeoBounds;
  token: number;
}

function freshnessLabel(value: FreshnessFilter): string {
  return value === "all" ? "All" : FRESHNESS_LABELS[value];
}

export default function MapPage({
  selectedEventId = null,
  onEventSelect = () => {},
}: {
  selectedEventId?: string | null;
  onEventSelect?: (eventId: string | null) => void;
}) {
  const data = useAppData();
  const [regionId, setRegionId] = useState("global");
  const [freshness, setFreshness] = useState<FreshnessFilter>("current");
  const [hazards, setHazards] = useState<string[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(selectedEventId);
  const [nearbyRadiusKm, setNearbyRadiusKm] = useState(100);
  const [searchNotice, setSearchNotice] = useState<string | null>(null);
  const [regionScope, setRegionScope] = useState<RegionScope | null>(null);
  const [scopeLoading, setScopeLoading] = useState(false);
  const [scopeError, setScopeError] = useState<string | null>(null);
  const [viewBounds, setViewBounds] = useState<GeoBounds | null>(null);
  const [tileError, setTileError] = useState(false);
  const [resetToken, setResetToken] = useState(0);
  const [focus, setFocus] = useState<MapFocus | null>(null);
  const detail = useEventDetail(selectedId);

  const selectEvent = useCallback(
    (eventId: string | null) => {
      setSelectedId(eventId);
      setSearchNotice(null);
      onEventSelect(eventId);
    },
    [onEventSelect],
  );

  // The hash query is the source of truth for the selected event. A shared
  // link may name a record outside the current region or freshness scope; the
  // detail request still resolves it, so the selection is not cleared here.
  useEffect(() => {
    setSelectedId(selectedEventId);
  }, [selectedEventId]);

  const abortRef = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      abortRef.current?.abort();
    },
    [],
  );

  const region = regionById(regionId);
  const hazardOptions = data.hazards?.hazards ?? [];

  const loadRegion = useCallback(
    (id: string) => {
      const definition = regionById(id);
      if (!definition.bbox) {
        return;
      }
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      setScopeLoading(true);
      setScopeError(null);
      setRegionScope(null);
      data.client
        .getList<DisasterEvent>("events", {
          query: { bbox: bboxParam(definition.bbox), limit: REGION_QUERY_LIMIT },
          signal: controller.signal,
        })
        .then((envelope) => {
          if (controller.signal.aborted) {
            return;
          }
          setRegionScope({
            regionId: id,
            events: envelope.data,
            total: envelope.meta.total,
            truncated: envelope.meta.total > envelope.data.length,
          });
        })
        .catch((error: unknown) => {
          if (isAbortError(error) || controller.signal.aborted) {
            return;
          }
          setScopeError(describeApiError(error));
        })
        .finally(() => {
          if (!controller.signal.aborted) {
            setScopeLoading(false);
          }
        });
    },
    [data.client],
  );

  const handleRegionSelect = useCallback(
    (id: string) => {
      const definition = regionById(id);
      selectEvent(null);
      setSearchNotice(null);
      setRegionId(id);
      if (!definition.bbox) {
        abortRef.current?.abort();
        setRegionScope(null);
        setScopeError(null);
        setScopeLoading(false);
        setFocus(null);
        setResetToken((token) => token + 1);
        return;
      }
      setFocus((current) => ({
        bounds: definition.bbox as GeoBounds,
        token: (current?.token ?? 0) + 1,
      }));
      setResetToken(0);
      loadRegion(id);
    },
    [loadRegion, selectEvent],
  );

  const resetToGlobal = useCallback(() => {
    abortRef.current?.abort();
    setSearchNotice(null);
    setRegionId("global");
    setRegionScope(null);
    setScopeError(null);
    setScopeLoading(false);
    selectEvent(null);
    setFocus(null);
    setResetToken((token) => token + 1);
  }, [selectEvent]);

  const handleViewportChange = useCallback((bbox: string) => {
    const parsed = parseBounds(bbox);
    if (parsed) {
      setViewBounds(parsed);
    }
  }, []);

  const toggleHazardLayer = useCallback((hazardId: string) => {
    setHazards((current) =>
      current.includes(hazardId)
        ? current.filter((entry) => entry !== hazardId)
        : [...current, hazardId],
    );
  }, []);

  const showAllHazardLayers = useCallback(() => {
    setHazards([]);
  }, []);

  const handleSearchRegion = useCallback(
    (id: string) => {
      handleRegionSelect(id);
      setSearchNotice(
        `Map moved to the ${regionById(id).label} shortcut envelope. Region shortcuts are documented rectangles, not political borders.`,
      );
    },
    [handleRegionSelect],
  );

  const handleSearchBounds = useCallback((bounds: GeoBounds, label: string) => {
    setFocus((current) => ({
      bounds,
      token: (current?.token ?? 0) + 1,
    }));
    setResetToken(0);
    setSearchNotice(
      `Fitted to the loaded records for “${label}”. This is not a gazetteer result and no new area was queried.`,
    );
  }, []);

  const handleSearchEvent = useCallback(
    (eventId: string) => {
      selectEvent(eventId);
      setSearchNotice(
        "Selected a loaded disaster event from search. The detail panel and map point refer to the same record.",
      );
    },
    [selectEvent],
  );

  const globalSnapshot = regionId === "global";
  const activeScope =
    !globalSnapshot && regionScope?.regionId === regionId ? regionScope : null;
  const scopedEvents = globalSnapshot ? data.events : (activeScope?.events ?? []);
  const scopeTotal = globalSnapshot
    ? data.eventsTotal
    : (activeScope?.total ?? 0);
  const scopeTruncated = globalSnapshot
    ? data.eventsTruncated
    : (activeScope?.truncated ?? false);

  const freshnessFiltered = useMemo(
    () => filterEvents(scopedEvents, { freshness }),
    [scopedEvents, freshness],
  );
  const filtered = useMemo(
    () => filterEvents(freshnessFiltered, { hazards }),
    [freshnessFiltered, hazards],
  );
  const markers = useMemo(() => buildMarkers(filtered), [filtered]);
  const scopeSummary = useMemo(
    () => summarizeMapScope(filtered, markers, viewBounds),
    [filtered, markers, viewBounds],
  );
  const facets = useMemo(
    () => facetCounts(scopedEvents, hazardOptions, { freshness, hazards }),
    [scopedEvents, hazardOptions, freshness, hazards],
  );
  const baseSummary = useMemo(
    () => summarizeFreshness(scopedEvents),
    [scopedEvents],
  );
  const excludedFreshness =
    freshness === "all" ? null : describeExcludedFreshness(baseSummary, freshness);
  const excludedByFreshness = scopedEvents.length - freshnessFiltered.length;
  const excludedByHazards = freshnessFiltered.length - filtered.length;
  const inView = scopeSummary.inViewport ?? 0;

  const selectedEvent =
    detail.event ?? scopedEvents.find((event) => event.id === selectedId) ?? null;

  // A shared link, or a nearby record hidden by the current filters, still
  // needs a visible point. It is drawn for context but is not counted as a
  // plotted/filtered record.
  const selectedContextMarker = useMemo(() => {
    if (!selectedEvent || !selectedId) {
      return null;
    }
    if (markers.some((marker) => marker.eventId === selectedId)) {
      return null;
    }
    return buildMarkers([selectedEvent])[0] ?? null;
  }, [markers, selectedEvent, selectedId]);

  const nearbyRecords = useMemo<NearbyLoadedEvent[]>(() => {
    if (!selectedEvent) {
      return [];
    }
    const latitude = selectedEvent.location.latitude;
    const longitude = selectedEvent.location.longitude;
    if (typeof latitude !== "number" || typeof longitude !== "number") {
      return [];
    }
    return nearbyLoadedEvents(
      scopedEvents,
      {
        id: selectedEvent.id,
        latitude,
        longitude,
      },
      nearbyRadiusKm,
      50,
    );
  }, [nearbyRadiusKm, scopedEvents, selectedEvent]);

  const nearbyRows = useMemo<NearbyDisplayRow[]>(() => {
    const plottedIds = new Set(markers.map((marker) => marker.eventId));
    return nearbyRecords.map((record) => ({
      ...record,
      plotted: plottedIds.has(record.event.id),
    }));
  }, [markers, nearbyRecords]);

  const nearbyMarkerDistances = useMemo(() => {
    const distances = new Map<string, number>();
    for (const row of nearbyRows) {
      if (row.plotted) {
        distances.set(row.event.id, row.distanceKm);
      }
    }
    return distances;
  }, [nearbyRows]);

  const legendMarkers = useMemo(() => {
    if (
      selectedContextMarker &&
      !markers.some((marker) => marker.eventId === selectedContextMarker.eventId)
    ) {
      return [...markers, selectedContextMarker];
    }
    return markers;
  }, [markers, selectedContextMarker]);

  const legendHazards = useMemo(
    () =>
      [...new Set(legendMarkers.map((marker) => marker.hazard))].map(
        (hazardId) => ({
          id: hazardId,
          label:
            hazardOptions.find((entry) => entry.id === hazardId)?.label ??
            hazardId.replaceAll("_", " "),
        }),
      ),
    [hazardOptions, legendMarkers],
  );

  const offline = data.connection === "offline";
  const initialLoading =
    data.eventsState === "loading" && data.events.length === 0;
  const failed = data.eventsState === "error" && data.events.length === 0;
  const busy = initialLoading || scopeLoading;

  if (offline || data.mode === "showcase") {
    return (
      <div className="rq-page rq-page--map">
        <header className="rq-page-head">
          <div>
            <p className="rq-eyebrow">MONITORING &amp; INTELLIGENCE</p>
            <h1>Global disaster map</h1>
            <p className="rq-lede">
              Provider event coordinates only. No affected-area polygons, cyclone
              tracks, or flood boundaries are drawn.
            </p>
          </div>
        </header>
        <ConnectionPanel
          mode={data.mode}
          connection={data.connection}
          detail={data.connectionDetail}
          onRetry={data.refresh}
        />
      </div>
    );
  }

  const layerLabel = (hazardId: string) =>
    hazardOptions.find((definition) => definition.id === hazardId)?.label ??
    hazardId.replaceAll("_", " ");
  const layerSummary =
    hazards.length === 0
      ? "All hazard layers"
      : hazards.map(layerLabel).join(", ");

  const freshnessOptions: Array<{ value: FreshnessFilter; count: number }> = [
    { value: "current", count: facets.freshness.current },
    { value: "stale", count: facets.freshness.stale },
    { value: "all", count: facets.freshness.total },
  ];

  const emptyTitle =
    scopedEvents.length === 0
      ? "No events returned for this scope"
      : "No events match these filters";
  const emptyMessage =
    scopedEvents.length === 0
      ? globalSnapshot
        ? "The backend returned no events in the loaded snapshot."
        : `${region.label} returned no events inside its documented bounding box.`
      : `${excludedByFreshness} record${
          excludedByFreshness === 1 ? " is" : "s are"
        } excluded by the ${freshnessLabel(freshness).toLowerCase()} freshness filter${
          hazards.length > 0
            ? ` and the ${layerSummary} layer selection`
            : ""
        }.`;

  return (
    <div className="rq-page rq-page--map">
      <header className="rq-page-head">
        <div>
          <p className="rq-eyebrow">MONITORING &amp; INTELLIGENCE</p>
          <h1>Global disaster map</h1>
          <p className="rq-lede">
            Every marker is a source-reported event point, not an affected-area
            footprint. Clusters count the records currently plotted.
          </p>
        </div>
        <div className="rq-page-scope">
          <Icon name="map" size={15} />
          <span>
            {region.label} · {markers.length} plotted · {filtered.length} matching
          </span>
        </div>
      </header>

      <section className="rq-map-page-shell" aria-label="Global disaster map workspace">
        <div className="rq-map-toolbar">
          <div
            className="rq-region-bar"
            role="group"
            aria-label="Map region shortcuts"
          >
            {REGIONS.map((definition) => (
              <button
                key={definition.id}
                type="button"
                className={`rq-region-button${
                  regionId === definition.id ? " is-active" : ""
                }`}
                aria-pressed={regionId === definition.id}
                title={definition.description}
                onClick={() => handleRegionSelect(definition.id)}
              >
                {definition.label}
              </button>
            ))}
          </div>
          <div className="rq-map-controls">
            <MapSearch
              events={scopedEvents}
              onSelectRegion={handleSearchRegion}
              onSelectBounds={handleSearchBounds}
              onSelectEvent={handleSearchEvent}
            />
            <button
              type="button"
              className="rq-button rq-button--ghost"
              onClick={resetToGlobal}
              disabled={regionId === "global"}
            >
              <Icon name="refresh" size={14} />
              Reset to world
            </button>
            <button
              type="button"
              className="rq-button rq-button--ghost"
              onClick={() => {
                if (globalSnapshot) {
                  data.refresh();
                } else {
                  loadRegion(regionId);
                }
              }}
              aria-label="Reload events in this scope"
            >
              <Icon name="refresh" size={14} />
              Reload scope
            </button>
          </div>
        </div>

        <div className="rq-map-filterbar">
          <div
            className="rq-freshness-group"
            role="group"
            aria-label="Freshness filter"
          >
            <span className="rq-filter-label">Freshness</span>
            {freshnessOptions.map((option) => (
              <button
                key={option.value}
                type="button"
                className={`rq-chip rq-chip--compact${
                  freshness === option.value ? " is-active" : ""
                }`}
                aria-pressed={freshness === option.value}
                onClick={() => setFreshness(option.value)}
              >
                {freshnessLabel(option.value)}
                <span className="rq-chip-count">{option.count}</span>
              </button>
            ))}
          </div>

          <MapLayers
            hazards={hazardOptions}
            counts={facets.hazards}
            active={hazards}
            onToggle={toggleHazardLayer}
            onShowAll={showAllHazardLayers}
          />
        </div>

        <div className="rq-map-scope-line" role="status" aria-live="polite">
          <span className="rq-map-scope-label">
            <Icon name="pin" size={13} />
            {region.label}
          </span>
          <span className="rq-map-scope-bounds">{regionSummary(region)}</span>
          <span>
            {filtered.length} of {scopedEvents.length} loaded record
            {scopedEvents.length === 1 ? "" : "s"} match · {inView} in view
          </span>
          {scopeTruncated ? (
            <span className="rq-map-scope-warn">
              Loaded {scopedEvents.length} of {scopeTotal} records in scope
              (page limit)
            </span>
          ) : (
            <span>{scopeTotal} record{scopeTotal === 1 ? "" : "s"} in scope</span>
          )}
          {freshness !== "all" && excludedFreshness && excludedFreshness.total > 0 ? (
            <span className="rq-map-scope-warn">
              {excludedFreshness.description} record
              {excludedFreshness.total === 1 ? " is" : "s are"} excluded by the{" "}
              {freshnessLabel(freshness).toLowerCase()} filter. Choose All to
              include them
              {excludedFreshness.includesStale
                ? "; staleness is historical, not evidence of inactivity"
                : ""}
              .
            </span>
          ) : null}
          <span className="rq-map-scope-layers">
            <Icon name="layers" size={12} />
            {layerSummary}
          </span>
          {excludedByHazards > 0 ? (
            <span className="rq-map-scope-warn">
              {excludedByHazards} record
              {excludedByHazards === 1 ? " is" : "s are"} outside the selected
              hazard layer{excludedByHazards === 1 ? "" : "s"}.
            </span>
          ) : null}
          {selectedContextMarker ? (
            <span className="rq-map-scope-warn">
              The selected event is outside the current filters. Its point is
              shown for context and is not counted as plotted.
            </span>
          ) : null}
          {searchNotice ? (
            <span className="rq-map-search-notice">{searchNotice}</span>
          ) : null}
        </div>

        <div
          className={`rq-map-stage${selectedId && !failed ? " has-detail" : ""}`}
        >
          {tileError ? (
            <div className="rq-map-banner" role="alert">
              <Icon name="alert" size={14} />
              <span>
                Map tiles could not be loaded. Event markers and the detail
                panel remain available.
              </span>
              <button
                type="button"
                className="rq-text-button"
                onClick={() => setTileError(false)}
              >
                Dismiss
              </button>
            </div>
          ) : null}

          {scopeError ? (
            <div className="rq-map-banner rq-map-banner--warn" role="alert">
              <Icon name="alert" size={14} />
              <span>
                {region.label} scope query failed: {scopeError}. No regional
                markers are shown until a retry succeeds.
              </span>
              <button
                type="button"
                className="rq-text-button"
                onClick={() => loadRegion(regionId)}
              >
                Retry
              </button>
            </div>
          ) : null}

          {busy && !failed ? (
            <div className="rq-map-busy" role="status">
              <span className="rq-spinner" />
              {initialLoading ? "Loading event snapshot" : `Loading ${region.label} scope`}
            </div>
          ) : null}

          {failed ? (
            <StatePanel
              kind="error"
              title="The map data could not be loaded"
              message={data.eventsError ?? "The event list request failed."}
              detail="No markers are fabricated. The map is hidden until data is available."
              action={
                <button type="button" className="rq-button" onClick={data.refresh}>
                  Retry data load
                </button>
              }
            />
          ) : (
            <>
              <MapCanvas
                markers={markers}
                selectedId={selectedId}
                nearby={nearbyMarkerDistances}
                contextMarker={selectedContextMarker}
                onSelect={selectEvent}
                onViewportChange={handleViewportChange}
                onTileError={() => setTileError(true)}
                onTilesLoaded={() => setTileError(false)}
                resetToken={resetToken}
                focus={focus}
                ariaLabel={`Disaster event map, ${region.label} scope`}
              />

              <div className="rq-map-overlay">
                <div className="rq-map-stats">
                  <span className="rq-map-stat">
                    <strong>{markers.length}</strong>
                    <span>plotted</span>
                  </span>
                  <span className="rq-map-stat">
                    <strong>{inView}</strong>
                    <span>in view</span>
                  </span>
                  <span className="rq-map-stat">
                    <strong>{filtered.length}</strong>
                    <span>matching</span>
                  </span>
                  <span className="rq-map-stat">
                    <strong>{scopeSummary.unmapped}</strong>
                    <span>unplottable</span>
                  </span>
                  <span className="rq-map-stat">
                    <strong>{scopeTotal}</strong>
                    <span>in scope</span>
                  </span>
                  {scopeSummary.hidden > 0 ? (
                    <span className="rq-map-stat">
                      <strong>{scopeSummary.hidden}</strong>
                      <span>over display cap</span>
                    </span>
                  ) : null}
                  {selectedContextMarker ? (
                    <span className="rq-map-stat">
                      <strong>1</strong>
                      <span>selected context</span>
                    </span>
                  ) : null}
                </div>
              </div>

              <MapLegend hazards={legendHazards} />

              {markers.length === 0 && !selectedContextMarker && !busy ? (
                <div className="rq-map-empty">
                  <StatePanel
                    kind="empty"
                    compact
                    title={
                      filtered.length === 0 && scopedEvents.length > 0
                        ? emptyTitle
                        : filtered.length > 0
                          ? "Matching events cannot be plotted"
                          : "No mappable events in this scope"
                    }
                    message={
                      filtered.length === 0 && scopedEvents.length > 0
                        ? emptyMessage
                        : filtered.length > 0
                          ? "The matching records have no usable coordinates in the provider payload."
                          : globalSnapshot
                            ? "No events were returned in the loaded snapshot."
                            : `${region.label} returned no events inside its documented bounding box.`
                    }
                    detail="Events without coordinates are counted, never plotted with invented positions."
                    action={
                      <div className="rq-inline-actions">
                        {freshness !== "all" ? (
                          <button
                            type="button"
                            className="rq-button rq-button--ghost"
                            onClick={() => setFreshness("all")}
                          >
                            Show all freshness
                          </button>
                        ) : null}
                        {hazards.length > 0 ? (
                          <button
                            type="button"
                            className="rq-button rq-button--ghost"
                            onClick={showAllHazardLayers}
                          >
                            Show all hazard layers
                          </button>
                        ) : null}
                        {regionId !== "global" ? (
                          <button
                            type="button"
                            className="rq-button rq-button--ghost"
                            onClick={resetToGlobal}
                          >
                            Reset to world
                          </button>
                        ) : null}
                      </div>
                    }
                  />
                </div>
              ) : null}

              {selectedId ? (
                <MapDetailPanel
                  selectedEventId={selectedId}
                  event={selectedEvent}
                  detailState={detail.state}
                  detailError={detail.error}
                  onRetry={detail.retry}
                  onClose={() => selectEvent(null)}
                  nearbyRows={nearbyRows}
                  nearbyRadiusKm={nearbyRadiusKm}
                  onNearbyRadiusChange={setNearbyRadiusKm}
                  onNearbySelect={(eventId) => {
                    selectEvent(eventId);
                    setSearchNotice(
                      "Selected a nearby loaded record. It is shown for context if the current filters hide it.",
                    );
                  }}
                />
              ) : null}
            </>
          )}
        </div>

        <div className="rq-map-foot">
          <span>
            Map tiles © OpenStreetMap contributors, available under the Open
            Database Licence. Event data © GDACS, NASA EONET, and USGS as
            attributed in each record.
          </span>
          <span>
            Regional shortcuts filter by documented bounding rectangles, not
            political borders. Bounds do not cross the antimeridian, and records
            without coordinates cannot be returned by a bounding-box query or
            plotted; those exclusions are counted above, never hidden.
          </span>
          <span>
            Loaded scope: {baseSummary.current} current · {baseSummary.stale}{" "}
            stale · {baseSummary.unknown} unknown of {scopedEvents.length}
            {scopedEvents.length === 1 ? " record" : " records"}. Stale records
            are historical, not evidence of inactivity.
          </span>
          <span>
            Location search and nearby lists use only records already loaded in
            this scope — no external geocoder, routing service, or completeness
            guarantee. Hazard layers filter hazard categories; provider severity
            is a separate source label, never a RESQNET risk score.
          </span>
        </div>
      </section>
    </div>
  );
}
