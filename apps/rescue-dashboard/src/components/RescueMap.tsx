import { useEffect, useMemo, useRef, useState } from "react";
import {
  Map as MapLibreMap,
  NavigationControl,
  Popup,
  ScaleControl,
  setWorkerUrl,
  type GeoJSONSource,
  type MapGeoJSONFeature,
} from "maplibre-gl";
import maplibreWorkerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import "maplibre-gl/dist/maplibre-gl.css";
import type { Feature, FeatureCollection, Point } from "geojson";

import { Icon } from "./Icon";
import {
  MAP_LAYERS,
  eventCoordinates,
  fitView,
  incidentCoordinates,
  projectMercator,
  unprojectMercator,
} from "../rescueState";
import {
  clusterPoints,
  eventTime,
  highestSeverity,
  primaryProviderName,
  prioritizeOfficialEvents,
  severityFor,
} from "../disasterEvents";
import { formatTime } from "../format";
import type { Coordinates, DisasterEvent, Incident, SatelliteExtentFeature } from "../types";

// Ensure MapLibre worker URL works in production
setWorkerUrl(maplibreWorkerUrl);

const TILE_SIZE = 256;
const MIN_ZOOM = 2;
const MAX_ZOOM = 17;
const CLUSTER_CELL_PX = 58;
const OSM_ATTRIBUTION = "https://www.openstreetmap.org/copyright";

interface RescueMapProps {
  incidents: Incident[];
  events: DisasterEvent[];
  satelliteExtents?: SatelliteExtentFeature[];
  selectedIncidentId: string | null;
  selectedEventId: string | null;
  eventsState: "idle" | "loading" | "loaded" | "error";
  eventsError: string | null;
  visibleLayers: Record<"incidents" | "events" | "satellite", boolean>;
  onToggleLayer: (layer: "incidents" | "events" | "satellite") => void;
  onSelectIncident: (id: string) => void;
  onSelectEvent: (event: DisasterEvent) => void;
  isDrawerOpen?: boolean;
  onToggleDrawer?: () => void;
}

interface ViewState {
  latitude: number;
  longitude: number;
  zoom: number;
}

function riskColor(risk: string): string {
  switch (risk) {
    case "high":
      return "var(--rq-bad, #cf7373)";
    case "elevated":
      return "var(--rq-warn, #d3a04a)";
    case "lower":
      return "var(--rq-accent, #68c4e2)";
    default:
      return "var(--rq-neutral, #8f9eb0)";
  }
}

function tileUrl(zoom: number, x: number, y: number): string {
  return "https://tile.openstreetmap.org/" + zoom + "/" + x + "/" + y + ".png";
}

const CLUSTER_SOURCE = "rq-rescue-clusters";
const EVENT_SOURCE = "rq-rescue-events";
const HIGHLIGHT_SOURCE = "rq-rescue-highlight";
const INCIDENT_SOURCE = "rq-rescue-incidents";

const CLUSTER_HIT_LAYER = "rq-rescue-cluster-hit";
const CLUSTER_ICON_LAYER = "rq-rescue-cluster-icon";
const EVENT_HIT_LAYER = "rq-rescue-event-hit";
const HIGHLIGHT_HALO_LAYER = "rq-rescue-highlight-halo";
const HIGHLIGHT_ICON_LAYER = "rq-rescue-highlight-icon";
const EVENT_ICON_LAYER = "rq-rescue-event-icon";
const INCIDENT_HALO_LAYER = "rq-rescue-incident-halo";
const INCIDENT_HIT_LAYER = "rq-rescue-incident-hit";
const INCIDENT_ICON_LAYER = "rq-rescue-incident-icon";

interface EventProperties {
  eventId: string;
  hazard: string;
  hazardLabel: string;
  title: string;
  freshness: string;
  severity: string | null;
  icon: string;
  role?: "selected" | "context" | "nearby";
}

