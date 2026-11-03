import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import {
  MapContainer,
  Marker,
  TileLayer,
  Tooltip,
  useMap,
  useMapEvents,
} from "react-leaflet";

import {
  clusterMapPoints,
  createClusterIndex,
  partitionMarkers,
  type ClusterMapPoint,
} from "../lib/clusters";
import { hazardShape, hazardTone } from "../lib/hazards";
import { viewportBounds } from "../lib/mapBounds";
import type { GeoBounds } from "../lib/regions";
import { selectedMarker, type MarkerModel } from "../lib/viewModel";

const EMPTY_NEARBY = new Map<string, number>();

export const WORLD_CENTER: [number, number] = [18, 8];
export const WORLD_ZOOM = 2;
/** Phone-sized viewports cannot show the zoom-2 world width, so step out one level. */
export const COMPACT_ZOOM = 1;

/**
 * A 256 px tile world is 512 px tall at zoom 1 and 1024 px at zoom 2. The map
 * stage is up to 900 px tall, so zoom 1 cannot cover it vertically and Leaflet
 * would expose the container background as empty horizontal bands. The map's
 * minimum zoom therefore matches the zoom used for the global view instead of
 * the tile layer minimum. These bounds clamp vertical travel at the Web
 * Mercator limit while a wide longitude range keeps horizontal wrapping usable.
 */
export const WORLD_MAX_BOUNDS: [[number, number], [number, number]] = [
  [-85.0511, -540],
  [85.0511, 540],
];

function isCompactViewport(): boolean {
  return (
    typeof window !== "undefined" &&
    window.matchMedia("(max-width: 640px)").matches
  );
}

function worldZoom(): number {
  return isCompactViewport() ? COMPACT_ZOOM : WORLD_ZOOM;
}

function animationDuration(seconds: number): number {
  if (
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  ) {
    return 0;
  }
  return seconds;
}

function escapeAttribute(value: string): string {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function markerIcon(
  marker: MarkerModel,
  options: {
    selected?: boolean;
    nearby?: boolean;
    context?: boolean;
  } = {},
): L.DivIcon {
  const tone = hazardTone(marker.hazard);
  const shape = hazardShape(marker.hazard);
  const staleClass = marker.freshness === "current" ? "" : " is-stale";
  const selectedClass = options.selected ? " is-selected" : "";
  const nearbyClass = options.nearby ? " is-nearby" : "";
  const contextClass = options.context ? " is-context" : "";
  const severityClass = marker.severity ? " has-severity" : "";
  const freshnessText =
    marker.freshness === "current"
      ? "current"
      : `${marker.freshness} freshness`;
  const severityText = marker.severity
    ? `Provider severity ${marker.severity}. `
    : "";
  return L.divIcon({
    className: "rq-marker-container",
    html: `
      <span class="rq-marker rq-marker--${tone} rq-marker--shape-${shape}${staleClass}${selectedClass}${nearbyClass}${contextClass}${severityClass}"
            role="img"
            aria-label="${escapeAttribute(marker.hazardLabel)} source point, ${escapeAttribute(freshnessText)}. ${escapeAttribute(severityText)}">
        <span class="rq-marker-glyph rq-marker-glyph--${shape}" aria-hidden="true">
          <span class="rq-marker-core"></span>
        </span>
        ${marker.severity ? '<span class="rq-marker-severity" aria-hidden="true"></span>' : ""}
      </span>
    `,
    iconSize: [22, 22],
    iconAnchor: [11, 11],
    tooltipAnchor: [0, -12],
  });
}

function clusterIcon(point: ClusterMapPoint): L.DivIcon {
  const mixed = point.current < point.count;
  // Smaller circles keep dense areas from overlapping while leaving room for
  // three-digit counts in the widest tier.
  const size = point.count >= 100 ? 44 : point.count >= 10 ? 38 : 32;
  const tier = size >= 44 ? " is-large" : size <= 32 ? " is-small" : "";
  return L.divIcon({
    className: "rq-cluster-container",
    html: `
      <span class="rq-cluster${mixed ? " has-noncurrent" : ""}${tier}"
            role="img"
            aria-label="${point.count} events: ${point.current} current, ${point.stale} stale, ${point.unknown} unknown freshness. Activate to zoom in.">
        <span class="rq-cluster-count">${point.count}</span>
      </span>
    `,
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
    tooltipAnchor: [0, -size / 2],
  });
}

function MapController({
  selected,
  resetToken,
  focus,
}: {
  selected: MarkerModel | null;
  resetToken: number;
  focus: { bounds: GeoBounds; token: number } | null;
}) {
  const map = useMap();

  useEffect(() => {
    if (resetToken > 0) {
      map.flyTo(WORLD_CENTER, worldZoom(), {
        duration: animationDuration(0.6),
      });
    }
  }, [resetToken, map]);

  useEffect(() => {
    if (focus && focus.token > 0) {
      map.flyToBounds(
        [
          [focus.bounds.south, focus.bounds.west],
          [focus.bounds.north, focus.bounds.east],
        ],
        {
          padding: [26, 26],
          duration: animationDuration(0.7),
        },
      );
    }
  }, [focus, map]);

  useEffect(() => {
    if (selected) {
      map.flyTo(
        [selected.latitude, selected.longitude],
        Math.max(map.getZoom(), 3),
        { duration: animationDuration(0.6) },
      );
    }
  }, [selected, map]);

  return null;
}

function ResizeBridge() {
  const map = useMap();
  useEffect(() => {
    const container = map.getContainer();
    if (typeof ResizeObserver === "undefined") {
      return;
    }
    let frame = 0;
    const observer = new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        map.invalidateSize({ pan: false });
      });
    });
    observer.observe(container);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [map]);
  return null;
}

