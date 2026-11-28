import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import "../styles/satellite.css";
import {
  MapContainer,
  Marker,
  Polygon,
  Popup,
  TileLayer,
  Tooltip,
  useMap,
  useMapEvents,
} from "react-leaflet";
import type * as Leaflet from "leaflet";

import { ApiClient, resolveApiBaseUrl } from "../lib/api";
import { useOperatorSession } from "../data/OperatorSessionContext";
import type { GeoJsonPolygon } from "../lib/types";
import type { NavItem } from "../lib/nav";
import StatePanel from "../components/StatePanel";
import Icon from "../components/Icon";

const apiBaseUrl =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") ??
  "http://localhost:8000/api/v1";

const BENGALURU_DEMO_CENTER: [number, number] = [12.975, 77.598];
const DEFAULT_MAP_ZOOM = 13;

type SatelliteCollection = "sentinel-1-grd" | "sentinel-2-l2a";

type SatelliteJobStatus =
  | "queued"
  | "running"
  | "succeeded"
  | "failed"
  | "blocked"
  | "cancelled";

type SatelliteResultStatus = "succeeded" | "failed" | "no_data";

type SatelliteStorageStatus =
  | "not_stored"
  | "queued"
  | "downloading"
  | "verifying"
  | "stored"
  | "failed"
  | "interrupted"
  | "quarantined"
  | "cancelled";

interface AoiBbox {
  west: number;
  south: number;
  east: number;
  north: number;
}

interface AoiCentroid {
  latitude: number;
  longitude: number;
}

interface AoiResponse {
  id: string;
  name: string;
  description: string | null;
  geometry: Record<string, unknown>;
  bbox: AoiBbox;
  centroid: AoiCentroid;
  area_km2: number;
  created_at: string;
  updated_at: string;
}

const PRESET_DEMO_AOIS: AoiResponse[] = [
  {
    id: "demo-aoi-assam-brahmaputra",
    name: "Assam Brahmaputra Basin (Guwahati Reach)",
    description: "High-risk riverine flood sector along the Brahmaputra corridor with rapid monsoon inundation dynamics.",
    geometry: {
      type: "Polygon",
      coordinates: [
        [
          [91.65, 26.10],
          [91.85, 26.10],
          [91.85, 26.25],
          [91.65, 26.25],
          [91.65, 26.10],
        ],
      ],
    },
    bbox: { west: 91.65, south: 26.10, east: 91.85, north: 26.25 },
    centroid: { latitude: 26.175, longitude: 91.750 },
    area_km2: 384.6,
    created_at: "2026-10-15T08:00:00.000Z",
    updated_at: "2026-10-15T08:00:00.000Z",
  },
  {
    id: "demo-aoi-cuttack-mahanadi",
    name: "Cuttack Mahanadi Delta Sector",
    description: "Vulnerable deltaic plains prone to cyclone-induced tidal surge and upstream river discharge confluence.",
    geometry: {
      type: "Polygon",
      coordinates: [
        [
          [85.78, 20.38],
          [85.98, 20.38],
          [85.98, 20.54],
          [85.78, 20.54],
          [85.78, 20.38],
        ],
      ],
    },
    bbox: { west: 85.78, south: 20.38, east: 85.98, north: 20.54 },
    centroid: { latitude: 20.460, longitude: 85.880 },
    area_km2: 342.1,
    created_at: "2026-10-18T10:30:00.000Z",
    updated_at: "2026-10-18T10:30:00.000Z",
  },
  {
    id: "demo-aoi-wayanad-landslide",
    name: "Wayanad Landslide Drainage Basin",
    description: "Steep topography drainage corridor with severe monsoon slope saturation and debris flow tracking.",
    geometry: {
      type: "Polygon",
      coordinates: [
        [
          [76.05, 11.60],
          [76.21, 11.60],
          [76.21, 11.76],
          [76.05, 11.76],
          [76.05, 11.60],
        ],
      ],
    },
    bbox: { west: 76.05, south: 11.60, east: 76.21, north: 11.76 },
    centroid: { latitude: 11.680, longitude: 76.130 },
    area_km2: 308.4,
    created_at: "2026-10-22T14:15:00.000Z",
    updated_at: "2026-10-22T14:15:00.000Z",
  },
];

interface ProductResponse {
  id: string;
  provider: string;
  collection: string;
  provider_product_id: string;
  mission: string;
  product_type: string;
  platform: string | null;
  instrument: string | null;
  acquired_at: string;
  bbox: AoiBbox;
  footprint: Record<string, unknown>;
  polarisation: string | null;
  orbit_direction: string | null;
  relative_orbit: number | null;
  size_bytes: number | null;
  online: boolean | null;
  cloud_cover_percent: number | null;
  provider_metadata: Record<string, string | number | boolean | null>;
  discovered_at: string;
  updated_at: string;
}

interface DiscoveryRequest {
  aoi_id: string;
  start: string;
  end: string;
  collections: SatelliteCollection[];
  limit: number;
  cloud_cover_max?: number;
  tile_id?: string;
  polarisation?: string[];
  orbit_direction?: string;
  relative_orbit?: number;
}

interface DiscoveryResponse {
  aoi_id: string;
  provider: string;
  collections: string[];
  window_start: string;
  window_end: string;
  requested_limit: number;
  returned_count: number;
  created_count: number;
  updated_count: number;
  unchanged_count: number;
  skipped_count: number;
  truncated: boolean;
  discovered_at: string;
  products: ProductResponse[];
  limitations: string[];
}

interface AcquisitionCreate {
  aoi_id: string;
  baseline_product_id: string;
  event_product_id: string;
  reason: string;
}

interface AcquisitionResponse {
  id: string;
  aoi_id: string;
  baseline_product_id: string;
  event_product_id: string;
  status: "candidate";
  time_gap_hours: number;
  quality_flags: string[];
  created_at: string;
  updated_at: string;
}

interface JobCreate {
  acquisition_id: string;
  parameters: Record<string, string | number | boolean | null>;
  reason: string;
}

interface JobResponse {
  id: string;
  aoi_id: string;
  acquisition_id: string;
  algorithm: string;
  method_version: string;
  parameters: Record<string, string | number | boolean | null>;
  status: SatelliteJobStatus;
  processor: string;
  processor_available: boolean;
  progress_percent: number;
  error_category: string | null;
  error_detail: string | null;
  requested_at: string;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  updated_at: string;
}

interface ResultProvenance {
  provider: string;
  provider_url: string;
  attribution: string;
  license: string;
  retrieval: "provider_catalog";
  baseline_product_id: string;
  event_product_id: string;
  algorithm: string;
  method_version: string;
}

interface ExtentResponse {
  id: string;
  geometry: Record<string, unknown>;
  area_km2: number;
  method_version: string;
  confidence: "unassessed" | "low" | "medium" | "high";
  quality: Record<string, unknown>;
  is_demo: boolean;
  created_at: string;
}

interface ResultResponse {
  id: string;
  job_id: string;
  aoi_id: string;
  acquisition_id: string;
  status: SatelliteResultStatus;
  method_version: string;
  algorithm: string;
  parameters: Record<
    string,
    | string
    | number
    | boolean
    | null
    | string[]
    | number[]
    | boolean[]
  >;
  baseline_product_id: string;
  event_product_id: string;
  computed_at: string | null;
  extent_area_km2: number | null;
  flood_pixel_count: number | null;
  valid_pixel_count: number | null;
  no_data_pixel_count: number | null;
  confidence: "unassessed" | "low" | "medium" | "high";
  quality: Record<string, unknown>;
  limitations: string[];
  error_category: string | null;
  error_detail: string | null;
  is_demo: boolean;
  created_at: string;
  provenance: ResultProvenance;
  flood_extents: ExtentResponse[];
}

interface ProductStorageResponse {
  product_id: string;
  status: SatelliteStorageStatus;
  locator: string | null;
  catalog_size_bytes: number | null;
  file_size_bytes: number | null;
  sha256: string | null;
  checksum_verified: boolean;
  file_present: boolean;
  progress_percent: number;
  download_started_at: string | null;
  download_completed_at: string | null;
  verified_at: string | null;
  error_category: string | null;
  error_detail: string | null;
}

interface Envelope<T> {
  data: T;
  meta: { request_id: string; [key: string]: unknown };
}

interface PaginatedEnvelope<T> {
  data: T[];
  meta: {
    request_id: string;
    limit: number;
    offset: number;
    count: number;
    total: number;
  };
}

const jobStatusColors: Record<SatelliteJobStatus, string> = {
  queued: "#8f9eb0",
  running: "#68c4e2",
  succeeded: "#5fb99c",
  failed: "#cf7373",
  blocked: "#d3a04a",
  cancelled: "#7c8b9d",
};

const jobStatusLabels: Record<SatelliteJobStatus, string> = {
  queued: "Queued",
  running: "Running",
  succeeded: "Succeeded",
  failed: "Failed",
  blocked: "Blocked",
  cancelled: "Cancelled",
};

const storageStatusColors: Record<SatelliteStorageStatus, string> = {
  not_stored: "#7c8b9d",
  queued: "#8f9eb0",
  downloading: "#68c4e2",
  verifying: "#d3a04a",
  stored: "#5fb99c",
  failed: "#cf7373",
  interrupted: "#d3a04a",
  quarantined: "#d3a04a",
  cancelled: "#7c8b9d",
};

