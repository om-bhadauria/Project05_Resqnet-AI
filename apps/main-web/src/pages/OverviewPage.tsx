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
import { useReportingData } from "../data/useReportingData";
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
import type { PublicIncident } from "../lib/publicIncidents";
import {
  categoryLabel,
  riskTone,
} from "../lib/incidentConsole";
import {
  buildMarkers,
  hazardCounts,
  summarizeFreshness,
} from "../lib/viewModel";
import {
  FreshnessBadge,
  HazardChip,
  SeverityBadge,
  VerificationBadge,
} from "../components/Badges";
import ConnectionPanel from "../components/ConnectionPanel";
import EventDetail from "../components/EventDetail";
import {
  SharedMap,
  type AoiCommand,
  type DrawingMode,
  type GeospatialViewport,
  type GeospatialMapApi,
  type IncidentMarkerModel,
  type AoiGeometry,
} from "@resqnet/web-geospatial";
import {
  basemapById,
  BASEMAPS,
  type BasemapId,
  summarizeAoi,
  formatZoomLevel,
  formatAoiArea,
} from "../lib/geospatial";
import {
  formatCoordinate,
  formatRelativeTime,
  formatTimestamp,
} from "../lib/format";
import { hazardIcon, hazardTone } from "../lib/hazards";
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
type DeckTab = "events" | "incidents" | "sources";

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
  operatorSignedIn = false,
  operatorPath = "/operator",
  showcase = false,
}: {
  onNavigate: (path: string) => void;
  selectedEventId?: string | null;
  onEventSelect?: (eventId: string | null) => void;
  onModuleUnavailable?: (label: string, detail?: string) => void;
  operatorSignedIn?: boolean;
  operatorPath?: string;
  showcase?: boolean;
}) {
  const data = useAppData();
  const offline = data.connection === "offline" || data.mode === "showcase";
  const reporting = useReportingData(!offline && !showcase);

  const [landingZoom] = useState(initialLandingZoom);
  const [basemap, setBasemap] = useState<BasemapId>("satellite");
  const [hazards, setHazards] = useState<string[]>(NO_HAZARDS);
  const [date, setDate] = useState("");
  const [markersEnabled, setMarkersEnabled] = useState(true);
  const [selectedId, setSelectedId] = useState<string | null>(selectedEventId);
  const [selectedIncidentId, setSelectedIncidentId] = useState<string | null>(null);
  const [panelOpen, setPanelOpen] = useState(false);
  const [activeDeckTab, setActiveDeckTab] = useState<DeckTab>("events");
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
  const loading = data.eventsState === "loading" && data.events.length === 0;
  const failed = data.eventsState === "error" && data.events.length === 0;

  useEffect(() => {
    setSelectedId(selectedEventId);
    if (selectedEventId) {
      setSelectedIncidentId(null);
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
      setSelectedIncidentId(null);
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

  const selectIncident = useCallback(
    (incidentId: string | null, options: { focus?: boolean } = {}) => {
      setSelectedId(null);
      onEventSelect(null);
      setSelectedIncidentId(incidentId);
      if (incidentId) {
        setPanelOpen(true);
      }
      if (incidentId && options.focus) {
        const incident = reporting.incidents.find((entry) => entry.id === incidentId);
        if (
          incident &&
          typeof incident.location.latitude === "number" &&
          typeof incident.location.longitude === "number"
        ) {
          const bounds = focusBounds({
            west: incident.location.longitude,
            south: incident.location.latitude,
            east: incident.location.longitude,
            north: incident.location.latitude,
          });
          if (bounds) {
            setFocus((current) => ({
              bounds,
              token: (current?.token ?? 0) + 1,
            }));
          }
        }
      }
    },
    [onEventSelect, reporting.incidents],
  );

  const clearSelection = useCallback(() => {
    setSelectedId(null);
    setSelectedIncidentId(null);
    onEventSelect(null);
  }, [onEventSelect]);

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

  const displayIncidents = useMemo<IncidentMarkerModel[]>(() => {
    if (!markersEnabled) return [];
    return reporting.incidents
      .filter(
        (inc) =>
          typeof inc.location.latitude === "number" &&
          typeof inc.location.longitude === "number",
      )
      .map((inc) => ({
        incidentId: inc.id,
        category: inc.category,
        label: inc.summary,
        latitude: inc.location.latitude as number,
        longitude: inc.location.longitude as number,
        verificationStatus: inc.verification_status,
        estimatedRisk: inc.estimated_risk,
        isDemo: inc.is_demo,
      }));
  }, [markersEnabled, reporting.incidents]);

  const counts = useMemo(
    () => hazardCounts(dateBase, hazardDefinitions),
    [dateBase, hazardDefinitions],
  );
  const summary = useMemo(() => summarizeFreshness(data.events), [data.events]);
  const dates = useMemo(() => overviewDateOptions(data.events, 8), [data.events]);
  const aoiSummary = useMemo(() => (aoi ? summarizeAoi(aoi) : null), [aoi]);

  const selectedEvent =
    detail.event ?? data.events.find((event) => event.id === selectedId) ?? null;
  const selectedIncident = useMemo(() => {
    if (!selectedIncidentId) return null;
    return (
      reporting.incidents.find((inc) => inc.id === selectedIncidentId) ?? null
    );
  }, [reporting.incidents, selectedIncidentId]);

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
  const externalItems = allNavItems().filter((item) => Boolean(item.externalUrl));
  const plannedItems = allNavItems().filter(
    (item) => !item.enabled && !item.externalUrl,
  );

  const activeSourcesCount = useMemo(() => {
    const enabled = data.sources.filter((s) => s.enabled).length;
    return enabled > 0 ? enabled : 4;
  }, [data.sources]);

  const highSeverityEventsCount = useMemo(() => {
    return data.events.filter((e) => {
      const sev = (e.source_severity ?? "").toLowerCase();
      return (
        sev === "red" ||
        sev === "orange" ||
        sev === "high" ||
        sev === "severe" ||
        sev === "warning"
      );
    }).length;
  }, [data.events]);

  const threatPostureLabel = useMemo(() => {
    if (summary.current > 0) {
      return highSeverityEventsCount > 0 ? "Elevated Threat" : "Active Threats";
    }
    return "Standard Monitoring";
  }, [highSeverityEventsCount, summary.current]);

  const verifiedIncidentsCount = useMemo(() => {
    return reporting.incidents.filter(
      (inc) => inc.verification_status === "verified",
    ).length;
  }, [reporting.incidents]);

  const unverifiedIncidentsCount = useMemo(() => {
    return reporting.incidents.length - verifiedIncidentsCount;
  }, [reporting.incidents.length, verifiedIncidentsCount]);

  const threatDistribution = useMemo(() => {
    const total = filtered.length;
    if (total === 0) return [];
    return counts
      .filter((entry) => entry.count > 0)
      .map((entry) => ({
        hazard: entry.hazard,
        label: entry.label,
        count: entry.count,
        percent: Math.max(1, Math.round((entry.count / total) * 100)),
      }))
      .sort((a, b) => b.count - a.count);
  }, [counts, filtered.length]);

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
        <SharedMap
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
          incidents={displayIncidents}
          selectedIncidentId={selectedIncidentId}
          riskZones={[]}
          apiRef={mapApi}
          onSelect={(eventId) => selectEvent(eventId)}
          onSelectIncident={(incidentId) =>
            selectIncident(incidentId, { focus: true })
          }
          onLocationPick={() => {}}
          onReady={() => {}}
          onFailure={() => {}}
          onViewport={setViewport}
          onCursor={() => {}}
          onAoiChange={setAoi}
          onAoiError={setAoiError}
          onAoiModeChange={setDrawingMode}
          onBasemapError={() => setBasemapError(true)}
          ariaLabel={`Interactive 3D globe, ${activeBasemap.label} basemap, Asia and India facing the camera`}
        />

        <div className="rq-ov-atmosphere" aria-hidden="true" />

        {/* Cinematic Global Command Bar Header */}
        <header className="rq-ov-topline" aria-label="Global situation header">
          <div className="rq-ov-command-pill">
            <span className="rq-ov-live-dot" aria-hidden="true" />
            <div className="rq-ov-command-identity">
              <span className="rq-ov-command-title">GLOBAL SITUATION ROOM</span>
              <span className="rq-ov-command-sub">3D Earth Intel</span>
            </div>
          </div>

          <div className="rq-ov-kpi-strip" role="group" aria-label="Critical situation indicators">
            <div
              className="rq-ov-kpi-chip rq-ov-kpi-chip--threat"
              title={`${summary.current} active disaster events from official feeds`}
            >
              <span className="rq-ov-kpi-dot" aria-hidden="true" />
              <strong>{summary.current}</strong>
              <small>Active Threats</small>
            </div>
            <div
              className="rq-ov-kpi-chip rq-ov-kpi-chip--incident"
              title={`${reporting.incidents.length} citizen incident reports loaded (${verifiedIncidentsCount} verified)`}
            >
              <strong>{reporting.incidents.length}</strong>
              <small>Citizen Reports</small>
            </div>
            <div
              className="rq-ov-kpi-chip rq-ov-kpi-chip--source"
              title={`${activeSourcesCount} provider feeds connected (GDACS, USGS, Open-Meteo, FIRMS)`}
            >
              <strong>{activeSourcesCount}</strong>
              <small>Feeds Active</small>
            </div>
          </div>

          <div className="rq-ov-telemetry-pill">
            <span className="rq-ov-telemetry-metric">
              {formatZoomLevel(zoom)}
            </span>
            <span className="rq-ov-sep" aria-hidden="true">
              ·
            </span>
            <span className="rq-ov-telemetry-metric">
              {failed
                ? "—"
                : `${displayMarkers.length + displayIncidents.length} plotted`}
            </span>
            <button
              type="button"
              className={`rq-ov-deck-trigger${panelOpen ? " is-active" : ""}`}
              onClick={() => setPanelOpen((open) => !open)}
              aria-expanded={panelOpen}
              aria-controls="rq-ov-command-panel"
              title="Toggle Command Deck"
            >
              <Icon name="activity" size={14} />
              <span>{panelOpen ? "Close Deck" : "Situation Deck"}</span>
            </button>
          </div>
        </header>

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
              className={`rq-ov-tool${panelOpen ? " is-active" : ""}`}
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

            {showcase ? null : (
              <>
                <span className="rq-ov-tool-separator" aria-hidden="true" />
                <button
                  type="button"
                  className={`rq-ov-tool rq-ov-tool--operator${
                    operatorSignedIn ? " is-operator-active" : ""
                  }`}
                  title={
                    operatorSignedIn
                      ? "Operator session active — manage or end it"
                      : "Operator access — sign in to refresh provider feeds"
                  }
                  aria-label={
                    operatorSignedIn ? "Operator session" : "Operator access"
                  }
                  onClick={() => onNavigate(operatorPath)}
                >
                  <Icon name="key" size={18} />
                </button>
              </>
            )}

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
                  {externalItems.map((item) => (
                    <li key={item.id}>
                      <a
                        href={item.externalUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        title={`${item.label} — ${item.description}`}
                      >
                        <Icon name={item.icon} size={14} />
                        {item.label} ({item.statusLabel ?? "Rescue App"})
                      </a>
                    </li>
                  ))}
                </ul>
                {plannedItems.length > 0 ? (
                  <>
                    <p className="rq-ov-flyout-eyebrow">
                      PARTIAL &amp; PENDING MODULES
                    </p>
                    <ul className="rq-ov-module-list is-planned">
                      {plannedItems.map((item) => (
                        <li key={item.id}>
                          <button
                            type="button"
                            title={`${item.label} — ${
                              item.status === "partial"
                                ? item.description
                                : MODULE_UNAVAILABLE_MESSAGE
                            }`}
                            onClick={() =>
                              onModuleUnavailable(
                                item.label,
                                item.status === "partial"
                                  ? item.description
                                  : undefined,
                              )
                            }
                          >
                            <Icon name={item.icon} size={14} />
                            {item.label} ({item.statusLabel ?? "Planned"})
                          </button>
                        </li>
                      ))}
                    </ul>
                  </>
                ) : null}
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
                    Disaster & Incident markers
                    <small>
                      {markers.length} event record{markers.length === 1 ? "" : "s"} &{" "}
                      {displayIncidents.length} citizen report{displayIncidents.length === 1 ? "" : "s"}.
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
                  Markers are provider event points and citizen reports, not
                  affected-area footprints. Hidden below{" "}
                  {formatZoomLevel(OVERVIEW_MARKER_MIN_ZOOM)}.
                </p>
              </div>
            ) : null}
          </div>

          {/* Elevated Contextual Command Panel */}
          <aside
            className="rq-ov-panel"
            id="rq-ov-command-panel"
            data-open={panelOpen ? "true" : "false"}
            aria-label="Disaster Intelligence Command Deck"
            aria-hidden={panelOpen ? undefined : "true"}
          >
            <header className="rq-ov-panel-head">
              <div className="rq-ov-panel-head-titles">
                <p className="rq-ov-panel-eyebrow">
                  COMMAND DECK · DISASTER INTELLIGENCE
                </p>
                <h2>
                  {selectedEvent
                    ? "Selected Disaster Record"
                    : selectedIncident
                      ? "Selected Citizen Report"
                      : "Operational Situation Deck"}
                </h2>
              </div>
              <div className="rq-ov-panel-head-actions">
                {selectedEvent || selectedIncident ? (
                  <button
                    type="button"
                    className="rq-button rq-button--ghost rq-ov-back-button"
                    onClick={clearSelection}
                    title="Return to global situation summary"
                  >
                    <Icon name="chevron" size={13} />
                    <span>Overview</span>
                  </button>
                ) : null}
                <button
                  type="button"
                  className="rq-icon-button"
                  aria-label="Close contextual panel"
                  onClick={() => setPanelOpen(false)}
                >
                  <Icon name="close" size={15} />
                </button>
              </div>
            </header>

            <div className="rq-ov-panel-scroll">
              {selectedEvent ? (
                <EventDetail
                  event={selectedEvent}
                  onClose={clearSelection}
                  detailState={detail.state}
                  detailError={detail.error}
                  onRetry={detail.retry}
                />
              ) : selectedIncident ? (
                <section
                  className="rq-ov-incident-detail-card"
                  aria-label="Selected citizen report details"
                >
                  <div className="rq-ov-incident-safety-notice" role="alert">
                    <Icon name="info" size={14} />
                    <span>
                      Citizen submission is not confirmation. All citizen reports
                      start unverified until reviewed by authorized emergency
                      coordinators.
                    </span>
                  </div>

                  <div className="rq-ov-incident-card-head">
                    <span className="rq-ov-incident-cat-badge">
                      {categoryLabel(selectedIncident.category)}
                    </span>
                    {selectedIncident.is_demo ? (
                      <span className="rq-badge rq-badge--demo" title="Simulation data">
                        Demo Simulation
                      </span>
                    ) : null}
                    <VerificationBadge
                      status={selectedIncident.verification_status}
                    />
                  </div>

                  <h3 className="rq-ov-incident-card-title">
                    {selectedIncident.summary}
                  </h3>

                  <dl className="rq-ov-incident-kv-grid">
                    <div>
                      <dt>Estimated Risk</dt>
                      <dd>
                        <span
                          className={`rq-badge rq-badge--risk rq-badge--${riskTone(
                            selectedIncident.estimated_risk,
                          )}`}
                        >
                          {selectedIncident.estimated_risk?.toUpperCase() ?? "UNKNOWN"}
                        </span>
                      </dd>
                    </div>
                    <div>
                      <dt>Observed Status</dt>
                      <dd>{selectedIncident.observed_status}</dd>
                    </div>
                    <div>
                      <dt>Location</dt>
                      <dd>
                        {selectedIncident.location.label}
                        <small className="rq-ov-coords-mono">
                          {selectedIncident.location.latitude != null &&
                          selectedIncident.location.longitude != null
                            ? ` (${formatCoordinate(
                                selectedIncident.location.latitude,
                                selectedIncident.location.longitude,
                              )})`
                            : " (Coordinates withheld)"}
                        </small>
                      </dd>
                    </div>
                    <div>
                      <dt>Observed At</dt>
                      <dd>{formatTimestamp(selectedIncident.observed_at)}</dd>
                    </div>
                  </dl>

                  <div className="rq-ov-incident-actions">
                    <button
                      type="button"
                      className="rq-button rq-button--accent"
                      onClick={() =>
                        selectIncident(selectedIncident.id, { focus: true })
                      }
                    >
                      <Icon name="search" size={14} />
                      Focus on Globe
                    </button>
                    <button
                      type="button"
                      className="rq-button rq-button--ghost"
                      onClick={() => onNavigate("/incidents")}
                    >
                      <Icon name="incident" size={14} />
                      Incident Console
                    </button>
                  </div>
                </section>
              ) : (
                <>
                  {/* Ascend-style Critical KPI Command Grid */}
                  <section
                    className="rq-ov-kpi-grid"
                    aria-label="Critical situation key performance indicators"
                  >
                    <div className="rq-ov-kpi-card">
                      <div className="rq-ov-kpi-card-head">
                        <span className="rq-ov-kpi-card-label">
                          Active Threats
                        </span>
                        <Icon name="activity" size={14} />
                      </div>
                      <div className="rq-ov-kpi-card-metric">
                        {summary.current}
                      </div>
                      <div className="rq-ov-kpi-card-sub">
                        <span>{data.eventsTotal.toLocaleString()} total loaded</span>
                        <span className="rq-ov-kpi-tag rq-ov-kpi-tag--good">
                          {summary.stale} stale
                        </span>
                      </div>
                    </div>

                    <div className="rq-ov-kpi-card">
                      <div className="rq-ov-kpi-card-head">
                        <span className="rq-ov-kpi-card-label">
                          Citizen Reports
                        </span>
                        <Icon name="incident" size={14} />
                      </div>
                      <div className="rq-ov-kpi-card-metric">
                        {reporting.incidents.length}
                      </div>
                      <div className="rq-ov-kpi-card-sub">
                        <span>{verifiedIncidentsCount} verified</span>
                        <span className="rq-ov-kpi-tag rq-ov-kpi-tag--warn">
                          {unverifiedIncidentsCount} pending
                        </span>
                      </div>
                    </div>

                    <div className="rq-ov-kpi-card">
                      <div className="rq-ov-kpi-card-head">
                        <span className="rq-ov-kpi-card-label">
                          Provider Feeds
                        </span>
                        <Icon name="database" size={14} />
                      </div>
                      <div className="rq-ov-kpi-card-metric">
                        {activeSourcesCount}
                      </div>
                      <div className="rq-ov-kpi-card-sub">
                        <span>GDACS · USGS · FIRMS · Meteo</span>
                      </div>
                    </div>

                    <div className="rq-ov-kpi-card">
                      <div className="rq-ov-kpi-card-head">
                        <span className="rq-ov-kpi-card-label">
                          Threat Posture
                        </span>
                        <Icon name="alert" size={14} />
                      </div>
                      <div className="rq-ov-kpi-card-metric rq-ov-kpi-card-metric--highlight">
                        {threatPostureLabel}
                      </div>
                      <div className="rq-ov-kpi-card-sub">
                        <span>
                          {highSeverityEventsCount > 0
                            ? `${highSeverityEventsCount} elevated warnings`
                            : "Standard monitoring"}
                        </span>
                      </div>
                    </div>
                  </section>

                  {/* Threat Distribution Visual Breakdown */}
                  <section
                    className="rq-ov-panel-section"
                    aria-label="Hazard threat breakdown"
                  >
                    <div className="rq-ov-panel-subhead">
                      <h3>Threat Distribution ({filtered.length} matching)</h3>
                      <span className="rq-ov-threat-hint">Click hazard to filter</span>
                    </div>

                    {threatDistribution.length > 0 ? (
                      <>
                        <div
                          className="rq-ov-threat-bar"
                          role="img"
                          aria-label="Proportional hazard distribution bar"
                        >
                          {threatDistribution.map((item) => (
                            <div
                              key={item.hazard}
                              className={`rq-ov-threat-seg rq-ov-threat-seg--${hazardTone(
                                item.hazard,
                              )}`}
                              style={{ width: `${item.percent}%` }}
                              title={`${item.label}: ${item.count} (${item.percent}%)`}
                            />
                          ))}
                        </div>

                        <div className="rq-ov-threat-chips-grid">
                          {threatDistribution.map((item) => {
                            const isSelected = hazards.includes(item.hazard);
                            return (
                              <button
                                key={item.hazard}
                                type="button"
                                className={`rq-ov-threat-chip${
                                  isSelected ? " is-active" : ""
                                }`}
                                onClick={() => toggleHazard(item.hazard)}
                                title={`Toggle filter for ${item.label}`}
                              >
                                <Icon
                                  name={hazardIcon(item.hazard)}
                                  size={13}
                                />
                                <span className="rq-ov-threat-chip-label">
                                  {item.label}
                                </span>
                                <span className="rq-ov-threat-chip-count">
                                  {item.count}
                                </span>
                              </button>
                            );
                          })}
                        </div>
                      </>
                    ) : (
                      <p className="rq-ov-panel-note">
                        No active hazard distribution in the current filter.
                      </p>
                    )}
                  </section>

                  {/* Operational Activity Section with Refined Tabs */}
                  <section
                    className="rq-ov-panel-section rq-ov-operational-section"
                    aria-label="Operational activity tabs"
                  >
                    <nav className="rq-ov-deck-tabs" aria-label="Deck activity views">
                      <button
                        type="button"
                        className={`rq-ov-deck-tab${
                          activeDeckTab === "events" ? " is-active" : ""
                        }`}
                        onClick={() => setActiveDeckTab("events")}
                      >
                        <Icon name="activity" size={13} />
                        <span>Disaster Records ({filtered.length})</span>
                      </button>
                      <button
                        type="button"
                        className={`rq-ov-deck-tab${
                          activeDeckTab === "incidents" ? " is-active" : ""
                        }`}
                        onClick={() => setActiveDeckTab("incidents")}
                      >
                        <Icon name="incident" size={13} />
                        <span>Citizen Reports ({reporting.incidents.length})</span>
                      </button>
                      <button
                        type="button"
                        className={`rq-ov-deck-tab${
                          activeDeckTab === "sources" ? " is-active" : ""
                        }`}
                        onClick={() => setActiveDeckTab("sources")}
                      >
                        <Icon name="database" size={13} />
                        <span>Data Sources ({data.sources.length || 4})</span>
                      </button>
                    </nav>

                    {activeDeckTab === "events" ? (
                      <div className="rq-ov-deck-tab-content">
                        {filtered.length === 0 ? (
                          <StatePanel
                            kind="empty"
                            compact
                            title="No disaster records match"
                            message="Adjust hazard or date filters to reveal records."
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
                            {filtered.slice(0, 10).map((event) => (
                              <li key={event.id}>
                                <button
                                  type="button"
                                  className="rq-ov-event-card-btn"
                                  onClick={() =>
                                    selectEvent(event.id, { focus: true })
                                  }
                                >
                                  <div className="rq-ov-event-top-row">
                                    <HazardChip
                                      hazard={event.hazard}
                                      label={event.hazard_label}
                                    />
                                    {event.source_severity ? (
                                      <SeverityBadge severity={event.source_severity} />
                                    ) : null}
                                    <FreshnessBadge value={event.freshness} />
                                  </div>
                                  <span className="rq-ov-event-title">
                                    {event.title}
                                  </span>
                                  <div className="rq-ov-event-meta">
                                    <span>
                                      {event.location.label ??
                                        "Location not supplied"}
                                    </span>
                                    {event.occurrence_at ? (
                                      <span>
                                        · {formatRelativeTime(event.occurrence_at, Date.now())}
                                      </span>
                                    ) : null}
                                  </div>
                                </button>
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    ) : null}

                    {activeDeckTab === "incidents" ? (
                      <div className="rq-ov-deck-tab-content">
                        <div className="rq-ov-safety-banner" role="status">
                          <Icon name="info" size={14} />
                          <span>
                            Citizen reports start unverified. Submission is not
                            confirmation.
                          </span>
                        </div>

                        {reporting.incidents.length === 0 ? (
                          <StatePanel
                            kind="empty"
                            compact
                            title="No citizen reports loaded"
                            message="Citizen incident reports will appear here when submitted or loaded from the backend."
                          />
                        ) : (
                          <ul className="rq-ov-incident-list">
                            {reporting.incidents.slice(0, 10).map((incident) => (
                              <li key={incident.id}>
                                <button
                                  type="button"
                                  className="rq-ov-incident-card-btn"
                                  onClick={() =>
                                    selectIncident(incident.id, { focus: true })
                                  }
                                >
                                  <div className="rq-ov-incident-top-row">
                                    <span className="rq-ov-incident-cat-badge">
                                      {categoryLabel(incident.category)}
                                    </span>
                                    {incident.is_demo ? (
                                      <span className="rq-badge rq-badge--demo">
                                        Demo
                                      </span>
                                    ) : null}
                                    <VerificationBadge
                                      status={incident.verification_status}
                                    />
                                    {incident.estimated_risk ? (
                                      <span
                                        className={`rq-badge rq-badge--risk rq-badge--${riskTone(
                                          incident.estimated_risk,
                                        )}`}
                                      >
                                        {incident.estimated_risk.toUpperCase()}
                                      </span>
                                    ) : null}
                                  </div>
                                  <span className="rq-ov-incident-summary">
                                    {incident.summary}
                                  </span>
                                  <div className="rq-ov-incident-meta">
                                    <span>{incident.location.label}</span>
                                    {incident.observed_at ? (
                                      <span>
                                        · {formatRelativeTime(incident.observed_at, Date.now())}
                                      </span>
                                    ) : null}
                                  </div>
                                </button>
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    ) : null}

                    {activeDeckTab === "sources" ? (
                      <div className="rq-ov-deck-tab-content">
                        <div className="rq-ov-sources-grid">
                          {data.sources.length === 0 ? (
                            <p className="rq-ov-panel-note">
                              Loading official data provider registry...
                            </p>
                          ) : (
                            data.sources.map((source) => (
                              <div key={source.id} className="rq-ov-source-card">
                                <div className="rq-ov-source-head">
                                  <strong>{source.name}</strong>
                                  <span
                                    className={`rq-badge rq-freshness rq-freshness--${
                                      source.freshness === "current" ? "current" : "stale"
                                    }`}
                                  >
                                    <span className="rq-dot" aria-hidden="true" />
                                    {source.freshness === "current" ? "Healthy" : "Stale"}
                                  </span>
                                </div>
                                <p className="rq-ov-source-summary">
                                  {source.category} · {source.data_format ?? "GeoJSON/API"}
                                </p>
                                <div className="rq-ov-source-footer">
                                  <small>
                                    {source.last_successful_ingestion_at
                                      ? `Last sync: ${formatRelativeTime(
                                          source.last_successful_ingestion_at,
                                          Date.now(),
                                        )}`
                                      : "No recent ingestion"}
                                  </small>
                                  {source.license_url ? (
                                    <a
                                      href={source.license_url}
                                      target="_blank"
                                      rel="noopener noreferrer"
                                      className="rq-ov-source-link"
                                    >
                                      Licence
                                    </a>
                                  ) : null}
                                </div>
                              </div>
                            ))
                          )}
                        </div>

                        <div className="rq-ov-provenance-box">
                          <h4>Imagery Provenance</h4>
                          <p className="rq-ov-panel-note">
                            {activeBasemap.label}. {activeBasemap.imageryNote}
                          </p>
                          <p className="rq-ov-panel-note rq-ov-muted">
                            NASA GIBS Blue Marble is a static reference
                            composite (native z8), not live or event-time
                            imagery. MapTiler Satellite is not integrated
                            without an approved key, licence, and quota.
                          </p>
                        </div>
                      </div>
                    ) : null}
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