/**
 * react-leaflet only forwards className, id, and style to the container div, so
 * the map's accessible name has to be applied to the Leaflet element directly.
 */
function MapAccessibility({ label }: { label: string }) {
  const map = useMap();
  useEffect(() => {
    const container = map.getContainer();
    container.setAttribute("aria-label", label);
    return () => container.removeAttribute("aria-label");
  }, [map, label]);
  return null;
}

function ViewportBridge({
  onViewportChange,
}: {
  onViewportChange?: (bbox: string) => void;
}) {
  const map = useMap();
  useMapEvents({
    moveend: () => {
      onViewportChange?.(viewportBounds(map));
    },
  });
  useEffect(() => {
    onViewportChange?.(viewportBounds(map));
  }, [map, onViewportChange]);
  return null;
}

function useMarkerKeyboard(activate: () => void) {
  const markerRef = useRef<L.Marker | null>(null);
  const activateRef = useRef(activate);
  activateRef.current = activate;

  useEffect(() => {
    const element = markerRef.current?.getElement();
    if (!element) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Enter" && event.key !== " ") {
        return;
      }
      event.preventDefault();
      activateRef.current();
    };
    element.addEventListener("keydown", handleKeyDown);
    return () => element.removeEventListener("keydown", handleKeyDown);
  }, []);

  return markerRef;
}

function ClusterMarker({
  point,
  onZoom,
}: {
  point: ClusterMapPoint;
  onZoom: (point: ClusterMapPoint) => void;
}) {
  const markerRef = useMarkerKeyboard(() => onZoom(point));
  return (
    <Marker
      ref={markerRef}
      position={[point.latitude, point.longitude]}
      icon={clusterIcon(point)}
      keyboard
      zIndexOffset={800}
      title={`${point.count} events in this area`}
      eventHandlers={{ click: () => onZoom(point) }}
    >
      <Tooltip direction="top" offset={[0, -8]} opacity={0.94}>
        <div className="rq-map-tooltip">
          <strong>{point.count} events clustered</strong>
          <span>
            {point.current} current · {point.stale} stale · {point.unknown}{" "}
            unknown
          </span>
          <span>Select to zoom in</span>
        </div>
      </Tooltip>
    </Marker>
  );
}

function EventMarker({
  marker,
  selected,
  nearby = false,
  context = false,
  distanceLabel,
  onSelect,
}: {
  marker: MarkerModel;
  selected: boolean;
  nearby?: boolean;
  context?: boolean;
  distanceLabel?: string;
  onSelect: (eventId: string) => void;
}) {
  const markerRef = useMarkerKeyboard(() => onSelect(marker.eventId));
  return (
    <Marker
      ref={markerRef}
      position={[marker.latitude, marker.longitude]}
      icon={markerIcon(marker, { selected, nearby, context })}
      keyboard
      title={marker.title}
      alt={`${marker.hazardLabel} event: ${marker.title}`}
      zIndexOffset={selected ? 1200 : nearby ? 1000 : context ? 900 : 400}
      eventHandlers={{ click: () => onSelect(marker.eventId) }}
    >
      <Tooltip direction="top" offset={[0, -10]} opacity={0.92}>
        <div className="rq-map-tooltip">
          <strong>{marker.title}</strong>
          <span>
            {marker.hazardLabel} · {marker.freshness} freshness
          </span>
          {marker.severity ? (
            <span>Provider severity: {marker.severity}</span>
          ) : null}
          {nearby && distanceLabel ? (
            <span>Nearby: {distanceLabel} from selected point</span>
          ) : null}
          {context ? (
            <span>Selected event outside the current filters</span>
          ) : null}
          <span>Source-reported point</span>
        </div>
      </Tooltip>
    </Marker>
  );
}

