import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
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

import {
  errorAfterDetailOutcome,
  excludeHiddenIncidents,
  loadIncidentDetail,
  mappableIncidents,
  nextSelectedIdAfterRefresh,
  nextSelectedIncidentAfterRefresh,
  planDetailRequest,
  removeIncidentById,
  selectionAfterFeedFailure,
} from "./incidentState";
import PointRiskCard from "./PointRiskCard";
import {
  classifyPointRiskOutcome,
  loadPointRiskAssessment,
  pointRiskUrl,
} from "./pointRiskState";
import type { PointRiskAssessment } from "./pointRiskState";

type RiskLevel = "high" | "elevated" | "lower" | "unknown";
type VerificationStatus =
  | "unverified"
  | "under_review"
  | "corroborated"
  | "verified"
  | "rejected";

type LocationPrecision = "coarse" | "approximate" | "unavailable";

// Public feed/detail shape (GET /incidents, GET /incidents/{id}).
// The server withholds description, source, reporter linkage, and exact coordinates.
interface Incident {
  id: string;
  category: "flood" | "urban_waterlogging";
  summary: string;
  location: {
    label: string;
    latitude: number | null;
    longitude: number | null;
    precision: LocationPrecision;
    precision_meters: number | null;
  };
  observed_at: string;
  reported_at: string;
  observed_status: string;
  estimated_risk: RiskLevel;
  verification_status: VerificationStatus;
  is_demo: boolean;
  data_classification: "demo" | "operational";
}

// Authenticated citizen submission response (POST /incidents) still carries the
// reporter's own description and exact coordinates.
interface SubmittedIncident {
  id: string;
  category: "flood" | "urban_waterlogging";
  description: string;
  location: { label: string; latitude: number | null; longitude: number | null };
  observed_at: string;
  reported_at: string;
  observed_status: string;
  estimated_risk: RiskLevel;
  verification_status: VerificationStatus;
  source: string;
  is_demo: boolean;
}

interface RiskAssessmentFeature {
  type: "Feature";
  id: string;
  geometry: {
    type: "Polygon";
    coordinates: number[][][]; // GeoJSON: list of rings with [lon, lat]
  };
  properties: {
    id: string;
    title: string;
    risk_level: RiskLevel;
    score: number;
    confidence: "low" | "medium" | "high";
    depth_estimate_cm: number | null;
    source: string;
    provenance: string;
    assessed_at: string;
    freshness: "current" | "stale" | "unavailable";
    method_version: string;
    uncertainty_note: string;
    is_demo: boolean;
    satellite_evidence?: {
      product_id?: string | null;
      mission?: string | null;
      sensor?: string | null;
      area_km2: number;
      evidence_category: string;
      baseline_status?: string | null;
      scl_status?: string | null;
      valid_coverage_percent?: number | null;
      confidence: string;
      observed_at?: string | null;
      limitations: string[];
      storage_sha256?: string | null;
      source: string;
    } | null;
  };
}

interface Envelope<T> {
  data: T;
  meta: { request_id: string; [key: string]: unknown };
}

type WeatherFreshness = "current" | "stale" | "unavailable";

interface WeatherContextData {
  status: "available" | "unavailable";
  reason:
    | "disabled"
    | "timeout"
    | "rate_limited"
    | "provider_error"
    | "invalid_response"
    | null;
  message: string;
  location: { latitude: number; longitude: number };
  units: { precipitation: "mm"; probability: "percent" };
  current: {
    time: string;
    precipitation_mm: number;
    rain_mm: number | null;
    showers_mm: number | null;
    data_kind: "model_current";
    note: string;
  } | null;
  forecast: {
    start: string;
    end: string;
    precipitation_sum_mm: number;
    max_probability_percent: number | null;
    data_kind: "model_forecast";
    note: string;
  } | null;
  retrieved_at: string;
  freshness: WeatherFreshness;
  stale_after_minutes: number;
  retry_after_seconds: number | null;
  cache: {
    status: "hit" | "miss" | "bypass";
    cached_at: string | null;
    ttl_seconds: number;
    age_seconds: number | null;
    key_precision_decimals: number;
  } | null;
  provenance: {
    provider: string;
    provider_url: string;
    attribution: string;
    license: string;
    retrieval: "backend_adapter";
    is_demo: boolean;
  };
  limitations: string[];
}

const apiBaseUrl =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") ??
  "http://localhost:8000/api/v1";

const BENGALURU_DEMO_CENTER: [number, number] = [12.975, 77.598];
const DEFAULT_MAP_ZOOM = 13;

const riskLabels: Record<RiskLevel, string> = {
  high: "High estimated risk",
  elevated: "Elevated risk",
  lower: "Lower assessed risk",
  unknown: "Unknown risk",
};

const verificationLabels: Record<VerificationStatus, string> = {
  verified: "Verified",
  corroborated: "Corroborated",
  under_review: "Under review",
  unverified: "Unverified",
  rejected: "Rejected",
};

const riskColors: Record<RiskLevel, { stroke: string; fill: string; opacity: number }> = {
  high: { stroke: "#ff5b65", fill: "#ff5b65", opacity: 0.25 },
  elevated: { stroke: "#ffb84d", fill: "#ffb84d", opacity: 0.22 },
  lower: { stroke: "#60d6ff", fill: "#60d6ff", opacity: 0.18 },
  unknown: { stroke: "#94a3b8", fill: "#94a3b8", opacity: 0.15 },
};

const weatherReasonLabels: Record<string, string> = {
  disabled: "Weather provider is disabled",
  timeout: "Weather provider timed out",
  rate_limited: "Weather provider rate limit reached",
  provider_error: "Weather provider is unavailable",
  invalid_response: "Weather provider returned unusable data",
};

function displayLabel(value: string): string {
  return value.replaceAll("_", " ");
}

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

function formatCoordinatePair(
  latitude: number,
  longitude: number,
  digits: number,
): string {
  const latHemisphere = latitude >= 0 ? "N" : "S";
  const lonHemisphere = longitude >= 0 ? "E" : "W";
  return `${Math.abs(latitude).toFixed(digits)}° ${latHemisphere}, ${Math.abs(longitude).toFixed(digits)}° ${lonHemisphere}`;
}

function formatPublicCoordinates(incident: Incident): string {
  const { latitude, longitude, precision } = incident.location;
  if (latitude === null || longitude === null) {
    return "No coordinates published";
  }
  return formatCoordinatePair(
    latitude,
    longitude,
    precision === "coarse" ? 2 : 3,
  );
}