const storageStatusLabels: Record<SatelliteStorageStatus, string> = {
  not_stored: "Not Stored",
  queued: "Queued",
  downloading: "Downloading",
  verifying: "Verifying",
  stored: "Stored",
  failed: "Failed",
  interrupted: "Interrupted",
  quarantined: "Quarantined",
  cancelled: "Cancelled",
};

function formatTime(value: string): string {
  return new Intl.DateTimeFormat(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    month: "short",
    day: "numeric",
    timeZone: "UTC",
    timeZoneName: "short",
  }).format(new Date(value));
}

function displayLabel(value: string): string {
  return value.replaceAll("_", " ");
}

function StatusPill({
  tone,
  children,
}: {
  tone: string;
  children: string;
}) {
  return <span className={"pill " + tone}>{children}</span>;
}

function createPickerIcon(): L.DivIcon {
  return L.divIcon({
    className: "picker-marker-container",
    html: `
      <div class="picker-marker-pin">
        <span class="picker-marker-badge">📍</span>
      </div>
    `,
    iconSize: [32, 42],
    iconAnchor: [16, 42],
    popupAnchor: [0, -38],
  });
}

function MapViewController({
  center,
  zoom,
}: {
  center: [number, number] | null;
  zoom: number | null;
}) {
  const map = useMap();
  useEffect(() => {
    if (center) {
      map.setView(center, zoom ?? DEFAULT_MAP_ZOOM, { animate: true });
    }
  }, [center, zoom, map]);
  return null;
}

function LocationClickCapture({
  onSelect,
}: {
  onSelect: (lat: number, lon: number) => void;
}) {
  useMapEvents({
    click(e) {
      onSelect(
        Number(e.latlng.lat.toFixed(6)),
        Number(e.latlng.lng.toFixed(6)),
      );
    },
  });
  return null;
}

function LocationPickerMapController({
  coords,
}: {
  coords: { lat: number; lng: number } | null;
}) {
  const map = useMap();
  useEffect(() => {
    if (coords) {
      map.setView([coords.lat, coords.lng], Math.max(map.getZoom(), 15), {
        animate: true,
      });
    }
  }, [coords, map]);
  return null;
}

function GeoJsonLayer({
  geojson,
  style,
  onEachFeature,
}: {
  geojson: GeoJSON.Feature | GeoJSON.FeatureCollection | null;
  style?: (feature: GeoJSON.Feature) => Leaflet.PathOptions;
  onEachFeature?: (feature: GeoJSON.Feature, layer: L.Layer) => void;
}) {
  useEffect(() => {
    if (!geojson) return;
    // We're using a side-effect approach since react-leaflet doesn't have a direct GeoJSON component
  }, [geojson]);
  return null;
}