function MarkerLayer({
  markers,
  selectedId,
  nearby,
  contextMarker,
  onSelect,
}: {
  markers: MarkerModel[];
  selectedId: string | null;
  nearby: Map<string, number>;
  contextMarker: MarkerModel | null;
  onSelect: (eventId: string) => void;
}) {
  const map = useMap();
  const [zoom, setZoom] = useState(() => map.getZoom());
  useMapEvents({
    zoomend: () => setZoom(map.getZoom()),
  });

  // Keep the selected and nearby events out of clustering so a shared detail
  // link or nearby row always shows which point it refers to, even when the
  // surrounding records would otherwise collapse into a cluster.
  const partition = useMemo(
    () => partitionMarkers(markers, selectedId, nearby.keys()),
    [markers, selectedId, nearby],
  );
  const clusterable = partition.clusterable;
  const index = useMemo(
    () => createClusterIndex(clusterable),
    [clusterable],
  );
  const points = useMemo(
    () => clusterMapPoints(index, clusterable, zoom),
    [index, clusterable, zoom],
  );

  const zoomToCluster = useCallback(
    (point: ClusterMapPoint) => {
      map.flyTo([point.latitude, point.longitude], point.expansionZoom, {
        duration: animationDuration(0.55),
      });
    },
    [map],
  );

  return (
    <>
      {points.map((point) =>
        point.kind === "cluster" ? (
          <ClusterMarker
            key={point.key}
            point={point}
            onZoom={zoomToCluster}
          />
        ) : (
          <EventMarker
            key={point.key}
            marker={point.marker}
            selected={point.marker.eventId === selectedId}
            onSelect={onSelect}
          />
        ),
      )}
      {partition.nearby.map((marker) => (
        <EventMarker
          key={`nearby-${marker.eventId}`}
          marker={marker}
          selected={false}
          nearby
          distanceLabel={
            nearby.has(marker.eventId)
              ? `${Math.round(nearby.get(marker.eventId) as number)} km`
              : undefined
          }
          onSelect={onSelect}
        />
      ))}
      {partition.selected ? (
        <EventMarker
          key={`selected-${partition.selected.eventId}`}
          marker={partition.selected}
          selected
          onSelect={onSelect}
        />
      ) : contextMarker ? (
        <EventMarker
          key={`context-${contextMarker.eventId}`}
          marker={contextMarker}
          selected
          context
          onSelect={onSelect}
        />
      ) : null}
    </>
  );
}

export default function MapCanvas({
  markers,
  selectedId,
  nearby = EMPTY_NEARBY,
  contextMarker = null,
  onSelect,
  onViewportChange,
  onTileError,
  onTilesLoaded,
  resetToken = 0,
  focus = null,
  interactive = true,
  ariaLabel = "Global disaster map",
}: {
  markers: MarkerModel[];
  selectedId: string | null;
  nearby?: Map<string, number>;
  /** Selected event outside the current filters, shown for context only. */
  contextMarker?: MarkerModel | null;
  onSelect: (eventId: string) => void;
  onViewportChange?: (bbox: string) => void;
  onTileError?: () => void;
  onTilesLoaded?: () => void;
  resetToken?: number;
  focus?: { bounds: GeoBounds; token: number } | null;
  interactive?: boolean;
  ariaLabel?: string;
}) {
  const selected =
    selectedMarker(markers, selectedId) ?? contextMarker ?? null;

  return (
    <MapContainer
      center={WORLD_CENTER}
      zoom={worldZoom()}
      minZoom={worldZoom()}
      maxZoom={18}
      maxBounds={WORLD_MAX_BOUNDS}
      maxBoundsViscosity={1}
      scrollWheelZoom={interactive}
      dragging={interactive}
      worldCopyJump
      zoomControl={interactive}
      className="rq-map"
    >
      <MapAccessibility label={ariaLabel} />
      <MapController selected={selected} resetToken={resetToken} focus={focus} />
      <ResizeBridge />
      {onViewportChange ? (
        <ViewportBridge onViewportChange={onViewportChange} />
      ) : null}
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        detectRetina
        eventHandlers={{
          tileerror: () => onTileError?.(),
          load: () => onTilesLoaded?.(),
        }}
      />
      <MarkerLayer
        markers={markers}
        selectedId={selectedId}
        nearby={nearby}
        contextMarker={contextMarker}
        onSelect={onSelect}
      />
    </MapContainer>
  );
}
