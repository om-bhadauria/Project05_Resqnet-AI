/**
 * Renderer-only globe surface shared by the Citizen WebView and, later, any
 * other embedder. It owns MapLibre, TerraDraw, basemap and AOI controls only:
 * no fetch, no router, no auth, no session, and no submission. Data arrives as
 * validated public snapshots from the host.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { getVersion } from "maplibre-gl";

import { SharedMap, type AoiCommand, type DrawingMode, type GeospatialMapApi } from "@resqnet/web-geospatial";
import {
  AOI_SCOPE_NOTE,
  BASEMAPS,
  summarizeAoi,
  type AoiGeometry,
  type AoiShape,
  type BasemapId,
} from "../lib/geospatial";
import {
  incidentMarkerFromGlobeIncident,
  markerFromGlobeEvent,
  summarizeGlobeLayers,
} from "./mapping";
import type {
  GlobeErrorPayload,
  GlobeEvent,
  GlobeIncident,
  GlobeReadyPayload,
  RequestPublicEventsPayload,
  SelectLocationPayload,
} from "./contract";
import { detectBrowserWebglSupport, type WebglSupport } from "./webgl";
import "./globe-module.css";

export interface GlobeModuleProps {
  events: GlobeEvent[];
  incidents: GlobeIncident[];
  initialBasemap?: BasemapId;
  initialCenter?: [number, number];
  initialZoom?: number;
  markerMinZoom?: number;
  selectedEventId?: string | null;
  selectedIncidentId?: string | null;
  onReady?: (payload: GlobeReadyPayload) => void;
  onError?: (payload: GlobeErrorPayload) => void;
  onRequestPublicEvents?: (payload: RequestPublicEventsPayload) => void;
  onSelectEvent?: (eventId: string) => void;
  onSelectIncident?: (incidentId: string) => void;
  onSelectLocation?: (payload: SelectLocationPayload) => void;
}

const AOI_KINDS: ReadonlyArray<{ kind: AoiShape | "edit" | "clear"; label: string }> = [
  { kind: "rectangle", label: "Rectangle" },
  { kind: "polygon", label: "Polygon" },
  { kind: "edit", label: "Edit" },
  { kind: "clear", label: "Clear" },
];

export default function GlobeModule({
  events,
  incidents,
  initialBasemap = "terrain",
  initialCenter = [78.96, 20.59],
  initialZoom = 1.98,
  markerMinZoom = 2.35,
  selectedEventId = null,
  selectedIncidentId = null,
  onReady,
  onError,
  onRequestPublicEvents,
  onSelectEvent,
  onSelectIncident,
  onSelectLocation,
}: GlobeModuleProps) {
  const [webgl, setWebgl] = useState<WebglSupport | null>(null);
  const [basemap, setBasemap] = useState<BasemapId>(initialBasemap);
  const [drawingMode, setDrawingMode] = useState<DrawingMode>("select");
  const [aoi, setAoi] = useState<AoiGeometry | null>(null);
  const [aoiCommand, setAoiCommand] = useState<AoiCommand | null>(null);
  const [aoiError, setAoiError] = useState<string | null>(null);
  const [basemapFailed, setBasemapFailed] = useState(false);
  const [rendererFailed, setRendererFailed] = useState<string | null>(null);
  const apiRef = useRef<GeospatialMapApi | null>(null);
  const commandToken = useRef(0);
  const readySent = useRef(false);
  const errorSent = useRef(false);

  const markers = useMemo(() => events.map(markerFromGlobeEvent), [events]);
  const incidentMarkers = useMemo(
    () =>
      incidents
        .map(incidentMarkerFromGlobeIncident)
        .filter((marker) => marker !== null),
    [incidents],
  );
  const counts = useMemo(
    () => summarizeGlobeLayers(events, incidents),
    [events, incidents],
  );
  const aoiSummary = useMemo(
    () => (aoi ? summarizeAoi(aoi) : null),
    [aoi],
  );
  const noNearby = useMemo(() => new Map<string, number>(), []);
  const activeBasemap =
    BASEMAPS.find((definition) => definition.id === basemap) ?? BASEMAPS[0];

  useEffect(() => {
    setWebgl(detectBrowserWebglSupport());
  }, []);

  useEffect(() => {
    onRequestPublicEvents?.({ reason: "ready" });
    // The request is a one-shot readiness signal, not a polling loop.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!webgl || webgl.supported || errorSent.current) {
      return;
    }
    errorSent.current = true;
    onError?.({
      code: "webgl_unavailable",
      message: "This device or WebView does not expose WebGL.",
    });
  }, [webgl, onError]);

  useEffect(() => {
    if (!selectedEventId) {
      return;
    }
    const event = events.find((candidate) => candidate.eventId === selectedEventId);
    if (!event) {
      return;
    }
    apiRef.current?.flyToEvent(event.longitude, event.latitude, 4);
  }, [selectedEventId, events]);

  useEffect(() => {
    if (!selectedIncidentId) {
      return;
    }
    const incident = incidents.find(
      (candidate) => candidate.incidentId === selectedIncidentId,
    );
    if (!incident) {
      return;
    }
    apiRef.current?.flyToEvent(incident.longitude, incident.latitude, 6);
  }, [selectedIncidentId, incidents]);

  const handleMapReady = () => {
    if (readySent.current) {
      return;
    }
    readySent.current = true;
    onReady?.({ mapLibreVersion: getVersion(), webgl: true });
  };

  const handleMapFailure = (message: string) => {
    setRendererFailed(message);
    if (errorSent.current) {
      return;
    }
    errorSent.current = true;
    onError?.({ code: "renderer_failure", message });
  };

  const issueAoiCommand = (kind: AoiShape | "edit" | "clear") => {
    commandToken.current += 1;
    setAoiCommand({ kind, token: commandToken.current });
  };

  if (webgl && !webgl.supported) {
    return (
      <div className="rq-globe-unavailable" role="alert">
        <strong>3D globe unavailable on this device</strong>
        <span>{webgl.reason}</span>
        <span>
          No flat map, image, or substitute globe is shown. Official events and
          public reports remain available in the app's text lists.
        </span>
      </div>
    );
  }

  return (
    <div className="rq-globe-module">
      <div className="rq-globe-canvas">
        {webgl?.supported ? (
          <SharedMap
            basemap={basemap}
            markers={markers}
            selectedId={selectedEventId}
            nearby={noNearby}
            contextMarker={null}
            focus={null}
            resetToken={0}
            aoi={aoi}
            aoiCommand={aoiCommand}
            projection="globe"
            initialCenter={initialCenter}
            initialZoom={initialZoom}
            initialPitch={0}
            initialBearing={0}
            markerMinZoom={markerMinZoom}
            showBuiltinControls
            incidents={incidentMarkers}
            selectedIncidentId={selectedIncidentId}
            riskZones={[]}
            apiRef={apiRef}
            onSelect={(eventId) => onSelectEvent?.(eventId)}
            onSelectIncident={(incidentId) => onSelectIncident?.(incidentId)}
            onLocationPick={(position) => onSelectLocation?.(position)}
            onReady={handleMapReady}
            onFailure={handleMapFailure}
            onViewport={() => undefined}
            onCursor={() => undefined}
            onAoiChange={setAoi}
            onAoiError={setAoiError}
            onAoiModeChange={setDrawingMode}
            onBasemapError={() => setBasemapFailed(true)}
            ariaLabel="RESQNET globe of official disaster events and public citizen reports"
          />
        ) : (
          <div className="rq-globe-loading" role="status">
            Preparing the globe renderer…
          </div>
        )}
        {rendererFailed ? (
          <div className="rq-globe-failure" role="alert">
            The globe renderer stopped: {rendererFailed}
          </div>
        ) : null}
      </div>

      <div className="rq-globe-toolbar" role="toolbar" aria-label="Globe layers and area tools">
        <fieldset className="rq-globe-group">
          <legend>Basemap</legend>
          {BASEMAPS.map((definition) => (
            <button
              key={definition.id}
              type="button"
              className={
                definition.id === basemap
                  ? "rq-globe-button is-active"
                  : "rq-globe-button"
              }
              aria-pressed={definition.id === basemap}
              onClick={() => {
                setBasemap(definition.id);
                setBasemapFailed(false);
              }}
            >
              {definition.label}
            </button>
          ))}
        </fieldset>
        <fieldset className="rq-globe-group">
          <legend>Area of interest</legend>
          {AOI_KINDS.map((action) => (
            <button
              key={action.kind}
              type="button"
              className={
                drawingMode === action.kind
                  ? "rq-globe-button is-active"
                  : "rq-globe-button"
              }
              aria-pressed={drawingMode === action.kind}
              onClick={() => issueAoiCommand(action.kind)}
            >
              {action.label}
            </button>
          ))}
        </fieldset>
      </div>

      <aside className="rq-globe-legend" aria-label="Globe legend and data notices">
        <div className="rq-globe-legend-row">
          <span className="rq-globe-swatch rq-globe-swatch-event" aria-hidden="true" />
          <strong>Official events</strong>
          <span>{counts.officialEvents}</span>
        </div>
        <div className="rq-globe-legend-row">
          <span className="rq-globe-swatch rq-globe-swatch-report" aria-hidden="true" />
          <strong>Public reports</strong>
          <span>{counts.publicReports}</span>
        </div>
        <p>
          Public reports are citizen submissions with approximate locations.
          They are not official events and are not verified by RESQNET.
          {counts.unverifiedReports > 0
            ? ` ${counts.unverifiedReports} ${
                counts.unverifiedReports === 1 ? "is" : "are"
              } unverified or under review.`
            : ""}
          {counts.demoReports > 0
            ? ` ${counts.demoReports} ${
                counts.demoReports === 1 ? "is a labelled demo record" : "are labelled demo records"
              }.`
            : ""}
        </p>
        <p>{activeBasemap.imageryNote}</p>
        {basemapFailed ? (
          <p className="rq-globe-warning">
            The selected basemap could not load. Markers and controls remain
            available; no substitute imagery is shown.
          </p>
        ) : null}
        {aoiError ? (
          <p className="rq-globe-warning" role="alert">
            {aoiError}
          </p>
        ) : null}
        {aoiSummary ? (
          <p className="rq-globe-aoi">
            {aoiSummary.shape === "rectangle" ? "Rectangle" : "Polygon"} ·{" "}
            {aoiSummary.areaKm2.toFixed(1)} km² · {aoiSummary.vertexCount}{" "}
            vertices
          </p>
        ) : null}
        <p className="rq-globe-scope-note">{AOI_SCOPE_NOTE}</p>
      </aside>
    </div>
  );
}
