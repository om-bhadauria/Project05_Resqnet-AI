/** Deterministic fixtures shaped like the Phase 1A/1B API contracts. */

export function makeProviderSource(overrides = {}) {
  return {
    provider_id: "gdacs",
    provider_name: "GDACS",
    external_event_id: "GDACS-1001",
    source_url: "https://www.gdacs.org/report.aspx?eventid=1001",
    source_severity: null,
    source_status: "Alert",
    retrieved_at: "2026-10-30T06:10:00Z",
    source_updated_at: "2026-10-30T06:00:00Z",
    ingested_at: "2026-10-30T06:11:00Z",
    attribution: "Data supplied by GDACS.",
    license_url: null,
    raw_reference: null,
    raw_payload_hash: null,
    attributes: { alertlevel: "Orange", country: "Testland" },
    is_primary: true,
    ...overrides,
  };
}

export function makeEvent(overrides = {}) {
  const base = {
    id: "evt-flood-1",
    hazard: "flood",
    hazard_label: "Flood",
    title: "Flood in Test Basin",
    description: "A provider-supplied description.",
    location: { label: "Test Basin", latitude: 12.9, longitude: 77.5 },
    geometry: null,
    occurrence_at: "2026-10-29T08:00:00Z",
    first_detected_at: "2026-10-29T09:00:00Z",
    last_updated_at: "2026-10-30T06:00:00Z",
    verification_status: "unverified",
    freshness: "current",
    source_severity: null,
    source_status: "ongoing",
    sources: [makeProviderSource()],
    duplicate: { status: "none", of_event_id: null, reason: null },
    created_at: "2026-10-29T09:00:00Z",
    updated_at: "2026-10-30T06:11:00Z",
  };
  const event = { ...base, ...overrides };
  if (overrides.location) {
    event.location = { ...base.location, ...overrides.location };
  }
  if (overrides.duplicate) {
    event.duplicate = { ...base.duplicate, ...overrides.duplicate };
  }
  if (overrides.sources) {
    event.sources = overrides.sources;
  }
  return event;
}

export function makeDataSource(overrides = {}) {
  return {
    id: "gdacs",
    name: "GDACS",
    category: "multi_hazard",
    documentation_url: "https://www.gdacs.org/",
    data_format: "GeoJSON and RSS",
    geographic_coverage: "Global",
    supported_hazards: ["flood", "earthquake"],
    authentication: { required: false, note: null },
    attribution: "Data supplied by GDACS and its contributing agencies.",
    license_url: null,
    enabled: true,
    expected_update_interval_minutes: 30,
    last_successful_update_at: "2026-10-30T06:05:00Z",
    last_attempted_update_at: "2026-10-30T06:10:00Z",
    last_successful_ingestion_at: "2026-10-30T06:11:00Z",
    last_ingestion_attempted_at: "2026-10-30T06:11:00Z",
    last_received_records: 20,
    last_accepted_records: 18,
    last_inserted_records: null,
    last_rejected_records: 2,
    last_updated_records: 5,
    last_duplicate_records: 1,
    last_error_category: null,
    freshness: "current",
    status: "degraded",
    created_at: "2026-10-20T00:00:00Z",
    updated_at: "2026-10-30T06:11:00Z",
    ...overrides,
  };
}

export const NOW = Date.parse("2026-10-30T07:00:00Z");
