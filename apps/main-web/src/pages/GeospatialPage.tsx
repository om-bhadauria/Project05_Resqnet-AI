import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import "../styles/geospatial.css";
import { describeApiError, useAppData } from "../data/AppDataContext";
import { useEventDetail } from "../data/useEventDetail";
import { isAbortError } from "../lib/api";
import { FRESHNESS_LABELS } from "../lib/format";
import {
  AOI_SCOPE_NOTE,
  BASEMAPS,
  basemapById,
  formatAoiArea,
  formatBounds,
  formatCoordinatePair,
  formatZoomLevel,
  summarizeAoi,
  workspaceStateFromQuery,
  type AoiGeometry,
  type BasemapId,
  type WorkspaceState,
} from "../lib/geospatial";
import {
  nearbyLoadedEvents,
  type NearbyLoadedEvent,
} from "../lib/mapSearch";
import {
  bboxParam,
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
import { describeConnection } from "../lib/showcase";
import ConnectionPanel from "../components/ConnectionPanel";
import { SharedMap, type AoiCommand, type DrawingMode, type GeospatialViewport } from "@resqnet/web-geospatial";
import Icon from "../components/Icon";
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

function ToolGlyph({
  kind,
}: {
  kind: "rectangle" | "polygon" | "select";
}) {
  if (kind === "rectangle") {
    return (
      <svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true">
        <rect
          x="3.5"
          y="6"
          width="17"
          height="12"
          rx="1"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
        />
      </svg>
    );
  }
  if (kind === "polygon") {
    return (
      <svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true">
        <path
          d="m5 17.5-2-8 7.5-4.5 7 3.5 2.5 7.5-8 3.5-7-2Z"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinejoin="round"
        />
      </svg>
    );
  }
  return (
    <svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true">
      <path
        d="m5 3 6.5 17 2.6-6.9L21 10 5 3Z"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function attributionLinks(basemap: BasemapId) {
  if (basemap === "satellite") {
    return (
      <a
        href="https://earthdata.nasa.gov/gibs"
        target="_blank"
        rel="noopener noreferrer"
      >
        NASA GIBS imagery
      </a>
    );
  }
  return (
    <>
      <a
        href="https://www.openstreetmap.org/copyright"
        target="_blank"
        rel="noopener noreferrer"
      >
        OSM licence
      </a>
      {basemap === "terrain" ? (
        <a
          href="https://registry.opendata.aws/terrain-tiles/"
          target="_blank"
          rel="noopener noreferrer"
        >
          AWS Terrain Tiles
        </a>
      ) : null}
    </>
  );
}

export default function GeospatialPage({
  query,
  selectedEventId,
  onEventSelect,
  onWorkspaceState,
  onNavigate,
  variant = "global",
}: {
  query: URLSearchParams;
  selectedEventId: string | null;
  onEventSelect: (eventId: string | null) => void;
  onWorkspaceState: (patch: Partial<WorkspaceState>) => void;
  onNavigate: (path: string) => void;
  /** `/map` is the primary advanced map; `/geospatial` is a compatibility alias. */
  variant?: "global" | "legacy";
}) {
  const data = useAppData();
  const { basemap, panel } = workspaceStateFromQuery(query);
  const activeBasemap = basemapById(basemap);
  const legacy = variant === "legacy";
  const workspaceTitle = legacy
    ? "Reference map workspace"
    : "Global disaster map";
  const workspaceEyebrow = legacy
    ? "GEOSPATIAL WORKSPACE · B1 COMPATIBILITY"
    : "GLOBAL DISASTER MAP · ADVANCED EXPLORATION";

  const [regionId, setRegionId] = useState("global");
  const [freshness, setFreshness] = useState<FreshnessFilter>("current");
  const [hazards, setHazards] = useState<string[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(selectedEventId);
  const [nearbyRadiusKm, setNearbyRadiusKm] = useState(100);
  const [searchNotice, setSearchNotice] = useState<string | null>(null);
  const [regionScope, setRegionScope] = useState<RegionScope | null>(null);
  const [scopeLoading, setScopeLoading] = useState(false);
  const [scopeError, setScopeError] = useState<string | null>(null);
  const [viewport, setViewport] = useState<GeospatialViewport | null>(null);
  const [basemapError, setBasemapError] = useState(false);
  const [resetToken, setResetToken] = useState(0);
  const [focus, setFocus] = useState<MapFocus | null>(null);
  const [aoi, setAoi] = useState<AoiGeometry | null>(null);
  const [aoiError, setAoiError] = useState<string | null>(null);
  const [drawingMode, setDrawingMode] = useState<DrawingMode>("select");
  const [aoiCommand, setAoiCommand] = useState<AoiCommand | null>(null);
  const commandToken = useRef(0);
  const cursorRef = useRef<HTMLSpanElement | null>(null);
  const detail = useEventDetail(selectedId);

  const selectEvent = useCallback(
    (eventId: string | null) => {
      setSelectedId(eventId);
      setSearchNotice(null);
      onEventSelect(eventId);
    },
    [onEventSelect],
  );

  const openPanel = useCallback(() => {
    if (panel === "closed") {
      onWorkspaceState({ panel: "open" });
    }
  }, [onWorkspaceState, panel]);

  const handleMapSelect = useCallback(
    (eventId: string) => {
      selectEvent(eventId);
      openPanel();
    },
    [openPanel, selectEvent],
  );

  useEffect(() => {
    setSelectedId(selectedEventId);
  }, [selectedEventId]);

  useEffect(() => {
    setBasemapError(false);
  }, [basemap]);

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

  const handleViewport = useCallback((next: GeospatialViewport) => {
    setViewport(next);
  }, []);

  const handleCursor = useCallback(
    (position: { latitude: number; longitude: number } | null) => {
      const element = cursorRef.current;
      if (!element) {
        return;
      }
      element.textContent = position
        ? formatCoordinatePair(position.latitude, position.longitude)
        : "—";
    },
    [],
  );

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
      openPanel();
      setSearchNotice(
        "Selected a loaded disaster event from search. The detail panel and map point refer to the same record.",
      );
    },
    [openPanel, selectEvent],
  );

  const pushAoiCommand = useCallback(
    (kind: AoiCommand["kind"]) => {
      commandToken.current += 1;
      setAoiCommand({ kind, token: commandToken.current });
    },
    [],
  );

  const startAoi = useCallback(
    (shape: "rectangle" | "polygon") => {
      setAoiError(null);
      setDrawingMode(shape);
      pushAoiCommand(shape);
    },
    [pushAoiCommand],
  );

  const editAoi = useCallback(() => {
    setAoiError(null);
    pushAoiCommand("edit");
  }, [pushAoiCommand]);

  const clearAoi = useCallback(() => {
    setAoiError(null);
    setAoi(null);
    setDrawingMode("select");
    pushAoiCommand("clear");
  }, [pushAoiCommand]);

  const handleAoiChange = useCallback((next: AoiGeometry | null) => {
    setAoi(next);
  }, []);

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
    () => summarizeMapScope(filtered, markers, viewport?.bounds ?? null),
    [filtered, markers, viewport],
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
  const aoiSummary = useMemo(
    () => (aoi ? summarizeAoi(aoi) : null),
    [aoi],
  );

  const selectedEvent =
    detail.event ?? scopedEvents.find((event) => event.id === selectedId) ?? null;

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
      { id: selectedEvent.id, latitude, longitude },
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
  const connection = describeConnection(
    data.mode === "showcase" ? "offline" : data.connection,
    data.connectionDetail,
  );

  if (offline || data.mode === "showcase") {
    return (
      <div className="rq-geo-workspace">
        <header className="rq-geo-topbar">
          <div className="rq-geo-brand-group">
            <a
              className="rq-geo-brand"
              href="#/overview"
              onClick={(event) => {
                event.preventDefault();
                onNavigate("/overview");
              }}
            >
              <span className="rq-geo-brand-mark" aria-hidden="true">
                RQ
              </span>
              <span className="rq-geo-brand-text">RESQNET-AI</span>
            </a>
            <span className="rq-geo-brand-rule" aria-hidden="true" />
            <div className="rq-geo-title">
              <p className="rq-geo-eyebrow">{workspaceEyebrow}</p>
              <h1>{workspaceTitle} · offline</h1>
            </div>
          </div>
          <div className="rq-geo-top-actions">
            <span className={`rq-geo-connection is-${connection.tone}`}>
              <span className="rq-geo-connection-dot" aria-hidden="true" />
              {connection.label}
            </span>
            <a
              className="rq-geo-top-link"
              href="#/overview"
              onClick={(event) => {
                event.preventDefault();
                onNavigate("/overview");
              }}
            >
              <Icon name="overview" size={13} />
              Globe view
            </a>
          </div>
        </header>
        <main className="rq-geo-offline" id="rq-geo-main" tabIndex={-1}>
          <ConnectionPanel
            mode={data.mode}
            connection={data.connection}
            detail={data.connectionDetail}
            onRetry={data.refresh}
          />
          <p className="rq-geo-offline-note">
            No MapLibre canvas, basemap tiles, markers, or area-of-interest
            geometry are initialized while the map is offline. The immersive
            Overview and recorded-event pages remain available and use the same
            connection state.
          </p>
        </main>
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
    <div
      className="rq-geo-workspace"
      data-panel={panel}
      data-basemap={basemap}
    >
      <a className="rq-skip-link" href="#rq-geo-main">
        Skip to map workspace
      </a>

      <header className="rq-geo-topbar">
        <div className="rq-geo-brand-group">
          <a
            className="rq-geo-brand"
            href="#/overview"
            onClick={(event) => {
              event.preventDefault();
              onNavigate("/overview");
            }}
          >
            <span className="rq-geo-brand-mark" aria-hidden="true">
              RQ
            </span>
            <span className="rq-geo-brand-text">RESQNET-AI</span>
          </a>
          <span className="rq-geo-brand-rule" aria-hidden="true" />
          <div className="rq-geo-title">
            <p className="rq-geo-eyebrow">{workspaceEyebrow}</p>
            <h1>{workspaceTitle}</h1>
          </div>
        </div>

        <div className="rq-geo-telemetry" aria-label="Map telemetry">
          <span className="rq-geo-telemetry-item">
            <span className="rq-geo-telemetry-label">Cursor</span>
            <span className="rq-geo-telemetry-value" ref={cursorRef}>
              —
            </span>
          </span>
          <span className="rq-geo-telemetry-item">
            <span className="rq-geo-telemetry-label">Zoom</span>
            <span className="rq-geo-telemetry-value">
              {viewport ? formatZoomLevel(viewport.zoom) : "z —"}
            </span>
          </span>
          <span className="rq-geo-telemetry-item">
            <span className="rq-geo-telemetry-label">Plotted</span>
            <span className="rq-geo-telemetry-value">
              {failed ? "—" : markers.length}
            </span>
          </span>
          <span className="rq-geo-telemetry-item is-secondary">
            <span className="rq-geo-telemetry-label">Matching</span>
            <span className="rq-geo-telemetry-value">
              {failed ? "—" : filtered.length}
            </span>
          </span>
        </div>

        <div className="rq-geo-top-actions">
          <span
            className={`rq-geo-connection is-${connection.tone}`}
            title={connection.detail}
          >
            <span className="rq-geo-connection-dot" aria-hidden="true" />
            {connection.label}
          </span>
          <a
            className="rq-geo-top-link"
            href="#/overview"
            onClick={(event) => {
              event.preventDefault();
              onNavigate("/overview");
            }}
          >
            <Icon name="overview" size={13} />
            Globe view
          </a>
          <button
            type="button"
            className="rq-geo-panel-toggle"
            aria-pressed={panel === "open"}
            aria-controls="rq-geo-panel"
            onClick={() =>
              onWorkspaceState({
                panel: panel === "open" ? "closed" : "open",
              })
            }
          >
            <Icon name="layers" size={14} />
            {panel === "open" ? "Hide panel" : "Show panel"}
          </button>
        </div>
      </header>

      <main className="rq-geo-main" id="rq-geo-main" tabIndex={-1}>
        <nav className="rq-geo-rail" aria-label="Geospatial tools">
          <div className="rq-geo-rail-group" role="group" aria-label="Basemap">
            <span className="rq-geo-rail-label">Basemap</span>
            {BASEMAPS.map((definition) => (
              <button
                key={definition.id}
                type="button"
                className={`rq-geo-tool${
                  basemap === definition.id ? " is-active" : ""
                }`}
                aria-pressed={basemap === definition.id}
                title={`${definition.label} — ${definition.summary}. ${definition.imageryNote}`}
                onClick={() => onWorkspaceState({ basemap: definition.id })}
              >
                <Icon
                  name={
                    definition.id === "satellite"
                      ? "satellite"
                      : definition.id === "terrain"
                        ? "layers"
                        : "map"
                  }
                  size={17}
                />
                <span>{definition.label}</span>
              </button>
            ))}
          </div>

          <span className="rq-geo-rail-separator" aria-hidden="true" />

          <div className="rq-geo-rail-group" role="group" aria-label="Area of interest">
            <span className="rq-geo-rail-label">Area</span>
            <button
              type="button"
              className={`rq-geo-tool${
                drawingMode === "rectangle" ? " is-active" : ""
              }`}
              aria-pressed={drawingMode === "rectangle"}
              title="Draw an area-of-interest rectangle. The area is browser-session context only."
              onClick={() => startAoi("rectangle")}
            >
              <ToolGlyph kind="rectangle" />
              <span>Rectangle</span>
            </button>
            <button
              type="button"
              className={`rq-geo-tool${
                drawingMode === "polygon" ? " is-active" : ""
              }`}
              aria-pressed={drawingMode === "polygon"}
              title="Draw an area-of-interest polygon. The area is browser-session context only."
              onClick={() => startAoi("polygon")}
            >
              <ToolGlyph kind="polygon" />
              <span>Polygon</span>
            </button>
            <button
              type="button"
              className="rq-geo-tool"
              disabled={!aoi}
              title={
                aoi
                  ? aoi.shape === "rectangle"
                    ? "Select the drawn rectangle and drag it to move it."
                    : "Select the drawn polygon. Drag corners or midpoint handles to reshape it."
                  : "Draw an area before editing it."
              }
              onClick={editAoi}
            >
              <ToolGlyph kind="select" />
              <span>Edit</span>
            </button>
            <button
              type="button"
              className="rq-geo-tool"
              disabled={!aoi}
              title={aoi ? "Clear the drawn area." : "No area is drawn."}
              onClick={clearAoi}
            >
              <Icon name="close" size={16} />
              <span>Clear</span>
            </button>
          </div>

          <span className="rq-geo-rail-separator" aria-hidden="true" />

          <div className="rq-geo-rail-group" role="group" aria-label="Map view">
            <button
              type="button"
              className="rq-geo-tool"
              title="Fit the map back to the world view."
              onClick={resetToGlobal}
            >
              <Icon name="refresh" size={16} />
              <span>World</span>
            </button>
          </div>
        </nav>

        <div className="rq-geo-map-region">
          <div className="rq-geo-banners">
            {basemapError ? (
              <div className="rq-geo-banner" role="alert">
                <Icon name="alert" size={14} />
                <span>
                  {activeBasemap.label} basemap tiles could not be loaded. Event
                  points remain available and no substitute imagery is shown.
                </span>
                <button
                  type="button"
                  className="rq-text-button"
                  onClick={() => setBasemapError(false)}
                >
                  Dismiss
                </button>
              </div>
            ) : null}

            {scopeError ? (
              <div className="rq-geo-banner is-warn" role="alert">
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

            {aoiError ? (
              <div className="rq-geo-banner is-warn" role="alert">
                <Icon name="alert" size={14} />
                <span>{aoiError} No invalid area is kept.</span>
                <button
                  type="button"
                  className="rq-text-button"
                  onClick={() => setAoiError(null)}
                >
                  Dismiss
                </button>
              </div>
            ) : null}
          </div>

          {failed ? (
            <div className="rq-geo-state">
              <StatePanel
                kind="error"
                title="The map data could not be loaded"
                message={data.eventsError ?? "The event list request failed."}
                detail="No markers are fabricated and the MapLibre canvas is not started. Retry the backend load, then the workspace will initialize."
                action={
                  <button type="button" className="rq-button" onClick={data.refresh}>
                    Retry data load
                  </button>
                }
              />
            </div>
          ) : (
            <>
              <SharedMap
                basemap={basemap}
                markers={markers}
                selectedId={selectedId}
                nearby={nearbyMarkerDistances}
                contextMarker={selectedContextMarker}
                focus={focus}
                resetToken={resetToken}
                aoi={aoi}
                aoiCommand={aoiCommand}
                projection="mercator"
                markerMinZoom={0}
                showBuiltinControls={true}
                incidents={[]}
                selectedIncidentId={null}
                riskZones={[]}
                onSelect={handleMapSelect}
                onSelectIncident={() => {}}
                onLocationPick={() => {}}
                onReady={() => {}}
                onFailure={() => {}}
                onViewport={handleViewport}
                onCursor={handleCursor}
                onAoiChange={handleAoiChange}
                onAoiError={setAoiError}
                onAoiModeChange={setDrawingMode}
                onBasemapError={() => setBasemapError(true)}
                ariaLabel={`${workspaceTitle}, ${region.label} scope, ${activeBasemap.label} basemap`}
              />

              {busy ? (
                <div className="rq-geo-busy" role="status">
                  <span className="rq-spinner" />
                  {initialLoading
                    ? "Loading event snapshot"
                    : `Loading ${region.label} scope`}
                </div>
              ) : null}

              <div className="rq-geo-map-meta">
                <span className="rq-geo-imagery-note" title={activeBasemap.imageryNote}>
                  {activeBasemap.imageryNote}
                </span>
                <span className="rq-geo-attribution">
                  {activeBasemap.attribution} · {attributionLinks(basemap)}
                </span>
              </div>

              {markers.length === 0 && !selectedContextMarker && !busy ? (
                <div className="rq-geo-empty">
                  <StatePanel
                    kind="empty"
                    compact
                    title={
                      filtered.length === 0 && scopedEvents.length > 0
                        ? "No events match these filters"
                        : filtered.length > 0
                          ? "Matching events cannot be plotted"
                          : "No mappable events in this scope"
                    }
                    message={emptyMessage}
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
                      </div>
                    }
                  />
                </div>
              ) : null}
            </>
          )}
        </div>

        {panel === "open" ? (
          <aside className="rq-geo-panel" id="rq-geo-panel" aria-label="Intelligence panel">
            <header className="rq-geo-panel-head">
              <div>
                <p className="rq-geo-panel-eyebrow">INTELLIGENCE PANEL</p>
                <h2>Loaded records and reference context</h2>
              </div>
              <button
                type="button"
                className="rq-icon-button"
                aria-label="Close intelligence panel"
                onClick={() => onWorkspaceState({ panel: "closed" })}
              >
                <Icon name="close" size={15} />
              </button>
            </header>

            <div className="rq-geo-panel-scroll">
              <section className="rq-geo-panel-section" aria-label="Map scope">
                {failed ? (
                  <p className="rq-geo-panel-note is-warn">
                    The event snapshot could not be loaded, so plotted, matching,
                    and scope counts are unavailable. No sample counts are shown.
                    Retry from the map message.
                  </p>
                ) : (
                  <>
                    <div className="rq-geo-stats">
                      <span className="rq-geo-stat">
                        <strong>{markers.length}</strong>
                        <span>plotted</span>
                      </span>
                      <span className="rq-geo-stat">
                        <strong>{inView}</strong>
                        <span>in view</span>
                      </span>
                      <span className="rq-geo-stat">
                        <strong>{filtered.length}</strong>
                        <span>matching</span>
                      </span>
                      <span className="rq-geo-stat">
                        <strong>{scopeSummary.unmapped}</strong>
                        <span>unplottable</span>
                      </span>
                      <span className="rq-geo-stat">
                        <strong>{scopeTotal}</strong>
                        <span>in scope</span>
                      </span>
                    </div>
                    <p className="rq-geo-scope-line">
                      <Icon name="pin" size={12} />
                      <strong>{region.label}</strong> · {regionSummary(region)}
                    </p>
                    <p className="rq-geo-panel-note">
                      {filtered.length} of {scopedEvents.length} loaded record
                      {scopedEvents.length === 1 ? "" : "s"} match · {inView} in
                      view
                      {scopeTruncated
                        ? ` · loaded ${scopedEvents.length} of ${scopeTotal} in scope (page limit)`
                        : ` · ${scopeTotal} in scope`}
                      . Loaded scope: {baseSummary.current} current ·{" "}
                      {baseSummary.stale} stale · {baseSummary.unknown} unknown.
                    </p>
                    {freshness !== "all" &&
                    excludedFreshness &&
                    excludedFreshness.total > 0 ? (
                      <p className="rq-geo-panel-note is-warn">
                        {excludedFreshness.description} record
                        {excludedFreshness.total === 1 ? " is" : "s are"}{" "}
                        excluded by the {freshnessLabel(freshness).toLowerCase()}{" "}
                        filter. Choose All to include them
                        {excludedFreshness.includesStale
                          ? "; staleness is historical, not evidence of inactivity"
                          : ""}
                        .
                      </p>
                    ) : null}
                    {excludedByHazards > 0 ? (
                      <p className="rq-geo-panel-note is-warn">
                        {excludedByHazards} record
                        {excludedByHazards === 1 ? " is" : "s are"} outside the
                        selected hazard layer{excludedByHazards === 1 ? "" : "s"}.
                      </p>
                    ) : null}
                    {selectedContextMarker ? (
                      <p className="rq-geo-panel-note is-warn">
                        The selected event is outside the current filters. Its
                        point is shown for context and is not counted as plotted.
                      </p>
                    ) : null}
                    {searchNotice ? (
                      <p className="rq-geo-panel-note is-info">{searchNotice}</p>
                    ) : null}
                  </>
                )}
              </section>

              <section className="rq-geo-panel-section" aria-label="Active basemap">
                <h3>Basemap</h3>
                <p className="rq-geo-panel-strong">
                  {activeBasemap.label} · {activeBasemap.provider}
                </p>
                <p className="rq-geo-panel-note">
                  {activeBasemap.summary}. Keyless reference tiles, native detail
                  to z{activeBasemap.maxNativeZoom}. Zooming beyond native detail
                  stretches the reference image; it does not reveal more detail.
                </p>
                <p className="rq-geo-panel-note is-warn">
                  {activeBasemap.imageryNote}
                </p>
                <p className="rq-geo-panel-note">
                  MapTiler Satellite is not integrated in B1: no API key is
                  configured and its pricing, licensing, attribution, and usage
                  limits have not been approved for this build.
                </p>
              </section>

              <section className="rq-geo-panel-section" aria-label="Area of interest">
                <h3>Area of interest</h3>
                {aoi && aoiSummary ? (
                  <>
                    <dl className="rq-geo-aoi">
                      <div>
                        <dt>Shape</dt>
                        <dd>
                          {aoiSummary.shape === "rectangle"
                            ? "Rectangle"
                            : "Polygon"}
                        </dd>
                      </div>
                      <div>
                        <dt>Area</dt>
                        <dd>{formatAoiArea(aoiSummary.areaKm2)}</dd>
                      </div>
                      <div>
                        <dt>Corners</dt>
                        <dd>{aoiSummary.vertexCount}</dd>
                      </div>
                      <div>
                        <dt>Bounds</dt>
                        <dd>{formatBounds(aoiSummary.bounds)}</dd>
                      </div>
                      <div>
                        <dt>Centre</dt>
                        <dd>
                          {formatCoordinatePair(
                            aoiSummary.center[1],
                            aoiSummary.center[0],
                          )}
                        </dd>
                      </div>
                    </dl>
                    <div className="rq-geo-aoi-actions">
                      <button
                        type="button"
                        className="rq-button rq-button--ghost"
                        onClick={editAoi}
                      >
                        {aoi.shape === "rectangle"
                          ? "Move area"
                          : "Edit corners"}
                      </button>
                      <button
                        type="button"
                        className="rq-button rq-button--ghost"
                        onClick={clearAoi}
                      >
                        Clear area
                      </button>
                    </div>
                  </>
                ) : (
                  <p className="rq-geo-panel-note">
                    No area drawn. Use Rectangle or Polygon in the left toolbar.
                    A drawn area stays in this browser session and is never sent
                    to the backend in B1.
                  </p>
                )}
                <p className="rq-geo-panel-note is-warn">{AOI_SCOPE_NOTE}</p>
              </section>

              <section className="rq-geo-panel-section" aria-label="Hazard layers">
                <h3>Hazard layers</h3>
                <MapLayers
                  hazards={hazardOptions}
                  counts={facets.hazards}
                  active={hazards}
                  onToggle={toggleHazardLayer}
                  onShowAll={showAllHazardLayers}
                />
              </section>

              <section className="rq-geo-panel-section" aria-label="Legend">
                <h3>Legend</h3>
                <MapLegend
                  hazards={legendHazards}
                  keyboardNote="Keyboard: focus the map canvas and use the arrow keys to pan; select events from map search. Canvas markers are not individually tabbable in B1."
                />
              </section>

              <section className="rq-geo-panel-section" aria-label="Selected event">
                <h3>Selected event</h3>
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
                ) : (
                  <StatePanel
                    kind="empty"
                    compact
                    title="No event selected"
                    message="Select a plotted event on the map or a loaded event from map search. Detail, nearby loaded records, and shareable links appear here."
                    detail="The panel never substitutes a sample event or inferred location."
                  />
                )}
              </section>

              <footer className="rq-geo-panel-foot">
                <p>
                  The workspace renders reference basemaps and provider event
                  points only. It does not detect floods, draw hazard footprints,
                  score confidence, or predict risk in B1.
                </p>
                <p>
                  Regional shortcuts are documented bounding rectangles, not
                  political borders. Records without coordinates cannot be
                  plotted or returned by a bbox query. The immersive Overview
                  uses the same MapLibre engine in globe landing mode.
                </p>
              </footer>
            </div>
          </aside>
        ) : null}
      </main>

      <footer className="rq-geo-dock" aria-label="Geospatial control dock">
        <div className="rq-geo-dock-group">
          <span className="rq-geo-dock-label">Region</span>
          <div
            className="rq-geo-region-bar"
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
        </div>

        <div className="rq-geo-dock-search">
          <MapSearch
            events={scopedEvents}
            onSelectRegion={handleSearchRegion}
            onSelectBounds={handleSearchBounds}
            onSelectEvent={handleSearchEvent}
          />
        </div>

        <div className="rq-geo-dock-group">
          <span className="rq-geo-dock-label">Freshness</span>
          <div className="rq-freshness-group" role="group" aria-label="Freshness filter">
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
        </div>

        <div className="rq-geo-dock-actions">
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
            Reload
          </button>
          <button
            type="button"
            className="rq-button rq-button--ghost"
            onClick={resetToGlobal}
            disabled={regionId === "global"}
          >
            <Icon name="refresh" size={14} />
            World
          </button>
        </div>
      </footer>
    </div>
  );
}
