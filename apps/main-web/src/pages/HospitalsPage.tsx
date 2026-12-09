import { useEffect, useMemo, useRef, useState } from "react";
import "../styles/intelligence.css";
import {
  SharedMap,
  type BasemapId,
  type GeospatialMapApi,
} from "@resqnet/web-geospatial";
import { useAppData } from "../data/AppDataContext";
import { useHospitals } from "../data/useHospitals";
import { formatTimestamp } from "../lib/format";
import {
  EMPTY_FACILITY_FILTERS,
  capacityVerificationLabel,
  edStatusLabel,
  facilityToMapOverlay,
  facilityTypeLabel,
  facilityVerificationLabel,
  filterFacilities,
  formatBedFraction,
  formatBedMetric,
  operationalStatusLabel,
  validateCapacityPayload,
  validateFacilityCreatePayload,
  validateProximityInputs,
  type AmbulanceDiversionStatus,
  type CapacityObservation,
  type CapacityVerificationStatus,
  type EmergencyDepartmentStatus,
  type FacilityFilters,
  type FacilityProvenanceSource,
  type FacilityType,
  type FacilityVerificationStatus,
  type OperationalStatus,
} from "../lib/hospitals";
import StatePanel from "../components/StatePanel";
import { resolveDirectoryState } from "../lib/pageStates";

const EMPTY_NEARBY = new Map<string, number>();

