import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import "../styles/overview.css";
import { useAppData } from "../data/AppDataContext";
import { useEventDetail } from "../data/useEventDetail";
import {
  BASEMAPS,
  basemapById,
  formatAoiArea,
  formatZoomLevel,
  summarizeAoi,
  type AoiGeometry,
  type BasemapId,
} from "../lib/geospatial";
import {
  OVERVIEW_CENTER,
  OVERVIEW_MARKER_MIN_ZOOM,
  filterOverviewEvents,
  overviewDateLabel,
  overviewDateOptions,
  overviewLandingZoom,
} from "../lib/overview";
import { focusBounds } from "../lib/mapSearch";
import { regionById, type GeoBounds } from "../lib/regions";
import { MODULE_UNAVAILABLE_MESSAGE, allNavItems } from "../lib/nav";
import type { DisasterEvent } from "../lib/types";
import {
  buildMarkers,
  hazardCounts,
  summarizeFreshness,
} from "../lib/viewModel";
import {
  FreshnessBadge,
  HazardChip,
} from "../components/Badges";
import ConnectionPanel from "../components/ConnectionPanel";
import EventDetail from "../components/EventDetail";
import GeospatialMap, {
  type AoiCommand,
  type DrawingMode,
  type GeospatialMapApi,
  type GeospatialViewport,
} from "../components/GeospatialMap";
import Icon from "../components/Icon";
import MapSearch from "../components/MapSearch";
import StatePanel from "../components/StatePanel";

const EMPTY_NEARBY = new Map<string, number>();
const NO_HAZARDS: string[] = [];

/** Initial camera zoom for this viewport, sized before the map mounts. */
function initialLandingZoom(): number {
  if (typeof window === "undefined") {
    return overviewLandingZoom(1440, 900);
  }
  return overviewLandingZoom(window.innerWidth, window.innerHeight);
}

type ToolbarPanel = "navigate" | "search" | "tools" | "modules" | null;
type DockPanel = "hazards" | "date" | "visibility" | null;

function eventFocus(event: DisasterEvent): GeoBounds | null {
  const latitude = event.location.latitude;
  const longitude = event.location.longitude;
  if (typeof latitude !== "number" || typeof longitude !== "number") {
    return null;
  }
  return focusBounds({
    west: longitude,
    south: latitude,
    east: longitude,
    north: latitude,
  });
}

function attributionFor(basemap: BasemapId) {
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
    <a
      href="https://www.openstreetmap.org/copyright"
      target="_blank"
      rel="noopener noreferrer"
    >
      © OpenStreetMap contributors
    </a>
  );
}