function formatPublicPrecision(incident: Incident): string {
  const { precision, precision_meters: meters } = incident.location;
  if (precision === "unavailable") {
    return "No public coordinates";
  }
  if (meters === null) {
    return precision === "coarse"
      ? "Coarse public location"
      : "Approximate public location";
  }
  return meters >= 1000
    ? `Approximate public location (~${(meters / 1000).toFixed(1)} km)`
    : `Approximate public location (~${meters} m)`;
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

function createCustomIcon(
  risk: RiskLevel,
  verification: VerificationStatus,
  isSelected: boolean,
): L.DivIcon {
  const symbol =
    verification === "verified"
      ? "✓"
      : verification === "corroborated"
        ? "≈"
        : verification === "under_review"
          ? "…"
          : verification === "rejected"
            ? "✕"
            : "?";

  const selectedClass = isSelected ? " selected" : "";
  const html = `
    <div class="geo-marker ${risk} ${verification}${selectedClass}"
         role="img"
         aria-label="${riskLabels[risk]}, verification: ${verificationLabels[verification]}">
      <div class="geo-marker-pin"></div>
      <span class="geo-marker-badge">${symbol}</span>
    </div>
  `;

  return L.divIcon({
    className: "custom-marker-container",
    html,
    iconSize: [32, 42],
    iconAnchor: [16, 42],
    popupAnchor: [0, -40],
    tooltipAnchor: [16, -20],
  });
}

function MapViewController({
  selectedIncident,
  resetTrigger,
}: {
  selectedIncident: Incident | null;
  resetTrigger: number;
}) {
  const map = useMap();

  useEffect(() => {
    if (resetTrigger > 0) {
      map.setView(BENGALURU_DEMO_CENTER, DEFAULT_MAP_ZOOM, { animate: true });
    }
  }, [resetTrigger, map]);

  useEffect(() => {
    if (
      selectedIncident &&
      selectedIncident.location.latitude !== null &&
      selectedIncident.location.longitude !== null
    ) {
      map.setView(
        [selectedIncident.location.latitude, selectedIncident.location.longitude],
        Math.max(map.getZoom(), 14),
        { animate: true },
      );
    }
  }, [selectedIncident, map]);

  return null;
}

function MapViewportListener({
  onViewportChange,
}: {
  onViewportChange: (bounds: [number, number, number, number]) => void;
}) {
  const map = useMapEvents({
    moveend: () => {
      const bounds = map.getBounds();
      const minLon = Math.max(-180, Math.min(180, bounds.getWest()));
      const minLat = Math.max(-90, Math.min(90, bounds.getSouth()));
      const maxLon = Math.max(-180, Math.min(180, bounds.getEast()));
      const maxLat = Math.max(-90, Math.min(90, bounds.getNorth()));
      onViewportChange([minLon, minLat, maxLon, maxLat]);
    },
  });

  return null;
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

function LocationPickerMapController({
  coords,
}: {
  coords: { lat: number; lon: number } | null;
}) {
  const map = useMap();
  useEffect(() => {
    if (coords) {
      map.setView([coords.lat, coords.lon], Math.max(map.getZoom(), 15), {
        animate: true,
      });
    }
  }, [coords, map]);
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

function WeatherContextCard({
  context,
  isLoading,
  error,
  targetLabel,
  latitude,
  longitude,
  onRefresh,
}: {
  context: WeatherContextData | null;
  isLoading: boolean;
  error: string | null;
  targetLabel: string;
  latitude: number;
  longitude: number;
  onRefresh: () => void;
}) {
  const isAvailable = context?.status === "available";
  const stateTone = isAvailable ? context.freshness : "unavailable";
  const stateLabel = isAvailable
    ? context.freshness.toUpperCase()
    : "UNAVAILABLE";

  return (
    <div className="glass weather-card" aria-label="Weather context">
      <div className="weather-card-header">
        <div>
          <p className="eyebrow">WEATHER CONTEXT · EXTERNAL MODEL DATA</p>
          <h3>Rainfall context</h3>
        </div>
        <div className="weather-card-actions">
          <span className={"weather-state " + stateTone}>{stateLabel}</span>
          <button
            type="button"
            className="weather-refresh-btn"
            onClick={onRefresh}
            disabled={isLoading}
          >
            {isLoading ? "Loading…" : "Refresh"}
          </button>
        </div>
      </div>

      <p className="weather-target">
        Point context for {targetLabel} · {latitude.toFixed(4)},{" "}
        {longitude.toFixed(4)} (WGS84)
      </p>

      {isLoading && !context && (
        <p className="state-message">Loading weather context…</p>
      )}

      {error && (
        <div className="weather-unavailable" role="status">
          <strong>Weather context unavailable</strong>
          <p>
            {error} Incident pins and simulated risk polygons remain available.
          </p>
        </div>
      )}

      {!error && context && context.status === "unavailable" && (
        <div className="weather-unavailable" role="status">
          <strong>
            {context.reason
              ? (weatherReasonLabels[context.reason] ??
                "Weather data unavailable")
              : "Weather data unavailable"}
          </strong>
          <p>
            {context.message} Incident pins and simulated risk polygons remain
            available.
            {context.retry_after_seconds !== null
              ? ` Retry in about ${context.retry_after_seconds}s.`
              : ""}
          </p>
        </div>
      )}

      {!error &&
        context &&
        context.status === "available" &&
        context.current && (
          <div className="weather-metrics">
            <div>
              <span>Current model precipitation</span>
              <strong>
                {context.current.precipitation_mm.toFixed(2)}{" "}
                {context.units.precipitation}
              </strong>
              <small>
                {formatTime(context.current.time)} ·{" "}
                {displayLabel(context.current.data_kind)}
              </small>
            </div>
            <div>
              <span>Forecast window</span>
              <strong>
                {context.forecast
                  ? `${context.forecast.precipitation_sum_mm.toFixed(2)} ${context.units.precipitation}`
                  : "Not available"}
              </strong>
              <small>
                {context.forecast
                  ? `${
                      context.forecast.max_probability_percent !== null
                        ? `Max probability ${context.forecast.max_probability_percent}% · `
                        : ""
                    }${formatTime(context.forecast.start)} – ${formatTime(context.forecast.end)}`
                  : "Provider returned no hourly forecast window."}
              </small>
            </div>
            <div>
              <span>Retrieved</span>
              <strong>{formatTime(context.retrieved_at)}</strong>
              <small>
                {context.cache?.status === "hit"
                  ? `Served from server cache · ${Math.round(
                      context.cache.age_seconds ?? 0,
                    )}s old, ${context.cache.ttl_seconds}s TTL. `
                  : ""}
                {context.freshness === "stale"
                  ? `Older than ${context.stale_after_minutes} min; treat as stale context.`
                  : `Freshness threshold ${context.stale_after_minutes} min.`}
              </small>
            </div>
          </div>
        )}

      {context && (
        <div className="weather-attribution">
          <span>
            {context.provenance.attribution}
            {context.provenance.license
              ? ` · ${context.provenance.license}`
              : ""}
          </span>
          {context.provenance.provider_url && (
            <a
              href={context.provenance.provider_url}
              target="_blank"
              rel="noopener noreferrer"
            >
              Provider site
            </a>
          )}
        </div>
      )}

      <p className="weather-caveat">
        Model-derived context only. Not a rain-gauge observation; rainfall alone
        does not confirm flooding or determine official risk. Weather context
        does not change incident verification, incident records, or simulated
        risk polygons.
      </p>
    </div>
  );
}

export default function App() {
  const [allIncidents, setAllIncidents] = useState<Incident[]>([]);
  const [viewportIncidents, setViewportIncidents] = useState<Incident[]>([]);
  const [isViewportFiltering, setIsViewportFiltering] = useState(false);
  const [currentViewportBbox, setCurrentViewportBbox] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedIncident, setSelectedIncident] = useState<Incident | null>(null);
  // Incremented only when the user re-selects the current record. The detail
  // effect depends on it so a same-id click issues a fresh request.
  const [detailAttempt, setDetailAttempt] = useState(0);

  const [isLoading, setIsLoading] = useState(true);
  const [isViewportLoading, setIsViewportLoading] = useState(false);
  const [isDetailLoading, setIsDetailLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Risk layers state
  const [riskZones, setRiskZones] = useState<RiskAssessmentFeature[]>([]);
  const [showRiskLayer, setShowRiskLayer] = useState(true);
  const [isRiskLoading, setIsRiskLoading] = useState(false);
  const [riskError, setRiskError] = useState<string | null>(null);

  // Weather context state (read-only external context; never merged with incidents/risk)
  const [weather, setWeather] = useState<WeatherContextData | null>(null);
  const [isWeatherLoading, setIsWeatherLoading] = useState(false);
  const [weatherError, setWeatherError] = useState<string | null>(null);
  const weatherAbortRef = useRef<AbortController | null>(null);
  const weatherRequestSeq = useRef(0);

  // Point flood-risk state (read-only; kept separate from the synthetic
  // riskZones collection, its bbox loader, toggle, legend, and rendering).
  const [pointRisk, setPointRisk] = useState<PointRiskAssessment | null>(null);
  const [isPointRiskLoading, setIsPointRiskLoading] = useState(false);
  const [pointRiskError, setPointRiskError] = useState<string | null>(null);
  const [isPointRiskEmpty, setIsPointRiskEmpty] = useState(false);
  const pointRiskAbortRef = useRef<AbortController | null>(null);
  const pointRiskRequestSeq = useRef(0);

  const [tileError, setTileError] = useState(false);
  const [resetCount, setResetCount] = useState(0);

  // Ref to cancel stale viewport requests
  const viewportAbortRef = useRef<AbortController | null>(null);
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Rejected/hidden ids stay excluded for this session, so a list request that
  // was already in flight when a detail 404 arrived cannot reinsert them.
  const hiddenIncidentIdsRef = useRef<Set<string>>(new Set());

  // Citizen Incident Report state
  const [showReportModal, setShowReportModal] = useState(false);
  const [citizenToken, setCitizenToken] = useState<string | null>(null);
  const [citizenEmail, setCitizenEmail] = useState("");
  const [citizenPassword, setCitizenPassword] = useState("");
  const [isCitizenSigningIn, setIsCitizenSigningIn] = useState(false);
  const [citizenAuthError, setCitizenAuthError] = useState<string | null>(null);

  const [reportCategory, setReportCategory] = useState<"flood" | "urban_waterlogging">("urban_waterlogging");
  const [reportDescription, setReportDescription] = useState("");
  const [reportLocationText, setReportLocationText] = useState("");
  const [pickedCoords, setPickedCoords] = useState<{ lat: number; lon: number } | null>(null);
  const [manualLat, setManualLat] = useState("");
  const [manualLon, setManualLon] = useState("");
  const [geolocationError, setGeolocationError] = useState<string | null>(null);
  const [isLocating, setIsLocating] = useState(false);
  const [isSubmittingReport, setIsSubmittingReport] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submittedIncident, setSubmittedIncident] = useState<SubmittedIncident | null>(null);

  const handleLocateMe = () => {
    if (!navigator.geolocation) {
      setGeolocationError("Geolocation is not supported by your browser. Please click on the map to set your location.");
      return;
    }
    setIsLocating(true);
    setGeolocationError(null);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setIsLocating(false);
        const lat = Number(pos.coords.latitude.toFixed(6));
        const lon = Number(pos.coords.longitude.toFixed(6));
        setPickedCoords({ lat, lon });
        setManualLat(lat.toString());
        setManualLon(lon.toString());
      },
      (err) => {
        setIsLocating(false);
        if (err.code === 1) {
          setGeolocationError("Location permission denied. Click on the map or enter coordinates manually.");
        } else if (err.code === 2) {
          setGeolocationError("GPS position unavailable. Please click on the map to choose your location.");
        } else if (err.code === 3) {
          setGeolocationError("Location request timed out. Please click on the map to choose your location.");
        } else {
          setGeolocationError(`Location error (${err.message}). Please select on the map.`);
        }
      },
      { enableHighAccuracy: true, timeout: 8000, maximumAge: 0 },
    );
  };

  const handleMapLocationSelect = (lat: number, lon: number) => {
    setPickedCoords({ lat, lon });
    setManualLat(lat.toString());
    setManualLon(lon.toString());
    setGeolocationError(null);
  };

  const handleManualCoordsChange = (latStr: string, lonStr: string) => {
    setManualLat(latStr);
    setManualLon(lonStr);
    const latNum = parseFloat(latStr);
    const lonNum = parseFloat(lonStr);
    if (!isNaN(latNum) && !isNaN(lonNum) && latNum >= -90 && latNum <= 90 && lonNum >= -180 && lonNum <= 180) {
      setPickedCoords({ lat: latNum, lon: lonNum });
      setGeolocationError(null);
    }
  };

  const handleClearCoords = () => {
    setPickedCoords(null);
    setManualLat("");
    setManualLon("");
    setGeolocationError(null);
  };

  const handleCitizenSignIn = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsCitizenSigningIn(true);
    setCitizenAuthError(null);
    try {
      const res = await fetch(`${apiBaseUrl}/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: citizenEmail.trim(), password: citizenPassword }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.error?.message ?? "Authentication failed.");
      }
      const data = await res.json();
      if (data.data.user.role !== "citizen") {
        throw new Error("This account is not authorized as a citizen reporter.");
      }
      setCitizenToken(data.data.access_token);
      setCitizenPassword("");
    } catch (err) {
      setCitizenAuthError(err instanceof Error ? err.message : "Unable to sign in.");
    } finally {
      setIsCitizenSigningIn(false);
    }
  };

  const handleSubmitReport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!citizenToken) {
      setSubmitError("Please sign in as a local demo citizen first.");
      return;
    }
    if (reportDescription.trim().length < 10) {
      setSubmitError("Description must be at least 10 characters.");
      return;
    }
    let lat: number | null = null;
    let lon: number | null = null;
    if (manualLat.trim() || manualLon.trim()) {
      lat = parseFloat(manualLat);
      lon = parseFloat(manualLon);
      if (isNaN(lat) || lat < -90 || lat > 90) {
        setSubmitError("Latitude must be between -90 and 90.");
        return;
      }
      if (isNaN(lon) || lon < -180 || lon > 180) {
        setSubmitError("Longitude must be between -180 and 180.");
        return;
      }
    }

    setIsSubmittingReport(true);
    setSubmitError(null);
    try {
      const payload: {
        category: string;
        description: string;
        location_text?: string;
        latitude?: number;
        longitude?: number;
      } = {
        category: reportCategory,
        description: reportDescription.trim(),
      };
      if (reportLocationText.trim()) {
        payload.location_text = reportLocationText.trim();
      }
      if (lat !== null && lon !== null) {
        payload.latitude = lat;
        payload.longitude = lon;
      }

      const res = await fetch(`${apiBaseUrl}/incidents`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${citizenToken}`,
        },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        throw new Error(errBody.error?.message ?? `Submission failed (${res.status})`);
      }

      const json = await res.json();
      const newIncident = json.data as SubmittedIncident;
      setSubmittedIncident(newIncident);
      // Reload incidents so the newly created incident is immediately present in feed & map
      void loadInitialData();
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to submit demo report.");
    } finally {
      setIsSubmittingReport(false);
    }
  };

  const handleResetReportForm = () => {
    setReportDescription("");
    setReportLocationText("");
    setPickedCoords(null);
    setManualLat("");
    setManualLon("");
    setGeolocationError(null);
    setSubmitError(null);
    setSubmittedIncident(null);
  };

  // Initial load: all incidents (feed) and risk zones
  const loadInitialData = useCallback(async () => {
    setIsLoading(true);
    try {
      const response = await fetch(apiBaseUrl + "/incidents");
      if (!response.ok) {
        throw new Error("The local API returned " + response.status + ".");
      }
      const payload = (await response.json()) as Envelope<Incident[]>;
      const incidents = excludeHiddenIncidents(
        payload.data,
        hiddenIncidentIdsRef.current,
      );
      setAllIncidents(incidents);
      setViewportIncidents(incidents);
      // A refresh may remove a record that is no longer public (e.g. rejected).
      // Clear its selection instead of leaving a stale detail panel behind.
      setSelectedId((currentId) => nextSelectedIdAfterRefresh(incidents, currentId));
      setSelectedIncident((current) => nextSelectedIncidentAfterRefresh(incidents, current));
      // The feed answered, so any previous outage banner is stale.
      setError(null);
    } catch (caughtError) {
      setError(
        caughtError instanceof Error
          ? caughtError.message
          : "The local API could not be reached.",
      );
      setAllIncidents([]);
      setViewportIncidents([]);
      const cleared = selectionAfterFeedFailure<Incident>();
      setSelectedId(cleared.selectedId);
      setSelectedIncident(cleared.selectedIncident);
    } finally {
      setIsLoading(false);
    }
  }, []);

  const loadRiskZones = useCallback(async (bboxQuery?: string) => {
    setIsRiskLoading(true);
    setRiskError(null);
    try {
      const url = bboxQuery
        ? `${apiBaseUrl}/risk/assessments?bbox=${bboxQuery}`
        : `${apiBaseUrl}/risk/assessments`;
      const response = await fetch(url);
      if (!response.ok) {
        throw new Error("Risk assessment service returned " + response.status + ".");
      }
      const payload = (await response.json()) as Envelope<{
        type: "FeatureCollection";
        features: RiskAssessmentFeature[];
      }>;
      setRiskZones(payload.data.features);
    } catch (caughtError) {
      setRiskError(
        caughtError instanceof Error
          ? caughtError.message
          : "Unable to load simulated risk zones.",
      );
    } finally {
      setIsRiskLoading(false);
    }
  }, []);

  const loadWeatherContext = useCallback(async (latitude: number, longitude: number) => {
    const requestId = weatherRequestSeq.current + 1;
    weatherRequestSeq.current = requestId;
    weatherAbortRef.current?.abort();
    const controller = new AbortController();
    weatherAbortRef.current = controller;

    setIsWeatherLoading(true);
    setWeatherError(null);
    try {
      const response = await fetch(
        `${apiBaseUrl}/weather/context?latitude=${latitude.toFixed(6)}&longitude=${longitude.toFixed(6)}`,
        { signal: controller.signal },
      );
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(
          body.error?.message ??
            `Weather context service returned ${response.status}.`,
        );
      }
      const payload = (await response.json()) as Envelope<WeatherContextData>;
      if (weatherRequestSeq.current !== requestId) {
        return;
      }
      setWeather(payload.data);
    } catch (caughtError) {
      if (weatherRequestSeq.current !== requestId) {
        return;
      }
      if (caughtError instanceof Error && caughtError.name === "AbortError") {
        return;
      }
      setWeatherError(
        caughtError instanceof Error
          ? caughtError.message
          : "Weather context is unavailable.",
      );
      setWeather(null);
    } finally {
      if (weatherRequestSeq.current === requestId) {
        setIsWeatherLoading(false);
      }
    }
  }, []);

  const loadPointRisk = useCallback(
    async (latitude: number, longitude: number) => {
      const requestId = pointRiskRequestSeq.current + 1;
      pointRiskRequestSeq.current = requestId;
      pointRiskAbortRef.current?.abort();
      const controller = new AbortController();
      pointRiskAbortRef.current = controller;

      setIsPointRiskLoading(true);
      setPointRiskError(null);
      setIsPointRiskEmpty(false);
      try {
        const outcome = await loadPointRiskAssessment(
          pointRiskUrl(apiBaseUrl, latitude, longitude),
          (input, init) => fetch(input, init),
          controller.signal,
        );
        const decision = classifyPointRiskOutcome(
          outcome,
          requestId,
          pointRiskRequestSeq.current,
        );
        // A superseded or aborted request must not touch current point state.
        if (decision.kind === "ignore") {
          return;
        }
        if (decision.kind === "apply") {
          setPointRisk(decision.assessment);
          return;
        }
        setPointRisk(null);
        if (decision.kind === "empty") {
          setIsPointRiskEmpty(true);
          return;
        }
        setPointRiskError(decision.message);
      } finally {
        if (pointRiskRequestSeq.current === requestId) {
          setIsPointRiskLoading(false);
        }
      }
    },
    [],
  );

  useEffect(() => {
    void loadInitialData();
    void loadRiskZones();
  }, [loadInitialData, loadRiskZones]);

  useEffect(() => () => weatherAbortRef.current?.abort(), []);
  useEffect(() => () => pointRiskAbortRef.current?.abort(), []);

  // Debounced Viewport Handler with AbortController for stale-response protection
  const handleViewportChange = useCallback(
    (bounds: [number, number, number, number]) => {
      const bboxStr = `${bounds[0].toFixed(5)},${bounds[1].toFixed(5)},${bounds[2].toFixed(5)},${bounds[3].toFixed(5)}`;
      setCurrentViewportBbox(bboxStr);

      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }

      debounceTimerRef.current = setTimeout(() => {
        if (viewportAbortRef.current) {
          viewportAbortRef.current.abort();
        }
        const controller = new AbortController();
        viewportAbortRef.current = controller;

        setIsViewportLoading(true);

        // Fetch viewport-filtered incidents and risk zones in parallel
        Promise.all([
          fetch(`${apiBaseUrl}/incidents?bbox=${bboxStr}`, {
            signal: controller.signal,
          })
            .then(async (res) => {
              if (!res.ok) throw new Error("API returned " + res.status);
              return (await res.json()) as Envelope<Incident[]>;
            })
            .then((payload) => {
              if (viewportAbortRef.current !== controller) return;
              setViewportIncidents(
                excludeHiddenIncidents(
                  payload.data,
                  hiddenIncidentIdsRef.current,
                ),
              );
            }),
          fetch(`${apiBaseUrl}/risk/assessments?bbox=${bboxStr}`, {
            signal: controller.signal,
          })
            .then(async (res) => {
              if (!res.ok) throw new Error("Risk API returned " + res.status);
              return (await res.json()) as Envelope<{
                type: "FeatureCollection";
                features: RiskAssessmentFeature[];
              }>;
            })
            .then((payload) => {
              if (viewportAbortRef.current !== controller) return;
              setRiskZones(payload.data.features);
              setRiskError(null);
            }),
        ])
          .catch((err: unknown) => {
            if (err instanceof Error && err.name === "AbortError") {
              // Intentionally aborted due to user movement; ignore
              return;
            }
            // Retain existing data gracefully if network issue occurs
          })
          .finally(() => {
            if (viewportAbortRef.current === controller) {
              setIsViewportLoading(false);
            }
          });
      }, 350);
    },
    [],
  );

  // A row or marker click selects another incident. Clicking the current
  // selection is an explicit retry, which revalidates a hidden/rejected record
  // or recovers from a transient detail failure without changing selection.
  const requestIncidentDetail = useCallback(
    (incidentId: string) => {
      const plan = planDetailRequest(selectedId, incidentId, detailAttempt);
      if (plan.kind === "retry") {
        setDetailAttempt(plan.attempt);
        return;
      }
      setSelectedId(plan.id);
    },
    [selectedId, detailAttempt],
  );

  // Detail panel loading for selected incident
  useEffect(() => {
    if (!selectedId) {
      setSelectedIncident(null);
      setIsDetailLoading(false);
      return;
    }

    let cancelled = false;
    setIsDetailLoading(true);
    void loadIncidentDetail<Incident>(apiBaseUrl + "/incidents/" + selectedId)
      .then((outcome) => {
        if (cancelled) {
          return;
        }
        // A 404 or a successful fetch clears a previous outage banner; a genuine
        // failure keeps its message until a later request answers successfully.
        setError(errorAfterDetailOutcome(outcome));
        if (outcome.kind === "hidden") {
          // The record is no longer public (e.g. rejected while this dashboard
          // was open). Drop the stale feed entry, map pin, and selection without
          // reporting a backend outage, and suppress it in any late list response.
          hiddenIncidentIdsRef.current.add(selectedId);
          setSelectedIncident(null);
          setSelectedId(null);
          setAllIncidents((current) => removeIncidentById(current, selectedId));
          setViewportIncidents((current) => removeIncidentById(current, selectedId));
          return;
        }
        if (outcome.kind === "error") {
          setSelectedIncident(null);
          return;
        }
        setSelectedIncident(outcome.incident);
      })
      .finally(() => {
        if (!cancelled) {
          setIsDetailLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [selectedId, detailAttempt]);

  // Which incidents to display in the feed list
  const displayedIncidents = isViewportFiltering
    ? viewportIncidents
    : allIncidents;

  const viewportIncidentIds = useMemo(
    () => new Set(viewportIncidents.map((i) => i.id)),
    [viewportIncidents],
  );

  // Mappable incidents (only those with valid coordinates)
  const mappableIncidentsForMap = useMemo(
    () => mappableIncidents(allIncidents),
    [allIncidents],
  );

  const unmappedCount = allIncidents.length - mappableIncidentsForMap.length;

  const weatherTargetIncident =
    allIncidents.find((incident) => incident.id === selectedId) ??
    (selectedIncident && selectedIncident.id === selectedId
      ? selectedIncident
      : null);

  const weatherTarget = useMemo(() => {
    const latitude = weatherTargetIncident?.location.latitude;
    const longitude = weatherTargetIncident?.location.longitude;
    if (typeof latitude === "number" && typeof longitude === "number") {
      return {
        latitude,
        longitude,
        label: "the selected incident",
        pointLabel: "Approximate public incident location",
      };
    }
    return {
      latitude: BENGALURU_DEMO_CENTER[0],
      longitude: BENGALURU_DEMO_CENTER[1],
      label: "the Bengaluru demo map center",
      pointLabel: "Bengaluru demo map center",
    };
  }, [weatherTargetIncident]);

  const weatherTargetKey = `${weatherTarget.latitude.toFixed(6)}:${weatherTarget.longitude.toFixed(6)}`;

  useEffect(() => {
    if (isLoading) return;
    // Clear immediately so stale data is never labelled with a new target.
    setWeather(null);
    setWeatherError(null);
    void loadWeatherContext(
      weatherTarget.latitude,
      weatherTarget.longitude,
    );
  }, [
    isLoading,
    loadWeatherContext,
    weatherTargetKey,
    weatherTarget.latitude,
    weatherTarget.longitude,
  ]);

  useEffect(() => {
    if (isLoading) return;
    // Clear immediately so an old target's result is never shown under a new
    // target; the request sequence guards against late responses.
    setPointRisk(null);
    setPointRiskError(null);
    setIsPointRiskEmpty(false);
    void loadPointRisk(weatherTarget.latitude, weatherTarget.longitude);
  }, [
    isLoading,
    loadPointRisk,
    weatherTargetKey,
    weatherTarget.latitude,
    weatherTarget.longitude,
  ]);

  return (
    <main className="app-shell">
      <header className="topbar">
        <div>
          <p className="eyebrow">DEMO INCIDENTS · READ-ONLY EXTERNAL WEATHER CONTEXT</p>
          <h1>
            RESQNET <span>AI</span>
          </h1>
        </div>
        <div className="topbar-actions">
          <span className="demo-badge">DEMO / NOT LIVE EMERGENCY DISPATCH</span>
          <button
            className="report-incident-button"
            onClick={() => {
              setShowReportModal(true);
              handleResetReportForm();
            }}
          >
            + Report Incident
          </button>
          <button
            className="refresh-button"
            onClick={() => {
              void loadInitialData();
              void loadRiskZones(currentViewportBbox ?? undefined);
              void loadWeatherContext(
                weatherTarget.latitude,
                weatherTarget.longitude,
              );
            }}
          >
            Refresh feed
          </button>
        </div>
      </header>

      <section className="notice" aria-label="Risk communication notice">
        <span className="notice-mark">i</span>
        Risk labels and flood polygons are estimates from demo records. Lower
        assessed risk is not a guarantee that an area is safe.
      </section>

      <section className="dashboard-grid">
        <aside className="glass incident-panel">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">OBSERVED REPORTS</p>
              <h2>Incident feed</h2>
            </div>
            <div className="feed-header-controls">
              <span className="count">{displayedIncidents.length}</span>
            </div>
          </div>

          <div className="feed-filter-bar">
            <button
              className={
                "feed-filter-toggle " + (isViewportFiltering ? "active" : "")
              }
              onClick={() => setIsViewportFiltering((v) => !v)}
              title="Toggle filtering reports to current map bounding box"
            >
              {isViewportFiltering
                ? `Filtered to view (${viewportIncidents.length} of ${allIncidents.length})`
                : `Showing all reports (${allIncidents.length})`}
            </button>
            {isViewportLoading && (
              <span className="filter-loading-indicator">Updating…</span>
            )}
          </div>

          {isLoading && (
            <p className="state-message">Loading local demo incidents…</p>
          )}
          {error && !isLoading && (
            <div className="state-card error-state">
              <strong>Backend unavailable</strong>
              <p>{error} Start the FastAPI server, then try again.</p>
              <button onClick={() => void loadInitialData()}>Retry connection</button>
            </div>
          )}
          {!isLoading && !error && displayedIncidents.length === 0 && (
            <div className="state-card">
              <p>No incidents match the current view filter.</p>
              <button onClick={() => setIsViewportFiltering(false)}>
                Show all reports
              </button>
            </div>
          )}

          <div className="incident-list">
            {displayedIncidents.map((incident) => {
              const inView = viewportIncidentIds.has(incident.id);
              return (
                <button
                  className={
                    "incident-row " +
                    (incident.id === selectedId ? "selected" : "")
                  }
                  key={incident.id}
                  onClick={() => requestIncidentDetail(incident.id)}
                >
                  <div className="incident-row-top">
                    <span className="category">
                      {displayLabel(incident.category)}
                    </span>
                    <div className="row-badges">
                      {currentViewportBbox && (
                        <span
                          className={
                            "view-chip " + (inView ? "in-view" : "out-view")
                          }
                        >
                          {inView ? "In view" : "Out of view"}
                        </span>
                      )}
                      <span className={"risk-dot " + incident.estimated_risk} />
                    </div>
                  </div>
                  <strong>{incident.location.label}</strong>
                  <span>{formatTime(incident.observed_at)}</span>
                  <div className="pill-row">
                    <StatusPill tone={"risk " + incident.estimated_risk}>
                      {riskLabels[incident.estimated_risk]}
                    </StatusPill>
                    <StatusPill
                      tone={"verification " + incident.verification_status}
                    >
                      {verificationLabels[incident.verification_status]}
                    </StatusPill>
                  </div>
                </button>
              );
            })}
          </div>
        </aside>

        <section className="map-column">
          <div className="glass map-panel">
            <div className="panel-heading">
              <div>
                <p className="eyebrow">GEOSPATIAL SITUATION VIEW</p>
                <h2>Interactive demo map</h2>
              </div>
              <div className="map-controls-row">
                <button
                  className={
                    "layer-toggle-btn " + (showRiskLayer ? "active" : "")
                  }
                  onClick={() => setShowRiskLayer((v) => !v)}
                  title="Toggle simulated flood-risk polygon layer"
                >
                  {showRiskLayer ? "Risk Layer: ON" : "Risk Layer: OFF"}
                </button>
                {unmappedCount > 0 && (
                  <span
                    className="unmapped-badge"
                    title="Reports missing coordinates"
                  >
                    {unmappedCount} unmapped
                  </span>
                )}
                <span className="map-status">BENGALURU DEMO AREA</span>
                <button
                  className="reset-btn"
                  onClick={() => setResetCount((c) => c + 1)}
                  title="Center map on Bengaluru demo boundary"
                >
                  Center View
                </button>
              </div>
            </div>

            <div className="map-wrapper">
              {tileError && (
                <div className="tile-error-banner" role="alert">
                  <span>
                    Map tile service unreachable or offline. Coordinate grid,
                    incident pins, and risk zones remain active.
                  </span>
                  <button onClick={() => setTileError(false)}>Dismiss</button>
                </div>
              )}

              {riskError && (
                <div className="risk-error-banner" role="alert">
                  <span>{riskError} (Incident reports remain active)</span>
                  <button onClick={() => setRiskError(null)}>Dismiss</button>
                </div>
              )}

              <MapContainer
                center={BENGALURU_DEMO_CENTER}
                zoom={DEFAULT_MAP_ZOOM}
                scrollWheelZoom={true}
                className="leaflet-dark-container"
              >
                <MapViewController
                  selectedIncident={selectedIncident}
                  resetTrigger={resetCount}
                />
                <MapViewportListener
                  onViewportChange={handleViewportChange}
                />
                <TileLayer
                  attribution='&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors'
                  url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                  eventHandlers={{
                    tileerror: () => setTileError(true),
                    load: () => setTileError(false),
                  }}
                />

                {/* Step 4: Synthetic Flood Risk Polygons & Satellite Extents */}
                {showRiskLayer &&
                  riskZones.map((zone) => {
                    // GeoJSON coordinates are [lon, lat]; Leaflet Polygon takes [lat, lon]
                    const positions: [number, number][] =
                      zone.geometry.coordinates[0].map(([lon, lat]) => [
                        lat,
                        lon,
                      ]);
                    const colors = riskColors[zone.properties.risk_level];
                    const isSatellite =
                      zone.properties.source === "satellite_observation" ||
                      Boolean(zone.properties.satellite_evidence);
                    const satEv = zone.properties.satellite_evidence;
                    const isChange =
                      satEv?.evidence_category === "potential_flood_change";
                    const badgeLabel = isSatellite
                      ? isChange
                        ? "POTENTIAL FLOOD CHANGE"
                        : "SATELLITE WATER EXTENT"
                      : "SIMULATED RISK POLYGON";
                    const strokeColor = isSatellite
                      ? isChange
                        ? "#e07a5f"
                        : "#4fa8d1"
                      : colors.stroke;
                    const fillColor = isSatellite
                      ? isChange
                        ? "#e07a5f"
                        : "#4fa8d1"
                      : colors.fill;
                    const fillOpacity = isSatellite
                      ? isChange
                        ? 0.35
                        : 0.28
                      : colors.opacity;

                    return (
                      <Polygon
                        key={zone.id}
                        positions={positions}
                        pathOptions={{
                          color: strokeColor,
                          fillColor: fillColor,
                          fillOpacity: fillOpacity,
                          weight: 2,
                          dashArray: isChange ? undefined : "4 5",
                        }}
                      >
                        <Tooltip sticky direction="top" opacity={0.95}>
                          <div className="risk-tooltip">
                            <span className="risk-tooltip-badge">
                              {badgeLabel}
                            </span>
                            <strong>{zone.properties.title}</strong>
                            <div>
                              Level: {zone.properties.risk_level.toUpperCase()} ·
                              {isSatellite && satEv?.area_km2
                                ? ` Extent Area: ${satEv.area_km2.toFixed(1)} km²`
                                : ` Est. Depth: ${zone.properties.depth_estimate_cm ? `${zone.properties.depth_estimate_cm} cm` : "N/A"}`}
                            </div>
                          </div>
                        </Tooltip>

                        <Popup className="resqnet-popup" autoPan={true}>
                          <div className="popup-card risk-popup">
                            <div className="popup-header">
                              <span
                                className={
                                  "popup-category " + zone.properties.risk_level
                                }
                              >
                                {zone.properties.risk_level.toUpperCase()} RISK
                                ZONE
                              </span>
                              <span
                                className={
                                  "popup-demo-chip " +
                                  (isSatellite && !zone.properties.is_demo
                                    ? "operational"
                                    : "simulation")
                                }
                              >
                                {isSatellite && !zone.properties.is_demo
                                  ? "SATELLITE EVIDENCE"
                                  : "SIMULATED DATA"}
                              </span>
                            </div>

                            <h3 className="popup-title">
                              {zone.properties.title}
                            </h3>

                            <p className="popup-desc">
                              {zone.properties.provenance}
                            </p>

                            <div className="popup-grid">
                              {isSatellite ? (
                                <>
                                  <div>
                                    <span>Sensor</span>
                                    <strong>
                                      {satEv?.sensor ?? "SAR/MSI"}
                                    </strong>
                                  </div>
                                  <div>
                                    <span>Extent Area</span>
                                    <strong>
                                      {satEv?.area_km2
                                        ? `${satEv.area_km2.toFixed(1)} km²`
                                        : "N/A"}
                                    </strong>
                                  </div>
                                  <div>
                                    <span>Baseline Status</span>
                                    <strong>
                                      {satEv?.baseline_status ?? "unavailable"}
                                    </strong>
                                  </div>
                                  <div>
                                    <span>Cloud Mask</span>
                                    <strong>
                                      {satEv?.scl_status ?? "N/A"}
                                    </strong>
                                  </div>
                                </>
                              ) : (
                                <>
                                  <div>
                                    <span>Estimated Depth</span>
                                    <strong>
                                      {zone.properties.depth_estimate_cm
                                        ? `${zone.properties.depth_estimate_cm} cm`
                                        : "N/A"}
                                    </strong>
                                  </div>
                                  <div>
                                    <span>Confidence</span>
                                    <strong>
                                      {zone.properties.confidence.toUpperCase()}
                                    </strong>
                                  </div>
                                </>
                              )}
                              <div>
                                <span>Freshness</span>
                                <strong>
                                  {zone.properties.freshness.toUpperCase()}
                                </strong>
                              </div>
                              <div>
                                <span>Method Version</span>
                                <strong>
                                  {zone.properties.method_version}
                                </strong>
                              </div>
                            </div>

                            <div className="popup-id-row">
                              <span>Zone ID:</span>
                              <code>{zone.id}</code>
                            </div>

                            <div
                              className={
                                "popup-safety-disclaimer " +
                                (isSatellite && !zone.properties.is_demo
                                  ? "operational"
                                  : "simulated")
                              }
                            >
                              <strong>
                                {isSatellite
                                  ? isChange
                                    ? "POTENTIAL FLOOD CHANGE — GROUND TRUTH REQUIRED"
                                    : "SURFACE WATER OBSERVATION — BASELINE COMPARISON REQUIRED"
                                  : "SIMULATED FLOOD RISK — DEMO DATA"}
                              </strong>
                              <br />
                              {zone.properties.uncertainty_note}
                            </div>
                          </div>
                        </Popup>
                      </Polygon>
                    );
                  })}

                {/* Step 2: Incident Markers */}
                {mappableIncidentsForMap.map((incident) => {
                  const lat = incident.location.latitude!;
                  const lon = incident.location.longitude!;
                  const isSelected = incident.id === selectedId;

                  return (
                    <Marker
                      key={incident.id}
                      position={[lat, lon]}
                      icon={createCustomIcon(
                        incident.estimated_risk,
                        incident.verification_status,
                        isSelected,
                      )}
                      eventHandlers={{
                        click: () => requestIncidentDetail(incident.id),
                      }}
                    >
                      <Tooltip direction="top" offset={[0, -32]} opacity={0.95}>
                        <div className="marker-tooltip">
                          <strong>{incident.location.label}</strong>
                          <div>
                            {displayLabel(incident.category)} ·{" "}
                            {riskLabels[incident.estimated_risk]} ·{" "}
                            {verificationLabels[incident.verification_status]}
                          </div>
                        </div>
                      </Tooltip>

                      <Popup className="resqnet-popup" autoPan={true}>
                        <div className="popup-card">
                          <div className="popup-header">
                            <span className="popup-category">
                              {displayLabel(incident.category)}
                            </span>
                            <span className="popup-demo-chip">
                              {incident.data_classification === "demo"
                                ? "DEMO RECORD"
                                : "OPERATIONAL"}
                            </span>
                          </div>

                          <h3 className="popup-title">
                            {incident.location.label}
                          </h3>

                          <div className="popup-coords">
                            {formatPublicCoordinates(incident)}
                          </div>

                          <p className="popup-desc">{incident.summary}</p>

                          <div className="popup-grid">
                            <div>
                              <span>Observed Status</span>
                              <strong>
                                {displayLabel(incident.observed_status)}
                              </strong>
                            </div>
                            <div>
                              <span>Estimated Risk</span>
                              <strong
                                className={
                                  "risk-text " + incident.estimated_risk
                                }
                              >
                                {riskLabels[incident.estimated_risk]}
                              </strong>
                            </div>
                            <div>
                              <span>Verification</span>
                              <strong
                                className={
                                  "verification-text " +
                                  incident.verification_status
                                }
                              >
                                {verificationLabels[incident.verification_status]}
                              </strong>
                            </div>
                            <div>
                              <span>Observed At</span>
                              <strong>{formatTime(incident.observed_at)}</strong>
                            </div>
                          </div>

                          <div className="popup-id-row">
                            <span>Incident ID:</span>
                            <code>{incident.id}</code>
                          </div>

                          <div className="popup-safety-disclaimer">
                            <strong>Safety Notice:</strong> Lower assessed risk
                            is not a safety guarantee. Demo data only.
                          </div>

                          {selectedId !== incident.id && (
                            <button
                              className="popup-select-btn"
                              onClick={() => requestIncidentDetail(incident.id)}
                            >
                              Select in Feed
                            </button>
                          )}
                        </div>
                      </Popup>
                    </Marker>
                  );
                })}
              </MapContainer>

              <div className="map-disclaimer-strip">
                <span>
                  OpenStreetMap tiles · Simulated Bengaluru coordinates · Not for
                  live navigation or real emergency dispatch
                </span>
              </div>
            </div>
          </div>

          <div className="glass legend-card">
            <div className="legend-section">
              <span className="legend-title">Estimated Risk (Pins)</span>
              <div className="legend-items">
                {(Object.keys(riskLabels) as RiskLevel[]).map((risk) => (
                  <span className="legend-item" key={risk}>
                    <span className={"risk-dot " + risk} />
                    {riskLabels[risk]}
                  </span>
                ))}
              </div>
            </div>

            <div className="legend-divider" />

            <div className="legend-section">
              <span className="legend-title">Verification State (Badges)</span>
              <div className="legend-items">
                <span className="legend-item">
                  <span className="badge-preview verified">✓</span> Verified
                </span>
                <span className="legend-item">
                  <span className="badge-preview corroborated">≈</span> Corroborated
                </span>
                <span className="legend-item">
                  <span className="badge-preview under_review">…</span> Under review
                </span>
                <span className="legend-item">
                  <span className="badge-preview unverified">?</span> Unverified
                </span>
              </div>
            </div>

            <div className="legend-divider" />

            <div className="legend-section">
              <span className="legend-title">
                Flood Risk Zones &amp; Satellite Extents (Polygons)
              </span>
              <div className="legend-items">
                <span className="legend-item">
                  <span className="zone-preview high"></span> High Risk Basin (~45cm)
                </span>
                <span className="legend-item">
                  <span className="zone-preview elevated"></span> Elevated Runoff (~20-25cm)
                </span>
                <span className="legend-item">
                  <span className="zone-preview lower"></span> Lower Catchment (~10cm)
                </span>
                <span className="legend-item">
                  <span className="zone-preview" style={{ background: "rgba(79, 168, 209, 0.35)", border: "1.5px dashed #4fa8d1" }}></span> Satellite Surface Water
                </span>
                <span className="legend-item">
                  <span className="zone-preview" style={{ background: "rgba(224, 122, 95, 0.4)", border: "1.5px solid #e07a5f" }}></span> Satellite Flood Change
                </span>
              </div>
            </div>

            <div className="legend-footer-note">
              <strong>SIMULATED FLOOD RISK — DEMO DATA:</strong> Synthetic
              polygons represent model simulations, not observed ground facts.
              Verification and risk are separate indicators. Lower assessed risk
              is not a safety guarantee. Rejected reports are withheld from the
              public feed and map; unverified reports show only a coarse
              approximate location.
            </div>
          </div>

          <WeatherContextCard
            context={weather}
            isLoading={isWeatherLoading}
            error={weatherError}
            targetLabel={weatherTarget.label}
            latitude={weatherTarget.latitude}
            longitude={weatherTarget.longitude}
            onRefresh={() =>
              void loadWeatherContext(
                weatherTarget.latitude,
                weatherTarget.longitude,
              )
            }
          />

          <PointRiskCard
            assessment={pointRisk}
            isLoading={isPointRiskLoading}
            error={pointRiskError}
            isEmpty={isPointRiskEmpty}
            targetLabel={weatherTarget.pointLabel}
            onRetry={() =>
              void loadPointRisk(
                weatherTarget.latitude,
                weatherTarget.longitude,
              )
            }
          />
        </section>

        <aside className="glass detail-panel">
          <p className="eyebrow">SELECTED RECORD</p>
          {isDetailLoading && (
            <p className="state-message">Loading incident details…</p>
          )}
          {!isDetailLoading && selectedIncident && (
            <>
              <h2>{selectedIncident.location.label}</h2>
              <p className="detail-description">{selectedIncident.summary}</p>
              <div className="detail-stats">
                <div>
                  <span>Coordinates</span>
                  <strong>{formatPublicCoordinates(selectedIncident)}</strong>
                </div>
                <div>
                  <span>Location precision</span>
                  <strong>{formatPublicPrecision(selectedIncident)}</strong>
                </div>
                <div>
                  <span>Observed status</span>
                  <strong>{displayLabel(selectedIncident.observed_status)}</strong>
                </div>
                <div>
                  <span>Estimated risk</span>
                  <StatusPill tone={"risk " + selectedIncident.estimated_risk}>
                    {riskLabels[selectedIncident.estimated_risk]}
                  </StatusPill>
                </div>
                <div>
                  <span>Verification</span>
                  <StatusPill
                    tone={"verification " + selectedIncident.verification_status}
                  >
                    {verificationLabels[selectedIncident.verification_status]}
                  </StatusPill>
                </div>
                <div>
                  <span>Observed at</span>
                  <strong>{formatTime(selectedIncident.observed_at)}</strong>
                </div>
                <div>
                  <span>Reported at</span>
                  <strong>{formatTime(selectedIncident.reported_at)}</strong>
                </div>
              </div>
              <div className="provenance">
                <span>Data classification</span>
                <strong>
                  {selectedIncident.data_classification === "demo"
                    ? "Demo data — not live operations"
                    : "Operational data"}
                </strong>
                <span>Incident Reference</span>
                <code>{selectedIncident.id}</code>
                <span>Privacy boundary</span>
                <strong>
                  Public view — reporter identity, narrative, source, and exact
                  coordinates withheld
                </strong>
              </div>
            </>
          )}
          {!isDetailLoading && !selectedIncident && !error && (
            <p className="state-message">
              Select an incident to review its demo details.
            </p>
          )}
        </aside>
      </section>

      {showReportModal && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="modal-title">
          <div className="modal-dialog">
            <div className="modal-header">
              <div>
                <p className="eyebrow">CITIZEN INCIDENT REPORT</p>
                <h2 id="modal-title">Report an Observed Incident</h2>
              </div>
              <button
                type="button"
                className="modal-close-btn"
                onClick={() => setShowReportModal(false)}
                aria-label="Close modal"
              >
                ✕
              </button>
            </div>

            <div className="modal-safety-banner">
              <strong>SIMULATED REPORT — DEMO DATA ONLY</strong>
              <p>
                Reports are recorded in the local demo database. Submissions begin as <em>unverified</em> and do not notify or dispatch real emergency responders.
              </p>
            </div>

            {submittedIncident ? (
              <div className="submission-success-card">
                <div className="success-header">
                  <span className="success-icon">✓</span>
                  <div>
                    <h3>Demo Report Recorded</h3>
                    <p>Your observation has been submitted to the local backend.</p>
                  </div>
                </div>
                <div className="success-details">
                  <div>
                    <span>Reference ID:</span>
                    <code>{submittedIncident.id}</code>
                  </div>
                  <div>
                    <span>Category:</span>
                    <strong>{displayLabel(submittedIncident.category)}</strong>
                  </div>
                  <div>
                    <span>Observed Status:</span>
                    <strong>{displayLabel(submittedIncident.observed_status)}</strong>
                  </div>
                  <div>
                    <span>Verification:</span>
                    <span className="pill verification unverified">unverified</span>
                  </div>
                  <div>
                    <span>Coordinates (WGS84):</span>
                    <strong>
                      {typeof submittedIncident.location.latitude === "number" && typeof submittedIncident.location.longitude === "number"
                        ? `${submittedIncident.location.latitude.toFixed(5)}, ${submittedIncident.location.longitude.toFixed(5)}`
                        : "None (landmark only)"}
                    </strong>
                  </div>
                  <div>
                    <span>Location:</span>
                    <strong>{submittedIncident.location.label}</strong>
                  </div>
                </div>
                <div className="modal-actions">
                  <button
                    type="button"
                    className="btn-primary"
                    onClick={() => {
                      setSelectedId(submittedIncident.id);
                      setSelectedIncident(null);
                      setShowReportModal(false);
                    }}
                  >
                    View on Map
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => {
                      handleResetReportForm();
                    }}
                  >
                    Submit Another Report
                  </button>
                </div>
              </div>
            ) : (
              <>
                {/* Citizen Authentication Section */}
                <div className="citizen-auth-section">
                  {citizenToken ? (
                    <div className="auth-confirmed-banner">
                      <span>✓ Authenticated Citizen Session</span>
                      <button
                        type="button"
                        className="btn-text-action"
                        onClick={() => setCitizenToken(null)}
                      >
                        Sign out
                      </button>
                    </div>
                  ) : (
                    <div className="auth-prompt-card">
                      <div className="auth-prompt-header">
                        <strong>Local Citizen Sign-In Required</strong>
                        <p>Citizen authentication is required by the backend to submit reports.</p>
                      </div>
                      <form className="citizen-auth-form" onSubmit={handleCitizenSignIn}>
                        <div className="auth-inputs-row">
                          <label>
                            Citizen Email
                            <input
                              type="email"
                              value={citizenEmail}
                              onChange={(e) => setCitizenEmail(e.target.value)}
                              placeholder="citizen@demo.resqnet.local"
                              required
                            />
                          </label>
                          <label>
                            Password
                            <input
                              type="password"
                              value={citizenPassword}
                              onChange={(e) => setCitizenPassword(e.target.value)}
                              placeholder="Demo password"
                              minLength={12}
                              required
                            />
                          </label>
                          <button
                            type="submit"
                            className="btn-auth-submit"
                            disabled={isCitizenSigningIn}
                          >
                            {isCitizenSigningIn ? "Signing in…" : "Sign In"}
                          </button>
                        </div>
                        <div className="auth-demo-hint">
                          <span>Demo email: <code>citizen@demo.resqnet.local</code></span>
                          <button
                            type="button"
                            className="btn-prefill"
                            onClick={() => setCitizenEmail("citizen@demo.resqnet.local")}
                          >
                            Use demo email
                          </button>
                          <span className="muted">Password set via RESQNET_DEMO_PASSWORD</span>
                        </div>
                      </form>
                      {citizenAuthError && (
                        <p className="auth-error-text">{citizenAuthError}</p>
                      )}
                    </div>
                  )}
                </div>

                {/* Incident Report Form */}
                <form className="report-form" onSubmit={handleSubmitReport}>
                  <div className="form-group">
                    <label htmlFor="report-category">Incident Type *</label>
                    <select
                      id="report-category"
                      value={reportCategory}
                      onChange={(e) => setReportCategory(e.target.value as "flood" | "urban_waterlogging")}
                      disabled={isSubmittingReport}
                    >
                      <option value="urban_waterlogging">Urban Waterlogging</option>
                      <option value="flood">Flood</option>
                    </select>
                  </div>

                  <div className="form-group">
                    <label htmlFor="report-description">
                      Observation Description *
                      <span className="char-count">({reportDescription.length}/1000 characters, min 10)</span>
                    </label>
                    <textarea
                      id="report-description"
                      rows={3}
                      value={reportDescription}
                      onChange={(e) => setReportDescription(e.target.value)}
                      placeholder="Describe the depth, street conditions, stranded vehicles, or drainage blockage observed..."
                      minLength={10}
                      maxLength={1000}
                      required
                      disabled={isSubmittingReport}
                    />
                  </div>

                  <div className="form-group">
                    <label htmlFor="report-location-text">
                      Landmark or Address Text (optional)
                    </label>
                    <input
                      id="report-location-text"
                      type="text"
                      value={reportLocationText}
                      onChange={(e) => setReportLocationText(e.target.value)}
                      placeholder="e.g. Near 4th Cross underpass, East Market Road"
                      maxLength={200}
                      disabled={isSubmittingReport}
                    />
                  </div>

                  {/* Map-based Location Picker */}
                  <div className="form-group location-picker-group">
                    <div className="picker-header">
                      <div>
                        <label>Location Coordinates (WGS84 Map Picker)</label>
                        <p className="picker-hint">
                          Click anywhere on the map to pin the incident coordinates, or use GPS location.
                        </p>
                      </div>
                      <div className="picker-actions">
                        <button
                          type="button"
                          className="btn-locate-me"
                          onClick={handleLocateMe}
                          disabled={isLocating || isSubmittingReport}
                        >
                          {isLocating ? "Acquiring GPS…" : "📍 Locate Me (GPS)"}
                        </button>
                        {pickedCoords && (
                          <button
                            type="button"
                            className="btn-clear-coords"
                            onClick={handleClearCoords}
                            disabled={isSubmittingReport}
                          >
                            Clear Coordinates
                          </button>
                        )}
                      </div>
                    </div>

                    {geolocationError && (
                      <div className="geo-error-banner" role="alert">
                        <strong>Location notice:</strong> {geolocationError}
                      </div>
                    )}

                    <div className="picker-map-wrapper">
                      <MapContainer
                        center={pickedCoords ? [pickedCoords.lat, pickedCoords.lon] : BENGALURU_DEMO_CENTER}
                        zoom={13}
                        scrollWheelZoom={true}
                        className="picker-map-container"
                      >
                        <TileLayer
                          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
                          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                        />
                        <LocationClickCapture onSelect={handleMapLocationSelect} />
                        <LocationPickerMapController coords={pickedCoords} />
                        {pickedCoords && (
                          <Marker
                            position={[pickedCoords.lat, pickedCoords.lon]}
                            icon={createPickerIcon()}
                          >
                            <Popup>
                              Selected Incident Location<br />
                              Latitude: {pickedCoords.lat.toFixed(5)}<br />
                              Longitude: {pickedCoords.lon.toFixed(5)}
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
                          value={manualLat}
                          onChange={(e) => handleManualCoordsChange(e.target.value, manualLon)}
                          placeholder="e.g. 12.971600"
                          disabled={isSubmittingReport}
                        />
                      </label>
                      <label>
                        Longitude (WGS84)
                        <input
                          type="number"
                          step="0.000001"
                          min="-180"
                          max="180"
                          value={manualLon}
                          onChange={(e) => handleManualCoordsChange(manualLat, e.target.value)}
                          placeholder="e.g. 77.594600"
                          disabled={isSubmittingReport}
                        />
                      </label>
                      <div className="coords-status">
                        {pickedCoords ? (
                          <span className="coords-active-chip">
                            ✓ {pickedCoords.lat.toFixed(4)}, {pickedCoords.lon.toFixed(4)}
                          </span>
                        ) : (
                          <span className="coords-optional-chip">
                            No coordinates selected (optional)
                          </span>
                        )}
                      </div>
                    </div>
                    <p className="privacy-note">
                      Privacy: Only the point you explicitly select is sent. No continuous location tracking occurs.
                    </p>
                  </div>

                  {submitError && (
                    <div className="submit-error-banner" role="alert">
                      {submitError}
                    </div>
                  )}

                  <div className="modal-form-actions">
                    <button
                      type="submit"
                      className="btn-primary"
                      disabled={isSubmittingReport || !citizenToken || reportDescription.trim().length < 10}
                    >
                      {isSubmittingReport ? "Submitting Demo Report…" : "Submit Demo Report"}
                    </button>
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => setShowReportModal(false)}
                      disabled={isSubmittingReport}
                    >
                      Cancel
                    </button>
                  </div>
                </form>
              </>
            )}
          </div>
        </div>
      )}
    </main>
  );
}
