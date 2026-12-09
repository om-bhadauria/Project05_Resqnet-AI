import { useEffect, useMemo, useRef, useState } from "react";
import "../styles/intelligence.css";
import {
  SharedMap,
  type BasemapId,
  type GeospatialMapApi,
} from "@resqnet/web-geospatial";
import { useAppData } from "../data/AppDataContext";
import { useShelters } from "../data/useShelters";
import { formatTimestamp } from "../lib/format";
import {
  EMPTY_SHELTER_FILTERS,
  ESSENTIAL_CAPABILITY_LABELS,
  capabilityStateLabel,
  filterShelters,
  formatCapacitySummary,
  formatCapacityValue,
  locationKindLabel,
  shelterFacilityTypeLabel,
  shelterOperationalLabel,
  shelterToMapOverlay,
  shelterVerificationLabel,
  validateShelterCapacityPayload,
  validateShelterCreatePayload,
  validateShelterProximityInputs,
  type CapabilityState,
  type CapacityVerificationStatus,
  type LocationKind,
  type ShelterCapacityObservation,
  type ShelterFacilityType,
  type ShelterFilters,
  type ShelterFloodRiskDetail,
  type ShelterOperationalStatus,
  type ShelterProvenanceSource,
  type ShelterVerificationStatus,
} from "../lib/shelters";
import StatePanel from "../components/StatePanel";
import { resolveDirectoryState } from "../lib/pageStates";

const EMPTY_NEARBY = new Map<string, number>();