export default function HospitalsPage({
  onNavigate,
}: {
  onNavigate: (path: string) => void;
}) {
  const app = useAppData();
  const [filters, setFilters] = useState<FacilityFilters>(EMPTY_FACILITY_FILTERS);
  const [proxLat, setProxLat] = useState("");
  const [proxLon, setProxLon] = useState("");
  const [proxRadiusKm, setProxRadiusKm] = useState("");
  const [activeProximity, setActiveProximity] = useState<{
    lat?: number;
    lon?: number;
    radiusKm?: number;
  }>({});

  const hospitals = useHospitals(activeProximity);
  const mapApiRef = useRef<GeospatialMapApi | null>(null);
  const [basemap, setBasemap] = useState<BasemapId>("default");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [history, setHistory] = useState<CapacityObservation[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);

  // Operator registration form state
  const [showRegister, setShowRegister] = useState(false);
  const [regName, setRegName] = useState("");
  const [regType, setRegType] = useState<FacilityType>("hospital");
  const [regCity, setRegCity] = useState("");
  const [regAddress, setRegAddress] = useState("");
  const [regLat, setRegLat] = useState("12.9716");
  const [regLon, setRegLon] = useState("77.5946");
  const [regOps, setRegOps] = useState<OperationalStatus>("unknown");
  const [regEd, setRegEd] = useState<EmergencyDepartmentStatus>("unknown");
  const [regCaps, setRegCaps] = useState("emergency, trauma");
  const [regContact, setRegContact] = useState("");
  const [regProv, setRegProv] =
    useState<FacilityProvenanceSource>("manual_operator_entry");
  const [regSourceName, setRegSourceName] = useState("");
  const [regSubmitForVerif, setRegSubmitForVerif] = useState(true);
  const [regReason, setRegReason] = useState("Initial operator facility registration.");
  const [formError, setFormError] = useState<string | null>(null);

  // Operational/ED status update state
  const [statusOps, setStatusOps] = useState<OperationalStatus>("unknown");
  const [statusEd, setStatusEd] = useState<EmergencyDepartmentStatus>("unknown");
  const [statusReason, setStatusReason] = useState("");

  // Capacity observation state (blank stays null/unknown, NEVER 0)
  const [capTotal, setCapTotal] = useState("");
  const [capAvail, setCapAvail] = useState("");
  const [capIcuTotal, setCapIcuTotal] = useState("");
  const [capIcuAvail, setCapIcuAvail] = useState("");
  const [capDiversion, setCapDiversion] =
    useState<AmbulanceDiversionStatus>("unknown");
  const [capEd, setCapEd] = useState<EmergencyDepartmentStatus>("unknown");
  const [capNotes, setCapNotes] = useState("");
  const [capReason, setCapReason] = useState("");

  // Verifier state
  const [verifState, setVerifState] =
    useState<FacilityVerificationStatus>("verified");
  const [verifNotes, setVerifNotes] = useState("");
  const [verifReason, setVerifReason] = useState("");
  const [capVerifState, setCapVerifState] =
    useState<CapacityVerificationStatus>("verified");
  const [capVerifReason, setCapVerifReason] = useState("");

  const canOperate =
    hospitals.operatorRole === "rescue_operator" ||
    hospitals.operatorRole === "coordinator" ||
    hospitals.operatorRole === "administrator";
  const canVerify = hospitals.operatorRole === "verifier";

  const visibleFacilities = useMemo(
    () => filterFacilities(hospitals.facilities, filters),
    [hospitals.facilities, filters],
  );

  const selected = useMemo(() => {
    return (
      visibleFacilities.find((item) => item.id === selectedId) ??
      visibleFacilities[0] ??
      null
    );
  }, [visibleFacilities, selectedId]);

  useEffect(() => {
    if (!selected) {
      setHistory([]);
      return;
    }
    setStatusOps(selected.operational_status);
    setStatusEd(selected.emergency_department_status);
    setCapEd(selected.capacity.emergency_department_status);
    setCapDiversion(selected.capacity.ambulance_diversion_status);

    let active = true;
    setHistoryLoading(true);
    hospitals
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
  }, [selected?.id, hospitals.fetchCapacityHistory]);

  const mapOverlays = useMemo(
    () => visibleFacilities.map(facilityToMapOverlay),
    [visibleFacilities],
  );

  if (app.mode === "showcase") {
    return (
      <div className="rq-page">
        <header className="rq-page-head">
          <div>
            <p className="rq-eyebrow">RESPONSE &amp; COORDINATION</p>
            <h1>Hospitals &amp; Medical Infrastructure</h1>
          </div>
        </header>
        <StatePanel
          kind="info"
          title="Medical Facility Registry requires a live backend"
          message="Offline showcase mode never displays fabricated hospital records or bed counts."
        />
      </div>
    );
  }

  async function handleRegisterSubmit(event: React.FormEvent) {
    event.preventDefault();
    setFormError(null);
    const check = validateFacilityCreatePayload({
      name: regName,
      latitude: regLat,
      longitude: regLon,
      reason: regReason,
    });
    if (!check.valid || check.latitude === undefined || check.longitude === undefined) {
      setFormError(check.error ?? "Invalid facility registration input.");
      return;
    }
    const created = await hospitals.registerFacility({
      name: regName.trim(),
      facility_type: regType,
      address_line: regAddress.trim() || undefined,
      city: regCity.trim() || undefined,
      latitude: check.latitude,
      longitude: check.longitude,
      operational_status: regOps,
      emergency_department_status: regEd,
      services_capabilities: regCaps
        .split(",")
        .map((part) => part.trim())
        .filter(Boolean),
      public_contact: regContact.trim() || undefined,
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
      setFormError("Provide an audit reason (3+ chars) for operational status change.");
      return;
    }
    const updated = await hospitals.updateStatus(selected.id, {
      operational_status: statusOps,
      emergency_department_status: statusEd,
      reason: statusReason.trim(),
    });
    if (updated) setStatusReason("");
  }

  async function handleCapacitySubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!selected) return;
    setFormError(null);
    const check = validateCapacityPayload({
      totalBeds: capTotal,
      availableBeds: capAvail,
      icuBeds: capIcuTotal,
      availableIcuBeds: capIcuAvail,
      reason: capReason,
    });
    if (!check.valid || !check.values) {
      setFormError(check.error ?? "Invalid capacity observation.");
      return;
    }
    const obs = await hospitals.recordCapacity(selected.id, {
      ...check.values,
      ambulance_diversion_status: capDiversion,
      emergency_department_status: capEd,
      notes: capNotes.trim() || undefined,
    });
    if (obs) {
      setCapReason("");
      setCapNotes("");
      setCapTotal("");
      setCapAvail("");
      setCapIcuTotal("");
      setCapIcuAvail("");
    }
  }

  async function handleVerifyFacilitySubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!selected) return;
    setFormError(null);
    if (verifReason.trim().length < 3) {
      setFormError("Provide a verification reason (3+ chars).");
      return;
    }
    const updated = await hospitals.verifyFacility(selected.id, {
      verification_status: verifState,
      verification_notes: verifNotes.trim() || undefined,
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
      setFormError("Provide a capacity verification reason (3+ chars).");
      return;
    }
    const updated = await hospitals.verifyCapacity(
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
          <h1>Hospitals &amp; Medical Infrastructure</h1>
          <p className="rq-lede">
            Verified hospitals, trauma centers, clinics, field hospitals, and
            supply hubs. Facility verification, operational status, emergency
            department status, and capacity freshness are tracked independently.
            Blank bed counts mean Unknown — never zero.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <button
            type="button"
            className="rq-button rq-button--ghost"
            onClick={() => void hospitals.refresh()}
            disabled={hospitals.isLoading}
          >
            {hospitals.isLoading ? "Refreshing…" : "Refresh Registry"}
          </button>
          {canOperate && (
            <button
              type="button"
              className="rq-button"
              onClick={() => setShowRegister((prev) => !prev)}
            >
              {showRegister ? "Close Registration" : "Register Facility"}
            </button>
          )}
        </div>
      </header>

      <div className="rq-intel-scope" style={{ marginBottom: 16 }}>
        <div>
          <p>
            <strong>Operational Honesty Notice:</strong> Listed facilities and
            straight-line distances reflect stored registry records only.
            Facility presence never guarantees available beds, and safe road
            access must be evaluated separately via Safe Route Planning.
          </p>
          {!hospitals.signedIn && (
            <p className="rq-intel-scope-note">
              Viewing public verified facilities only; unverified records and
              private operational notes are withheld.{" "}
              <button
                type="button"
                className="rq-link-button"
                onClick={() => onNavigate("/operator?returnTo=%2Fhospitals")}
              >
                Sign in as operator/verifier
              </button>{" "}
              to inspect pending submissions or manage capacity.
            </p>
          )}
        </div>
      </div>

      {hospitals.summary && (
        <section className="rq-intel-stats" style={{ marginBottom: 16 }}>
          <div className="rq-intel-stat">
            <span className="rq-intel-stat-label">Verified Facilities</span>
            <strong className="rq-intel-stat-value">
              {hospitals.summary.verified_facilities}
            </strong>
            <span className="rq-intel-stat-sub">
              {hospitals.summary.pending_or_unverified_facilities} pending /{" "}
              {hospitals.summary.demo_facilities} demo
            </span>
          </div>
          <div className="rq-intel-stat">
            <span className="rq-intel-stat-label">Operational</span>
            <strong className="rq-intel-stat-value">
              {hospitals.summary.operational_facilities}
            </strong>
            <span className="rq-intel-stat-sub">
              {hospitals.summary.limited_facilities} limited ·{" "}
              {hospitals.summary.unavailable_or_closed_facilities} closed/unavail
            </span>
          </div>
          <div className="rq-intel-stat">
            <span className="rq-intel-stat-label">Verified Current Capacity</span>
            <strong className="rq-intel-stat-value">
              {hospitals.summary.current_verified_capacity_facilities}
            </strong>
            <span className="rq-intel-stat-sub">
              Within 6h freshness window
            </span>
          </div>
          <div className="rq-intel-stat">
            <span className="rq-intel-stat-label">Unknown / Unverified Cap.</span>
            <strong className="rq-intel-stat-value">
              {hospitals.summary.unknown_or_unverified_capacity_facilities}
            </strong>
            <span className="rq-intel-stat-sub">
              Never defaulted to zero
            </span>
          </div>
        </section>
      )}

      {(hospitals.error || formError || hospitals.actionMessage) && (
        <section className="rq-card" style={{ marginBottom: 16 }}>
          {(hospitals.error || formError) && (
            <p style={{ color: "#f87171", margin: 0 }}>
              {formError || hospitals.error}
            </p>
          )}
          {hospitals.actionMessage && (
            <p style={{ color: "#34d399", margin: formError || hospitals.error ? "6px 0 0" : 0 }}>
              {hospitals.actionMessage}
            </p>
          )}
        </section>
      )}

      {showRegister && canOperate && (
        <section className="rq-card" style={{ marginBottom: 16 }}>
          <h2 style={{ marginTop: 0 }}>Register Medical Facility</h2>
          <p className="rq-muted">
            New registrations always start Unverified or Pending Verification and
            require Verifier review before public visibility.
          </p>
          <form
            onSubmit={handleRegisterSubmit}
            className="rq-form-grid-auto"
          >
            <label>
              <span>Facility Name *</span>
              <input
                className="rq-input"
                value={regName}
                onChange={(e) => setRegName(e.target.value)}
                required
              />
            </label>
            <label>
              <span>Facility Type</span>
              <select
                className="rq-input"
                value={regType}
                onChange={(e) => setRegType(e.target.value as FacilityType)}
              >
                <option value="hospital">Hospital</option>
                <option value="trauma_center">Trauma Center</option>
                <option value="clinic">Clinic</option>
                <option value="field_hospital">Field Hospital</option>
                <option value="medical_supply_hub">Medical Supply Hub</option>
                <option value="other">Other</option>
              </select>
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
              <span>City / Region</span>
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
                onChange={(e) => setRegOps(e.target.value as OperationalStatus)}
              >
                <option value="unknown">Unknown</option>
                <option value="operational">Operational</option>
                <option value="limited">Limited</option>
                <option value="temporarily_unavailable">Temporarily Unavailable</option>
                <option value="closed">Closed</option>
              </select>
            </label>
            <label>
              <span>ED Status</span>
              <select
                className="rq-input"
                value={regEd}
                onChange={(e) =>
                  setRegEd(e.target.value as EmergencyDepartmentStatus)
                }
              >
                <option value="unknown">Unknown</option>
                <option value="available">Available</option>
                <option value="limited">Limited</option>
                <option value="diverting">Diverting</option>
                <option value="unavailable">Unavailable</option>
              </select>
            </label>
            <label>
              <span>Capabilities (comma-separated)</span>
              <input
                className="rq-input"
                value={regCaps}
                onChange={(e) => setRegCaps(e.target.value)}
              />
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
                  setRegProv(e.target.value as FacilityProvenanceSource)
                }
              >
                <option value="manual_operator_entry">Manual Operator Entry</option>
                <option value="official_registry_import">Official Registry Import</option>
                <option value="partner_facility_feed">Partner Facility Feed</option>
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
                disabled={hospitals.isMutating}
              >
                {hospitals.isMutating ? "Saving…" : "Save Unverified Facility"}
              </button>
            </div>
          </form>
        </section>
      )}

      {/* Filter & Proximity Search Controls */}
      <section className="rq-card" style={{ marginBottom: 16 }}>
        <div className="rq-filter-grid">
          <input
            className="rq-input"
            placeholder="Search name or city…"
            value={filters.q}
            onChange={(e) => setFilters((f) => ({ ...f, q: e.target.value }))}
          />
          <select
            className="rq-input"
            value={filters.facilityType}
            onChange={(e) =>
              setFilters((f) => ({ ...f, facilityType: e.target.value }))
            }
          >
            <option value="">All facility types</option>
            <option value="hospital">Hospital</option>
            <option value="trauma_center">Trauma Center</option>
            <option value="clinic">Clinic</option>
            <option value="field_hospital">Field Hospital</option>
            <option value="medical_supply_hub">Medical Supply Hub</option>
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
            <option value="limited">Limited</option>
            <option value="temporarily_unavailable">Temporarily Unavailable</option>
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
          <input
            className="rq-input"
            placeholder="Specialty (e.g. trauma)"
            value={filters.capability}
            onChange={(e) =>
              setFilters((f) => ({ ...f, capability: e.target.value }))
            }
          />
          <select
            className="rq-input"
            value={filters.demoScope}
            onChange={(e) =>
              setFilters((f) => ({
                ...f,
                demoScope: e.target.value as FacilityFilters["demoScope"],
              }))
            }
          >
            <option value="all">Operational + Demo records</option>
            <option value="operational_only">Real / Operational only</option>
            <option value="demo_only">Seeded Demo only</option>
          </select>
        </div>
        <div className="rq-proximity-row">
          <span className="rq-muted">Proximity rank (straight-line km):</span>
          <input
            className="rq-input rq-proximity-input"
            placeholder="Ref Lat (12.97)"
            value={proxLat}
            onChange={(e) => setProxLat(e.target.value)}
          />
          <input
            className="rq-input rq-proximity-input"
            placeholder="Ref Lon (77.59)"
            value={proxLon}
            onChange={(e) => setProxLon(e.target.value)}
          />
          <input
            className="rq-input rq-proximity-input"
            placeholder="Radius (km)"
            value={proxRadiusKm}
            onChange={(e) => setProxRadiusKm(e.target.value)}
          />
          <button
            type="button"
            className="rq-button rq-button--ghost"
            onClick={() => {
              const check = validateProximityInputs(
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

      {/* Main Map + Directory + Detail Layout */}
      <div className="rq-split-grid">
        <div style={{ display: "flex", flexDirection: "column", gap: 16, minWidth: 0 }}>
          <section className="rq-card" style={{ padding: 0, overflow: "hidden" }}>
            <div className="rq-map-panel-head">
              <strong>Facility Spatial Map ({mapOverlays.length})</strong>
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
                facilities={mapOverlays}
                selectedFacilityId={selected?.id ?? null}
                apiRef={mapApiRef}
                onSelect={() => {}}
                onSelectFacility={(id) => setSelectedId(id)}
                onViewport={() => {}}
                onCursor={() => {}}
                onAoiChange={() => {}}
                onAoiError={() => {}}
                onAoiModeChange={() => {}}
                onBasemapError={() => {}}
                ariaLabel="Medical facilities map"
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
              <span>Green: Verified Operational</span>
              <span>Amber: Verified Limited</span>
              <span>Red: Verified Closed / Unavailable</span>
              <span>Indigo: Unverified / Pending Review</span>
            </div>
          </section>

          <section className="rq-card">
            <h2 style={{ marginTop: 0 }}>
              Facility Directory ({visibleFacilities.length})
            </h2>
            {(() => {
              const verifiedCount = hospitals.facilities.filter(
                (f) => f.verification_status === "verified",
              ).length;
              const descriptor = resolveDirectoryState({
                entityPlural: "medical facilities",
                isLoading: hospitals.isLoading,
                totalCount: hospitals.facilities.length,
                visibleCount: visibleFacilities.length,
                verifiedCount,
                error: hospitals.errorInfo,
                showcase: hospitals.isShowcase,
                offline: hospitals.isOffline,
                hasLoaded: hospitals.hasLoaded,
                offlineDetail: hospitals.offlineDetail,
                emptyRecordsMessage: hospitals.signedIn
                  ? "No medical facilities are registered for this organization yet. Register a facility or wait for verifier review."
                  : "No verified public medical facilities are currently published. Unverified submissions remain restricted until verified by an authorized verifier.",
                noVerifiedMessage:
                  "Pending/unverified facilities exist or public feed is awaiting verifier confirmation; zero verified facilities match active filters.",
                emptyFilteredMessage:
                  "No loaded medical facilities match your current search or filters. Unknown bed capacity remains Unknown.",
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
                          onClick={() => onNavigate("/operator?returnTo=%2Fhospitals")}
                        >
                          Open Operator Access
                        </button>
                      ) : descriptor.kind === "empty_filtered" ||
                        descriptor.kind === "no_verified" ? (
                        <button
                          type="button"
                          className="rq-button rq-button--ghost"
                          onClick={() => setFilters(EMPTY_FACILITY_FILTERS)}
                        >
                          Clear Filters
                        </button>
                      ) : descriptor.kind !== "loading" ? (
                        <button
                          type="button"
                          className="rq-button rq-button--ghost"
                          onClick={() => void hospitals.refresh()}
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
            {visibleFacilities.length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                {visibleFacilities.map((facility) => {
                  const active = selected?.id === facility.id;
                  return (
                    <button
                      key={facility.id}
                      type="button"
                      onClick={() => setSelectedId(facility.id)}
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
                        <strong>{facility.name}</strong>
                        <span className="rq-badge rq-badge--neutral">
                          {facility.straight_line_km !== null
                            ? `${facility.straight_line_km} km straight-line`
                            : facilityTypeLabel(facility.facility_type)}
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
                          {facilityVerificationLabel(facility.verification_status)}
                        </span>
                        <span className="rq-badge rq-badge--warn">
                          {operationalStatusLabel(facility.operational_status)}
                        </span>
                        <span className="rq-badge rq-badge--neutral">
                          {edStatusLabel(facility.emergency_department_status)}
                        </span>
                        {facility.is_demo && (
                          <span className="rq-badge rq-badge--warn">DEMO</span>
                        )}
                      </div>
                      <p className="rq-muted" style={{ margin: "6px 0 0" }}>
                        Beds Avail/Total:{" "}
                        <strong>
                          {formatBedFraction(
                            facility.capacity.available_beds,
                            facility.capacity.total_beds,
                          )}
                        </strong>{" "}
                        · ICU:{" "}
                        <strong>
                          {formatBedFraction(
                            facility.capacity.available_icu_beds,
                            facility.capacity.icu_beds,
                          )}
                        </strong>{" "}
                        ·{" "}
                        {capacityVerificationLabel(
                          facility.capacity.capacity_verification_status,
                        )}{" "}
                        ({facility.capacity.freshness})
                      </p>
                    </button>
                  );
                })}
              </div>
            )}
          </section>
        </div>

        {/* Detail & Authorized Workflows Inspector */}
        <aside className="rq-card">
          {!selected ? (
            <StatePanel
              kind="empty"
              compact
              title="Select a facility"
              message="Choose a facility from the map or directory to inspect capacity provenance, verification status, and routing options."
            />
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <div>
                <p className="rq-eyebrow" style={{ marginBottom: 4 }}>
                  {facilityTypeLabel(selected.facility_type)}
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
                    ? ` · ${selected.straight_line_km} km straight-line (not road travel distance)`
                    : ""}
                </p>
              </div>

              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                <span className="rq-badge rq-badge--ok">
                  {facilityVerificationLabel(selected.verification_status)}
                </span>
                <span className="rq-badge rq-badge--warn">
                  {operationalStatusLabel(selected.operational_status)}
                </span>
                <span className="rq-badge rq-badge--neutral">
                  {edStatusLabel(selected.emergency_department_status)}
                </span>
              </div>

              <div>
                <strong>Capabilities &amp; Specialties:</strong>{" "}
                {selected.services_capabilities.length > 0
                  ? selected.services_capabilities.join(", ")
                  : "Not specified"}
              </div>

              <div
                style={{
                  border: "1px solid var(--rq-line)",
                  padding: 10,
                  borderRadius: 6,
                }}
              >
                <strong>Capacity &amp; Freshness</strong>
                <p className="rq-muted" style={{ margin: "6px 0" }}>
                  {selected.capacity.capacity_disclosure}
                </p>
                <ul style={{ margin: 0, paddingLeft: 18, fontSize: "0.85rem" }}>
                  <li>
                    General Beds (Avail / Total):{" "}
                    <strong>
                      {formatBedFraction(
                        selected.capacity.available_beds,
                        selected.capacity.total_beds,
                      )}
                    </strong>
                  </li>
                  <li>
                    ICU Beds (Avail / Total):{" "}
                    <strong>
                      {formatBedFraction(
                        selected.capacity.available_icu_beds,
                        selected.capacity.icu_beds,
                      )}
                    </strong>
                  </li>
                  <li>
                    Total Beds:{" "}
                    {formatBedMetric(selected.capacity.total_beds)} ·
                    Ambulance Diversion:{" "}
                    {selected.capacity.ambulance_diversion_status}
                  </li>
                  <li>
                    Verification:{" "}
                    {capacityVerificationLabel(
                      selected.capacity.capacity_verification_status,
                    )}{" "}
                    · Freshness: {selected.capacity.freshness}
                    {selected.capacity.observed_at
                      ? ` (${formatTimestamp(selected.capacity.observed_at)})`
                      : ""}
                  </li>
                </ul>
              </div>

              <div className="rq-muted" style={{ fontSize: "0.8rem" }}>
                <strong>Provenance:</strong> {selected.provenance_source}
                {selected.source_name ? ` (${selected.source_name})` : ""}
                {selected.public_contact
                  ? ` · Contact: ${selected.public_contact}`
                  : ""}
                {selected.private_fields_redacted
                  ? " · Internal dispatch & verification notes hidden in public view."
                  : selected.dispatch_contact_note
                    ? ` · Internal note: ${selected.dispatch_contact_note}`
                    : ""}
              </div>

              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button
                  type="button"
                  className="rq-button"
                  onClick={() =>
                    onNavigate(
                      `/routes?facilityId=${encodeURIComponent(selected.id)}&destLat=${selected.latitude}&destLon=${selected.longitude}&destLabel=${encodeURIComponent(selected.name)}`,
                    )
                  }
                >
                  Assess Safe Route to Facility
                </button>
              </div>

              <div>
                <strong>Capacity Observation History</strong>
                {historyLoading ? (
                  <p className="rq-muted">Loading history…</p>
                ) : history.length === 0 ? (
                  <p className="rq-muted">
                    No disclosed capacity observations on record.
                  </p>
                ) : (
                  <ul style={{ margin: "6px 0 0", paddingLeft: 18, fontSize: "0.8rem" }}>
                    {history.map((item) => (
                      <li key={item.id}>
                        {formatTimestamp(item.observed_at)} · Avail:{" "}
                        {formatBedFraction(item.available_beds, item.total_beds)}{" "}
                        · {item.capacity_verification_status} ({item.freshness})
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
                      Update Operational &amp; ED Status
                    </h3>
                    <div style={{ display: "grid", gap: 8 }}>
                      <select
                        className="rq-input"
                        value={statusOps}
                        onChange={(e) =>
                          setStatusOps(e.target.value as OperationalStatus)
                        }
                      >
                        <option value="operational">Operational</option>
                        <option value="limited">Limited</option>
                        <option value="temporarily_unavailable">
                          Temporarily Unavailable
                        </option>
                        <option value="closed">Closed</option>
                        <option value="unknown">Unknown</option>
                      </select>
                      <select
                        className="rq-input"
                        value={statusEd}
                        onChange={(e) =>
                          setStatusEd(e.target.value as EmergencyDepartmentStatus)
                        }
                      >
                        <option value="available">ED Accepting</option>
                        <option value="limited">ED Limited</option>
                        <option value="diverting">ED Diverting</option>
                        <option value="unavailable">ED Unavailable</option>
                        <option value="unknown">ED Unknown</option>
                      </select>
                      <input
                        className="rq-input"
                        placeholder="Status update reason (required)"
                        value={statusReason}
                        onChange={(e) => setStatusReason(e.target.value)}
                        required
                      />
                      <button
                        type="submit"
                        className="rq-button rq-button--ghost"
                        disabled={hospitals.isMutating}
                      >
                        Save Operational Status
                      </button>
                    </div>
                  </form>

                  <form onSubmit={handleCapacitySubmit}>
                    <h3 style={{ margin: "0 0 8px" }}>
                      Record Capacity Observation
                    </h3>
                    <p className="rq-muted" style={{ fontSize: "0.78rem", margin: "0 0 6px" }}>
                      Leave unknown values blank (sent as null, never 0).
                    </p>
                    <div className="rq-form-grid-2">
                      <input
                        className="rq-input"
                        placeholder="Available beds (blank=unknown)"
                        value={capAvail}
                        onChange={(e) => setCapAvail(e.target.value)}
                      />
                      <input
                        className="rq-input"
                        placeholder="Total beds (blank=unknown)"
                        value={capTotal}
                        onChange={(e) => setCapTotal(e.target.value)}
                      />
                      <input
                        className="rq-input"
                        placeholder="Avail ICU (blank=unknown)"
                        value={capIcuAvail}
                        onChange={(e) => setCapIcuAvail(e.target.value)}
                      />
                      <input
                        className="rq-input"
                        placeholder="Total ICU (blank=unknown)"
                        value={capIcuTotal}
                        onChange={(e) => setCapIcuTotal(e.target.value)}
                      />
                      <select
                        className="rq-input"
                        value={capDiversion}
                        onChange={(e) =>
                          setCapDiversion(
                            e.target.value as AmbulanceDiversionStatus,
                          )
                        }
                      >
                        <option value="unknown">Diversion: Unknown</option>
                        <option value="accepting">Accepting</option>
                        <option value="limited">Limited</option>
                        <option value="diverting">Diverting</option>
                      </select>
                      <select
                        className="rq-input"
                        value={capEd}
                        onChange={(e) =>
                          setCapEd(e.target.value as EmergencyDepartmentStatus)
                        }
                      >
                        <option value="unknown">ED Snapshot: Unknown</option>
                        <option value="available">Available</option>
                        <option value="limited">Limited</option>
                        <option value="diverting">Diverting</option>
                        <option value="unavailable">Unavailable</option>
                      </select>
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
                        placeholder="Capacity observation audit reason (required)"
                        value={capReason}
                        onChange={(e) => setCapReason(e.target.value)}
                        required
                      />
                      <button
                        type="submit"
                        className="rq-button"
                        style={{ gridColumn: "1 / -1" }}
                        disabled={hospitals.isMutating}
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
                  <form onSubmit={handleVerifyFacilitySubmit}>
                    <h3 style={{ margin: "0 0 8px" }}>
                      Verifier: Facility Verification
                    </h3>
                    <div style={{ display: "grid", gap: 8 }}>
                      <select
                        className="rq-input"
                        value={verifState}
                        onChange={(e) =>
                          setVerifState(
                            e.target.value as FacilityVerificationStatus,
                          )
                        }
                      >
                        <option value="verified">Verify Facility</option>
                        <option value="pending_verification">
                          Pending Verification
                        </option>
                        <option value="needs_reverification">
                          Flag Needs Re-verification
                        </option>
                        <option value="rejected">Reject Facility</option>
                      </select>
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
                        disabled={hospitals.isMutating}
                      >
                        Apply Facility Verification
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
                          disabled={hospitals.isMutating}
                        >
                          Verify Latest Capacity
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