interface ClusterProperties {
  cluster: true;
  count: number;
  current: number;
  stale: number;
  unknown: number;
  expansionZoom: number;
  longitude: number;
  latitude: number;
  icon: string;
}

interface IncidentProperties {
  incidentId: string;
  category: string;
  label: string;
  verificationStatus: string;
  estimatedRisk: string | null;
  isDemo: boolean;
  icon: string;
  selected: boolean;
}

type EventFeature = import("geojson").Feature<import("geojson").Point, EventProperties>;
type ClusterFeature = import("geojson").Feature<import("geojson").Point, ClusterProperties>;
type IncidentFeature = import("geojson").Feature<import("geojson").Point, IncidentProperties>;

interface EventProperties {
  eventId: string;
  hazard: string;
  hazardLabel: string;
  title: string;
  freshness: string;
  severity: string | null;
  icon: string;
  role?: "selected" | "context" | "nearby";
}

interface ClusterProperties {
  cluster: true;
  count: number;
  current: number;
  stale: number;
  unknown: number;
  expansionZoom: number;
  longitude: number;
  latitude: number;
  icon: string;
}

interface IncidentProperties {
  incidentId: string;
  category: string;
  label: string;
  verificationStatus: string;
  estimatedRisk: string | null;
  isDemo: boolean;
  icon: string;
  selected: boolean;
}

interface ClusterProperties {
  cluster: true;
  count: number;
  current: number;
  stale: number;
  unknown: number;
  expansionZoom: number;
  longitude: number;
  latitude: number;
  icon: string;
}

interface IncidentProperties {
  incidentId: string;
  category: string;
  label: string;
  verificationStatus: string;
  estimatedRisk: string | null;
  isDemo: boolean;
  icon: string;
  selected: boolean;
}

function emptyCollection(): import("geojson").FeatureCollection<import("geojson").Point> {
  return { type: "FeatureCollection", features: [] };
}

function isGeospatialFeature(
  feature: MapGeoJSONFeature,
): feature is MapGeoJSONFeature & { properties: EventProperties } {
  return typeof feature.properties?.eventId === "string";
}

function isIncidentFeature(
  feature: MapGeoJSONFeature,
): feature is MapGeoJSONFeature & { properties: IncidentProperties } {
  return typeof feature.properties?.incidentId === "string";
}

function severityToBand(severity: import("../disasterEvents").EventSeverity): "critical" | "high" | "moderate" | "low" | "unknown" {
  return severity.band;
}