export default function SheltersPage({
  onNavigate,
}: {
  onNavigate: (path: string) => void;
}) {
  const app = useAppData();
  const [filters, setFilters] = useState<ShelterFilters>(EMPTY_SHELTER_FILTERS);
  const [proxLat, setProxLat] = useState("");
  const [proxLon, setProxLon] = useState("");
  const [proxRadiusKm, setProxRadiusKm] = useState("");
  const [activeProximity, setActiveProximity] = useState<{
    lat?: number;
    lon?: number;
    radiusKm?: number;
  }>({});

  const sheltersApi = useShelters(activeProximity);
  const mapApiRef = useRef<GeospatialMapApi | null>(null);
  const [basemap, setBasemap] = useState<BasemapId>("default");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [history, setHistory] = useState<ShelterCapacityObservation[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [floodDetail, setFloodDetail] = useState<ShelterFloodRiskDetail | null>(null);
  const [floodLoading, setFloodLoading] = useState(false);

  // Registration state
  const [showRegister, setShowRegister] = useState(false);
  const [regKind, setRegKind] = useState<LocationKind>("shelter");
  const [regType, setRegType] = useState<ShelterFacilityType>("government_shelter");
  const [regName, setRegName] = useState("");
  const [regCity, setRegCity] = useState("");
  const [regAddress, setRegAddress] = useState("");
  const [regLat, setRegLat] = useState("12.9716");
  const [regLon, setRegLon] = useState("77.5946");
  const [regOps, setRegOps] = useState<ShelterOperationalStatus>("unknown");
  const [regContact, setRegContact] = useState("");
  const [regProv, setRegProv] =
    useState<ShelterProvenanceSource>("manual_operator_entry");
  const [regSourceName, setRegSourceName] = useState("");
  const [regWheelchair, setRegWheelchair] = useState<CapabilityState>("unknown");
  const [regWater, setRegWater] = useState<CapabilityState>("unknown");
  const [regToilets, setRegToilets] = useState<CapabilityState>("unknown");
  const [regSubmitForVerif, setRegSubmitForVerif] = useState(true);
  const [regReason, setRegReason] = useState("Initial shelter / safe-zone registration.");
  const [formError, setFormError] = useState<string | null>(null);

  // Operational status state
  const [statusOps, setStatusOps] = useState<ShelterOperationalStatus>("unknown");
  const [statusReason, setStatusReason] = useState("");

  // Capacity state (blank stays null/unknown)
  const [capTotal, setCapTotal] = useState("");
  const [capOcc, setCapOcc] = useState("");
  const [capAvail, setCapAvail] = useState("");
  const [capNotes, setCapNotes] = useState("");
  const [capReason, setCapReason] = useState("");

  // Quick capability editor state
  const [editCapKey, setEditCapKey] = useState("drinking_water");
  const [editCapVal, setEditCapVal] = useState<CapabilityState>("available");
  const [editCapReason, setEditCapReason] = useState("");

  // Verifier state
  const [verifState, setVerifState] =
    useState<ShelterVerificationStatus>("verified");
  const [verifPhysSafe, setVerifPhysSafe] = useState(false);
  const [verifNotes, setVerifNotes] = useState("");
  const [verifReason, setVerifReason] = useState("");
  const [capVerifState, setCapVerifState] =
    useState<CapacityVerificationStatus>("verified");
  const [capVerifReason, setCapVerifReason] = useState("");

  const canOperate =
    sheltersApi.operatorRole === "rescue_operator" ||
    sheltersApi.operatorRole === "coordinator" ||
    sheltersApi.operatorRole === "administrator";
  const canVerify = sheltersApi.operatorRole === "verifier";

  const visible = useMemo(
    () => filterShelters(sheltersApi.shelters, filters),
    [sheltersApi.shelters, filters],
  );

  const selected = useMemo(
    () =>
      visible.find((item) => item.id === selectedId) ?? visible[0] ?? null,
    [visible, selectedId],
  );

  useEffect(() => {
    if (!selected) {
      setHistory([]);
      setFloodDetail(null);
      return;
    }
    setStatusOps(selected.operational_status);
    setVerifPhysSafe(selected.physical_safety_assessed);
    setFloodDetail(null);

    let active = true;
    setHistoryLoading(true);
    sheltersApi
      .fetchCapacityHistory(selected.id)
      .then((rows) => {
        if (active) setHistory(rows);
      })
      .catch(() => {
        if (active) setHistory([]);
      })
      .finally(() => {
        if (active) setHistoryLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selected?.id, sheltersApi.fetchCapacityHistory]);

  const mapOverlays = useMemo(
    () => visible.map(shelterToMapOverlay),
    [visible],
  );

  if (app.mode === "showcase") {
    return (
      <div className="rq-page">
        <header className="rq-page-head">
          <div>
            <p className="rq-eyebrow">RESPONSE &amp; COORDINATION</p>
            <h1>Shelters &amp; Safe Zones</h1>
          </div>
        </header>
        <StatePanel
          kind="info"
          title="Shelters &amp; Safe Zones require a live backend"
          message="Offline showcase mode never fabricates shelter occupancy, capacity, or safety assessments."
        />
      </div>
    );
  }

  async function handleRunLiveFloodCheck() {
    if (!selected) return;
    setFloodLoading(true);
    setFormError(null);
    try {
      const detail = await sheltersApi.fetchFloodRiskDetail(selected.id);
      setFloodDetail(detail);
    } catch (err) {
      setFormError(
        err instanceof Error ? err.message : "Could not load Flood Intelligence context.",
      );
    } finally {
      setFloodLoading(false);
    }
  }

  async function handleRegisterSubmit(event: React.FormEvent) {
    event.preventDefault();
    setFormError(null);
    const check = validateShelterCreatePayload({
      name: regName,
      locationKind: regKind,
      facilityType: regType,
      latitude: regLat,
      longitude: regLon,
      reason: regReason,
    });
    if (!check.valid || check.latitude === undefined || check.longitude === undefined) {
      setFormError(check.error ?? "Invalid registration input.");
      return;
    }
    const created = await sheltersApi.registerShelter({
      location_kind: regKind,
      facility_type: regType,
      name: regName.trim(),
      address_line: regAddress.trim() || undefined,
      city: regCity.trim() || undefined,
      latitude: check.latitude,
      longitude: check.longitude,
      public_contact: regContact.trim() || undefined,
      operational_status: regOps,
      essential_capabilities: {
        drinking_water: regWater,
        toilets: regToilets,
        wheelchair_accessibility: regWheelchair,
      },
      provenance_source: regProv,
      source_name: regSourceName.trim() || undefined,
      submit_for_verification: regSubmitForVerif,
      is_demo: false,
      reason: regReason.trim(),
    });
    if (created) {
      setSelectedId(created.id);
      setShowRegister(false);
      setRegName("");
      setRegAddress("");
      setRegContact("");
    }
  }

  async function handleStatusSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!selected) return;
    setFormError(null);
    if (statusReason.trim().length < 3) {
      setFormError("Provide an audit reason (3+ chars).");
      return;
    }
    const updated = await sheltersApi.updateStatus(selected.id, {
      operational_status: statusOps,
      reason: statusReason.trim(),
    });
    if (updated) setStatusReason("");
  }

  async function handleCapEditSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!selected) return;
    setFormError(null);
    if (editCapReason.trim().length < 3) {
      setFormError("Provide an audit reason for capability update.");
      return;
    }
    const updated = await sheltersApi.updateCapabilities(selected.id, {
      essential_capabilities: { [editCapKey]: editCapVal },
      reason: editCapReason.trim(),
    });
    if (updated) setEditCapReason("");
  }

  async function handleCapacitySubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!selected) return;
    setFormError(null);
    const check = validateShelterCapacityPayload({
      totalCapacity: capTotal,
      currentOccupancy: capOcc,
      availableCapacity: capAvail,
      reason: capReason,
    });
    if (!check.valid || !check.values) {
      setFormError(check.error ?? "Invalid occupancy values.");
      return;
    }
    const obs = await sheltersApi.recordCapacity(selected.id, {
      ...check.values,
      operational_status_snapshot: selected.operational_status,
      notes: capNotes.trim() || undefined,
    });
    if (obs) {
      setCapReason("");
      setCapNotes("");
      setCapTotal("");
      setCapOcc("");
      setCapAvail("");
    }
  }

  async function handleVerifyShelterSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!selected) return;
    setFormError(null);
    if (verifReason.trim().length < 3) {
      setFormError("Provide a verification audit reason (3+ chars).");
      return;
    }
    const updated = await sheltersApi.verifyShelter(selected.id, {
      verification_status: verifState,
      verification_notes: verifNotes.trim() || undefined,
      physical_safety_assessed: verifPhysSafe,
      reason: verifReason.trim(),
    });
    if (updated) {
      setVerifReason("");
      setVerifNotes("");
    }
  }

  async function handleVerifyCapacitySubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!selected || selected.capacity.id === "none") return;
    setFormError(null);
    if (capVerifReason.trim().length < 3) {
      setFormError("Provide a capacity verification reason.");
      return;
    }
    const updated = await sheltersApi.verifyCapacity(
      selected.id,
      selected.capacity.id,
      {
        capacity_verification_status: capVerifState,
        reason: capVerifReason.trim(),
      },
    );
    if (updated) setCapVerifReason("");
  }

  return (
    <div className="rq-page rq-page--flood">
      <header className="rq-page-head">
        <div>
          <p className="rq-eyebrow">RESPONSE &amp; COORDINATION</p>
          <h1>Shelters &amp; Designated Safe Zones</h1>
          <p className="rq-lede">
            Emergency shelters (evacuee accommodation) and designated safe zones
            (assembly/evacuation points without accommodation implied). Verification,
            occupancy freshness, essential utilities, accessibility, and Flood
            Intelligence context remain strictly independent.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <button
            type="button"
            className="rq-button rq-button--ghost"
            onClick={() => void sheltersApi.refresh()}
            disabled={sheltersApi.isLoading}
          >
            {sheltersApi.isLoading ? "Refreshing…" : "Refresh Registry"}
          </button>
          {canOperate && (
            <button
              type="button"
              className="rq-button"
              onClick={() => setShowRegister((prev) => !prev)}
            >
              {showRegister ? "Close Registration" : "Register Location"}
            </button>
          )}
        </div>
      </header>

      <div className="rq-intel-scope" style={{ marginBottom: 16 }}>
        <div>
          <p>
            <strong>Safety &amp; Model Limitation Notice:</strong> A low modelled
            flood-risk level NEVER proves physical safety or structural integrity,
            and never promotes an emergency shelter into a verified safe zone.
            Blank capacity/occupancy fields remain Unknown — never zero.
          </p>
          {!sheltersApi.signedIn && (
            <p className="rq-intel-scope-note">
              Viewing public verified locations only; unverified entries and internal
              notes are withheld.{" "}
              <button
                type="button"
                className="rq-link-button"
                onClick={() => onNavigate("/operator?returnTo=%2Fshelters")}
              >
                Sign in as operator/verifier
              </button>{" "}
              to manage occupancy, utilities, and verification.
            </p>
          )}
        </div>
      </div>

      {sheltersApi.summary && (
        <section className="rq-intel-stats" style={{ marginBottom: 16 }}>
          <div className="rq-intel-stat">
            <span className="rq-intel-stat-label">Verified Locations</span>
            <strong className="rq-intel-stat-value">
              {sheltersApi.summary.verified_locations}
            </strong>
            <span className="rq-intel-stat-sub">
              {sheltersApi.summary.shelters_count} shelters ·{" "}
              {sheltersApi.summary.safe_zones_count} safe zones
            </span>
          </div>
          <div className="rq-intel-stat">
            <span className="rq-intel-stat-label">Operational</span>
            <strong className="rq-intel-stat-value">
              {sheltersApi.summary.operational_locations}
            </strong>
            <span className="rq-intel-stat-sub">
              {sheltersApi.summary.limited_capacity_locations} limited ·{" "}
              {sheltersApi.summary.unavailable_or_closed_locations} closed/unavail
            </span>
          </div>
          <div className="rq-intel-stat">
            <span className="rq-intel-stat-label">Wheelchair Accessible</span>
            <strong className="rq-intel-stat-value">
              {sheltersApi.summary.wheelchair_accessible_locations}
            </strong>
            <span className="rq-intel-stat-sub">
              Verified/declared available
            </span>
          </div>
          <div className="rq-intel-stat">
            <span className="rq-intel-stat-label">Verified Current Cap.</span>
            <strong className="rq-intel-stat-value">
              {sheltersApi.summary.current_verified_capacity_locations}
            </strong>
            <span className="rq-intel-stat-sub">
              {sheltersApi.summary.unknown_or_unverified_capacity_locations} unknown/unverified
            </span>
          </div>
        </section>
      )}

      {(sheltersApi.error || formError || sheltersApi.actionMessage) && (
        <section className="rq-card" style={{ marginBottom: 16 }}>
          {(sheltersApi.error || formError) && (
            <p style={{ color: "#f87171", margin: 0 }}>
              {formError || sheltersApi.error}
            </p>
          )}
          {sheltersApi.actionMessage && (
            <p
              style={{
                color: "#34d399",
                margin: formError || sheltersApi.error ? "6px 0 0" : 0,
              }}
            >
              {sheltersApi.actionMessage}
            </p>
          )}
        </section>
      )}

      {showRegister && canOperate && (
        <section className="rq-card" style={{ marginBottom: 16 }}>
          <h2 style={{ marginTop: 0 }}>Register Shelter or Designated Safe Zone</h2>
          <form
            onSubmit={handleRegisterSubmit}
            className="rq-form-grid-auto"
          >
            <label>
              <span>Location Category *</span>
              <select
                className="rq-input"
                value={regKind}
                onChange={(e) => {
                  const next = e.target.value as LocationKind;
                  setRegKind(next);
                  setRegType(
                    next === "safe_zone"
                      ? "designated_safe_zone"
                      : "government_shelter",
                  );
                }}
              >
                <option value="shelter">Emergency Shelter (Accommodation)</option>
                <option value="safe_zone">Designated Safe Zone (Assembly)</option>
              </select>
            </label>
            <label>
              <span>Facility Type *</span>
              <select
                className="rq-input"
                value={regType}
                onChange={(e) =>
                  setRegType(e.target.value as ShelterFacilityType)
                }
              >
                <option value="government_shelter">Government Shelter</option>
                <option value="relief_camp">Relief Camp</option>
                <option value="community_shelter">Community Shelter</option>
                <option value="designated_school_building">
                  School / Public Building
                </option>
                <option value="temporary_evacuation_center">
                  Temporary Evacuation Center
                </option>
                <option value="emergency_assembly_point">
                  Emergency Assembly Point
                </option>
                <option value="designated_safe_zone">Designated Safe Zone</option>
                <option value="other_approved_location">
                  Other Approved Location
                </option>
              </select>
            </label>
            <label>
              <span>Name *</span>
              <input
                className="rq-input"
                value={regName}
                onChange={(e) => setRegName(e.target.value)}
                required
              />
            </label>
            <label>
              <span>Latitude (WGS84) *</span>
              <input
                className="rq-input"
                value={regLat}
                onChange={(e) => setRegLat(e.target.value)}
                required
              />
            </label>
            <label>
              <span>Longitude (WGS84) *</span>
              <input
                className="rq-input"
                value={regLon}
                onChange={(e) => setRegLon(e.target.value)}
                required
              />
            </label>
            <label>
              <span>City / District</span>
              <input
                className="rq-input"
                value={regCity}
                onChange={(e) => setRegCity(e.target.value)}
              />
            </label>
            <label>
              <span>Address</span>
              <input
                className="rq-input"
                value={regAddress}
                onChange={(e) => setRegAddress(e.target.value)}
              />
            </label>
            <label>
              <span>Operational Status</span>
              <select
                className="rq-input"
                value={regOps}
                onChange={(e) =>
                  setRegOps(e.target.value as ShelterOperationalStatus)
                }
              >
                <option value="unknown">Unknown</option>
                <option value="operational">Operational</option>
                <option value="limited_capacity">Limited Capacity</option>
                <option value="temporarily_unavailable">
                  Temporarily Unavailable
                </option>
                <option value="closed">Closed</option>
              </select>
            </label>
            <label>
              <span>Drinking Water</span>
              <select
                className="rq-input"
                value={regWater}
                onChange={(e) => setRegWater(e.target.value as CapabilityState)}
              >
                <option value="unknown">Unknown</option>
                <option value="available">Available</option>
                <option value="unavailable">Unavailable</option>
                <option value="not_applicable">Not Applicable</option>
              </select>
            </label>
            <label>
              <span>Toilets</span>
              <select
                className="rq-input"
                value={regToilets}
                onChange={(e) => setRegToilets(e.target.value as CapabilityState)}
              >
                <option value="unknown">Unknown</option>
                <option value="available">Available</option>
                <option value="unavailable">Unavailable</option>
                <option value="not_applicable">Not Applicable</option>
              </select>
            </label>
            <label>
              <span>Wheelchair Accessibility</span>
              <select
                className="rq-input"
                value={regWheelchair}
                onChange={(e) =>
                  setRegWheelchair(e.target.value as CapabilityState)
                }
              >
                <option value="unknown">Unknown</option>
                <option value="available">Available</option>
                <option value="unavailable">Unavailable</option>
                <option value="not_applicable">Not Applicable</option>
              </select>
            </label>
            <label>
              <span>Public Contact</span>
              <input
                className="rq-input"
                value={regContact}
                onChange={(e) => setRegContact(e.target.value)}
              />
            </label>
            <label>
              <span>Provenance Source</span>
              <select
                className="rq-input"
                value={regProv}
                onChange={(e) =>
                  setRegProv(e.target.value as ShelterProvenanceSource)
                }
              >
                <option value="manual_operator_entry">Manual Operator Entry</option>
                <option value="official_registry_import">
                  Official Registry Import
                </option>
                <option value="partner_shelter_feed">Partner Shelter Feed</option>
              </select>
            </label>
            <label>
              <span>Source Organization / Name</span>
              <input
                className="rq-input"
                value={regSourceName}
                onChange={(e) => setRegSourceName(e.target.value)}
              />
            </label>
            <label style={{ gridColumn: "1 / -1" }}>
              <span>Audit Reason *</span>
              <input
                className="rq-input"
                value={regReason}
                onChange={(e) => setRegReason(e.target.value)}
                required
              />
            </label>
            <label style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <input
                type="checkbox"
                checked={regSubmitForVerif}
                onChange={(e) => setRegSubmitForVerif(e.target.checked)}
              />
              <span>Submit immediately to verification queue</span>
            </label>
            <div style={{ gridColumn: "1 / -1" }}>
              <button
                type="submit"
                className="rq-button"
                disabled={sheltersApi.isMutating}
              >
                {sheltersApi.isMutating
                  ? "Saving…"
                  : "Save Unverified Location"}
              </button>
            </div>
          </form>
        </section>
      )}

      {/* Filter & Proximity Bar */}
      <section className="rq-card" style={{ marginBottom: 16 }}>
        <div className="rq-filter-grid">
          <input
            className="rq-input"
            placeholder="Search name, city, address…"
            value={filters.q}
            onChange={(e) => setFilters((f) => ({ ...f, q: e.target.value }))}
          />
          <select
            className="rq-input"
            value={filters.locationKind}
            onChange={(e) =>
              setFilters((f) => ({ ...f, locationKind: e.target.value }))
            }
          >
            <option value="">Shelters + Safe Zones</option>
            <option value="shelter">Emergency Shelters only</option>
            <option value="safe_zone">Designated Safe Zones only</option>
          </select>
          <select
            className="rq-input"
            value={filters.operationalStatus}
            onChange={(e) =>
              setFilters((f) => ({ ...f, operationalStatus: e.target.value }))
            }
          >
            <option value="">All operational states</option>
            <option value="operational">Operational</option>
            <option value="limited_capacity">Limited Capacity</option>
            <option value="temporarily_unavailable">
              Temporarily Unavailable
            </option>
            <option value="closed">Closed</option>
            <option value="unknown">Unknown</option>
          </select>
          <select
            className="rq-input"
            value={filters.verificationStatus}
            onChange={(e) =>
              setFilters((f) => ({ ...f, verificationStatus: e.target.value }))
            }
          >
            <option value="">All verification states</option>
            <option value="verified">Verified</option>
            <option value="pending_verification">Pending Verification</option>
            <option value="unverified">Unverified</option>
            <option value="needs_reverification">Needs Re-verification</option>
          </select>
          <select
            className="rq-input"
            value={filters.essentialService}
            onChange={(e) =>
              setFilters((f) => ({ ...f, essentialService: e.target.value }))
            }
          >
            <option value="">Any essential utility</option>
            {Object.entries(ESSENTIAL_CAPABILITY_LABELS).map(([key, label]) => (
              <option key={key} value={key}>
                Has {label}
              </option>
            ))}
          </select>
          <select
            className="rq-input"
            value={filters.accessibilityOnly}
            onChange={(e) =>
              setFilters((f) => ({
                ...f,
                accessibilityOnly: e.target
                  .value as ShelterFilters["accessibilityOnly"],
              }))
            }
          >
            <option value="all">All accessibility states</option>
            <option value="wheelchair">Wheelchair accessible only</option>
            <option value="disability">Disability accessible only</option>
          </select>
          <select
            className="rq-input"
            value={filters.demoScope}
            onChange={(e) =>
              setFilters((f) => ({
                ...f,
                demoScope: e.target.value as ShelterFilters["demoScope"],
              }))
            }
          >
            <option value="all">Operational + Demo records</option>
            <option value="operational_only">Real / Operational only</option>
            <option value="demo_only">Seeded Demo only</option>
          </select>
        </div>

        <div className="rq-proximity-row" style={{ gap: 10 }}>
          <label style={{ display: "flex", gap: 6, alignItems: "center" }}>
            <input
              type="checkbox"
              checked={filters.availableCapacityOnly}
              onChange={(e) =>
                setFilters((f) => ({
                  ...f,
                  availableCapacityOnly: e.target.checked,
                }))
              }
            />
            <span>Confirmed available capacity (&gt; 0)</span>
          </label>
          <span className="rq-muted">Proximity (straight-line km):</span>
          <input
            className="rq-input rq-proximity-input"
            placeholder="Ref Lat"
            value={proxLat}
            onChange={(e) => setProxLat(e.target.value)}
          />
          <input
            className="rq-input rq-proximity-input"
            placeholder="Ref Lon"
            value={proxLon}
            onChange={(e) => setProxLon(e.target.value)}
          />
          <input
            className="rq-input rq-proximity-input"
            placeholder="Radius km"
            value={proxRadiusKm}
            onChange={(e) => setProxRadiusKm(e.target.value)}
          />
          <button
            type="button"
            className="rq-button rq-button--ghost"
            onClick={() => {
              const check = validateShelterProximityInputs(
                proxLat,
                proxLon,
                proxRadiusKm,
              );
              if (!check.valid) {
                setFormError(check.error ?? "Invalid proximity coordinates.");
                return;
              }
              setFormError(null);
              setActiveProximity(check.query);
            }}
          >
            Apply Proximity
          </button>
          {(proxLat || proxLon || proxRadiusKm || activeProximity.lat !== undefined) && (
            <button
              type="button"
              className="rq-button rq-button--ghost"
              onClick={() => {
                setProxLat("");
                setProxLon("");
                setProxRadiusKm("");
                setActiveProximity({});
                setFormError(null);
              }}
            >
              Clear Proximity
            </button>
          )}
        </div>
      </section>

      <div
        className="rq-split-grid"
        style={{ "--rq-split-aside": "460px" } as React.CSSProperties}
      >
        <div style={{ display: "flex", flexDirection: "column", gap: 16, minWidth: 0 }}>
          <section className="rq-card" style={{ padding: 0, overflow: "hidden" }}>
            <div className="rq-map-panel-head">
              <strong>Shelter &amp; Safe-Zone Map ({mapOverlays.length})</strong>
              <select
                className="rq-input"
                style={{ width: 140 }}
                value={basemap}
                onChange={(e) => setBasemap(e.target.value as BasemapId)}
              >
                <option value="default">Street Basemap</option>
                <option value="terrain">Terrain Basemap</option>
                <option value="satellite">Satellite Basemap</option>
              </select>
            </div>
            <div style={{ height: 340, width: "100%" }}>
              <SharedMap
                basemap={basemap}
                markers={[]}
                selectedId={null}
                nearby={EMPTY_NEARBY}
                contextMarker={null}
                focus={null}
                resetToken={0}
                aoi={null}
                aoiCommand={null}
                initialCenter={[77.5946, 12.9716]}
                initialZoom={11}
                shelters={mapOverlays}
                selectedShelterId={selected?.id ?? null}
                apiRef={mapApiRef}
                onSelect={() => {}}
                onSelectShelter={(id) => setSelectedId(id)}
                onViewport={() => {}}
                onCursor={() => {}}
                onAoiChange={() => {}}
                onAoiError={() => {}}
                onAoiModeChange={() => {}}
                onBasemapError={() => {}}
                ariaLabel="Shelters and designated safe zones map"
              />
            </div>
            <div
              className="rq-muted"
              style={{
                padding: "8px 14px",
                fontSize: "0.75rem",
                display: "flex",
                gap: 14,
                flexWrap: "wrap",
              }}
            >
              <span>Sky Blue: Verified Shelter</span>
              <span>Indigo Halo: Verified Safe Zone (Assembly)</span>
              <span>Amber: Limited Capacity</span>
              <span>Red: Closed / Unavailable</span>
              <span>Slate: Unverified / Pending Review</span>
            </div>
          </section>

          <section className="rq-card">
            <h2 style={{ marginTop: 0 }}>
              Location Directory ({visible.length})
            </h2>
            {(() => {
              const verifiedCount = sheltersApi.shelters.filter(
                (s) => s.verification_status === "verified",
              ).length;
              const descriptor = resolveDirectoryState({
                entityPlural: "shelters and safe zones",
                isLoading: sheltersApi.isLoading,
                totalCount: sheltersApi.shelters.length,
                visibleCount: visible.length,
                verifiedCount,
                error: sheltersApi.errorInfo,
                showcase: sheltersApi.isShowcase,
                offline: sheltersApi.isOffline,
                hasLoaded: sheltersApi.hasLoaded,
                offlineDetail: sheltersApi.offlineDetail,
                emptyRecordsMessage: sheltersApi.signedIn
                  ? "No shelters or designated safe zones are recorded for this organization yet."
                  : "No verified public shelters or safe zones are currently published. Low Flood Intelligence risk never promotes an unverified site.",
                noVerifiedMessage:
                  "Submissions exist without verified status or physical-safety confirmation, and none match active filters.",
                emptyFilteredMessage:
                  "No shelters or safe zones match the active search or filters.",
              });
              if (descriptor) {
                return (
                  <StatePanel
                    kind={descriptor.panelKind}
                    compact
                    title={descriptor.title}
                    message={descriptor.message}
                    detail={descriptor.detail}
                    action={
                      descriptor.kind === "auth" ? (
                        <button
                          type="button"
                          className="rq-button"
                          onClick={() => onNavigate("/operator?returnTo=%2Fshelters")}
                        >
                          Open Operator Access
                        </button>
                      ) : descriptor.kind === "empty_filtered" ||
                        descriptor.kind === "no_verified" ? (
                        <button
                          type="button"
                          className="rq-button rq-button--ghost"
                          onClick={() => setFilters(EMPTY_SHELTER_FILTERS)}
                        >
                          Clear Filters
                        </button>
                      ) : descriptor.kind !== "loading" ? (
                        <button
                          type="button"
                          className="rq-button rq-button--ghost"
                          onClick={() => void sheltersApi.refresh()}
                        >
                          Retry
                        </button>
                      ) : undefined
                    }
                  />
                );
              }
              return null;
            })()}
            {visible.length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                {visible.map((item) => {
                  const active = selected?.id === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setSelectedId(item.id)}
                      className="rq-card"
                      style={{
                        textAlign: "left",
                        cursor: "pointer",
                        borderColor: active
                          ? "var(--rq-accent-line)"
                          : "var(--rq-line)",
                        background: active
                          ? "var(--rq-surface-raised, var(--rq-surface))"
                          : "var(--rq-surface)",
                      }}
                    >
                      <div
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          gap: 8,
                          alignItems: "center",
                        }}
                      >
                        <strong>{item.name}</strong>
                        <span className="rq-badge rq-badge--neutral">
                          {item.straight_line_km !== null
                            ? `${item.straight_line_km} km straight-line`
                            : locationKindLabel(item.location_kind)}
                        </span>
                      </div>
                      <div
                        style={{
                          display: "flex",
                          gap: 6,
                          flexWrap: "wrap",
                          marginTop: 6,
                        }}
                      >
                        <span className="rq-badge rq-badge--ok">
                          {shelterVerificationLabel(item.verification_status)}
                        </span>
                        <span className="rq-badge rq-badge--warn">
                          {shelterOperationalLabel(item.operational_status)}
                        </span>
                        <span className="rq-badge rq-badge--neutral">
                          {shelterFacilityTypeLabel(item.facility_type)}
                        </span>
                        {item.is_demo && (
                          <span className="rq-badge rq-badge--warn">DEMO</span>
                        )}
                      </div>
                      <p className="rq-muted" style={{ margin: "6px 0 0" }}>
                        {formatCapacitySummary(item.capacity)} · Cap.{" "}
                        {item.capacity.capacity_verification_status} (
                        {item.capacity.freshness})
                        {" · "}
                        Flood context:{" "}
                        {item.flood_risk_context.status === "assessed"
                          ? `${item.flood_risk_context.risk_level} (${item.flood_risk_context.confidence_level})`
                          : "Unassessed"}
                      </p>
                    </button>
                  );
                })}
              </div>
            )}
          </section>
        </div>

        {/* Inspector Drawer */}
        <aside className="rq-card">
          {!selected ? (
            <StatePanel
              kind="empty"
              compact
              title="Select a location"
              message="Choose a shelter or safe zone from the map or directory to inspect capacity, essential facilities, accessibility, and flood-risk context."
            />
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <div>
                <p className="rq-eyebrow" style={{ marginBottom: 4 }}>
                  {locationKindLabel(selected.location_kind)} ·{" "}
                  {shelterFacilityTypeLabel(selected.facility_type)}
                  {selected.is_demo ? " · DEMO DATA" : ""}
                </p>
                <h2 style={{ margin: 0 }}>{selected.name}</h2>
                <p className="rq-muted" style={{ margin: "4px 0 0" }}>
                  {[selected.address_line, selected.city, selected.region_or_state]
                    .filter(Boolean)
                    .join(", ") || "Address not recorded"}
                </p>
                <p className="rq-muted" style={{ margin: "2px 0 0" }}>
                  Coordinates: {selected.latitude.toFixed(5)},{" "}
                  {selected.longitude.toFixed(5)}
                  {selected.straight_line_km !== null
                    ? ` · ${selected.straight_line_km} km straight-line (not road travel time)`
                    : ""}
                </p>
              </div>

              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                <span className="rq-badge rq-badge--ok">
                  {shelterVerificationLabel(selected.verification_status)}
                </span>
                <span className="rq-badge rq-badge--warn">
                  {shelterOperationalLabel(selected.operational_status)}
                </span>
                <span className="rq-badge rq-badge--neutral">
                  Physical Safety Attested:{" "}
                  {selected.physical_safety_assessed ? "Yes (Verifier)" : "No / Unassessed"}
                </span>
              </div>

              {/* Capacity & Occupancy */}
              <div
                style={{
                  border: "1px solid var(--rq-line)",
                  padding: 10,
                  borderRadius: 6,
                }}
              >
                <strong>Occupancy, Capacity &amp; Freshness</strong>
                <p className="rq-muted" style={{ margin: "6px 0" }}>
                  {selected.capacity.capacity_disclosure}
                </p>
                <ul style={{ margin: 0, paddingLeft: 18, fontSize: "0.85rem" }}>
                  <li>
                    Available Capacity:{" "}
                    <strong>
                      {formatCapacityValue(selected.capacity.available_capacity)}
                    </strong>
                  </li>
                  <li>
                    Current Occupancy:{" "}
                    <strong>
                      {formatCapacityValue(selected.capacity.current_occupancy)}
                    </strong>{" "}
                    / Total Capacity:{" "}
                    <strong>
                      {formatCapacityValue(selected.capacity.total_capacity)}
                    </strong>
                  </li>
                  <li>
                    Cap. Verification:{" "}
                    {selected.capacity.capacity_verification_status} · Freshness:{" "}
                    {selected.capacity.freshness}
                    {selected.capacity.observed_at
                      ? ` (${formatTimestamp(selected.capacity.observed_at)})`
                      : ""}
                  </li>
                </ul>
              </div>

              {/* Essential Facilities & Accessibility */}
              <div
                style={{
                  border: "1px solid var(--rq-line)",
                  padding: 10,
                  borderRadius: 6,
                }}
              >
                <strong>Essential Services &amp; Accessibility</strong>
                <div
                  className="rq-form-grid-2"
                  style={{
                    gap: "4px 10px",
                    marginTop: 8,
                    fontSize: "0.8rem",
                  }}
                >
                  {Object.entries(ESSENTIAL_CAPABILITY_LABELS).map(
                    ([key, label]) => (
                      <div key={key}>
                        <span className="rq-muted">{label}:</span>{" "}
                        <strong>
                          {capabilityStateLabel(
                            selected.essential_capabilities?.[key] ?? "unknown",
                          )}
                        </strong>
                      </div>
                    ),
                  )}
                </div>
              </div>

              {/* Flood Intelligence Contextual Risk */}
              <div
                style={{
                  border: "1px solid var(--rq-line)",
                  padding: 10,
                  borderRadius: 6,
                }}
              >
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: 8,
                  }}
                >
                  <strong>Flood-Risk Context (Phase 2)</strong>
                  <button
                    type="button"
                    className="rq-button rq-button--ghost"
                    disabled={floodLoading}
                    onClick={() => void handleRunLiveFloodCheck()}
                  >
                    {floodLoading ? "Evaluating…" : "Run Live Flood Context"}
                  </button>
                </div>
                <p className="rq-muted" style={{ margin: "6px 0", fontSize: "0.82rem" }}>
                  {selected.flood_risk_context.safety_limitation}
                </p>
                {floodDetail && (
                  <div style={{ fontSize: "0.82rem", marginTop: 6 }}>
                    <div>
                      <strong>Modelled Risk:</strong>{" "}
                      {floodDetail.live_assessment.risk_level} (Confidence:{" "}
                      {floodDetail.live_assessment.confidence_level},{" "}
                      {floodDetail.live_assessment.freshness})
                    </div>
                    <p className="rq-muted" style={{ margin: "4px 0 0" }}>
                      {floodDetail.safety_distinction_notice}
                    </p>
                  </div>
                )}
              </div>

              <div className="rq-muted" style={{ fontSize: "0.8rem" }}>
                <strong>Provenance:</strong> {selected.provenance_source}
                {selected.source_name ? ` (${selected.source_name})` : ""}
                {selected.public_contact
                  ? ` · Contact: ${selected.public_contact}`
                  : ""}
                {selected.private_fields_redacted
                  ? " · Internal operational & verification notes withheld publicly."
                  : selected.internal_operational_note
                    ? ` · Internal note: ${selected.internal_operational_note}`
                    : ""}
              </div>

              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button
                  type="button"
                  className="rq-button"
                  onClick={() =>
                    onNavigate(
                      `/routes?shelterId=${encodeURIComponent(selected.id)}&shelterKind=${encodeURIComponent(selected.location_kind)}&destLat=${selected.latitude}&destLon=${selected.longitude}&destLabel=${encodeURIComponent(selected.name)}`,
                    )
                  }
                >
                  Assess Safe Route to Location
                </button>
              </div>

              <div>
                <strong>Occupancy Observation History</strong>
                {historyLoading ? (
                  <p className="rq-muted">Loading history…</p>
                ) : history.length === 0 ? (
                  <p className="rq-muted">
                    No disclosed occupancy observations on record.
                  </p>
                ) : (
                  <ul
                    style={{
                      margin: "6px 0 0",
                      paddingLeft: 18,
                      fontSize: "0.8rem",
                    }}
                  >
                    {history.map((item) => (
                      <li key={item.id}>
                        {formatTimestamp(item.observed_at)} ·{" "}
                        {formatCapacitySummary(item)} ·{" "}
                        {item.capacity_verification_status} ({item.freshness})
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              {canOperate && (
                <>
                  <hr style={{ borderColor: "var(--rq-line)", width: "100%" }} />
                  <form onSubmit={handleStatusSubmit}>
                    <h3 style={{ margin: "0 0 8px" }}>
                      Update Operational Status
                    </h3>
                    <div style={{ display: "grid", gap: 8 }}>
                      <select
                        className="rq-input"
                        value={statusOps}
                        onChange={(e) =>
                          setStatusOps(
                            e.target.value as ShelterOperationalStatus,
                          )
                        }
                      >
                        <option value="operational">Operational</option>
                        <option value="limited_capacity">
                          Limited Capacity
                        </option>
                        <option value="temporarily_unavailable">
                          Temporarily Unavailable
                        </option>
                        <option value="closed">Closed</option>
                        <option value="unknown">Unknown</option>
                      </select>
                      <input
                        className="rq-input"
                        placeholder="Operational status audit reason *"
                        value={statusReason}
                        onChange={(e) => setStatusReason(e.target.value)}
                        required
                      />
                      <button
                        type="submit"
                        className="rq-button rq-button--ghost"
                        disabled={sheltersApi.isMutating}
                      >
                        Save Operational Status
                      </button>
                    </div>
                  </form>

                  <form onSubmit={handleCapEditSubmit}>
                    <h3 style={{ margin: "0 0 8px" }}>
                      Update Essential / Accessibility Service
                    </h3>
                    <div style={{ display: "grid", gap: 8 }}>
                      <select
                        className="rq-input"
                        value={editCapKey}
                        onChange={(e) => setEditCapKey(e.target.value)}
                      >
                        {Object.entries(ESSENTIAL_CAPABILITY_LABELS).map(
                          ([key, label]) => (
                            <option key={key} value={key}>
                              {label}
                            </option>
                          ),
                        )}
                      </select>
                      <select
                        className="rq-input"
                        value={editCapVal}
                        onChange={(e) =>
                          setEditCapVal(e.target.value as CapabilityState)
                        }
                      >
                        <option value="available">Available</option>
                        <option value="unavailable">Unavailable</option>
                        <option value="unknown">Unknown</option>
                        <option value="not_applicable">Not Applicable</option>
                      </select>
                      <input
                        className="rq-input"
                        placeholder="Service update reason *"
                        value={editCapReason}
                        onChange={(e) => setEditCapReason(e.target.value)}
                        required
                      />
                      <button
                        type="submit"
                        className="rq-button rq-button--ghost"
                        disabled={sheltersApi.isMutating}
                      >
                        Save Capability Status
                      </button>
                    </div>
                  </form>

                  <form onSubmit={handleCapacitySubmit}>
                    <h3 style={{ margin: "0 0 8px" }}>
                      Record Occupancy &amp; Capacity Snapshot
                    </h3>
                    <p
                      className="rq-muted"
                      style={{ fontSize: "0.78rem", margin: "0 0 6px" }}
                    >
                      Leave unknown values blank (sent as null, never 0).
                    </p>
                    <div className="rq-form-grid-2">
                      <input
                        className="rq-input"
                        placeholder="Total capacity"
                        value={capTotal}
                        onChange={(e) => setCapTotal(e.target.value)}
                      />
                      <input
                        className="rq-input"
                        placeholder="Current occupancy"
                        value={capOcc}
                        onChange={(e) => setCapOcc(e.target.value)}
                      />
                      <input
                        className="rq-input"
                        style={{ gridColumn: "1 / -1" }}
                        placeholder="Available capacity (optional / verified diff)"
                        value={capAvail}
                        onChange={(e) => setCapAvail(e.target.value)}
                      />
                      <input
                        className="rq-input"
                        style={{ gridColumn: "1 / -1" }}
                        placeholder="Observation notes (optional)"
                        value={capNotes}
                        onChange={(e) => setCapNotes(e.target.value)}
                      />
                      <input
                        className="rq-input"
                        style={{ gridColumn: "1 / -1" }}
                        placeholder="Occupancy audit reason *"
                        value={capReason}
                        onChange={(e) => setCapReason(e.target.value)}
                        required
                      />
                      <button
                        type="submit"
                        className="rq-button"
                        style={{ gridColumn: "1 / -1" }}
                        disabled={sheltersApi.isMutating}
                      >
                        Record Unverified Capacity
                      </button>
                    </div>
                  </form>
                </>
              )}

              {canVerify && (
                <>
                  <hr style={{ borderColor: "var(--rq-line)", width: "100%" }} />
                  <form onSubmit={handleVerifyShelterSubmit}>
                    <h3 style={{ margin: "0 0 8px" }}>
                      Verifier: Location Verification
                    </h3>
                    <div style={{ display: "grid", gap: 8 }}>
                      <select
                        className="rq-input"
                        value={verifState}
                        onChange={(e) =>
                          setVerifState(
                            e.target.value as ShelterVerificationStatus,
                          )
                        }
                      >
                        <option value="verified">Verify Location</option>
                        <option value="pending_verification">
                          Pending Verification
                        </option>
                        <option value="needs_reverification">
                          Flag Needs Re-verification
                        </option>
                        <option value="rejected">Reject Location</option>
                      </select>
                      <label style={{ display: "flex", gap: 8, alignItems: "center" }}>
                        <input
                          type="checkbox"
                          checked={verifPhysSafe}
                          onChange={(e) => setVerifPhysSafe(e.target.checked)}
                        />
                        <span>Physical safety independently attested (ground check)</span>
                      </label>
                      <input
                        className="rq-input"
                        placeholder="Verification notes (optional)"
                        value={verifNotes}
                        onChange={(e) => setVerifNotes(e.target.value)}
                      />
                      <input
                        className="rq-input"
                        placeholder="Verification audit reason *"
                        value={verifReason}
                        onChange={(e) => setVerifReason(e.target.value)}
                        required
                      />
                      <button
                        type="submit"
                        className="rq-button"
                        disabled={sheltersApi.isMutating}
                      >
                        Apply Location Verification
                      </button>
                    </div>
                  </form>

                  {selected.capacity.id !== "none" && (
                    <form onSubmit={handleVerifyCapacitySubmit}>
                      <h3 style={{ margin: "0 0 8px" }}>
                        Verifier: Capacity Verification
                      </h3>
                      <div style={{ display: "grid", gap: 8 }}>
                        <select
                          className="rq-input"
                          value={capVerifState}
                          onChange={(e) =>
                            setCapVerifState(
                              e.target.value as CapacityVerificationStatus,
                            )
                          }
                        >
                          <option value="verified">Verify Capacity</option>
                          <option value="stale">Mark Stale</option>
                          <option value="unavailable">Mark Unavailable</option>
                          <option value="unverified">Keep Unverified</option>
                        </select>
                        <input
                          className="rq-input"
                          placeholder="Capacity verification reason *"
                          value={capVerifReason}
                          onChange={(e) => setCapVerifReason(e.target.value)}
                          required
                        />
                        <button
                          type="submit"
                          className="rq-button rq-button--ghost"
                          disabled={sheltersApi.isMutating}
                        >
                          Verify Latest Occupancy
                        </button>
                      </div>
                    </form>
                  )}
                </>
              )}
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