function ToolGlyph({
  kind,
}: {
  kind: "rectangle" | "polygon" | "compass";
}) {
  if (kind === "rectangle") {
    return (
      <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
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
      <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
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
    <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
      <circle
        cx="12"
        cy="12"
        r="8"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
      />
      <path
        d="m15.5 8.5-2 5-5 2 2-5 5-2Z"
        fill="currentColor"
        opacity="0.85"
      />
    </svg>
  );
}

export default function OverviewPage({
  onNavigate,
  selectedEventId = null,
  onEventSelect = () => {},
  onModuleUnavailable = () => {},
}: {
  onNavigate: (path: string) => void;
  selectedEventId?: string | null;
  onEventSelect?: (eventId: string | null) => void;
  onModuleUnavailable?: (label: string) => void;
}) {
  const data = useAppData();
  const [landingZoom] = useState(initialLandingZoom);
  const [basemap, setBasemap] = useState<BasemapId>("satellite");
  const [hazards, setHazards] = useState<string[]>(NO_HAZARDS);
  const [date, setDate] = useState("");
  const [markersEnabled, setMarkersEnabled] = useState(true);
  const [selectedId, setSelectedId] = useState<string | null>(selectedEventId);
  const [panelOpen, setPanelOpen] = useState(false);
  const [viewport, setViewport] = useState<GeospatialViewport | null>(null);
  const [focus, setFocus] = useState<{
    bounds: GeoBounds;
    token: number;
  } | null>(null);
  const [aoi, setAoi] = useState<AoiGeometry | null>(null);
  const [aoiCommand, setAoiCommand] = useState<AoiCommand | null>(null);
  const [aoiError, setAoiError] = useState<string | null>(null);
  const [drawingMode, setDrawingMode] = useState<DrawingMode>("select");
  const [basemapError, setBasemapError] = useState(false);
  const [toolbarPanel, setToolbarPanel] = useState<ToolbarPanel>(null);
  const [dockPanel, setDockPanel] = useState<DockPanel>(null);
  const mapApi = useRef<GeospatialMapApi | null>(null);
  const overlaysRef = useRef<HTMLDivElement | null>(null);
  const detail = useEventDetail(selectedId);

  const activeBasemap = basemapById(basemap);
  const hazardDefinitions = data.hazards?.hazards ?? [];
  const offline = data.connection === "offline" || data.mode === "showcase";
  const loading = data.eventsState === "loading" && data.events.length === 0;
  const failed = data.eventsState === "error" && data.events.length === 0;

  useEffect(() => {
    setSelectedId(selectedEventId);
    if (selectedEventId) {
      setPanelOpen(true);
    }
  }, [selectedEventId]);

  useEffect(() => {
    setBasemapError(false);
  }, [basemap]);

  useEffect(() => {
    const handleKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") {
        return;
      }
      if (toolbarPanel || dockPanel) {
        setToolbarPanel(null);
        setDockPanel(null);
        return;
      }
      if (panelOpen) {
        setPanelOpen(false);
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [dockPanel, panelOpen, toolbarPanel]);

  useEffect(() => {
    if (!toolbarPanel && !dockPanel) {
      return;
    }
    const handlePointer = (event: PointerEvent) => {
      if (!overlaysRef.current?.contains(event.target as Node)) {
        setToolbarPanel(null);
        setDockPanel(null);
      }
    };
    document.addEventListener("pointerdown", handlePointer);
    return () => document.removeEventListener("pointerdown", handlePointer);
  }, [dockPanel, toolbarPanel]);

  const selectEvent = useCallback(
    (eventId: string | null, options: { focus?: boolean } = {}) => {
      setSelectedId(eventId);
      onEventSelect(eventId);
      if (eventId) {
        setPanelOpen(true);
      }
      if (eventId && options.focus) {
        const event = data.events.find((entry) => entry.id === eventId);
        const bounds = event ? eventFocus(event) : null;
        if (bounds) {
          setFocus((current) => ({
            bounds,
            token: (current?.token ?? 0) + 1,
          }));
        }
      }
    },
    [data.events, onEventSelect],
  );

  const toggleHazard = useCallback((hazardId: string) => {
    setHazards((current) =>
      current.includes(hazardId)
        ? current.filter((entry) => entry !== hazardId)
        : [...current, hazardId],
    );
  }, []);

  const startAoi = useCallback((shape: "rectangle" | "polygon") => {
    setAoiError(null);
    setDrawingMode(shape);
    setAoiCommand((current) => ({
      kind: shape,
      token: (current?.token ?? 0) + 1,
    }));
    setToolbarPanel(null);
    setDockPanel(null);
  }, []);

  const editAoi = useCallback(() => {
    setAoiError(null);
    setAoiCommand((current) => ({
      kind: "edit",
      token: (current?.token ?? 0) + 1,
    }));
  }, []);

  const clearAoi = useCallback(() => {
    setAoi(null);
    setAoiError(null);
    setDrawingMode("select");
    setAoiCommand((current) => ({
      kind: "clear",
      token: (current?.token ?? 0) + 1,
    }));
  }, []);

  const selectRegion = useCallback((regionId: string) => {
    const region = regionById(regionId);
    if (!region.bbox) {
      mapApi.current?.resetView();
      setFocus(null);
      return;
    }
    setFocus((current) => ({
      bounds: region.bbox as GeoBounds,
      token: (current?.token ?? 0) + 1,
    }));
    setToolbarPanel(null);
  }, []);

  const searchEvent = useCallback(
    (eventId: string) => {
      setHazards([]);
      setDate("");
      setMarkersEnabled(true);
      selectEvent(eventId, { focus: true });
      setToolbarPanel(null);
    },
    [selectEvent],
  );

  const filtered = useMemo(
    () => filterOverviewEvents(data.events, { hazards, date }),
    [data.events, date, hazards],
  );
  const dateBase = useMemo(
    () => filterOverviewEvents(data.events, { hazards: [], date }),
    [data.events, date],
  );
  const markers = useMemo(() => buildMarkers(filtered), [filtered]);
  const displayMarkers = markersEnabled ? markers : [];
  const counts = useMemo(
    () => hazardCounts(dateBase, hazardDefinitions),
    [dateBase, hazardDefinitions],
  );
  const summary = useMemo(() => summarizeFreshness(data.events), [data.events]);
  const dates = useMemo(() => overviewDateOptions(data.events, 8), [data.events]);
  const aoiSummary = useMemo(() => (aoi ? summarizeAoi(aoi) : null), [aoi]);
  const selectedEvent =
    detail.event ?? data.events.find((event) => event.id === selectedId) ?? null;
  const selectedContextMarker = useMemo(() => {
    if (!selectedEvent || !selectedId) {
      return null;
    }
    if (markers.some((marker) => marker.eventId === selectedId)) {
      return null;
    }
    return buildMarkers([selectedEvent])[0] ?? null;
  }, [markers, selectedEvent, selectedId]);

  const zoom = viewport?.zoom ?? landingZoom;
  const markersRevealed = markersEnabled && zoom >= OVERVIEW_MARKER_MIN_ZOOM;
  const navigateItems = allNavItems().filter((item) => item.enabled);
  const plannedItems = allNavItems().filter((item) => !item.enabled);

  const toggleToolbar = (panel: Exclude<ToolbarPanel, null>) => {
    setDockPanel(null);
    setToolbarPanel((current) => (current === panel ? null : panel));
  };
  const toggleDock = (panel: Exclude<DockPanel, null>) => {
    setToolbarPanel(null);
    setDockPanel((current) => (current === panel ? null : panel));
  };

  if (offline) {
    return (
      <div className="rq-ov-immersive rq-ov-immersive--offline">
        <div className="rq-ov-offline">
          <header className="rq-ov-offline-head">
            <span className="rq-ov-brand-mark" aria-hidden="true">
              RQ
            </span>
            <div>
              <p className="rq-ov-eyebrow">GLOBAL SITUATION · IMMERSIVE OVERVIEW</p>
              <h1>Offline globe disabled</h1>
            </div>
          </header>
          <ConnectionPanel
            mode={data.mode}
            connection={data.connection}
            detail={data.connectionDetail}
            onRetry={data.refresh}
          />
          <p className="rq-ov-offline-note">
            Offline showcase mode does not start MapLibre, load basemap tiles,
            read event records, or simulate a globe. Every module remains
            visible; no substitute imagery is shown.
          </p>
          <div className="rq-ov-offline-actions">
            <button
              type="button"
              className="rq-button"
              onClick={() => onNavigate("/events")}
            >
              Open recorded-event context
            </button>
            <button
              type="button"
              className="rq-button rq-button--ghost"
              onClick={() => onNavigate("/sources")}
            >
              Data sources
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div
      className="rq-ov-immersive"
      data-basemap={basemap}
      data-panel={panelOpen ? "open" : "closed"}
    >
      <main className="rq-ov-stage" id="rq-ov-main" tabIndex={-1}>
        <GeospatialMap
          basemap={basemap}
          markers={displayMarkers}
          selectedId={selectedId}
          nearby={EMPTY_NEARBY}
          contextMarker={selectedContextMarker}
          focus={focus}
          resetToken={0}
          aoi={aoi}
          aoiCommand={aoiCommand}
          projection="globe"
          initialCenter={OVERVIEW_CENTER}
          initialZoom={landingZoom}
          markerMinZoom={OVERVIEW_MARKER_MIN_ZOOM}
          showBuiltinControls={false}
          apiRef={mapApi}
          onSelect={(eventId) => selectEvent(eventId)}
          onViewport={setViewport}
          onCursor={() => {}}
          onAoiChange={setAoi}
          onAoiError={setAoiError}
          onAoiModeChange={setDrawingMode}
          onBasemapError={() => setBasemapError(true)}
          ariaLabel={`Interactive 3D globe, ${activeBasemap.label} basemap, Asia and India facing the camera`}
        />

        <div className="rq-ov-atmosphere" aria-hidden="true" />

        <div className="rq-ov-topline">
          <p className="rq-ov-globe-note">
            <span className="rq-ov-live-dot" aria-hidden="true" />
            <span className="rq-ov-globe-copy">3D globe · Asia/India facing</span>
            <span className="rq-ov-globe-detail">
              <span className="rq-ov-sep" aria-hidden="true">
                ·
              </span>
              {markersRevealed
                ? `${markers.length} plotted`
                : "markers hidden at globe scale"}
            </span>
          </p>
          <p className="rq-ov-telemetry" aria-label="Map telemetry">
            <span>{formatZoomLevel(zoom)}</span>
            <span className="rq-ov-sep" aria-hidden="true">
              ·
            </span>
            <span>
              {failed ? "—" : `${filtered.length} matching`}
            </span>
          </p>
        </div>

        {!markersRevealed && !loading ? (
          <div className="rq-ov-hint" role="status">
            <Icon name="search" size={15} />
            <span>
              {markersEnabled
                ? "Zoom toward a region or search to reveal real disaster records."
                : "Disaster markers are hidden. Turn them on in the map dock."}
            </span>
          </div>
        ) : null}

        {loading ? (
          <div className="rq-ov-hint" role="status">
            <span className="rq-spinner" />
            <span>Loading the official event snapshot</span>
          </div>
        ) : null}

        <div className="rq-ov-alerts">
          {failed ? (
            <div className="rq-ov-error" role="alert">
              <Icon name="alert" size={15} />
              <span>
                Event data could not be loaded
                {data.eventsError ? `: ${data.eventsError}` : "."} The globe is
                interactive but no markers are shown.
              </span>
              <button type="button" className="rq-button" onClick={data.refresh}>
                Retry
              </button>
            </div>
          ) : null}

          {basemapError ? (
            <div className="rq-ov-error" role="alert">
              <Icon name="alert" size={15} />
              <span>
                {activeBasemap.label} tiles could not be loaded. No substitute
                imagery is shown.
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

          {aoiError ? (
            <div className="rq-ov-error" role="alert">
              <Icon name="alert" size={15} />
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

        <div className="rq-ov-overlays" ref={overlaysRef}>
          <nav className="rq-ov-toolbar" aria-label="Overview tools">
            <button
              type="button"
              className="rq-ov-tool rq-ov-tool--brand"
              title="Reset the globe to the Asia/India landing view"
              aria-label="Reset the globe to the Asia/India landing view"
              onClick={() => {
                mapApi.current?.resetView();
                setFocus(null);
              }}
            >
              RQ
            </button>

            <span className="rq-ov-tool-separator" aria-hidden="true" />

            {navigateItems.map((item) => (
              <button
                key={item.id}
                type="button"
                className={`rq-ov-tool${
                  item.path === "/overview" ? " is-current" : ""
                }`}
                title={`${item.label} — ${item.description}`}
                aria-label={item.label}
                aria-current={item.path === "/overview" ? "page" : undefined}
                onClick={() => onNavigate(item.path)}
              >
                <Icon name={item.icon} size={18} />
              </button>
            ))}

            <span className="rq-ov-tool-separator" aria-hidden="true" />

            <button
              type="button"
              className={`rq-ov-tool${
                toolbarPanel === "search" ? " is-active" : ""
              }`}
              aria-expanded={toolbarPanel === "search"}
              aria-controls="rq-ov-search-panel"
              title="Search loaded places, regions, and disaster records"
              aria-label="Search loaded records"
              onClick={() => toggleToolbar("search")}
            >
              <Icon name="search" size={18} />
            </button>

            <button
              type="button"
              className={`rq-ov-tool${
                toolbarPanel === "tools" ? " is-active" : ""
              }`}
              aria-expanded={toolbarPanel === "tools"}
              aria-controls="rq-ov-tools-panel"
              title="Area tools and contextual panel"
              aria-label="Area tools and contextual panel"
              onClick={() => toggleToolbar("tools")}
            >
              <Icon name="layers" size={18} />
            </button>

            <button
              type="button"
              className="rq-ov-tool"
              title="Toggle the right contextual panel"
              aria-label="Toggle contextual panel"
              aria-pressed={panelOpen}
              onClick={() => setPanelOpen((open) => !open)}
            >
              <Icon name="panel-left" size={18} />
            </button>

            <button
              type="button"
              className={`rq-ov-tool${
                toolbarPanel === "modules" ? " is-active" : ""
              }`}
              aria-expanded={toolbarPanel === "modules"}
              aria-controls="rq-ov-modules-panel"
              title="All approved and planned modules"
              aria-label="All modules"
              onClick={() => toggleToolbar("modules")}
            >
              <Icon name="info" size={18} />
            </button>

            {toolbarPanel === "search" ? (
              <div
                className="rq-ov-flyout rq-ov-flyout--search"
                id="rq-ov-search-panel"
                role="group"
                aria-label="Search loaded records"
              >
                <p className="rq-ov-flyout-eyebrow">SEARCH LOADED RECORDS</p>
                <MapSearch
                  events={data.events}
                  onSelectRegion={selectRegion}
                  onSelectBounds={(bounds, label) => {
                    setFocus((current) => ({
                      bounds,
                      token: (current?.token ?? 0) + 1,
                    }));
                    setToolbarPanel(null);
                    if (label) {
                      setMarkersEnabled(true);
                    }
                  }}
                  onSelectEvent={searchEvent}
                />
                <p className="rq-ov-flyout-note">
                  No external geocoder. Results come only from the loaded
                  provider snapshot; selecting one reveals its real record.
                </p>
              </div>
            ) : null}

            {toolbarPanel === "tools" ? (
              <div
                className="rq-ov-flyout"
                id="rq-ov-tools-panel"
                role="group"
                aria-label="Area and panel tools"
              >
                <p className="rq-ov-flyout-eyebrow">AREA OF INTEREST</p>
                <div className="rq-ov-flyout-grid">
                  <button
                    type="button"
                    className={`rq-ov-flyout-action${
                      drawingMode === "rectangle" ? " is-active" : ""
                    }`}
                    aria-pressed={drawingMode === "rectangle"}
                    onClick={() => startAoi("rectangle")}
                  >
                    <ToolGlyph kind="rectangle" />
                    Rectangle
                  </button>
                  <button
                    type="button"
                    className={`rq-ov-flyout-action${
                      drawingMode === "polygon" ? " is-active" : ""
                    }`}
                    aria-pressed={drawingMode === "polygon"}
                    onClick={() => startAoi("polygon")}
                  >
                    <ToolGlyph kind="polygon" />
                    Polygon
                  </button>
                  <button
                    type="button"
                    className="rq-ov-flyout-action"
                    disabled={!aoi}
                    onClick={editAoi}
                  >
                    <ToolGlyph kind="compass" />
                    Edit area
                  </button>
                  <button
                    type="button"
                    className="rq-ov-flyout-action"
                    disabled={!aoi}
                    onClick={clearAoi}
                  >
                    <Icon name="close" size={15} />
                    Clear area
                  </button>
                </div>
                {aoiSummary ? (
                  <dl className="rq-ov-aoi-summary">
                    <div>
                      <dt>Shape</dt>
                      <dd>{aoiSummary.shape === "rectangle" ? "Rectangle" : "Polygon"}</dd>
                    </div>
                    <div>
                      <dt>Area</dt>
                      <dd>{formatAoiArea(aoiSummary.areaKm2)}</dd>
                    </div>
                    <div>
                      <dt>Corners</dt>
                      <dd>{aoiSummary.vertexCount}</dd>
                    </div>
                  </dl>
                ) : (
                  <p className="rq-ov-flyout-note">
                    Draw one browser-session area. It is context only, not a
                    verified impact boundary.
                  </p>
                )}
                <button
                  type="button"
                  className="rq-button rq-button--ghost rq-ov-flyout-wide"
                  onClick={() => {
                    setPanelOpen((open) => !open);
                    setToolbarPanel(null);
                  }}
                >
                  {panelOpen ? "Hide contextual panel" : "Open contextual panel"}
                </button>
              </div>
            ) : null}

            {toolbarPanel === "modules" ? (
              <div
                className="rq-ov-flyout rq-ov-flyout--modules"
                id="rq-ov-modules-panel"
                role="group"
                aria-label="Approved and planned modules"
              >
                <p className="rq-ov-flyout-eyebrow">APPROVED MODULES</p>
                <ul className="rq-ov-module-list">
                  {navigateItems.map((item) => (
                    <li key={item.id}>
                      <button
                        type="button"
                        onClick={() => onNavigate(item.path)}
                      >
                        <Icon name={item.icon} size={14} />
                        {item.label}
                      </button>
                    </li>
                  ))}
                </ul>
                <p className="rq-ov-flyout-eyebrow">PLANNED MODULES</p>
                <ul className="rq-ov-module-list is-planned">
                  {plannedItems.map((item) => (
                    <li key={item.id}>
                      <button
                        type="button"
                        title={`${item.label} — ${MODULE_UNAVAILABLE_MESSAGE}`}
                        onClick={() => onModuleUnavailable(item.label)}
                      >
                        <Icon name={item.icon} size={14} />
                        {item.label}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </nav>

          <div className="rq-ov-dock-group">
            <div className="rq-ov-dock" aria-label="Map controls">
              <div className="rq-ov-dock-cluster" role="group" aria-label="Basemap">
                {BASEMAPS.map((definition) => (
                  <button
                    key={definition.id}
                    type="button"
                    className={`rq-ov-dock-button${
                      basemap === definition.id ? " is-active" : ""
                    }`}
                    aria-pressed={basemap === definition.id}
                    aria-label={`${definition.label} basemap`}
                    title={`${definition.label} — ${definition.summary}. ${definition.imageryNote}`}
                    onClick={() => setBasemap(definition.id)}
                  >
                    <Icon
                      name={
                        definition.id === "satellite"
                          ? "satellite"
                          : definition.id === "terrain"
                            ? "layers"
                            : "map"
                      }
                      size={16}
                    />
                    <span>{definition.label}</span>
                  </button>
                ))}
              </div>

              <span className="rq-ov-dock-separator" aria-hidden="true" />

              <div className="rq-ov-dock-cluster" role="group" aria-label="Filters">
                <button
                  type="button"
                  className={`rq-ov-dock-button${
                    dockPanel === "hazards" || hazards.length > 0
                      ? " is-active"
                      : ""
                  }`}
                  aria-expanded={dockPanel === "hazards"}
                  aria-controls="rq-ov-hazards-panel"
                  aria-label={
                    hazards.length === 0
                      ? "Hazard layers: all hazards"
                      : `Hazard layers: ${hazards.length} selected`
                  }
                  title="Hazard layers"
                  onClick={() => toggleDock("hazards")}
                >
                  <Icon name="alert" size={16} />
                  <span>
                    {hazards.length === 0
                      ? "All hazards"
                      : `${hazards.length} hazard${hazards.length === 1 ? "" : "s"}`}
                  </span>
                </button>
                <button
                  type="button"
                  className={`rq-ov-dock-button${
                    dockPanel === "date" || date ? " is-active" : ""
                  }`}
                  aria-expanded={dockPanel === "date"}
                  aria-controls="rq-ov-date-panel"
                  aria-label={`Timeline date: ${
                    date ? overviewDateLabel(date) : "any date"
                  }`}
                  title="Timeline / UTC occurrence date"
                  onClick={() => toggleDock("date")}
                >
                  <Icon name="clock" size={16} />
                  <span>{date ? overviewDateLabel(date) : "Any date"}</span>
                </button>
                <button
                  type="button"
                  className={`rq-ov-dock-button${
                    dockPanel === "visibility" ? " is-active" : ""
                  }`}
                  aria-expanded={dockPanel === "visibility"}
                  aria-controls="rq-ov-visibility-panel"
                  aria-label="Layer visibility"
                  title="Layer visibility"
                  onClick={() => toggleDock("visibility")}
                >
                  <Icon name="layers" size={16} />
                  <span>Layers</span>
                </button>
              </div>

              <span className="rq-ov-dock-separator" aria-hidden="true" />

              <div className="rq-ov-dock-cluster" role="group" aria-label="Area of interest">
                <button
                  type="button"
                  className={`rq-ov-dock-button${
                    drawingMode === "rectangle" ? " is-active" : ""
                  }`}
                  aria-pressed={drawingMode === "rectangle"}
                  title="Draw an area-of-interest rectangle"
                  aria-label="Draw area-of-interest rectangle"
                  onClick={() => startAoi("rectangle")}
                >
                  <ToolGlyph kind="rectangle" />
                </button>
                <button
                  type="button"
                  className={`rq-ov-dock-button${
                    drawingMode === "polygon" ? " is-active" : ""
                  }`}
                  aria-pressed={drawingMode === "polygon"}
                  title="Draw an area-of-interest polygon"
                  aria-label="Draw area-of-interest polygon"
                  onClick={() => startAoi("polygon")}
                >
                  <ToolGlyph kind="polygon" />
                </button>
                <button
                  type="button"
                  className="rq-ov-dock-button"
                  disabled={!aoi}
                  title={aoi ? "Clear the drawn area" : "No area is drawn"}
                  aria-label="Clear area of interest"
                  onClick={clearAoi}
                >
                  <Icon name="close" size={15} />
                </button>
              </div>

              <span className="rq-ov-dock-separator" aria-hidden="true" />

              <div className="rq-ov-dock-cluster" role="group" aria-label="Map navigation">
                <button
                  type="button"
                  className="rq-ov-dock-button"
                  title="Zoom out"
                  aria-label="Zoom out"
                  onClick={() => mapApi.current?.zoomOut()}
                >
                  −
                </button>
                <button
                  type="button"
                  className="rq-ov-dock-button"
                  title="Zoom in"
                  aria-label="Zoom in"
                  onClick={() => mapApi.current?.zoomIn()}
                >
                  +
                </button>
                <button
                  type="button"
                  className="rq-ov-dock-button"
                  title="Reset map bearing and pitch"
                  aria-label="Reset map bearing and pitch"
                  onClick={() => mapApi.current?.resetNorth()}
                >
                  <ToolGlyph kind="compass" />
                </button>
                <button
                  type="button"
                  className="rq-ov-dock-button"
                  title="Reset to the Asia/India globe"
                  aria-label="Reset to the Asia/India globe"
                  onClick={() => {
                    mapApi.current?.resetView();
                    setFocus(null);
                  }}
                >
                  <Icon name="refresh" size={15} />
                </button>
              </div>
            </div>

            {dockPanel === "hazards" ? (
              <div
                className="rq-ov-dock-pop"
                id="rq-ov-hazards-panel"
                role="group"
                aria-label="Hazard layers"
              >
                <div className="rq-ov-pop-head">
                  <strong>Hazard layers</strong>
                  <button
                    type="button"
                    className="rq-text-button"
                    onClick={() => setHazards([])}
                  >
                    All
                  </button>
                </div>
                <div className="rq-ov-hazard-list">
                  {counts.length === 0 ? (
                    <p className="rq-ov-flyout-note">
                      No hazard categories in the loaded scope.
                    </p>
                  ) : (
                    counts.map((entry) => (
                      <button
                        key={entry.hazard}
                        type="button"
                        className={`rq-ov-hazard-option${
                          hazards.includes(entry.hazard) ? " is-active" : ""
                        }`}
                        aria-pressed={hazards.includes(entry.hazard)}
                        onClick={() => toggleHazard(entry.hazard)}
                      >
                        <span>{entry.label}</span>
                        <span>{entry.count}</span>
                      </button>
                    ))
                  )}
                </div>
                <p className="rq-ov-flyout-note">
                  Filters change plotted records only. Stale and current
                  freshness remain separate on every marker and record.
                </p>
              </div>
            ) : null}

            {dockPanel === "date" ? (
              <div
                className="rq-ov-dock-pop"
                id="rq-ov-date-panel"
                role="group"
                aria-label="Timeline date"
              >
                <div className="rq-ov-pop-head">
                  <strong>Timeline · UTC occurrence</strong>
                  <button
                    type="button"
                    className="rq-text-button"
                    onClick={() => setDate("")}
                  >
                    Any date
                  </button>
                </div>
                <div className="rq-ov-date-list">
                  {dates.length === 0 ? (
                    <p className="rq-ov-flyout-note">
                      No dated records are loaded.
                    </p>
                  ) : (
                    dates.map((option) => (
                      <button
                        key={option.date}
                        type="button"
                        className={`rq-ov-date-option${
                          date === option.date ? " is-active" : ""
                        }`}
                        aria-pressed={date === option.date}
                        onClick={() =>
                          setDate((current) =>
                            current === option.date ? "" : option.date,
                          )
                        }
                      >
                        <span>{overviewDateLabel(option.date)}</span>
                        <span>{option.count}</span>
                      </button>
                    ))
                  )}
                </div>
                <p className="rq-ov-flyout-note">
                  Dates use provider occurrence timestamps, not RESQNET fetch
                  time. Stale records remain labelled stale.
                </p>
              </div>
            ) : null}

            {dockPanel === "visibility" ? (
              <div
                className="rq-ov-dock-pop"
                id="rq-ov-visibility-panel"
                role="group"
                aria-label="Layer visibility"
              >
                <div className="rq-ov-pop-head">
                  <strong>Layer visibility</strong>
                </div>
                <label className="rq-ov-toggle">
                  <input
                    type="checkbox"
                    checked={markersEnabled}
                    onChange={(event) => setMarkersEnabled(event.target.checked)}
                  />
                  <span>
                    Disaster markers
                    <small>
                      {markers.length} plottable record
                      {markers.length === 1 ? "" : "s"} in the current filter.
                    </small>
                  </span>
                </label>
                {aoiSummary ? (
                  <button
                    type="button"
                    className="rq-ov-flyout-action"
                    onClick={clearAoi}
                  >
                    <Icon name="close" size={14} />
                    Hide / clear AOI outline
                  </button>
                ) : null}
                <p className="rq-ov-flyout-note">
                  Markers are provider event points, not affected-area
                  footprints. They are hidden below {formatZoomLevel(OVERVIEW_MARKER_MIN_ZOOM)}.
                </p>
              </div>
            ) : null}
          </div>

          <aside
            className="rq-ov-panel"
            data-open={panelOpen ? "true" : "false"}
            aria-label="Contextual intelligence panel"
            aria-hidden={panelOpen ? undefined : "true"}
          >
            <header className="rq-ov-panel-head">
              <div>
                <p className="rq-ov-panel-eyebrow">CONTEXTUAL INTELLIGENCE</p>
                <h2>{selectedEvent ? "Selected disaster record" : "Situation context"}</h2>
              </div>
              <button
                type="button"
                className="rq-icon-button"
                aria-label="Close contextual panel"
                onClick={() => setPanelOpen(false)}
              >
                <Icon name="close" size={15} />
              </button>
            </header>

            <div className="rq-ov-panel-scroll">
              {selectedEvent ? (
                <EventDetail
                  event={selectedEvent}
                  onClose={() => {
                    selectEvent(null);
                    setPanelOpen(false);
                  }}
                  detailState={detail.state}
                  detailError={detail.error}
                  onRetry={detail.retry}
                />
              ) : (
                <>
                  <section className="rq-ov-panel-section" aria-label="Loaded snapshot">
                    <div className="rq-ov-panel-stats">
                      <span>
                        <strong>{data.eventsTotal.toLocaleString()}</strong>
                        <small>loaded</small>
                      </span>
                      <span>
                        <strong>{summary.current}</strong>
                        <small>current</small>
                      </span>
                      <span>
                        <strong>{summary.stale}</strong>
                        <small>stale</small>
                      </span>
                      <span>
                        <strong>{filtered.length}</strong>
                        <small>matching</small>
                      </span>
                    </div>
                    <p className="rq-ov-panel-note">
                      The globe starts with no markers. Zoom past{" "}
                      {formatZoomLevel(OVERVIEW_MARKER_MIN_ZOOM)} or use search
                      to reveal provider records. Current, stale, and unknown
                      freshness are never merged.
                    </p>
                  </section>

                  <section className="rq-ov-panel-section" aria-label="Recent loaded events">
                    <div className="rq-ov-panel-subhead">
                      <h3>Recent loaded records</h3>
                      <button
                        type="button"
                        className="rq-text-button"
                        onClick={() => onNavigate("/events")}
                      >
                        All events
                      </button>
                    </div>
                    {filtered.length === 0 ? (
                      <StatePanel
                        kind="empty"
                        compact
                        title="No loaded records match"
                        message="Change the hazard or date filter, or clear search-driven filters."
                        action={
                          <button
                            type="button"
                            className="rq-button rq-button--ghost"
                            onClick={() => {
                              setHazards([]);
                              setDate("");
                            }}
                          >
                            Clear filters
                          </button>
                        }
                      />
                    ) : (
                      <ul className="rq-ov-event-list">
                        {filtered.slice(0, 8).map((event) => (
                          <li key={event.id}>
                            <button
                              type="button"
                              onClick={() => selectEvent(event.id, { focus: true })}
                            >
                              <span className="rq-ov-event-title">{event.title}</span>
                              <span className="rq-ov-event-meta">
                                <HazardChip
                                  hazard={event.hazard}
                                  label={event.hazard_label}
                                />
                                <FreshnessBadge value={event.freshness} />
                                <span>
                                  {event.location.label ?? "Location not supplied"}
                                </span>
                              </span>
                            </button>
                          </li>
                        ))}
                      </ul>
                    )}
                  </section>

                  <section className="rq-ov-panel-section" aria-label="Basemap provenance">
                    <h3>Imagery provenance</h3>
                    <p className="rq-ov-panel-note">
                      {activeBasemap.label}. {activeBasemap.imageryNote}
                    </p>
                    <p className="rq-ov-panel-note rq-ov-muted">
                      NASA GIBS Blue Marble is a static reference composite
                      (native z8), not live or event-time imagery. MapTiler
                      Satellite is not integrated without an approved key,
                      licence, and quota.
                    </p>
                  </section>
                </>
              )}
            </div>
          </aside>
        </div>

        <div className="rq-ov-map-foot">
          <span className="rq-ov-imagery-note">
            {activeBasemap.attribution}
          </span>
          <span className="rq-ov-attribution">
            {attributionFor(basemap)}
            {basemap === "terrain" ? (
              <>
                {" · "}
                <a
                  href="https://registry.opendata.aws/terrain-tiles/"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  AWS Terrain Tiles
                </a>
              </>
            ) : null}
          </span>
        </div>
      </main>
    </div>
  );
}