export function RescueMap({
  incidents,
  events,
  satelliteExtents = [],
  selectedIncidentId,
  selectedEventId,
  eventsState,
  eventsError,
  visibleLayers,
  onToggleLayer,
  onSelectIncident,
  onSelectEvent,
  isDrawerOpen,
  onToggleDrawer,
}: RescueMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<import("maplibre-gl").Map | null>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [center, setCenter] = useState<{ latitude: number; longitude: number; zoom: number }>(() =>
    fitView(null, 1200, 600),
  );
  const [dragging, setDragging] = useState(false);
  const [layersOpen, setLayersOpen] = useState(false);
  const [selectedSatelliteExtent, setSelectedSatelliteExtent] = useState<SatelliteExtentFeature | null>(null);
  const [openClusterKey, setOpenClusterKey] = useState<string | null>(null);
  const [tileErrors, setTileErrors] = useState(0);
  const dragRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    worldX: number;
    worldY: number;
  } | null>(null);
  const didFitIncidents = useRef(false);
  const didFitEvents = useRef(false);

  const incidentPoints = useMemo(
    () =>
      incidents
        .map((incident) => incidentCoordinates(incident))
        .filter((point): point is { latitude: number; longitude: number } => point !== null),
    [incidents],
  );

  const eventPoints = useMemo(
    () =>
      events
        .map((event) => {
          const point = eventCoordinates(event);
          return point
            ? {
                id: event.id,
                latitude: point.latitude,
                longitude: point.longitude,
                event,
              }
            : null;
        })
        .filter(
          (
            item,
          ): item is {
            id: string;
            latitude: number;
            longitude: number;
            event: DisasterEvent;
          } => item !== null,
        ),
    [events],
  );

  useEffect(() => {
    const element = containerRef.current;
    if (!element) return;

    const measure = () => {
      const rect = element.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;
      const width = Math.round(rect.width);
      const height = Math.round(rect.height);
      setSize((current) =>
        current.width === width && current.height === height
          ? current
          : { width, height },
      );
    };

    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    window.addEventListener("resize", measure);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, []);

  useEffect(() => {
    if (size.width === 0 || size.height === 0) return;
    if (
      !didFitIncidents.current &&
      didFitEvents.current === false &&
      incidentPoints.length > 0 &&
      events.length === 0
    ) {
      didFitIncidents.current = true;
      setCenter(fitView(boundsOfPoints(incidentPoints), size.width, size.height));
    }
  }, [incidentPoints, events.length, size]);

  useEffect(() => {
    if (size.width === 0 || size.height === 0) return;
    if (didFitEvents.current) return;
    if (eventPoints.length > 0) {
      didFitEvents.current = true;
      setCenter(fitView(boundsOfPoints(eventPoints), size.width, size.height));
      return;
    }
    if (eventsState === "loaded" || eventsState === "error") {
      didFitEvents.current = true;
    }
  }, [eventPoints, eventsState, size]);

  useEffect(() => {
    setTileErrors(0);
  }, [center.zoom]);

  const world = projectMercator(center.latitude, center.longitude, center.zoom);
  const originX = world.x - size.width / 2;
  const originY = world.y - size.height / 2;
  const tileCount = 2 ** center.zoom;

  const tiles = useMemo(() => {
    if (size.width === 0 || size.height === 0) return [];
    const minX = Math.floor(originX / TILE_SIZE);
    const maxX = Math.floor((originX + size.width) / TILE_SIZE);
    const minY = Math.max(0, Math.floor(originY / TILE_SIZE));
    const maxY = Math.min(
      tileCount - 1,
      Math.floor((originY + size.height) / TILE_SIZE),
    );
    const result: {
      key: string;
      left: number;
      top: number;
      src: string;
    }[] = [];
    for (let x = minX; x <= maxX; x += 1) {
      for (let y = minY; y <= maxY; y += 1) {
        const wrappedX = ((x % tileCount) + tileCount) % tileCount;
        result.push({
          key: center.zoom + "/" + x + "/" + y,
          left: x * TILE_SIZE - originX,
          top: y * TILE_SIZE - originY,
          src: tileUrl(center.zoom, wrappedX, y),
        });
      }
    }
    return result;
  }, [center.zoom, originX, originY, size.height, size.width, tileCount]);

  function zoomBy(delta: number) {
    setCenter((current) => ({
      ...current,
      zoom: Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, current.zoom + delta)),
    }));
  }

  function fitIncidents() {
    setCenter(
      fitView(
        boundsOfPoints(incidentPoints),
        Math.max(size.width, 320),
        Math.max(size.height, 320),
      ),
    );
  }

  function fitEvents() {
    setCenter(
      fitView(
        boundsOfPoints(eventPoints),
        Math.max(size.width, 320),
        Math.max(size.height, 320),
      ),
    );
  }

  function screenPoint(point: Coordinates): { left: number; top: number } | null {
    const projected = projectMercator(point.latitude, point.longitude, center.zoom);
    const left = projected.x - originX;
    const top = projected.y - originY;
    if (left < -40 || top < -40 || left > size.width + 40 || top > size.height + 40) {
      return null;
    }
    return { left, top };
  }

  function polygonPointsToSvg(ring: number[][]): string | null {
    if (!ring || ring.length < 3) return null;
    const pts: string[] = [];
    for (const pt of ring) {
      if (!Array.isArray(pt) || pt.length < 2) continue;
      const lon = pt[0];
      const lat = pt[1];
      const projected = projectMercator(lat, lon, center.zoom);
      const left = projected.x - originX;
      const top = projected.y - originY;
      pts.push(`${left.toFixed(1)},${top.toFixed(1)}`);
    }
    return pts.length >= 3 ? pts.join(" ") : null;
  }

  const clusters = useMemo(
    () => clusterPoints(eventPoints, center.zoom, CLUSTER_CELL_PX),
    [eventPoints, center.zoom],
  );

  const clusterMarkers = useMemo(
    () =>
      clusters
        .map((cluster) => {
          const position = screenPoint({
            latitude: cluster.latitude,
            longitude: cluster.longitude,
          });
          return position ? { cluster, position } : null;
        })
        .filter(
          (
            item,
          ): item is {
            cluster: (typeof clusters)[number];
            position: { left: number; top: number };
          } => item !== null,
        ),
    [clusters, center.latitude, center.longitude, center.zoom, size.width, size.height],
  );

  const openCluster =
    clusterMarkers.find((item) => item.cluster.key === openClusterKey)?.cluster ?? null;

  const clusterModalEvents = openCluster
    ? prioritizeOfficialEvents(openCluster.items.map((item) => item.event)).slice(
        0,
        10,
      )
    : [];

  return (
    <div
      className={"rescue-map" + (dragging ? " dragging" : "")}
      ref={containerRef}
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        const projected = projectMercator(
          center.latitude,
          center.longitude,
          center.zoom,
        );
        dragRef.current = {
          pointerId: event.pointerId,
          startX: event.clientX,
          startY: event.clientY,
          worldX: projected.x,
          worldY: projected.y,
        };
        event.currentTarget.setPointerCapture(event.pointerId);
        setDragging(true);
      }}
      onPointerMove={(event) => {
        const drag = dragRef.current;
        if (!drag || drag.pointerId !== event.pointerId) return;
        const next = unprojectMercator(
          drag.worldX - (event.clientX - drag.startX),
          drag.worldY - (event.clientY - drag.startY),
          center.zoom,
        );
        setCenter((current) => ({
          ...current,
          latitude: next.latitude,
          longitude: next.longitude,
        }));
      }}
      onPointerUp={(event) => {
        if (dragRef.current?.pointerId === event.pointerId) {
          dragRef.current = null;
          setDragging(false);
        }
      }}
      onPointerCancel={() => {
        dragRef.current = null;
        setDragging(false);
      }}
      onDoubleClick={() => zoomBy(1)}
    >
      <div className="map-tiles" aria-hidden="true">
        {tiles.map((tile) => (
          <img
            key={tile.key}
            src={tile.src}
            alt=""
            draggable={false}
            style={{ left: tile.left, top: tile.top }}
            onError={() => setTileErrors((count) => count + 1)}
          />
        ))}
        <div className="map-grid" />
      </div>

      <div className="map-top-left">
        <span className="map-mode-chip">
          <Icon name="map" size={13} /> WGS84 GEOSPATIAL HUD
        </span>
        <span className="map-coordinates">
          {center.latitude.toFixed(4)}, {center.longitude.toFixed(4)} · z{center.zoom}
        </span>
      </div>

      <div className="map-controls" onPointerDown={(event) => event.stopPropagation()}>
        <button
          type="button"
          aria-label="Zoom in"
          title="Zoom in"
          onClick={() => zoomBy(1)}
          disabled={center.zoom >= MAX_ZOOM}
        >
          <Icon name="plus" size={16} />
        </button>
        <button
          type="button"
          aria-label="Zoom out"
          title="Zoom out"
          onClick={() => zoomBy(-1)}
          disabled={center.zoom <= MIN_ZOOM}
        >
          <Icon name="minus" size={16} />
        </button>
        <button
          type="button"
          aria-label="Fit all official events"
          title="Fit all official events"
          onClick={fitEvents}
          disabled={eventPoints.length === 0}
        >
          <Icon name="map" size={16} />
        </button>
        <button
          type="button"
          aria-label="Fit organization incidents"
          title="Fit organization incidents"
          onClick={fitIncidents}
          disabled={incidentPoints.length === 0}
        >
          <Icon name="target" size={16} />
        </button>
        <button
          type="button"
          aria-label="Map layers"
          title="Map layers"
          className={layersOpen ? "active" : ""}
          onClick={() => setLayersOpen((open) => !open)}
        >
          <Icon name="layers" size={16} />
        </button>
        {onToggleDrawer && (
          <button
            type="button"
            aria-label={isDrawerOpen ? "Collapse drawer" : "Expand drawer"}
            title={isDrawerOpen ? "Collapse drawer (Expand map to full width)" : "Expand contextual drawer"}
            className={isDrawerOpen ? "active" : ""}
            onClick={onToggleDrawer}
          >
            <Icon name="sidebar" size={16} />
          </button>
        )}
      </div>

      {layersOpen && (
        <div
          className="layer-panel"
          onPointerDown={(event) => event.stopPropagation()}
        >
          <div className="layer-panel-heading">
            <strong>Map layers</strong>
            <button
              type="button"
              aria-label="Close layer panel"
              onClick={() => setLayersOpen(false)}
            >
              <Icon name="close" size={14} />
            </button>
          </div>
          {MAP_LAYERS.map((layer) => {
            const available =
              layer.available &&
              (layer.id === "incidents" || layer.id === "events" || layer.id === "satellite");
            const checked =
              layer.id === "incidents"
                ? visibleLayers.incidents
                : layer.id === "events"
                ? visibleLayers.events
                : layer.id === "satellite"
                ? visibleLayers.satellite
                : false;
            return (
              <div
                className={"layer-row " + (available ? "" : "unavailable")}
                key={layer.id}
                title={layer.note}
              >
                <span className={"layer-swatch " + layer.id} />
                <div>
                  <strong>{layer.label}</strong>
                  <span>{layer.note}</span>
                </div>
                {available ? (
                  <input
                    type="checkbox"
                    checked={checked}
                    aria-label={"Toggle " + layer.label}
                    onChange={() =>
                      onToggleLayer(layer.id as "incidents" | "events" | "satellite")
                    }
                  />
                ) : (
                  <span className="layer-unavailable">N/A</span>
                )}
              </div>
            );
          })}
        </div>
      )}

      <div className="map-markers">
        {/* Satellite flood / water extent polygons */}
        {visibleLayers.satellite && satelliteExtents.length > 0 && (
          <svg
            className="map-satellite-svg"
            style={{
              position: "absolute",
              top: 0,
              left: 0,
              width: "100%",
              height: "100%",
              pointerEvents: "none",
              zIndex: 1,
            }}
            aria-label="Satellite flood extent overlays"
          >
            {satelliteExtents.map((ext) => {
              const geom = ext.geometry;
              if (!geom) return null;
              const rings: number[][][] =
                geom.type === "Polygon"
                  ? (geom.coordinates as unknown as number[][][])
                  : geom.type === "MultiPolygon"
                  ? (geom.coordinates as unknown as number[][][][]).map((p) => p[0])
                  : [];

              const category =
                ext.properties.satellite_evidence?.evidence_category ??
                "surface_water_observation";
              const isChange = category === "potential_flood_change";
              const strokeColor = isChange ? "#e07a5f" : "#4fa8d1";
              const fillColor = isChange
                ? "rgba(224, 122, 95, 0.35)"
                : "rgba(79, 168, 209, 0.28)";

              return rings.map((ring, rIdx) => {
                const ptsStr = polygonPointsToSvg(ring);
                if (!ptsStr) return null;
                return (
                  <polygon
                    key={`${ext.id}-ring-${rIdx}`}
                    points={ptsStr}
                    fill={fillColor}
                    stroke={strokeColor}
                    strokeWidth="2"
                    strokeDasharray={isChange ? undefined : "5 3"}
                    style={{ pointerEvents: "auto", cursor: "pointer" }}
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelectedSatelliteExtent(ext);
                    }}
                  >
                    <title>{`${ext.properties.title} (${ext.properties.satellite_evidence?.area_km2 ?? "N/A"} km²)`}</title>
                  </polygon>
                );
              });
            })}
          </svg>
        )}

        {visibleLayers.incidents &&
          incidents.map((incident) => {
            const point = incidentCoordinates(incident);
            if (!point) return null;
            const position = screenPoint(point);
            if (!position) return null;
            const selected = incident.id === selectedIncidentId;
            return (
              <button
                type="button"
                key={incident.id}
                className={
                  "incident-marker risk-" +
                  incident.estimated_risk +
                  " verification-" +
                  incident.verification_status +
                  (selected ? " selected" : "")
                }
                style={{
                  left: position.left,
                  top: position.top,
                  ["--marker-color" as string]: riskColor(
                    incident.estimated_risk,
                  ),
                }}
                onPointerDown={(event) => event.stopPropagation()}
                onClick={() => onSelectIncident(incident.id)}
                title={
                  incident.location.label +
                  " · " +
                  incident.estimated_risk +
                  " risk · " +
                  incident.verification_status
                }
              >
                <span className="marker-core" />
                {selected && (
                  <span className="marker-label">{incident.location.label}</span>
                )}
              </button>
            );
          })}

        {visibleLayers.events &&
          clusterMarkers.map(({ cluster, position }) => {
            const isCluster = cluster.items.length > 1;
            if (!isCluster) {
              const event = cluster.items[0].event;
              const severity = severityFor(event);
              const selected = event.id === selectedEventId;
              return (
                <button
                  type="button"
                  key={cluster.key}
                  className={
                    "event-marker sev-" +
                    severity.band +
                    (selected ? " selected" : "")
                  }
                  style={{ left: position.left, top: position.top }}
                  onPointerDown={(pointerEvent) => pointerEvent.stopPropagation()}
                  onClick={() => onSelectEvent(event)}
                  title={
                    event.title +
                    " · " +
                    severity.label +
                    " · " +
                    primaryProviderName(event)
                  }
                >
                  <span />
                  {selected && (
                    <span className="marker-label">{event.title}</span>
                  )}
                </button>
              );
            }
            const band = highestSeverity(cluster.items.map((item) => item.event));
            const count = cluster.items.length;
            return (
              <button
                type="button"
                key={cluster.key}
                className={
                  "event-cluster-marker sev-" +
                  band +
                  (count >= 20 ? " cluster-lg" : count >= 5 ? " cluster-md" : "")
                }
                style={{ left: position.left, top: position.top }}
                onPointerDown={(pointerEvent) => pointerEvent.stopPropagation()}
                onClick={() =>
                  setOpenClusterKey((current) =>
                    current === cluster.key ? null : cluster.key,
                  )
                }
                title={count + " official events in this cell"}
              >
                {count}
              </button>
            );
          })}
      </div>

      {openCluster && (
        <div
          className="map-cluster-card"
          onPointerDown={(event) => event.stopPropagation()}
        >
          <div className="map-event-heading">
            <span className="event-kind">
              {openCluster.items.length} OFFICIAL EVENTS IN THIS AREA
            </span>
            <button
              type="button"
              aria-label="Close cluster list"
              onClick={() => setOpenClusterKey(null)}
            >
              <Icon name="close" size={14} />
            </button>
          </div>
          <ol className="cluster-event-list">
            {clusterModalEvents.map((event) => {
              const severity = severityFor(event);
              return (
                <li key={event.id}>
                  <button
                    type="button"
                    onClick={() => {
                      onSelectEvent(event);
                      setOpenClusterKey(null);
                    }}
                  >
                    <span className={"sev-dot " + severity.band} />
                    <span>
                      <strong>{event.title}</strong>
                      <span>
                        {severity.label} · {primaryProviderName(event)} ·{" "}
                        {eventTime(event)
                          ? formatTime(eventTime(event)!)
                          : "time unavailable"}
                      </span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ol>
          {openCluster.items.length > clusterModalEvents.length && (
            <span className="hint">
              {openCluster.items.length - clusterModalEvents.length} more
              events in this cluster. Zoom in to separate them.
            </span>
          )}
          <button
            type="button"
            className="cluster-zoom-button"
            onClick={() => {
              setCenter({
                latitude: openCluster.latitude,
                longitude: openCluster.longitude,
                zoom: Math.min(MAX_ZOOM, center.zoom + 2),
              });
              setOpenClusterKey(null);
            }}
          >
            <Icon name="plus" size={14} /> Zoom into this area
          </button>
        </div>
      )}

      <div className="map-legend" onPointerDown={(event) => event.stopPropagation()}>
        <span>
          <i className="legend-dot high" /> High-risk incident
        </span>
        <span>
          <i className="legend-dot elevated" /> Elevated
        </span>
        <span>
          <i className="legend-dot lower" /> Lower assessed
        </span>
        <span>
          <i className="legend-diamond sev-critical" /> Event severity
        </span>
        <span>
          <i className="legend-cluster" /> Cluster count
        </span>
        <span>
          <i style={{ display: "inline-block", width: 10, height: 10, background: "rgba(79, 168, 209, 0.4)", border: "1.5px dashed #4fa8d1", verticalAlign: "middle", marginRight: 4 }} /> Surface Water
        </span>
        <span>
          <i style={{ display: "inline-block", width: 10, height: 10, background: "rgba(224, 122, 95, 0.4)", border: "1.5px solid #e07a5f", verticalAlign: "middle", marginRight: 4 }} /> Flood Change
        </span>
      </div>

      {selectedSatelliteExtent && (
        <div
          className="satellite-extent-popup-card"
          style={{
            position: "absolute",
            bottom: 50,
            left: 20,
            zIndex: 10,
            maxWidth: 380,
            background: "rgba(18, 24, 38, 0.95)",
            border: "1px solid rgba(79, 168, 209, 0.4)",
            borderRadius: 8,
            padding: "14px 16px",
            boxShadow: "0 8px 24px rgba(0,0,0,0.5)",
            backdropFilter: "blur(8px)",
          }}
          onPointerDown={(e) => e.stopPropagation()}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 8 }}>
            <div>
              <span
                style={{
                  display: "inline-block",
                  fontSize: 10,
                  fontWeight: 700,
                  letterSpacing: "0.5px",
                  padding: "2px 6px",
                  borderRadius: 4,
                  background:
                    selectedSatelliteExtent.properties.satellite_evidence?.evidence_category === "potential_flood_change"
                      ? "rgba(224, 122, 95, 0.2)"
                      : "rgba(79, 168, 209, 0.2)",
                  color:
                    selectedSatelliteExtent.properties.satellite_evidence?.evidence_category === "potential_flood_change"
                      ? "#e07a5f"
                      : "#4fa8d1",
                  border: `1px solid ${
                    selectedSatelliteExtent.properties.satellite_evidence?.evidence_category === "potential_flood_change"
                      ? "#e07a5f"
                      : "#4fa8d1"
                  }`,
                }}
              >
                {selectedSatelliteExtent.properties.satellite_evidence?.evidence_category === "potential_flood_change"
                  ? "POTENTIAL FLOOD CHANGE"
                  : "SURFACE WATER OBSERVATION"}
              </span>
              <h4 style={{ margin: "6px 0 2px 0", fontSize: 13, color: "#fff" }}>
                {selectedSatelliteExtent.properties.title}
              </h4>
            </div>
            <button
              type="button"
              onClick={() => setSelectedSatelliteExtent(null)}
              style={{
                background: "transparent",
                border: "none",
                color: "#8f9eb0",
                cursor: "pointer",
                padding: 4,
              }}
              aria-label="Close extent details"
            >
              <Icon name="close" size={14} />
            </button>
          </div>
          <p style={{ margin: "0 0 8px 0", fontSize: 11, color: "#a0aec0", lineHeight: 1.4 }}>
            {selectedSatelliteExtent.properties.uncertainty_note}
          </p>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "4px 8px", fontSize: 11, borderTop: "1px solid rgba(255,255,255,0.08)", paddingTop: 6 }}>
            <div>
              <span style={{ color: "#718096" }}>Sensor: </span>
              <strong style={{ color: "#cbd5e0" }}>
                {selectedSatelliteExtent.properties.satellite_evidence?.mission ?? "Sentinel"}{" "}
                ({selectedSatelliteExtent.properties.satellite_evidence?.sensor ?? "SAR/MSI"})
              </strong>
            </div>
            <div>
              <span style={{ color: "#718096" }}>Extent Area: </span>
              <strong style={{ color: "#cbd5e0" }}>
                {selectedSatelliteExtent.properties.satellite_evidence?.area_km2
                  ? `${selectedSatelliteExtent.properties.satellite_evidence.area_km2.toFixed(1)} km²`
                  : "N/A"}
              </strong>
            </div>
            <div>
              <span style={{ color: "#718096" }}>Baseline Status: </span>
              <strong style={{ color: "#cbd5e0" }}>
                {selectedSatelliteExtent.properties.satellite_evidence?.baseline_status ?? "unavailable"}
              </strong>
            </div>
            <div>
              <span style={{ color: "#718096" }}>Cloud Mask: </span>
              <strong style={{ color: "#cbd5e0" }}>
                {selectedSatelliteExtent.properties.satellite_evidence?.scl_status ?? "N/A"}
              </strong>
            </div>
          </div>
          <div style={{ marginTop: 8, fontSize: 10, color: "#cbd5e0", background: "rgba(255,255,255,0.04)", padding: "4px 8px", borderRadius: 4 }}>
            <em>Notice: Satellite surface water extent does not automatically verify citizen reports or confirm flooded dwellings. Field verification required.</em>
          </div>
        </div>
      )}

      <div className="map-footer">
        <span>
          Reference street tiles © OpenStreetMap contributors ·{" "}
          <a href={OSM_ATTRIBUTION} target="_blank" rel="noreferrer noopener">
            copyright
          </a>
          . Basemap is context only, not hazard or damage imagery.
        </span>
        <div>
          {eventsState === "loading" ? (
            <span className="events-count">Loading all official events…</span>
          ) : eventsState === "error" ? (
            <span className="events-error" title={eventsError ?? undefined}>
              Official event layer unavailable
            </span>
          ) : (
            <span className="events-count">
              {events.length} filtered official events · {clusterMarkers.length}{" "}
              markers / clusters
            </span>
          )}
        </div>
      </div>

      {tileErrors >= 3 && (
        <div className="map-tile-warning">
          <Icon name="warning" size={14} /> Basemap tiles are unavailable.
          Incident and event markers remain accurate to the stored coordinates.
        </div>
      )}

      {visibleLayers.incidents &&
        incidentPoints.length === 0 &&
        selectedEventId !== null && (
          <div className="map-empty compact">
            <strong>No mapped organization incidents</strong>
            <span>
              This organization record set has no stored WGS84 coordinates. The
              selected official event is not an operational incident.
            </span>
          </div>
        )}
    </div>
  );
}

function boundsOfPoints(points: { latitude: number; longitude: number }[]) {
  if (points.length === 0) return null;
  let minLat = 90;
  let minLon = 180;
  let maxLat = -90;
  let maxLon = -180;
  for (const point of points) {
    minLat = Math.min(minLat, point.latitude);
    maxLat = Math.max(maxLat, point.latitude);
    minLon = Math.min(minLon, point.longitude);
    maxLon = Math.max(maxLon, point.longitude);
  }
  return { minLat, minLon, maxLat, maxLon };
}