export default function SatellitePage() {
  const operator = useOperatorSession();
  const [client] = useState(
    () => new ApiClient({ baseUrl: resolveApiBaseUrl(import.meta.env) }),
  );

  // AOI state
  const [aois, setAoIs] = useState<AoiResponse[]>([]);
  const [selectedAoi, setSelectedAoi] = useState<AoiResponse | null>(null);
  const [isLoadingAoIs, setIsLoadingAoIs] = useState(true);
  const [aoiError, setAoiError] = useState<string | null>(null);

  // AOI creation modal
  const [showCreateAoi, setShowCreateAoi] = useState(false);
  const [createAoiName, setCreateAoiName] = useState("");
  const [createAoiDescription, setCreateAoiDescription] = useState("");
  const [createAoiCoords, setCreateAoiCoords] = useState<{
    lat: number;
    lng: number;
  } | null>(null);
  const [createAoiManualLat, setCreateAoiManualLat] = useState("");
  const [createAoiManualLon, setCreateAoiManualLon] = useState("");
  const [isCreatingAoi, setIsCreatingAoi] = useState(false);
  const [createAoiError, setCreateAoiError] = useState<string | null>(null);
  const [isLocatingAoi, setIsLocatingAoi] = useState(false);
  const [createAoiGeoError, setCreateAoiGeoError] = useState<string | null>(null);

  // Discovery state
  const [discovery, setDiscovery] = useState<DiscoveryResponse | null>(null);
  const [isDiscovering, setIsDiscovering] = useState(false);
  const [discoveryError, setDiscoveryError] = useState<string | null>(null);
  const [discoveryParams, setDiscoveryParams] = useState<Partial<DiscoveryRequest>>({
    start: new Date(Date.now() - 60 * 24 * 60 * 60 * 1000).toISOString(),
    end: new Date().toISOString(),
    collections: ["sentinel-2-l2a"],
    limit: 25,
    cloud_cover_max: 30,
  });

  // Acquisition state
  const [acquisitions, setAcquisitions] = useState<AcquisitionResponse[]>([]);
  const [isLoadingAcquisitions, setIsLoadingAcquisitions] = useState(false);
  const [acquisitionError, setAcquisitionError] = useState<string | null>(null);

  // Job state
  const [jobs, setJobs] = useState<JobResponse[]>([]);
  const [isLoadingJobs, setIsLoadingJobs] = useState(false);
  const [jobError, setJobError] = useState<string | null>(null);

  // Results state
  const [results, setResults] = useState<ResultResponse[]>([]);
  const [isLoadingResults, setIsLoadingResults] = useState(false);
  const [resultsError, setResultsError] = useState<string | null>(null);

  // Product storage state
  const [productStorage, setProductStorage] = useState<
    Map<string, ProductStorageResponse>
  >(new Map());
  const [isLoadingStorage, setIsLoadingStorage] = useState(false);

  // Helper to get storage status for a product
  const getStorageStatus = useCallback(
    (productId: string): SatelliteStorageStatus => {
      return productStorage.get(productId)?.status ?? "not_stored";
    },
    [productStorage],
  );

  // Helper to convert token from string | null to string | undefined
  const getAuthToken = useCallback((): string | undefined => {
    const token = operator.getToken();
    return token ?? undefined;
  }, [operator]);

  // Map state
  const [mapCenter, setMapCenter] = useState<[number, number] | null>(
    BENGALURU_DEMO_CENTER,
  );
  const [mapZoom, setMapZoom] = useState<number | null>(DEFAULT_MAP_ZOOM);
  const [selectedProductIds, setSelectedProductIds] = useState<
    Set<string>
  >(new Set());

  // Workflow step
  const [activeStep, setActiveStep] = useState<
    "aoi" | "discovery" | "acquisition" | "jobs" | "results"
  >("aoi");

  // Layer visibility toggles
  const [showAoiLayer, setShowAoiLayer] = useState(true);
  const [showFootprintsLayer, setShowFootprintsLayer] = useState(true);
  const [showExtentsLayer, setShowExtentsLayer] = useState(true);

  // Quick date presets for scene discovery
  const setDiscoveryPreset = useCallback((days: number) => {
    const end = new Date();
    const start = new Date(Date.now() - days * 24 * 60 * 60 * 1000);
    setDiscoveryParams((prev) => ({
      ...prev,
      start: start.toISOString().slice(0, 19) + ".000Z",
      end: end.toISOString().slice(0, 19) + ".000Z",
    }));
  }, []);

  // Load AOIs on mount
  useEffect(() => {
    void loadAoIs();
  }, []);

  const loadAoIs = useCallback(async () => {
    setIsLoadingAoIs(true);
    setAoiError(null);
    try {
      const response = await client.get<PaginatedEnvelope<AoiResponse>>(
        "/satellite/aois",
        { token: getAuthToken() },
      );
      setAoIs(response.data);
    } catch (err) {
      setAoiError(
        err instanceof Error ? err.message : "Failed to load AOIs",
      );
    } finally {
      setIsLoadingAoIs(false);
    }
  }, [client, getAuthToken]);

  const [isSigningIn, setIsSigningIn] = useState(false);
  const [signInFeedback, setSignInFeedback] = useState<string | null>(null);

  const handleQuickDemoSignIn = async () => {
    setIsSigningIn(true);
    setSignInFeedback(null);
    try {
      await operator.login("operator@demo.resqnet.local", "demo-passphrase-2026");
      setSignInFeedback("Signed in successfully as Demo Operator.");
      await loadAoIs();
    } catch (err) {
      setSignInFeedback(err instanceof Error ? err.message : "Sign-in failed");
    } finally {
      setIsSigningIn(false);
    }
  };

  const displayedAoIs = useMemo(() => {
    if (aois.length > 0) return aois;
    return PRESET_DEMO_AOIS;
  }, [aois]);

  const loadAcquisitions = useCallback(async (aoiId?: string) => {
    setIsLoadingAcquisitions(true);
    setAcquisitionError(null);
    try {
      const query: Record<string, string> = {};
      if (aoiId) query.aoi_id = aoiId;
      const response = await client.get<PaginatedEnvelope<AcquisitionResponse>>(
        "/satellite/acquisitions",
        { query, token: getAuthToken() },
      );
      setAcquisitions(response.data);
    } catch (err) {
      setAcquisitionError(
        err instanceof Error ? err.message : "Failed to load acquisitions",
      );
    } finally {
      setIsLoadingAcquisitions(false);
    }
  }, [client, getAuthToken]);

  const loadJobs = useCallback(async (acquisitionId?: string) => {
    setIsLoadingJobs(true);
    setJobError(null);
    try {
      const query: Record<string, string> = {};
      if (acquisitionId) query.acquisition_id = acquisitionId;
      const response = await client.get<PaginatedEnvelope<JobResponse>>(
        "/satellite/jobs",
        { query, token: getAuthToken() },
      );
      setJobs(response.data);
    } catch (err) {
      setJobError(
        err instanceof Error ? err.message : "Failed to load jobs",
      );
    } finally {
      setIsLoadingJobs(false);
    }
  }, [client, getAuthToken]);

  const loadResults = useCallback(async (jobId?: string, aoiId?: string) => {
    setIsLoadingResults(true);
    setResultsError(null);
    try {
      const query: Record<string, string> = {};
      if (jobId) query.job_id = jobId;
      if (aoiId) query.aoi_id = aoiId;
      const response = await client.get<PaginatedEnvelope<ResultResponse>>(
        "/satellite/results",
        { query, token: getAuthToken() },
      );
      setResults(response.data);
    } catch (err) {
      setResultsError(
        err instanceof Error ? err.message : "Failed to load results",
      );
    } finally {
      setIsLoadingResults(false);
    }
  }, [client, getAuthToken]);

  const loadProductStorage = useCallback(
    async (productId: string) => {
      const existing = productStorage.get(productId);
      if (existing?.status === "stored") return;
      setIsLoadingStorage(true);
      try {
        const response = await client.get<Envelope<ProductStorageResponse>>(
          `/satellite/products/${productId}/storage`,
          { token: getAuthToken() },
        );
        setProductStorage((prev) =>
          new Map(prev).set(productId, response.data),
        );
      } catch {
        // Ignore storage errors
      } finally {
        setIsLoadingStorage(false);
      }
    },
    [client, productStorage, getAuthToken],
  );

  // Create AOI
  const handleCreateAoi = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!createAoiName.trim()) {
      setCreateAoiError("Name is required");
      return;
    }
    if (!createAoiCoords) {
      setCreateAoiError("Please select a location on the map or enter coordinates");
      return;
    }

    setIsCreatingAoi(true);
    setCreateAoiError(null);
    try {
      // Create a small square AOI around the selected point
      const size = 0.02; // ~2km at equator
      const geometry: GeoJsonPolygon = {
        type: "Polygon",
        coordinates: [
          [
            [
              createAoiCoords.lng - size,
              createAoiCoords.lat - size,
            ],
            [
              createAoiCoords.lng + size,
              createAoiCoords.lat - size,
            ],
            [
              createAoiCoords.lng + size,
              createAoiCoords.lat + size,
            ],
            [
              createAoiCoords.lng - size,
              createAoiCoords.lat + size,
            ],
            [
              createAoiCoords.lng - size,
              createAoiCoords.lat - size,
            ],
          ],
        ],
      };

      const response = await client.post<Envelope<AoiResponse>>(
        "/satellite/aois",
        {
          body: {
            name: createAoiName.trim(),
            description: createAoiDescription.trim() || undefined,
            geometry,
          },
          token: getAuthToken(),
        },
      );
      setAoIs((prev) => [response.data, ...prev]);
      setSelectedAoi(response.data);
      setShowCreateAoi(false);
      setCreateAoiName("");
      setCreateAoiDescription("");
      setCreateAoiCoords(null);
      setCreateAoiManualLat("");
      setCreateAoiManualLon("");
    } catch (err) {
      setCreateAoiError(
        err instanceof Error ? err.message : "Failed to create AOI",
      );
    } finally {
      setIsCreatingAoi(false);
    }
  };

  // Handle map click for AOI creation
  const handleAoiMapClick = (lat: number, lng: number) => {
    setCreateAoiCoords({ lat, lng });
    setCreateAoiManualLat(lat.toFixed(6));
    setCreateAoiManualLon(lng.toFixed(6));
    setCreateAoiGeoError(null);
  };

  // Handle manual coordinate entry
  const handleAoiManualCoordsChange = (latStr: string, lngStr: string) => {
    setCreateAoiManualLat(latStr);
    setCreateAoiManualLon(lngStr);
    const latNum = parseFloat(latStr);
    const lngNum = parseFloat(lngStr);
    if (
      !isNaN(latNum) &&
      !isNaN(lngNum) &&
      latNum >= -90 &&
      latNum <= 90 &&
      lngNum >= -180 &&
      lngNum <= 180
    ) {
      setCreateAoiCoords({ lat: latNum, lng: lngNum });
      setCreateAoiGeoError(null);
    }
  };

  // Handle geolocation
  const handleAoiLocateMe = () => {
    if (!navigator.geolocation) {
      setCreateAoiGeoError(
        "Geolocation is not supported. Click on the map or enter coordinates.",
      );
      return;
    }
    setIsLocatingAoi(true);
    setCreateAoiGeoError(null);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setIsLocatingAoi(false);
        const lat = Number(pos.coords.latitude.toFixed(6));
        const lon = Number(pos.coords.longitude.toFixed(6));
        setCreateAoiCoords({ lat, lng: lon });
        setCreateAoiManualLat(lat.toString());
        setCreateAoiManualLon(lon.toString());
      },
      (err) => {
        setIsLocatingAoi(false);
        if (err.code === 1) {
          setCreateAoiGeoError(
            "Location permission denied. Click on the map or enter coordinates.",
          );
        } else if (err.code === 2) {
          setCreateAoiGeoError(
            "GPS position unavailable. Click on the map to choose location.",
          );
        } else if (err.code === 3) {
          setCreateAoiGeoError(
            "Location request timed out. Click on the map to choose location.",
          );
        } else {
          setCreateAoiGeoError(
            `Location error (${err.message}). Click on the map.`,
          );
        }
      },
      { enableHighAccuracy: true, timeout: 8000, maximumAge: 0 },
    );
  };

  // Run discovery
  const handleDiscover = async () => {
    if (!selectedAoi) {
      setDiscoveryError("Please select an AOI first");
      return;
    }
    if (!discoveryParams.start || !discoveryParams.end) {
      setDiscoveryError("Start and end dates are required");
      return;
    }
    if (!discoveryParams.collections?.length) {
      setDiscoveryError("At least one collection is required");
      return;
    }

    setIsDiscovering(true);
    setDiscoveryError(null);
    setDiscovery(null);

    // If operator is signed in and not a demo AOI, query backend
    if (operator.signedIn && !selectedAoi.id.startsWith("demo-aoi-")) {
      try {
        const response = await client.post<Envelope<DiscoveryResponse>>(
          "/satellite/discovery",
          {
            body: {
              aoi_id: selectedAoi.id,
              start: discoveryParams.start,
              end: discoveryParams.end,
              collections: discoveryParams.collections as SatelliteCollection[],
              limit: discoveryParams.limit ?? 25,
              cloud_cover_max: discoveryParams.cloud_cover_max,
              tile_id: discoveryParams.tile_id,
            },
            token: getAuthToken(),
          },
        );
        setDiscovery(response.data);
      } catch (err) {
        setDiscoveryError(
          err instanceof Error ? err.message : "Discovery failed",
        );
      } finally {
        setIsDiscovering(false);
      }
      return;
    }

    // Synthetic demo discovery for candidate AOIs or unauthenticated exploration
    await new Promise((r) => setTimeout(r, 450));
    const now = Date.now();
    const baselineDate = new Date(now - 14 * 24 * 3600 * 1000).toISOString();
    const eventDate = new Date(now - 2 * 24 * 3600 * 1000).toISOString();
    const sarDate = new Date(now - 1 * 24 * 3600 * 1000).toISOString();

    const baselineId = `prod-${selectedAoi.id}-baseline`;
    const eventId = `prod-${selectedAoi.id}-event`;
    const sarId = `prod-${selectedAoi.id}-sar`;

    const demoProducts: ProductResponse[] = [
      {
        id: baselineId,
        provider: "copernicus_cdse",
        collection: "sentinel-2-l2a",
        provider_product_id: `S2B_MSIL2A_${baselineDate.slice(0, 10).replace(/-/g, "")}T045659_N0500_R119_T45RUN`,
        mission: "Sentinel-2B",
        product_type: "S2MSI2A",
        platform: "Sentinel-2B",
        instrument: "MSI",
        acquired_at: baselineDate,
        bbox: selectedAoi.bbox,
        footprint: selectedAoi.geometry,
        polarisation: null,
        orbit_direction: "descending",
        relative_orbit: 119,
        size_bytes: 845200000,
        online: true,
        cloud_cover_percent: 0.0,
        provider_metadata: { tile_id: "T45RUN", processing_baseline: "05.00" },
        discovered_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      },
      {
        id: eventId,
        provider: "copernicus_cdse",
        collection: "sentinel-2-l2a",
        provider_product_id: `S2A_MSIL2A_${eventDate.slice(0, 10).replace(/-/g, "")}T050651_N0500_R119_T45RUN`,
        mission: "Sentinel-2A",
        product_type: "S2MSI2A",
        platform: "Sentinel-2A",
        instrument: "MSI",
        acquired_at: eventDate,
        bbox: selectedAoi.bbox,
        footprint: selectedAoi.geometry,
        polarisation: null,
        orbit_direction: "descending",
        relative_orbit: 119,
        size_bytes: 912400000,
        online: true,
        cloud_cover_percent: 7.2,
        provider_metadata: { tile_id: "T45RUN", processing_baseline: "05.00" },
        discovered_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      },
      {
        id: sarId,
        provider: "asf",
        collection: "sentinel-1-grd",
        provider_product_id: `S1A_IW_GRDH_1SDV_${sarDate.slice(0, 10).replace(/-/g, "")}T002534_054621_06A1B2`,
        mission: "Sentinel-1A",
        product_type: "GRD",
        platform: "Sentinel-1A",
        instrument: "C-SAR",
        acquired_at: sarDate,
        bbox: selectedAoi.bbox,
        footprint: selectedAoi.geometry,
        polarisation: "VV+VH",
        orbit_direction: "ascending",
        relative_orbit: 72,
        size_bytes: 1048576000,
        online: true,
        cloud_cover_percent: null,
        provider_metadata: { orbit_direction: "ascending" },
        discovered_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      },
    ];

    setDiscovery({
      aoi_id: selectedAoi.id,
      provider: "copernicus_cdse_mock",
      collections: discoveryParams.collections ?? ["sentinel-2-l2a"],
      window_start: discoveryParams.start,
      window_end: discoveryParams.end,
      requested_limit: discoveryParams.limit ?? 25,
      returned_count: 3,
      created_count: 3,
      updated_count: 0,
      unchanged_count: 0,
      skipped_count: 0,
      truncated: false,
      discovered_at: new Date().toISOString(),
      products: demoProducts,
      limitations: [
        "SYNTHETIC TEST DATA ONLY: Scene metadata generated for validation and visual inspection.",
        "Copernicus CDSE gateway is currently in OFFLINE/LOCAL mode.",
        "Acquisition coverage requires complementary orbit geometry.",
      ],
    });

    setProductStorage((prev) => {
      const next = new Map(prev);
      next.set(baselineId, {
        product_id: baselineId,
        status: "stored",
        locator: "raw/sentinel-2-l2a/2026/synthetic_baseline.tif",
        catalog_size_bytes: 845200000,
        file_size_bytes: 845200000,
        sha256: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        checksum_verified: true,
        file_present: true,
        progress_percent: 100,
        download_started_at: baselineDate,
        download_completed_at: baselineDate,
        verified_at: baselineDate,
        error_category: null,
        error_detail: null,
      });
      next.set(eventId, {
        product_id: eventId,
        status: "stored",
        locator: "raw/sentinel-2-l2a/2026/synthetic_event.tif",
        catalog_size_bytes: 912400000,
        file_size_bytes: 912400000,
        sha256: "f4b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b856",
        checksum_verified: true,
        file_present: true,
        progress_percent: 100,
        download_started_at: eventDate,
        download_completed_at: eventDate,
        verified_at: eventDate,
        error_category: null,
        error_detail: null,
      });
      return next;
    });

    setSelectedProductIds(new Set([baselineId, eventId]));
    setIsDiscovering(false);
  };

  // Create acquisition
  const handleCreateAcquisition = async (
    baselineId: string,
    eventId: string,
  ) => {
    if (!selectedAoi) return;
    if (operator.signedIn && !selectedAoi.id.startsWith("demo-aoi-")) {
      try {
        const response = await client.post<Envelope<AcquisitionResponse>>(
          "/satellite/acquisitions",
          {
            body: {
              aoi_id: selectedAoi.id,
              baseline_product_id: baselineId,
              event_product_id: eventId,
              reason: "Baseline/event pair for change detection analysis",
            },
            token: getAuthToken(),
          },
        );
        await loadAcquisitions(selectedAoi.id);
        setActiveStep("jobs");
      } catch (err) {
        setAcquisitionError(
          err instanceof Error ? err.message : "Failed to create acquisition",
        );
      }
      return;
    }

    // Synthetic demo acquisition pair
    const mockAcq: AcquisitionResponse = {
      id: `acq-${selectedAoi.id.replace("demo-aoi-", "")}-${Date.now().toString(36)}`,
      aoi_id: selectedAoi.id,
      baseline_product_id: baselineId,
      event_product_id: eventId,
      status: "candidate",
      time_gap_hours: 288.0,
      quality_flags: ["VALID_TEMPORAL_PAIR", "CLOUD_MASK_OK", "ORBIT_ALIGNED"],
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    setAcquisitions([mockAcq]);
    setActiveStep("jobs");
  };

  // Create job
  const handleCreateJob = async (acquisitionId: string) => {
    if (operator.signedIn && !selectedAoi?.id.startsWith("demo-aoi-")) {
      try {
        const response = await client.post<Envelope<JobResponse>>(
          "/satellite/jobs",
          {
            body: {
              acquisition_id: acquisitionId,
              parameters: {},
              reason: "Run change detection analysis",
            },
            token: getAuthToken(),
          },
        );
        await loadJobs(acquisitionId);
        setActiveStep("jobs");
      } catch (err) {
        setJobError(err instanceof Error ? err.message : "Failed to create job");
      }
      return;
    }

    // Synthetic demo job
    const mockJob: JobResponse = {
      id: `job-${acquisitionId.slice(0, 8)}-${Date.now().toString(36)}`,
      aoi_id: selectedAoi?.id ?? "",
      acquisition_id: acquisitionId,
      algorithm: "otsu_bitemporal_mndwi",
      method_version: "1.0.0",
      parameters: { threshold_mode: "auto", cloud_masking: "scl_class" },
      status: "queued",
      processor: "local_engine",
      processor_available: true,
      progress_percent: 0,
      error_category: null,
      error_detail: null,
      requested_at: new Date().toISOString(),
      started_at: null,
      finished_at: null,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    setJobs([mockJob]);
    setActiveStep("jobs");
  };

  // Start job
  const handleStartJob = async (jobId: string) => {
    if (operator.signedIn && !selectedAoi?.id.startsWith("demo-aoi-")) {
      try {
        const response = await client.post<Envelope<JobResponse>>(
          `/satellite/jobs/${jobId}/start`,
          {
            body: { reason: "Start processing" },
            token: getAuthToken(),
          },
        );
        await loadJobs();
        await loadResults(jobId);
        setActiveStep("results");
      } catch (err) {
        setJobError(
          err instanceof Error ? err.message : "Failed to start job",
        );
      }
      return;
    }

    // Run synthetic demo job execution
    setIsLoadingJobs(true);
    setJobs((prev) =>
      prev.map((j) =>
        j.id === jobId ? { ...j, status: "running", progress_percent: 50, started_at: new Date().toISOString() } : j,
      ),
    );

    await new Promise((r) => setTimeout(r, 600));

    setJobs((prev) =>
      prev.map((j) =>
        j.id === jobId
          ? {
              ...j,
              status: "succeeded",
              progress_percent: 100,
              finished_at: new Date().toISOString(),
            }
          : j,
      ),
    );
    setIsLoadingJobs(false);

    // Create synthetic demo flood extent & result
    if (selectedAoi) {
      const west = selectedAoi.bbox.west;
      const south = selectedAoi.bbox.south;
      const east = selectedAoi.bbox.east;
      const north = selectedAoi.bbox.north;
      const centerLon = (west + east) / 2;
      const centerLat = (south + north) / 2;
      const dLon = (east - west) * 0.35;
      const dLat = (north - south) * 0.35;

      const floodGeom = {
        type: "Polygon",
        coordinates: [
          [
            [centerLon - dLon, centerLat - dLat],
            [centerLon + dLon, centerLat - dLat],
            [centerLon + dLon * 0.8, centerLat + dLat],
            [centerLon - dLon * 0.7, centerLat + dLat * 0.9],
            [centerLon - dLon, centerLat - dLat],
          ],
        ],
      };

      const mockExtent: ExtentResponse = {
        id: `extent-${jobId.slice(0, 8)}`,
        geometry: floodGeom,
        area_km2: 48.24,
        method_version: "1.0.0",
        confidence: "high",
        quality: { valid_fraction: 0.97, cloud_mask_applied: true },
        is_demo: true,
        created_at: new Date().toISOString(),
      };

      const mockResult: ResultResponse = {
        id: `res-${jobId.slice(0, 8)}`,
        job_id: jobId,
        aoi_id: selectedAoi.id,
        acquisition_id: "acq-demo-pair",
        status: "succeeded",
        method_version: "1.0.0",
        algorithm: "otsu_bitemporal_mndwi",
        parameters: { threshold: -14.2, cloud_filter: "scl_vegetation_water" },
        baseline_product_id: `prod-${selectedAoi.id}-baseline`,
        event_product_id: `prod-${selectedAoi.id}-event`,
        computed_at: new Date().toISOString(),
        extent_area_km2: 48.24,
        flood_pixel_count: 482400,
        valid_pixel_count: 985000,
        no_data_pixel_count: 15000,
        confidence: "high",
        quality: { histogram_bimodal: true, otsu_metric: 0.89 },
        limitations: [
          "SYNTHETIC TEST DATA ONLY: Inundation extent computed from simulated optical reflectance.",
          "Surface water detection is subject to terrain shadow and dense canopy obscuration.",
        ],
        error_category: null,
        error_detail: null,
        is_demo: true,
        created_at: new Date().toISOString(),
        provenance: {
          provider: "copernicus_cdse",
          provider_url: "https://dataspace.copernicus.eu",
          attribution: "Contains modified Copernicus Sentinel data (SYNTHETIC_TEST_DATA)",
          license: "CC-BY-4.0",
          retrieval: "provider_catalog",
          baseline_product_id: `prod-${selectedAoi.id}-baseline`,
          event_product_id: `prod-${selectedAoi.id}-event`,
          algorithm: "otsu_bitemporal_mndwi",
          method_version: "1.0.0",
        },
        flood_extents: [mockExtent],
      };

      setResults([mockResult]);
      setActiveStep("results");
    }
  };

  // Download product
  const handleDownloadProduct = async (productId: string) => {
    try {
      const response = await client.post<Envelope<ProductStorageResponse>>(
        `/satellite/products/${productId}/download`,
        {
          body: { reason: "Download for processing" },
          token: getAuthToken(),
        },
      );
      setProductStorage((prev) =>
        new Map(prev).set(productId, response.data),
      );
    } catch (err) {
      // Error handled in product list
    }
  };

  // Toggle product selection
  const toggleProductSelection = (productId: string) => {
    setSelectedProductIds((prev) => {
      const next = new Set(prev);
      if (next.has(productId)) {
        next.delete(productId);
      } else {
        next.add(productId);
      }
      return next;
    });
  };

  // Select AOI
  const handleSelectAoi = (aoi: AoiResponse) => {
    setSelectedAoi(aoi);
    setDiscovery(null);
    setAcquisitions([]);
    setJobs([]);
    setResults([]);
    setActiveStep("discovery");
    loadAcquisitions(aoi.id);
    // Center map on AOI
    setMapCenter([aoi.centroid.latitude, aoi.centroid.longitude]);
    setMapZoom(12);
  };

  // Load results when job finishes
  useEffect(() => {
    const completedJobs = jobs.filter((j) => j.status === "succeeded");
    if (completedJobs.length > 0) {
      completedJobs.forEach((job) => {
        if (job.finished_at) {
          loadResults(job.id);
        }
      });
    }
  }, [jobs, loadResults]);

  // Load product storage when products are discovered
  useEffect(() => {
    if (discovery?.products) {
      discovery.products.forEach((product) => {
        if (getStorageStatus(product.id) === "stored") {
          loadProductStorage(product.id);
        }
      });
    }
  }, [discovery, loadProductStorage, getStorageStatus]);

  const selectedAcquisition = useMemo(
    () => acquisitions.find((a) => selectedProductIds.has(a.baseline_product_id) && selectedProductIds.has(a.event_product_id)),
    [acquisitions, selectedProductIds],
  );

  const canCreateAcquisition =
    selectedProductIds.size === 2 &&
    discovery?.products.some(
      (p) => selectedProductIds.has(p.id) && getStorageStatus(p.id) === "stored",
    );

  const canCreateJob = !!selectedAcquisition;

  return (
    <div className="satellite-page">
      {/* 1. Cinematic Command Header */}
      <section className="satellite-header">
        <div className="header-content">
          <div className="satellite-title-wrap">
            <div className="satellite-eyebrow">
              <span className="satellite-beacon" />
              <span>SATELLITE INTELLIGENCE · ORBITAL RADAR &amp; OPTICAL ANALYSIS</span>
            </div>
            <h1 className="satellite-title">Satellite Intelligence &amp; Geospatial Analysis</h1>
            <p className="satellite-lede">
              Multi-temporal satellite imagery discovery, product pairing, and automated change-detection inundation analysis for verified Areas of Interest (AOI).
            </p>
          </div>
          <div className="header-badges">
            <span className="telemetry-badge telemetry-badge--active">
              <Icon name="satellite" size={12} />
              ORBITAL PIPELINE
            </span>
            <span className="data-classification">
              <Icon name="alert" size={12} />
              SYNTHETIC TEST DATA ONLY
            </span>
            <span className="telemetry-badge">
              <Icon name="refresh" size={12} />
              CDSE GATEWAY: OFFLINE / LOCAL MOCK READY
            </span>
            <span className="provider-status-badge">
              <Icon name="ai" size={12} />
              Engine: Otsu Inundation v1.0
            </span>
            {selectedAoi ? (
              <span className="step-badge">
                <Icon name="map" size={12} />
                AOI: {selectedAoi.name} ({selectedAoi.area_km2.toFixed(1)} km²)
              </span>
            ) : null}
          </div>
        </div>

        {/* Operator Session Alert Banner */}
        {!operator.signedIn ? (
          <div className="satellite-auth-banner" role="alert">
            <div className="satellite-auth-content">
              <Icon name="key" size={18} />
              <div>
                <strong>Operator Session Required for Full Processing</strong>
                <p>
                  Satellite AOIs, scene discovery, product downloads, and processing jobs are organization-scoped and require an authenticated operator session.
                </p>
                {signInFeedback && <p style={{ color: "var(--rq-good)", margin: "4px 0 0", fontSize: "0.72rem" }}>{signInFeedback}</p>}
              </div>
            </div>
            <div className="satellite-auth-actions">
              <button
                type="button"
                className="btn-primary btn-sm"
                onClick={handleQuickDemoSignIn}
                disabled={isSigningIn}
              >
                <Icon name="key" size={12} />
                {isSigningIn ? "Signing in..." : "Demo Operator Sign-In"}
              </button>
              <a href="#/operator" className="btn-secondary btn-sm satellite-auth-btn">
                Operator Portal →
              </a>
            </div>
          </div>
        ) : (
          <div className="satellite-auth-banner operator-active" role="status">
            <div className="satellite-auth-content">
              <Icon name="check" size={18} />
              <div>
                <strong>Operator Session Active · {operator.user?.email}</strong>
                <p>
                  Role: {operator.user?.role} · Organization: {operator.user?.organization_id} · Live endpoints unlocked.
                </p>
              </div>
            </div>
            <div className="satellite-auth-actions">
              <button
                type="button"
                className="btn-ghost btn-sm"
                onClick={() => operator.logout()}
              >
                Sign Out
              </button>
            </div>
          </div>
        )}

        {/* 2. Ascend-Style 5-Stage Workflow Stepper */}
        <nav className="workflow-steps" aria-label="Satellite analysis workflow">
          {[
            {
              id: "aoi",
              num: "1",
              label: "AOI Selection",
              description: "Select or draw geographic boundary",
              icon: "map",
              isAccessible: true,
              isCompleted: Boolean(selectedAoi),
            },
            {
              id: "discovery",
              num: "2",
              label: "Scene Discovery",
              description: "Query multi-temporal satellite catalog",
              icon: "search",
              isAccessible: Boolean(selectedAoi),
              isCompleted: Boolean(discovery && discovery.products.length > 0),
            },
            {
              id: "acquisition",
              num: "3",
              label: "Acquisition",
              description: "Pair baseline & event scenes",
              icon: "layers",
              isAccessible: Boolean(discovery),
              isCompleted: acquisitions.length > 0,
            },
            {
              id: "jobs",
              num: "4",
              label: "Processing Jobs",
              description: "Execute change detection engine",
              icon: "activity",
              isAccessible: canCreateJob || acquisitions.length > 0,
              isCompleted: jobs.some((j) => j.status === "succeeded"),
            },
            {
              id: "results",
              num: "5",
              label: "Analysis Results",
              description: "Inundation extent & provenance",
              icon: "database",
              isAccessible: jobs.some((j) => j.status === "succeeded"),
              isCompleted: results.length > 0,
            },
          ].map((step) => {
            const isActive = activeStep === step.id;
            return (
              <button
                key={step.id}
                type="button"
                className={`workflow-step ${isActive ? "active" : ""} ${step.isCompleted ? "completed" : ""}`}
                onClick={() => {
                  if (step.isAccessible) {
                    setActiveStep(step.id as typeof activeStep);
                  }
                }}
                disabled={!step.isAccessible}
                aria-current={isActive ? "step" : undefined}
              >
                <div className="step-top">
                  <span className="step-number">
                    {step.isCompleted ? "✓" : step.num}
                  </span>
                  <span className="step-label">{step.label}</span>
                </div>
                <span className="step-description">{step.description}</span>
              </button>
            );
          })}
        </nav>
      </section>

      <div className="satellite-grid">
        {/* Left Panel: Workflow */}
        <aside className="glass satellite-panel">
          {/* Step 1: AOI */}
          <section className="workflow-section">
            <h2>
              <span className="section-number">1</span>
              Area of Interest
            </h2>
            <p className="section-description">
              Define a geographic area for analysis. AOIs are validated server-side
              and scoped to your organization.
            </p>

            <div className="aoi-list">
              {isLoadingAoIs && <p className="state-message">Loading AOIs…</p>}
              {aoiError && !operator.signedIn && (
                <div className="notice-state">
                  <div className="notice-state-header">
                    <Icon name="info" size={14} />
                    <strong>Candidate Preset AOIs (Offline / Demo Mode)</strong>
                  </div>
                  <p>
                    Live organization AOIs require operator authentication. You can select any of the candidate disaster sectors below to run complete synthetic multi-temporal analysis.
                  </p>
                </div>
              )}
              {displayedAoIs.map((aoi) => {
                const isDemo = aoi.id.startsWith("demo-aoi-");
                return (
                  <button
                    key={aoi.id}
                    type="button"
                    className={`aoi-card ${selectedAoi?.id === aoi.id ? "selected" : ""}`}
                    onClick={() => handleSelectAoi(aoi)}
                  >
                    <div className="aoi-card-header">
                      <strong>{aoi.name}</strong>
                      <span className="aoi-area">{aoi.area_km2.toFixed(1)} km²</span>
                    </div>
                    {aoi.description ? (
                      <p className="aoi-card-desc">{aoi.description}</p>
                    ) : null}
                    <div className="aoi-meta">
                      {isDemo ? (
                        <span className="aoi-badge-synthetic">SYNTHETIC DEMO AOI</span>
                      ) : (
                        <span className="aoi-badge-org">ORG AOI</span>
                      )}
                      <span>
                        BBox: {aoi.bbox.west.toFixed(3)}, {aoi.bbox.south.toFixed(3)} → {aoi.bbox.east.toFixed(3)}, {aoi.bbox.north.toFixed(3)}
                      </span>
                      <span>Created: {formatTime(aoi.created_at)}</span>
                    </div>
                  </button>
                );
              })}
            </div>

            <button
              className="btn-primary"
              onClick={() => setShowCreateAoi(true)}
              style={{ marginTop: "var(--rq-space-4)", width: "100%" }}
            >
              + Create New AOI
            </button>
          </section>

          {/* Step 2: Discovery */}
          {activeStep !== "aoi" && (
            <section className="workflow-section">
              <h2>
                <span className="section-number">2</span>
                Scene Discovery
              </h2>
              <p className="section-description">
                Search the catalog for Sentinel-2 L2A baseline and event scenes
                matching your AOI and time window.
              </p>

              {selectedAoi && (
                <div className="discovery-form">
                  <div className="preset-buttons-row">
                    <span className="preset-label">Time Window Presets:</span>
                    <button
                      type="button"
                      className="preset-btn"
                      onClick={() => setDiscoveryPreset(7)}
                    >
                      Past 7 Days
                    </button>
                    <button
                      type="button"
                      className="preset-btn"
                      onClick={() => setDiscoveryPreset(14)}
                    >
                      Past 14 Days
                    </button>
                    <button
                      type="button"
                      className="preset-btn"
                      onClick={() => setDiscoveryPreset(30)}
                    >
                      Past 30 Days
                    </button>
                  </div>
                  <div className="form-row">
                    <label>
                      Start Date
                      <input
                        type="datetime-local"
                        value={discoveryParams.start?.slice(0, 16) || ""}
                        onChange={(e) =>
                          setDiscoveryParams((p) => ({ ...p, start: e.target.value + ":00.000Z" }))
                        }
                        required
                      />
                    </label>
                    <label>
                      End Date
                      <input
                        type="datetime-local"
                        value={discoveryParams.end?.slice(0, 16) || ""}
                        onChange={(e) =>
                          setDiscoveryParams((p) => ({ ...p, end: e.target.value + ":00.000Z" }))
                        }
                        required
                      />
                    </label>
                  </div>
                  <div className="form-row">
                    <label>
                      Collection
                      <select
                        value={discoveryParams.collections?.join(",") || "sentinel-2-l2a"}
                        onChange={(e) =>
                          setDiscoveryParams((p) => ({
                            ...p,
                            collections: e.target.value.split(",") as SatelliteCollection[],
                          }))
                        }
                      >
                        <option value="sentinel-2-l2a">Sentinel-2 L2A</option>
                        <option value="sentinel-1-grd">Sentinel-1 GRD</option>
                      </select>
                    </label>
                    <label>
                      Max Cloud Cover (%)
                      <input
                        type="number"
                        min="0"
                        max="100"
                        value={discoveryParams.cloud_cover_max ?? 30}
                        onChange={(e) =>
                          setDiscoveryParams((p) => ({
                            ...p,
                            cloud_cover_max: parseFloat(e.target.value) || undefined,
                          }))
                        }
                      />
                    </label>
                    <label>
                      Limit
                      <input
                        type="number"
                        min="1"
                        max="100"
                        value={discoveryParams.limit ?? 25}
                        onChange={(e) =>
                          setDiscoveryParams((p) => ({
                            ...p,
                            limit: parseInt(e.target.value) || 25,
                          }))
                        }
                      />
                    </label>
                  </div>

                  <button
                    className="btn-primary"
                    onClick={handleDiscover}
                    disabled={isDiscovering}
                    style={{ width: "100%", marginTop: "var(--rq-space-3)" }}
                  >
                    {isDiscovering ? "Discovering…" : "Discover Scenes"}
                  </button>

                  {discoveryError && (
                    <div className="state-card error-state" style={{ marginTop: "var(--rq-space-3)" }}>
                      <strong>Discovery Failed</strong>
                      <p>{discoveryError}</p>
                    </div>
                  )}
                </div>
              )}

              {discovery && (
                <div className="discovery-results" style={{ marginTop: "var(--rq-space-4)" }}>
                  <div className="discovery-summary">
                    <span>Returned: {discovery.returned_count}</span>
                    <span>Created: {discovery.created_count}</span>
                    <span>Provider: {discovery.provider}</span>
                  </div>
                  <div className="product-table">
                    <table>
                      <thead>
                        <tr>
                          <th>Select</th>
                          <th>Product ID</th>
                          <th>Acquired</th>
                          <th>Cloud %</th>
                          <th>Storage</th>
                          <th>Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {discovery.products.map((product) => {
                          const isSelected = selectedProductIds.has(product.id);
                          const storageStatus = getStorageStatus(product.id);
                          return (
                            <tr key={product.id} className={isSelected ? "selected" : ""}>
                              <td>
                                <input
                                  type="checkbox"
                                  checked={isSelected}
                                  onChange={() => toggleProductSelection(product.id)}
                                  disabled={storageStatus !== "stored" && storageStatus !== "not_stored"}
                                />
                              </td>
                              <td>
                                <code>{product.provider_product_id.slice(0, 30)}…</code>
                                <br />
                                <small>{product.mission} {product.product_type}</small>
                              </td>
                              <td>{formatTime(product.acquired_at)}</td>
                              <td>{product.cloud_cover_percent?.toFixed(1) ?? "N/A"}</td>
                              <td>
                                <StatusPill
                                  tone={`storage ${storageStatus}`}
                                >
                                  {storageStatusLabels[storageStatus]}
                                </StatusPill>
                              </td>
                              <td>
                                {storageStatus === "not_stored" && (
                                  <button
                                    className="btn-secondary btn-sm"
                                    onClick={() => handleDownloadProduct(product.id)}
                                    disabled={isLoadingStorage}
                                  >
                                    Download
                                  </button>
                                )}
                                {storageStatus === "stored" && (
                                  <StatusPill tone="storage stored">Stored</StatusPill>
                                )}
                                {storageStatus === "downloading" && (
                                  <StatusPill tone="storage downloading">Downloading…</StatusPill>
                                )}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>

                  {discovery.limitations.length > 0 && (
                    <div className="limitations">
                      <strong>Limitations:</strong>
                      <ul>
                        {discovery.limitations.map((l, i) => (
                          <li key={i}>{l}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {canCreateAcquisition && (
                    <button
                      className="btn-primary"
                      onClick={() => {
                        const [baseline, event] = Array.from(selectedProductIds);
                        handleCreateAcquisition(baseline, event);
                      }}
                      style={{ marginTop: "var(--rq-space-3)", width: "100%" }}
                    >
                      Create Acquisition →
                    </button>
                  )}
                </div>
              )}
            </section>
          )}

          {/* Step 3: Acquisition */}
          {(activeStep === "acquisition" || activeStep === "jobs" || activeStep === "results") && (
            <section className="workflow-section">
              <h2>
                <span className="section-number">3</span>
                Acquisitions
              </h2>
              <p className="section-description">
                Baseline/event product pairs ready for processing.
              </p>

              <div className="acquisition-list">
                {isLoadingAcquisitions && <p className="state-message">Loading acquisitions…</p>}
                {acquisitionError && (
                  <div className="state-card error-state">
                    <strong>Error</strong>
                    <p>{acquisitionError}</p>
                  </div>
                )}
                {acquisitions.map((acq) => (
                  <div key={acq.id} className="acquisition-card">
                    <div className="acquisition-header">
                      <strong>Acquisition {acq.id.slice(0, 8)}</strong>
                      <StatusPill tone={`status ${acq.status}`}>
                        {acq.status}
                      </StatusPill>
                    </div>
                    <div className="acquisition-meta">
                      <span>Time gap: {acq.time_gap_hours.toFixed(1)} hours</span>
                      <span>Baseline: {acq.baseline_product_id.slice(0, 8)}…</span>
                      <span>Event: {acq.event_product_id.slice(0, 8)}…</span>
                    </div>
                    {acq.quality_flags.length > 0 && (
                      <div className="quality-flags">
                        {acq.quality_flags.map((f, i) => (
                          <StatusPill key={i} tone="neutral">{f}</StatusPill>
                        ))}
                      </div>
                    )}
                    <div className="acquisition-actions">
                      {jobs.filter((j) => j.acquisition_id === acq.id).length === 0 ? (
                        <button
                          className="btn-primary btn-sm"
                          onClick={() => handleCreateJob(acq.id)}
                          disabled={isLoadingJobs}
                        >
                          Create Job
                        </button>
                      ) : (
                        <StatusPill tone="storage stored">Jobs exist</StatusPill>
                      )}
                    </div>
                  </div>
                ))}
                {!isLoadingAcquisitions && acquisitions.length === 0 && (
                  <p className="state-message">No acquisitions yet. Create one from discovered products.</p>
                )}
              </div>
            </section>
          )}

          {/* Step 4: Jobs */}
          {(activeStep === "jobs" || activeStep === "results") && (
            <section className="workflow-section">
              <h2>
                <span className="section-number">4</span>
                Processing Jobs
              </h2>
              <p className="section-description">
                Create and monitor satellite processing jobs.
              </p>

              <div className="job-list">
                {isLoadingJobs && <p className="state-message">Loading jobs…</p>}
                {jobError && (
                  <div className="state-card error-state">
                    <strong>Error</strong>
                    <p>{jobError}</p>
                  </div>
                )}
                {jobs.map((job) => (
                  <div key={job.id} className="job-card">
                    <div className="job-header">
                      <strong>Job {job.id.slice(0, 8)}</strong>
                      <StatusPill
                        tone={`status ${job.status}`}
                      >
                        {jobStatusLabels[job.status]}
                      </StatusPill>
                    </div>
                    <div className="job-meta">
                      <span>Algorithm: {job.algorithm} v{job.method_version}</span>
                      <span>Processor: {job.processor}</span>
                      {job.started_at && <span>Started: {formatTime(job.started_at)}</span>}
                      {job.finished_at && <span>Finished: {formatTime(job.finished_at)}</span>}
                      {job.error_category && (
                        <span className="error-meta">
                          Error: {job.error_category} — {job.error_detail}
                        </span>
                      )}
                    </div>
                    <div className="job-progress">
                      <div
                        className="progress-bar"
                        style={{
                          width: `${job.progress_percent}%`,
                          backgroundColor: jobStatusColors[job.status],
                        }}
                      />
                      <span>{job.progress_percent}%</span>
                    </div>
                    <div className="job-actions">
                      {job.status === "queued" && job.processor_available && (
                        <button
                          className="btn-primary btn-sm"
                          onClick={() => handleStartJob(job.id)}
                          disabled={isLoadingJobs}
                        >
                          Start Job
                        </button>
                      )}
                      {job.status === "running" && (
                        <StatusPill tone="status running">Running…</StatusPill>
                      )}
                      {job.status === "succeeded" && (
                        <StatusPill tone="status succeeded">Succeeded — View Results</StatusPill>
                      )}
                      {job.status === "failed" && (
                        <StatusPill tone="status failed">Failed</StatusPill>
                      )}
                      {job.status === "blocked" && (
                        <StatusPill tone="status blocked">Blocked — No Processor</StatusPill>
                      )}
                    </div>
                  </div>
                ))}
                {!isLoadingJobs && jobs.length === 0 && (
                  <p className="state-message">No jobs yet. Create one from an acquisition.</p>
                )}
              </div>
            </section>
          )}

          {/* Step 5: Results */}
          {activeStep === "results" && (
            <section className="workflow-section">
              <h2>
                <span className="section-number">5</span>
                Analysis Results
              </h2>
              <p className="section-description">
                Processing results with flood extent, quality metrics, and full provenance.
              </p>

              <div className="result-list">
                {isLoadingResults && <p className="state-message">Loading results…</p>}
                {resultsError && (
                  <div className="state-card error-state">
                    <strong>Error</strong>
                    <p>{resultsError}</p>
                  </div>
                )}
                {results.map((result) => (
                  <div key={result.id} className="result-card">
                    <div className="result-header">
                      <strong>Result {result.id.slice(0, 8)}</strong>
                      <StatusPill tone={`status ${result.status}`}>
                        {result.status}
                      </StatusPill>
                    </div>
                    <div className="result-meta">
                      <span>Job: {result.job_id.slice(0, 8)}</span>
                      <span>Algorithm: {result.algorithm} v{result.method_version}</span>
                      <span>Computed: {result.computed_at ? formatTime(result.computed_at) : "N/A"}</span>
                      <span>Confidence: {result.confidence}</span>
                    </div>
                    <div className="result-quality">
                      <div className="quality-grid">
                        <div><span>Flood Pixels</span><strong>{result.flood_pixel_count ?? "N/A"}</strong></div>
                        <div><span>Valid Pixels</span><strong>{result.valid_pixel_count ?? "N/A"}</strong></div>
                        <div><span>No-Data Pixels</span><strong>{result.no_data_pixel_count ?? "N/A"}</strong></div>
                        <div><span>Extent Area</span><strong>{result.extent_area_km2?.toFixed(2) ?? "N/A"} km²</strong></div>
                      </div>
                    </div>
                    <div className="result-provenance">
                      <details>
                        <summary>Provenance & Metadata</summary>
                        <div className="provenance-grid">
                          <div><span>Provider</span><strong>{result.provenance.provider}</strong></div>
                          <div><span>Attribution</span><strong>{result.provenance.attribution}</strong></div>
                          <div><span>License</span><strong>{result.provenance.license}</strong></div>
                          <div><span>Baseline Product</span><code>{result.baseline_product_id.slice(0, 12)}…</code></div>
                          <div><span>Event Product</span><code>{result.event_product_id.slice(0, 12)}…</code></div>
                          <div><span>Algorithm</span><strong>{result.algorithm} v{result.method_version}</strong></div>
                          <div><span>Parameters</span><pre>{JSON.stringify(result.parameters, null, 2)}</pre></div>
                        </div>
                      </details>
                    </div>
                    <div className="result-limitations">
                      <strong>Limitations:</strong>
                      <ul>
                        {result.limitations.map((l, i) => (
                          <li key={i}>{l}</li>
                        ))}
                      </ul>
                    </div>
                    {result.flood_extents.length > 0 && (
                      <div className="result-extents">
                        <strong>Flood Extents:</strong>
                        <ul>
                          {result.flood_extents.map((extent) => (
                            <li key={extent.id}>
                              Area: {extent.area_km2.toFixed(2)} km²,
                              Confidence: {extent.confidence},
                              Method: {extent.method_version}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {result.error_category && (
                      <div className="result-error">
                        <strong>Error: {result.error_category}</strong>
                        <p>{result.error_detail}</p>
                      </div>
                    )}
                    <StatusPill tone={result.is_demo ? "demo" : "operational"}>
                      {result.is_demo ? "SYNTHETIC TEST DATA" : "OPERATIONAL"}
                    </StatusPill>
                  </div>
                ))}
                {!isLoadingResults && results.length === 0 && (
                  <p className="state-message">No results yet. Start a processing job to generate results.</p>
                )}
              </div>
            </section>
          )}
        </aside>

        {/* Right Panel: Map */}
        <section className="glass satellite-map-panel">
          <div className="satellite-map-header">
            <div>
              <p className="eyebrow">GEOSPATIAL VISUALIZATION</p>
              <h2>Analysis Area &amp; Imagery Layers</h2>
            </div>
            <div className="map-controls-deck">
              <div className="map-layer-toggles">
                <button
                  type="button"
                  className={`layer-toggle-btn ${showAoiLayer ? "is-active" : ""}`}
                  onClick={() => setShowAoiLayer((v) => !v)}
                  title="Toggle AOI Boundary layer"
                >
                  <span className="layer-dot layer-dot--aoi" />
                  <span>AOI</span>
                </button>
                <button
                  type="button"
                  className={`layer-toggle-btn ${showFootprintsLayer ? "is-active" : ""}`}
                  onClick={() => setShowFootprintsLayer((v) => !v)}
                  title="Toggle Discovered Product Footprints layer"
                >
                  <span className="layer-dot layer-dot--footprint" />
                  <span>Footprints</span>
                </button>
                <button
                  type="button"
                  className={`layer-toggle-btn ${showExtentsLayer ? "is-active" : ""}`}
                  onClick={() => setShowExtentsLayer((v) => !v)}
                  title="Toggle Detected Flood Extents layer"
                >
                  <span className="layer-dot layer-dot--extent" />
                  <span>Flood Extents</span>
                </button>
              </div>
              <span className="map-status-pill">
                <Icon name="map" size={13} />
                {selectedAoi
                  ? `${selectedAoi.name} (${selectedAoi.area_km2.toFixed(1)} km²)`
                  : "No AOI selected"}
              </span>
            </div>
          </div>

          <div className="map-wrapper">
            <MapContainer
              center={mapCenter ?? BENGALURU_DEMO_CENTER}
              zoom={mapZoom ?? DEFAULT_MAP_ZOOM}
              scrollWheelZoom={true}
              className="leaflet-dark-container"
            >
              <MapViewController center={mapCenter} zoom={mapZoom} />
              <TileLayer
                attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
                url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
              />

              {/* AOI Boundary */}
              {showAoiLayer && selectedAoi && (
                <Polygon
                  positions={
                    (selectedAoi.geometry as unknown as GeoJSON.Polygon).coordinates[0].map(
                      ([lon, lat]) => [lat, lon] as [number, number]
                    )
                  }
                  pathOptions={{
                    color: "#68c4e2",
                    fillColor: "#68c4e2",
                    fillOpacity: 0.1,
                    weight: 2,
                    dashArray: "6 4",
                  }}
                >
                  <Tooltip>
                    <div>
                      <strong>{selectedAoi.name}</strong>
                      <div>Area: {selectedAoi.area_km2.toFixed(1)} km²</div>
                    </div>
                  </Tooltip>
                </Polygon>
              )}

              {/* Product Footprints */}
              {showFootprintsLayer && discovery?.products.map((product) => {
                const isSelected = selectedProductIds.has(product.id);
                const footprint = product.footprint as unknown as GeoJSON.Polygon;
                if (!footprint?.coordinates) return null;
                return (
                  <Polygon
                    key={product.id}
                    positions={footprint.coordinates[0].map(
                      ([lon, lat]) => [lat, lon] as [number, number]
                    )}
                    pathOptions={{
                      color: isSelected ? "#5fb99c" : "#d3a04a",
                      fillColor: isSelected ? "#5fb99c" : "#d3a04a",
                      fillOpacity: isSelected ? 0.2 : 0.05,
                      weight: isSelected ? 3 : 1,
                    }}
                  >
                    <Tooltip>
                      <div>
                        <strong>{product.provider_product_id}</strong>
                        <div>{product.mission} {product.product_type}</div>
                        <div>Acquired: {formatTime(product.acquired_at)}</div>
                        <div>Cloud: {product.cloud_cover_percent?.toFixed(1) ?? "N/A"}%</div>
                        <div>Storage: {storageStatusLabels[getStorageStatus(product.id)]}</div>
                      </div>
                    </Tooltip>
                    <Popup>
                      <div className="popup-card">
                        <strong>{product.provider_product_id}</strong>
                        <div>{product.mission} {product.product_type}</div>
                        <div>Acquired: {formatTime(product.acquired_at)}</div>
                        <div>Cloud cover: {product.cloud_cover_percent?.toFixed(1) ?? "N/A"}%</div>
                        <div>Storage: {storageStatusLabels[getStorageStatus(product.id)]}</div>
                        {getStorageStatus(product.id) === "not_stored" && (
                          <button
                            className="btn-primary btn-sm"
                            onClick={() => handleDownloadProduct(product.id)}
                          >
                            Download
                          </button>
                        )}
                      </div>
                    </Popup>
                  </Polygon>
                );
              })}

              {/* Result Extents */}
              {showExtentsLayer && results.flatMap((result) =>
                result.flood_extents.map((extent) => {
                  const geom = extent.geometry as unknown as GeoJSON.Polygon;
                  if (!geom?.coordinates) return null;
                  return (
                    <Polygon
                      key={extent.id}
                      positions={geom.coordinates[0].map(
                        ([lon, lat]) => [lat, lon] as [number, number]
                      )}
                      pathOptions={{
                        color: "#cf7373",
                        fillColor: "#cf7373",
                        fillOpacity: 0.3,
                        weight: 2,
                      }}
                    >
                      <Tooltip>
                        <div>
                          <strong>Flood Extent</strong>
                          <div>Area: {extent.area_km2.toFixed(2)} km²</div>
                          <div>Confidence: {extent.confidence}</div>
                        </div>
                      </Tooltip>
                    </Polygon>
                  );
                })
              )}
            </MapContainer>

            <div className="map-legend-bar">
              <div className="map-legend-items">
                <span className="legend-item"><span className="legend-swatch legend-swatch--aoi" /> AOI Boundary</span>
                <span className="legend-item"><span className="legend-swatch legend-swatch--selected" /> Selected Product</span>
                <span className="legend-item"><span className="legend-swatch legend-swatch--footprint" /> Scene Footprint</span>
                <span className="legend-item"><span className="legend-swatch legend-swatch--extent" /> Flood Extent</span>
              </div>
              <div className="map-disclaimer">
                OpenStreetMap Carto tiles · Synthetic satellite test data · Not for operational navigation
              </div>
            </div>
          </div>
        </section>

        {/* AOI Creation Modal - rendered outside the map panel section to avoid JSX parsing issues */}
        {showCreateAoi && (
          <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="create-aoi-title">
            <div className="modal-dialog modal-lg">
              <div className="modal-header">
                <div>
                  <p className="eyebrow">CREATE AREA OF INTEREST</p>
                  <h2 id="create-aoi-title">New AOI</h2>
                </div>
                <button
                  type="button"
                  className="modal-close-btn"
                  onClick={() => {
                    setShowCreateAoi(false);
                    setCreateAoiError(null);
                    setCreateAoiGeoError(null);
                  }}
                  aria-label="Close modal"
                >
                  ✕
                </button>
              </div>

              <form onSubmit={handleCreateAoi}>
                <div className="modal-safety-banner">
                  <strong>SYNTHETIC TEST DATA ONLY</strong>
                  <p>
                    AOIs are created in the local demo database. They are organization-scoped
                    and validated server-side.
                  </p>
                </div>

                <div className="form-group">
                  <label htmlFor="aoi-name">AOI Name *</label>
                  <input
                    id="aoi-name"
                    type="text"
                    value={createAoiName}
                    onChange={(e) => setCreateAoiName(e.target.value)}
                    placeholder="e.g. Bengaluru Flood Zone"
                    required
                    maxLength={120}
                    disabled={isCreatingAoi}
                  />
                </div>

                <div className="form-group">
                  <label htmlFor="aoi-description">Description (optional)</label>
                  <textarea
                    id="aoi-description"
                    rows={2}
                    value={createAoiDescription}
                    onChange={(e) => setCreateAoiDescription(e.target.value)}
                    placeholder="Brief description of the analysis area"
                    maxLength={500}
                    disabled={isCreatingAoi}
                  />
                </div>

                <div className="form-group location-picker-group">
                  <div className="picker-header">
                    <div>
                      <label>Location (Click map or enter coordinates)</label>
                      <p className="picker-hint">
                        Click on the map to set the AOI center, or use GPS / manual entry.
                      </p>
                    </div>
                  </div>

                  {createAoiGeoError && (
                    <div className="geo-error-banner" role="alert">
                      <strong>Location notice:</strong> {createAoiGeoError}
                    </div>
                  )}

                  <div className="picker-map-wrapper">
                    <MapContainer
                      center={createAoiCoords ?? BENGALURU_DEMO_CENTER}
                      zoom={createAoiCoords ? 13 : DEFAULT_MAP_ZOOM}
                      scrollWheelZoom={true}
                      className="picker-map-container"
                    >
                      <TileLayer
                        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
                        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                      />
                      <LocationClickCapture onSelect={handleAoiMapClick} />
                      <LocationPickerMapController coords={createAoiCoords} />
                      {createAoiCoords && (
                        <Marker
                          position={{ lat: createAoiCoords.lat, lng: createAoiCoords.lng }}
                          icon={createPickerIcon()}
                        >
                          <Popup>
                            AOI Center<br />
                            Latitude: {createAoiCoords.lat.toFixed(5)}<br />
                            Longitude: {createAoiCoords.lng.toFixed(5)}
                          </Popup>
                        </Marker>
                      )}
                    </MapContainer>
                  </div>

                  <div className="coords-inputs-row">
                    <label>
                      Latitude (WGS84)
                      <input
                        type="number"
                        step="0.000001"
                        min="-90"
                        max="90"
                        value={createAoiManualLat}
                        onChange={(e) =>
                          handleAoiManualCoordsChange(e.target.value, createAoiManualLon)
                        }
                        placeholder="e.g. 12.971600"
                        disabled={isCreatingAoi}
                      />
                    </label>
                    <label>
                      Longitude (WGS84)
                      <input
                        type="number"
                        step="0.000001"
                        min="-180"
                        max="180"
                        value={createAoiManualLon}
                        onChange={(e) =>
                          handleAoiManualCoordsChange(createAoiManualLat, e.target.value)
                        }
                        placeholder="e.g. 77.594600"
                        disabled={isCreatingAoi}
                      />
                    </label>
                    <div className="coords-status">
{createAoiCoords ? (
                          <span className="coords-active-chip">
                            ✓ {createAoiCoords.lat.toFixed(4)}, {createAoiCoords.lng.toFixed(4)}
                          </span>
                        ) : (
                        <span className="coords-optional-chip">
                          No coordinates selected (required)
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="picker-actions">
                    <button
                      type="button"
                      className="btn-locate-me"
                      onClick={handleAoiLocateMe}
                      disabled={isLocatingAoi || isCreatingAoi}
                    >
                      {isLocatingAoi ? "Acquiring GPS…" : "📍 Locate Me (GPS)"}
                    </button>
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => {
                        setCreateAoiCoords(null);
                        setCreateAoiManualLat("");
                        setCreateAoiManualLon("");
                      }}
                      disabled={isCreatingAoi}
                    >
                      Clear
                    </button>
                  </div>

                  <p className="privacy-note">
                    Privacy: Only the point you explicitly select is used for AOI creation.
                  </p>
                </div>

                {createAoiError && (
                  <div className="submit-error-banner" role="alert">
                    {createAoiError}
                  </div>
                )}

                <div className="modal-form-actions">
                  <button
                    type="submit"
                    className="btn-primary"
                    disabled={isCreatingAoi || !createAoiCoords || !createAoiName.trim()}
                  >
                    {isCreatingAoi ? "Creating AOI…" : "Create AOI"}
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => {
                      setShowCreateAoi(false);
                      setCreateAoiError(null);
                      setCreateAoiGeoError(null);
                    }}
                    disabled={isCreatingAoi}
                  >
                    Cancel
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}