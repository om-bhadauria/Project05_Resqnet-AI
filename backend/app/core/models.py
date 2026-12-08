from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid4())


class Base(DeclarativeBase):
    pass


class OrganizationModel(Base):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class UserModel(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(512))
    role: Mapped[str] = mapped_column(String(40), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class IncidentModel(Base):
    __tablename__ = "incidents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    reporter_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    category: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text)
    location_label: Mapped[str] = mapped_column(String(200))
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)
    location_wkt: Mapped[str | None] = mapped_column(String(255), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    observed_status: Mapped[str] = mapped_column(String(40), default="reported")
    estimated_risk: Mapped[str] = mapped_column(String(40), default="unknown")
    verification_status: Mapped[str] = mapped_column(String(40), default="unverified")
    source: Mapped[str] = mapped_column(String(80))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)


class IncidentEvidenceModel(Base):
    """One citizen photo attached to an incident the citizen owns.

    ``storage_locator`` is a path relative to the approved storage root. It is
    never returned to a client and never contains a user-supplied filename.
    The row is written only after the image has been validated and stored.
    """

    __tablename__ = "incident_evidence"
    __table_args__ = (
        UniqueConstraint("incident_id", name="uq_incident_evidence_incident"),
        Index("ix_incident_evidence_organization", "organization_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id"), index=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    uploaded_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    media_type: Mapped[str] = mapped_column(String(40))
    byte_size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_locator: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class RescueTeamModel(Base):
    __tablename__ = "rescue_teams"
    __table_args__ = (UniqueConstraint("organization_id", "name", name="uq_team_organization_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    capability: Mapped[str] = mapped_column(String(200))
    specialization: Mapped[str | None] = mapped_column(String(120), nullable=True)
    capabilities: Mapped[list[str] | None] = mapped_column(JSON, default=list, nullable=True)
    team_leader: Mapped[str | None] = mapped_column(String(120), nullable=True)
    member_count: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    contact_reference: Mapped[str | None] = mapped_column(String(160), nullable=True)
    operating_area: Mapped[str | None] = mapped_column(String(200), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    availability: Mapped[str] = mapped_column(String(40), default="available")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    status_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=True)


class RescueTaskModel(Base):
    __tablename__ = "rescue_tasks"
    __table_args__ = (
        Index("ix_rescue_tasks_org_status", "organization_id", "status"),
        Index("ix_rescue_tasks_org_priority", "organization_id", "priority"),
        Index("ix_rescue_tasks_org_incident", "organization_id", "incident_id"),
        Index("ix_rescue_tasks_assigned_team", "assigned_team_id"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_rescue_tasks_org_idempotency"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id"), index=True)
    assigned_team_id: Mapped[str | None] = mapped_column(ForeignKey("rescue_teams.id"), nullable=True)
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(240))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[str] = mapped_column(String(40))
    priority_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    priority_factors: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)
    priority_override_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    priority_overridden_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="draft")
    completion_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(80), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    destination_facility_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("medical_facilities.id", use_alter=True, name="fk_rescue_tasks_destination_facility_id"),
        nullable=True,
        index=True,
    )
    destination_shelter_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("shelters_safe_zones.id", use_alter=True, name="fk_rescue_tasks_destination_shelter_id"),
        nullable=True,
        index=True,
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    en_route_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    on_scene_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class RescueTaskAssignmentModel(Base):
    __tablename__ = "rescue_task_assignments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    rescue_task_id: Mapped[str] = mapped_column(ForeignKey("rescue_tasks.id"), index=True)
    previous_team_id: Mapped[str | None] = mapped_column(ForeignKey("rescue_teams.id"), nullable=True)
    assigned_team_id: Mapped[str] = mapped_column(ForeignKey("rescue_teams.id"))
    actor_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(String(500))
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AuditEventModel(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id"), nullable=True, index=True)
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(120), index=True)
    entity_type: Mapped[str] = mapped_column(String(80), index=True)
    entity_id: Mapped[str] = mapped_column(String(36), index=True)
    reason: Mapped[str] = mapped_column(String(500))
    details: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)


class DataSourceModel(Base):
    """Registry metadata for a provider.

    Authentication is represented as a boolean plus a public note. API keys,
    tokens, and credentials must never be stored in this table.
    """

    __tablename__ = "data_sources"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(64), index=True)
    documentation_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    data_format: Mapped[str | None] = mapped_column(String(120), nullable=True)
    geographic_coverage: Mapped[str | None] = mapped_column(String(200), nullable=True)
    supported_hazards: Mapped[list[str]] = mapped_column(JSON, default=list)
    authentication_required: Mapped[bool] = mapped_column(Boolean, default=False)
    authentication_note: Mapped[str | None] = mapped_column(String(250), nullable=True)
    attribution: Mapped[str | None] = mapped_column(String(300), nullable=True)
    license_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    expected_update_interval_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # ``last_successful_update_at`` is the last fetch that produced a usable
    # provider document. It is deliberately not set for HTTP 200 responses that
    # fail parsing or validation.
    last_successful_update_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_attempted_update_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_ingestion_attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_successful_ingestion_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Counters for the most recent ingestion attempt. Null means no ingestion
    # attempt has been recorded, never zero by default.
    last_received_records: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_accepted_records: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_rejected_records: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_updated_records: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_duplicate_records: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class RefreshJobModel(Base):
    """Operational record for one manually requested provider refresh.

    Only safe operational metadata is stored: job status, per-provider
    progress, counters, timestamps, and a sanitized error category. Provider
    payloads, URLs, client addresses, credentials, and request headers are
    never stored here.

    ``active_key`` is ``'global'`` while a job is queued or running and
    ``NULL`` afterwards. A unique constraint on the column gives database-level
    single-flight: only one row can hold the active key, across processes.

    ``owner_*`` and ``scheduler_epoch`` record the fences that created the row.
    They are ``NULL`` only for rows created before migration ``20261106_0008``;
    a stored epoch is descriptive and is enforced by the write predicate, not
    by a constraint.
    """

    __tablename__ = "refresh_jobs"
    __table_args__ = (
        UniqueConstraint("active_key", name="uq_refresh_jobs_active_key"),
        Index("ix_refresh_jobs_requested_at", "requested_at"),
        Index("ix_refresh_jobs_status", "status"),
        Index(
            "ix_refresh_jobs_trigger_requested_at",
            "trigger",
            "requested_at",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    trigger: Mapped[str] = mapped_column(String(20), default="manual")
    owner_kind: Mapped[str | None] = mapped_column(String(10), nullable=True)
    owner_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    owner_epoch: Mapped[int | None] = mapped_column(Integer, nullable=True)
    scheduler_epoch: Mapped[int | None] = mapped_column(Integer, nullable=True)
    requested_providers: Mapped[list[str]] = mapped_column(JSON, default=list)
    providers: Mapped[list[dict]] = mapped_column(JSON, default=list)
    totals: Mapped[dict] = mapped_column(JSON, default=dict)
    active_key: Mapped[str | None] = mapped_column(String(32), nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_detail: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class SchedulerLeaseModel(Base):
    """One advisory lease row.

    ``scheduler`` names the leadership lease and ``instance:<id>`` names an
    instance's liveness lease. ``version`` is the fencing epoch: it changes
    only when ownership changes (first acquisition, a takeover of an expired
    row, or a self re-acquisition), never on a same-owner renewal. All lease
    times are decided from the database clock.
    """

    __tablename__ = "scheduler_leases"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64))
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)


class SatelliteAoiModel(Base):
    """Organization-scoped area of interest for satellite analysis.

    Geometry is stored as GeoJSON and the bounding box is duplicated into
    scalar columns for portable indexing without PostGIS. The area and
    centroid are computed by the server from the submitted ring.
    """

    __tablename__ = "satellite_aois"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_satellite_aoi_organization_name"),
        Index("ix_satellite_aois_organization", "organization_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    geometry: Mapped[dict] = mapped_column(JSON, default=dict)
    bbox_west: Mapped[float] = mapped_column(Float)
    bbox_south: Mapped[float] = mapped_column(Float)
    bbox_east: Mapped[float] = mapped_column(Float)
    bbox_north: Mapped[float] = mapped_column(Float)
    area_km2: Mapped[float] = mapped_column(Float)
    centroid_latitude: Mapped[float] = mapped_column(Float)
    centroid_longitude: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class SatelliteProductModel(Base):
    """Catalog metadata for one provider product.

    Catalog fields are written by discovery. The ``storage_*`` and
    ``download_*`` fields are written only by the storage coordinator after
    capacity checks and checksum verification. Catalogue metadata remains
    valid even when no file has been downloaded.
    """

    __tablename__ = "satellite_products"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "provider",
            "provider_product_id",
            name="uq_satellite_product_organization_provider_product",
        ),
        Index("ix_satellite_products_organization", "organization_id"),
        Index("ix_satellite_products_acquired_at", "acquired_at"),
        Index("ix_satellite_products_collection", "collection"),
        Index("ix_satellite_products_storage_status", "storage_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    provider: Mapped[str] = mapped_column(String(40))
    collection: Mapped[str] = mapped_column(String(40))
    provider_product_id: Mapped[str] = mapped_column(String(200))
    mission: Mapped[str] = mapped_column(String(40))
    product_type: Mapped[str] = mapped_column(String(40))
    platform: Mapped[str | None] = mapped_column(String(80), nullable=True)
    instrument: Mapped[str | None] = mapped_column(String(120), nullable=True)
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    bbox_west: Mapped[float] = mapped_column(Float)
    bbox_south: Mapped[float] = mapped_column(Float)
    bbox_east: Mapped[float] = mapped_column(Float)
    bbox_north: Mapped[float] = mapped_column(Float)
    footprint: Mapped[dict] = mapped_column(JSON, default=dict)
    polarisation: Mapped[str | None] = mapped_column(String(40), nullable=True)
    orbit_direction: Mapped[str | None] = mapped_column(String(20), nullable=True)
    relative_orbit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    online: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    cloud_cover_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    provider_metadata: Mapped[dict] = mapped_column(JSON, default=dict)
    asset_metadata: Mapped[dict] = mapped_column(JSON, default=dict)
    # Storage metadata. ``size_bytes`` above is the catalog-declared size;
    # ``storage_size_bytes`` is the verified on-disk size.
    storage_status: Mapped[str] = mapped_column(String(20), default="not_stored")
    storage_locator: Mapped[str | None] = mapped_column(String(500), nullable=True)
    storage_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    storage_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    download_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    download_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    storage_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    download_progress_percent: Mapped[int] = mapped_column(Integer, default=0)
    download_error_category: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )
    download_error_detail: Mapped[str | None] = mapped_column(
        String(200), nullable=True
    )
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class SatelliteAcquisitionModel(Base):
    """A candidate baseline/event product pair for one AOI.

    Pairing is metadata-only validation. It is not a statement that the scenes
    are usable for flood detection.
    """

    __tablename__ = "satellite_acquisitions"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "aoi_id",
            "baseline_product_id",
            "event_product_id",
            name="uq_satellite_acquisition_aoi_products",
        ),
        Index("ix_satellite_acquisitions_organization", "organization_id"),
        Index("ix_satellite_acquisitions_aoi", "aoi_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    aoi_id: Mapped[str] = mapped_column(ForeignKey("satellite_aois.id"))
    baseline_product_id: Mapped[str] = mapped_column(ForeignKey("satellite_products.id"))
    event_product_id: Mapped[str] = mapped_column(ForeignKey("satellite_products.id"))
    status: Mapped[str] = mapped_column(String(20), default="candidate")
    time_gap_hours: Mapped[float] = mapped_column(Float)
    quality_flags: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class SatelliteProcessingJobModel(Base):
    """Lifecycle record for one requested analysis.

    Phase 2A persists and validates the request. It does not execute raster
    processing or create analysis results.
    """

    __tablename__ = "satellite_processing_jobs"
    __table_args__ = (
        Index("ix_satellite_jobs_organization", "organization_id"),
        Index("ix_satellite_jobs_status", "status"),
        Index("ix_satellite_jobs_acquisition", "acquisition_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    aoi_id: Mapped[str] = mapped_column(ForeignKey("satellite_aois.id"))
    acquisition_id: Mapped[str] = mapped_column(ForeignKey("satellite_acquisitions.id"))
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    algorithm: Mapped[str] = mapped_column(String(80))
    method_version: Mapped[str] = mapped_column(String(40))
    parameters: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    processor: Mapped[str] = mapped_column(String(40), default="unavailable")
    progress_percent: Mapped[int] = mapped_column(Integer, default=0)
    error_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_detail: Mapped[str | None] = mapped_column(String(200), nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class SatelliteAnalysisResultModel(Base):
    """Provenance and quality record for one processing outcome.

    No row is created in Phase 2A because no processor is implemented. A
    failed or no-data result carries no flood-extent geometry.
    """

    __tablename__ = "satellite_analysis_results"
    __table_args__ = (
        UniqueConstraint("job_id", name="uq_satellite_result_job"),
        Index("ix_satellite_results_organization", "organization_id"),
        Index("ix_satellite_results_aoi", "aoi_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    job_id: Mapped[str] = mapped_column(ForeignKey("satellite_processing_jobs.id"))
    aoi_id: Mapped[str] = mapped_column(ForeignKey("satellite_aois.id"))
    acquisition_id: Mapped[str] = mapped_column(ForeignKey("satellite_acquisitions.id"))
    status: Mapped[str] = mapped_column(String(20))
    method_version: Mapped[str] = mapped_column(String(40))
    algorithm: Mapped[str] = mapped_column(String(80))
    parameters: Mapped[dict] = mapped_column(JSON, default=dict)
    baseline_product_id: Mapped[str] = mapped_column(ForeignKey("satellite_products.id"))
    event_product_id: Mapped[str] = mapped_column(ForeignKey("satellite_products.id"))
    computed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    extent_area_km2: Mapped[float | None] = mapped_column(Float, nullable=True)
    flood_pixel_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    valid_pixel_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    no_data_pixel_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence: Mapped[str] = mapped_column(String(20), default="unassessed")
    quality: Mapped[dict] = mapped_column(JSON, default=dict)
    limitations: Mapped[list[str]] = mapped_column(JSON, default=list)
    error_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_detail: Mapped[str | None] = mapped_column(String(200), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

class SatelliteFloodExtentModel(Base):
    """Computed flood-extent geometry belonging to one analysis result.

    No extent rows are produced in Phase 2A. The table exists for the future
    processor and preserves the result's method, confidence, and demo marker.
    """

    __tablename__ = "satellite_flood_extents"
    __table_args__ = (
        Index("ix_satellite_extents_result", "result_id"),
        Index("ix_satellite_extents_organization", "organization_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    result_id: Mapped[str] = mapped_column(ForeignKey("satellite_analysis_results.id"))
    geometry: Mapped[dict] = mapped_column(JSON, default=dict)
    area_km2: Mapped[float] = mapped_column(Float)
    method_version: Mapped[str] = mapped_column(String(40))
    confidence: Mapped[str] = mapped_column(String(20), default="unassessed")
    quality: Mapped[dict] = mapped_column(JSON, default=dict)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

class DisasterEventModel(Base):
    """Hazard-neutral canonical event assembled from one or more source records."""

    __tablename__ = "disaster_events"
    __table_args__ = (
        Index("ix_disaster_events_hazard_occurrence", "hazard_category", "occurrence_at"),
        Index("ix_disaster_events_latitude_longitude", "latitude", "longitude"),
        Index("ix_disaster_events_duplicate_of", "duplicate_of_event_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    hazard_category: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    location_label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    geometry: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    occurrence_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    last_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    verification_status: Mapped[str] = mapped_column(String(40), default="unverified")
    duplicate_status: Mapped[str] = mapped_column(String(20), default="none")
    duplicate_of_event_id: Mapped[str | None] = mapped_column(
        ForeignKey("disaster_events.id"),
        nullable=True,
    )
    duplicate_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class EventSourceRecordModel(Base):
    """Provider-specific provenance for one event.

    The raw payload is intentionally not stored. ``raw_reference`` is a
    public-safe locator (for example a provider record URL or identifier) and
    ``raw_payload_hash`` supports revision detection later. Neither may hold
    credentials or private internal paths.
    """

    __tablename__ = "event_source_records"
    __table_args__ = (
        UniqueConstraint(
            "source_id",
            "external_event_id",
            name="uq_event_source_provider_event",
        ),
        Index("ix_event_source_records_event_id", "event_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    event_id: Mapped[str] = mapped_column(ForeignKey("disaster_events.id"))
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"), index=True)
    external_event_id: Mapped[str] = mapped_column(String(200))
    source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    source_severity: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_status: Mapped[str | None] = mapped_column(String(120), nullable=True)
    retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    attribution: Mapped[str | None] = mapped_column(String(300), nullable=True)
    raw_reference: Mapped[str | None] = mapped_column(String(500), nullable=True)
    raw_payload_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # Curated, provider-specific scalar attributes (for example USGS magnitude
    # and depth). Never an unrestricted raw payload and never a RESQNET score.
    source_attributes: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)


class AlertModel(Base):
    """Geographically targeted emergency or hazard alert."""

    __tablename__ = "alerts"
    __table_args__ = (
        Index("ix_alerts_organization_status", "organization_id", "status"),
        Index("ix_alerts_severity_created", "severity", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    approved_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    supporting_incident_id: Mapped[str | None] = mapped_column(ForeignKey("incidents.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(250))
    message: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(40), default="warning")  # info, warning, critical, extreme
    status: Mapped[str] = mapped_column(String(40), default="draft")  # draft, pending_approval, approved, queued, sent, cancelled
    target_area_type: Mapped[str] = mapped_column(String(40), default="radius")  # radius, polygon, citywide
    center_latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    center_longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    radius_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_zone: Mapped[str | None] = mapped_column(String(200), nullable=True)
    channels: Mapped[list[str]] = mapped_column(JSON, default=list)  # ["sms", "push"]
    is_simulation: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AlertDeliveryAttemptModel(Base):
    """Individual recipient delivery attempt for an alert."""

    __tablename__ = "alert_delivery_attempts"
    __table_args__ = (
        UniqueConstraint("alert_id", "recipient_user_id", "channel", name="uq_alert_delivery_recipient_channel"),
        Index("ix_alert_delivery_alert_status", "alert_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    alert_id: Mapped[str] = mapped_column(ForeignKey("alerts.id"), index=True)
    recipient_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    recipient_contact: Mapped[str] = mapped_column(String(120))  # Masked phone or device token identifier
    channel: Mapped[str] = mapped_column(String(20))  # sms, push
    status: Mapped[str] = mapped_column(String(40), default="pending")  # pending, delivered, failed, skipped_simulation, opted_out
    provider: Mapped[str] = mapped_column(String(40), default="mock")  # mock, twilio, fcm
    provider_message_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    error_detail: Mapped[str | None] = mapped_column(String(500), nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    dispatched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CitizenNotificationPreferenceModel(Base):
    """Citizen emergency notification preferences and consent."""

    __tablename__ = "citizen_notification_preferences"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_citizen_pref_user"),
        Index("ix_citizen_pref_org", "organization_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    sms_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    push_consent: Mapped[bool] = mapped_column(Boolean, default=True)
    phone_number: Mapped[str | None] = mapped_column(String(30), nullable=True)
    fcm_token: Mapped[str | None] = mapped_column(String(500), nullable=True)
    home_latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    home_longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    monitoring_radius_km: Mapped[float] = mapped_column(Float, default=10.0)
    preferred_language: Mapped[str] = mapped_column(String(10), default="en")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class FloodRiskAssessmentModel(Base):
    """Persisted Phase 2 Flood Intelligence area assessment with full provenance."""

    __tablename__ = "flood_risk_assessments"
    __table_args__ = (
        Index("ix_flood_risk_area_calc", "area_key", "calculated_at"),
        Index("ix_flood_risk_level_calc", "risk_level", "calculated_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    area_key: Mapped[str] = mapped_column(String(80), index=True)
    area_name: Mapped[str] = mapped_column(String(200))
    latitude: Mapped[float] = mapped_column(Float, index=True)
    longitude: Mapped[float] = mapped_column(Float, index=True)
    geometry: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    geometry_kind: Mapped[str] = mapped_column(String(40), default="monitoring_cell")
    is_extent_polygon: Mapped[bool] = mapped_column(Boolean, default=False)
    risk_level: Mapped[str] = mapped_column(String(32), index=True)
    risk_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_score: Mapped[float] = mapped_column(Float)
    confidence_level: Mapped[str] = mapped_column(String(32))
    observation_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    freshness: Mapped[str] = mapped_column(String(24))
    method_version: Mapped[str] = mapped_column(String(64))
    source_identifiers: Mapped[list[str]] = mapped_column(JSON, default=list)
    weather_inputs: Mapped[dict] = mapped_column(JSON, default=dict)
    observed_evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    contributing_factors: Mapped[list[dict]] = mapped_column(JSON, default=list)
    missing_inputs: Mapped[list[str]] = mapped_column(JSON, default=list)
    limitations: Mapped[list[str]] = mapped_column(JSON, default=list)
    explanation: Mapped[str] = mapped_column(Text)
    alert_threshold_status: Mapped[str] = mapped_column(String(40), default="below_threshold")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)


class RoadClosureModel(Base):
    """Reported or verified road closure/obstruction used in route risk checks.

    Unverified reports are kept strictly separate from verified road closures
    and never enforce automatic closures without verification.
    """

    __tablename__ = "road_closures"
    __table_args__ = (
        Index("ix_road_closures_org_status", "organization_id", "verification_status"),
        Index("ix_road_closures_lat_lon", "latitude", "longitude"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    closure_type: Mapped[str] = mapped_column(String(48), default="flood_inundation")
    verification_status: Mapped[str] = mapped_column(String(32), default="unverified", index=True)
    severity: Mapped[str] = mapped_column(String(24), default="high")
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    radius_meters: Mapped[float] = mapped_column(Float, default=120.0)
    geometry: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    source: Mapped[str] = mapped_column(String(120), default="operator_report")
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    verified_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class RouteAssessmentModel(Base):
    """Persisted advisory route risk calculation linked optionally to a rescue task.

    Strictly advisory: never alters task status or dispatches rescue units.
    """

    __tablename__ = "route_assessments"
    __table_args__ = (
        Index("ix_route_assessments_org_calc", "organization_id", "calculated_at"),
        Index("ix_route_assessments_task", "rescue_task_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id"), nullable=True, index=True)
    rescue_task_id: Mapped[str | None] = mapped_column(ForeignKey("rescue_tasks.id"), nullable=True)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    origin_lat: Mapped[float] = mapped_column(Float)
    origin_lon: Mapped[float] = mapped_column(Float)
    origin_label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    destination_lat: Mapped[float] = mapped_column(Float)
    destination_lon: Mapped[float] = mapped_column(Float)
    destination_label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    destination_type: Mapped[str] = mapped_column(String(48), default="custom")
    travel_mode: Mapped[str] = mapped_column(String(32), default="driving")
    provider: Mapped[str] = mapped_column(String(48))
    provider_status: Mapped[str] = mapped_column(String(32))
    selected_route_index: Mapped[int] = mapped_column(Integer, default=0)
    overall_classification: Mapped[str] = mapped_column(String(48), index=True)
    avoidance_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    avoidance_enforced: Mapped[bool] = mapped_column(Boolean, default=False)
    summary_json: Mapped[dict] = mapped_column(JSON, default=dict)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)


class MedicalFacilityModel(Base):
    """Canonical registry entry for hospitals, clinics, trauma centers, and medical hubs.

    Facility verification and operational/capacity state remain strictly separate.
    Missing capacity data is never coerced to zero.
    """

    __tablename__ = "medical_facilities"
    __table_args__ = (
        Index("ix_medical_facilities_org_verif", "organization_id", "verification_status"),
        Index("ix_medical_facilities_org_ops", "organization_id", "operational_status"),
        Index("ix_medical_facilities_lat_lon", "latitude", "longitude"),
        UniqueConstraint("organization_id", "external_source_id", name="uq_medical_facilities_org_ext_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    external_source_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    name: Mapped[str] = mapped_column(String(200))
    facility_type: Mapped[str] = mapped_column(String(48), default="hospital", index=True)
    address_line: Mapped[str | None] = mapped_column(String(300), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    region_or_state: Mapped[str | None] = mapped_column(String(120), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    country: Mapped[str | None] = mapped_column(String(80), nullable=True)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    operational_status: Mapped[str] = mapped_column(String(32), default="unknown", index=True)
    emergency_department_status: Mapped[str] = mapped_column(String(32), default="unknown")
    services_capabilities: Mapped[list] = mapped_column(JSON, default=list)
    public_contact: Mapped[str | None] = mapped_column(String(160), nullable=True)
    dispatch_contact_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(32), default="unverified", index=True)
    verification_notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    provenance_source: Mapped[str] = mapped_column(String(64), default="manual_operator_entry")
    source_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    source_reference: Mapped[str | None] = mapped_column(String(300), nullable=True)
    latest_capacity_observation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    verified_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class FacilityCapacityObservationModel(Base):
    """Timestamped bed/ICU/diversion observation for a medical facility.

    Capacity verification is tracked independently from facility verification.
    Null counts denote unknown/unreported capacity and never mean zero.
    """

    __tablename__ = "facility_capacity_observations"
    __table_args__ = (
        Index("ix_facility_capacity_facility_observed", "facility_id", "observed_at"),
        Index("ix_facility_capacity_org_status", "organization_id", "capacity_verification_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    facility_id: Mapped[str] = mapped_column(ForeignKey("medical_facilities.id"), index=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    total_beds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    available_beds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    icu_beds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    available_icu_beds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ambulance_diversion_status: Mapped[str] = mapped_column(String(32), default="unknown")
    emergency_department_status: Mapped[str] = mapped_column(String(32), default="unknown")
    operational_status_snapshot: Mapped[str] = mapped_column(String(32), default="unknown")
    capacity_verification_status: Mapped[str] = mapped_column(String(32), default="unverified", index=True)
    provenance_source: Mapped[str] = mapped_column(String(64), default="manual_operator_entry")
    source_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reported_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    verified_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ShelterSafeZoneModel(Base):
    """Canonical registry entry for emergency shelters and designated safe zones.

    Shelters accommodate evacuees; safe zones are designated assembly/evacuation
    areas without accommodation implied. Verification, operational status,
    essential capabilities, capacity, and flood-risk context remain separate.
    """

    __tablename__ = "shelters_safe_zones"
    __table_args__ = (
        Index("ix_shelters_safe_zones_org_kind_verif", "organization_id", "location_kind", "verification_status"),
        Index("ix_shelters_safe_zones_org_ops", "organization_id", "operational_status"),
        Index("ix_shelters_safe_zones_lat_lon", "latitude", "longitude"),
        UniqueConstraint("organization_id", "external_source_id", name="uq_shelters_safe_zones_org_ext_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    external_source_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    location_kind: Mapped[str] = mapped_column(String(24), default="shelter", index=True)
    facility_type: Mapped[str] = mapped_column(String(48), default="government_shelter", index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    address_line: Mapped[str | None] = mapped_column(String(300), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    region_or_state: Mapped[str | None] = mapped_column(String(120), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    country: Mapped[str | None] = mapped_column(String(80), nullable=True)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    public_contact: Mapped[str | None] = mapped_column(String(160), nullable=True)
    internal_operational_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    operational_status: Mapped[str] = mapped_column(String(32), default="unknown", index=True)
    verification_status: Mapped[str] = mapped_column(String(32), default="unverified", index=True)
    verification_notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    physical_safety_assessed: Mapped[bool] = mapped_column(Boolean, default=False)
    physical_safety_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    essential_capabilities: Mapped[dict] = mapped_column(JSON, default=dict)
    provenance_source: Mapped[str] = mapped_column(String(64), default="manual_operator_entry")
    source_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    source_reference: Mapped[str | None] = mapped_column(String(300), nullable=True)
    latest_capacity_observation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    verified_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class ShelterCapacityObservationModel(Base):
    """Append-only historical occupancy and capacity snapshot for shelters/safe zones.

    Null metrics strictly signify unknown/unreported counts and never zero.
    """

    __tablename__ = "shelter_capacity_observations"
    __table_args__ = (
        Index("ix_shelter_capacity_shelter_observed", "shelter_id", "observed_at"),
        Index("ix_shelter_capacity_org_status", "organization_id", "capacity_verification_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    shelter_id: Mapped[str] = mapped_column(ForeignKey("shelters_safe_zones.id"), index=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    total_capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_occupancy: Mapped[int | None] = mapped_column(Integer, nullable=True)
    available_capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    operational_status_snapshot: Mapped[str] = mapped_column(String(32), default="unknown")
    capacity_verification_status: Mapped[str] = mapped_column(String(32), default="unverified", index=True)
    provenance_source: Mapped[str] = mapped_column(String(64), default="manual_operator_entry")
    source_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reported_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    verified_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ResourceCatalogModel(Base):
    """Canonical registry entry for emergency supply, medical, and rescue resources."""

    __tablename__ = "resources_catalog"
    __table_args__ = (
        Index("ix_resources_catalog_org_cat", "organization_id", "category"),
        Index("ix_resources_catalog_org_crit", "organization_id", "criticality"),
        UniqueConstraint("organization_id", "sku_or_reference", name="uq_resources_catalog_org_sku"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    sku_or_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(48), index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    unit_of_measurement: Mapped[str] = mapped_column(String(32))
    criticality: Mapped[str] = mapped_column(String(24), default="medium", index=True)
    storage_requirements: Mapped[str | None] = mapped_column(String(240), nullable=True)
    expiry_applicable: Mapped[bool] = mapped_column(Boolean, default=False)
    low_stock_threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    provenance_source: Mapped[str] = mapped_column(String(64), default="manual_operator_entry")
    source_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    source_reference: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class ResourceStorageLocationModel(Base):
    """Warehouse, hub, or facility-linked storage location for emergency resources."""

    __tablename__ = "resource_storage_locations"
    __table_args__ = (
        Index("ix_res_storage_org_type_verif", "organization_id", "location_type", "verification_status"),
        Index("ix_res_storage_org_ops", "organization_id", "operational_status"),
        UniqueConstraint("organization_id", "external_source_id", name="uq_res_storage_org_ext_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    external_source_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    name: Mapped[str] = mapped_column(String(200))
    location_type: Mapped[str] = mapped_column(String(48), index=True)
    linked_facility_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("medical_facilities.id", use_alter=True, name="fk_res_storage_linked_facility_id"),
        nullable=True,
        index=True,
    )
    linked_shelter_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("shelters_safe_zones.id", use_alter=True, name="fk_res_storage_linked_shelter_id"),
        nullable=True,
        index=True,
    )
    address_line: Mapped[str | None] = mapped_column(String(300), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    region_or_state: Mapped[str | None] = mapped_column(String(120), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    country: Mapped[str | None] = mapped_column(String(80), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    operational_status: Mapped[str] = mapped_column(String(32), default="unknown", index=True)
    verification_status: Mapped[str] = mapped_column(String(32), default="unverified", index=True)
    verified_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    public_contact: Mapped[str | None] = mapped_column(String(160), nullable=True)
    internal_contact_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    provenance_source: Mapped[str] = mapped_column(String(64), default="manual_operator_entry")
    source_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    source_reference: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class ResourceInventoryItemModel(Base):
    """Per-location (and optional lot/batch) resource stock ledger head with optimistic version."""

    __tablename__ = "resource_inventory_items"
    __table_args__ = (
        Index("ix_res_inv_org_res_loc", "organization_id", "resource_id", "storage_location_id"),
        Index("ix_res_inv_org_verif", "organization_id", "verification_status"),
        UniqueConstraint(
            "organization_id",
            "resource_id",
            "storage_location_id",
            "batch_lot_key",
            name="uq_res_inv_org_res_loc_batch",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    resource_id: Mapped[str] = mapped_column(ForeignKey("resources_catalog.id"), index=True)
    storage_location_id: Mapped[str] = mapped_column(ForeignKey("resource_storage_locations.id"), index=True)
    batch_lot_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    batch_lot_key: Mapped[str] = mapped_column(String(100), default="")
    expiry_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    total_recorded_quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    available_quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    reserved_quantity: Mapped[float] = mapped_column(Float, default=0.0)
    dispatched_quantity: Mapped[float] = mapped_column(Float, default=0.0)
    delivered_quantity: Mapped[float] = mapped_column(Float, default=0.0)
    damaged_quantity: Mapped[float] = mapped_column(Float, default=0.0)
    expired_quantity: Mapped[float] = mapped_column(Float, default=0.0)
    verification_status: Mapped[str] = mapped_column(String(32), default="unverified", index=True)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    expires_observation_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provenance_source: Mapped[str] = mapped_column(String(64), default="manual_operator_entry")
    source_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    verified_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class ResourceStockMovementModel(Base):
    """Immutable append-only stock movement and observation ledger."""

    __tablename__ = "resource_stock_movements"
    __table_args__ = (
        Index("ix_res_mov_inv_created", "inventory_item_id", "created_at"),
        Index("ix_res_mov_org_type", "organization_id", "movement_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    inventory_item_id: Mapped[str] = mapped_column(ForeignKey("resource_inventory_items.id"), index=True)
    resource_id: Mapped[str] = mapped_column(ForeignKey("resources_catalog.id"), index=True)
    storage_location_id: Mapped[str] = mapped_column(ForeignKey("resource_storage_locations.id"), index=True)
    movement_type: Mapped[str] = mapped_column(String(48), index=True)
    quantity_delta: Mapped[float | None] = mapped_column(Float, nullable=True)
    quantity_after_total: Mapped[float | None] = mapped_column(Float, nullable=True)
    quantity_after_available: Mapped[float | None] = mapped_column(Float, nullable=True)
    quantity_after_reserved: Mapped[float] = mapped_column(Float, default=0.0)
    quantity_after_dispatched: Mapped[float] = mapped_column(Float, default=0.0)
    quantity_after_delivered: Mapped[float] = mapped_column(Float, default=0.0)
    quantity_after_damaged: Mapped[float] = mapped_column(Float, default=0.0)
    quantity_after_expired: Mapped[float] = mapped_column(Float, default=0.0)
    reference_entity_type: Mapped[str | None] = mapped_column(String(48), nullable=True)
    reference_entity_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reason: Mapped[str] = mapped_column(String(500))
    provenance_source: Mapped[str] = mapped_column(String(64), default="manual_operator_entry")
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)


class ResourceRequestModel(Base):
    """Operational emergency resource request originating from tasks, facilities, shelters, or hubs."""

    __tablename__ = "resource_requests"
    __table_args__ = (
        Index("ix_res_req_org_status", "organization_id", "status"),
        Index("ix_res_req_org_prio", "organization_id", "priority"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_res_req_org_idempotency"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    origin_type: Mapped[str] = mapped_column(String(40), index=True)
    rescue_task_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("rescue_tasks.id", use_alter=True, name="fk_res_req_rescue_task_id"),
        nullable=True,
        index=True,
    )
    facility_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("medical_facilities.id", use_alter=True, name="fk_res_req_facility_id"),
        nullable=True,
        index=True,
    )
    shelter_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("shelters_safe_zones.id", use_alter=True, name="fk_res_req_shelter_id"),
        nullable=True,
        index=True,
    )
    rescue_team_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("rescue_teams.id", use_alter=True, name="fk_res_req_rescue_team_id"),
        nullable=True,
        index=True,
    )
    priority: Mapped[str] = mapped_column(String(24), default="medium", index=True)
    justification: Mapped[str] = mapped_column(Text)
    required_by_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="draft", index=True)
    requested_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    reviewed_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class ResourceRequestItemModel(Base):
    """Line item belonging to a resource request tracking requested vs approved/allocated/delivered totals."""

    __tablename__ = "resource_request_items"
    __table_args__ = (
        Index("ix_res_req_items_req_res", "request_id", "resource_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    request_id: Mapped[str] = mapped_column(ForeignKey("resource_requests.id"), index=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    resource_id: Mapped[str] = mapped_column(ForeignKey("resources_catalog.id"), index=True)
    requested_quantity: Mapped[float] = mapped_column(Float)
    approved_quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    allocated_quantity: Mapped[float] = mapped_column(Float, default=0.0)
    dispatched_quantity: Mapped[float] = mapped_column(Float, default=0.0)
    delivered_quantity: Mapped[float] = mapped_column(Float, default=0.0)
    verified_delivered_quantity: Mapped[float] = mapped_column(Float, default=0.0)
    shortage_quantity: Mapped[float] = mapped_column(Float, default=0.0)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)


class ResourceAllocationModel(Base):
    """Explicit stock reservation binding a request line item to an inventory lot."""

    __tablename__ = "resource_allocations"
    __table_args__ = (
        Index("ix_res_alloc_org_req", "organization_id", "request_id"),
        Index("ix_res_alloc_inv_status", "inventory_item_id", "status"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_res_alloc_org_idempotency"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("resource_requests.id"), index=True)
    request_item_id: Mapped[str] = mapped_column(ForeignKey("resource_request_items.id"), index=True)
    inventory_item_id: Mapped[str] = mapped_column(ForeignKey("resource_inventory_items.id"), index=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    allocated_quantity: Mapped[float] = mapped_column(Float)
    dispatched_quantity: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(32), default="allocated", index=True)
    allocated_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(String(500))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class ResourceDispatchModel(Base):
    """Separate dispatch, transit, delivery, and delivery-verification record."""

    __tablename__ = "resource_dispatches"
    __table_args__ = (
        Index("ix_res_disp_org_status", "organization_id", "status"),
        Index("ix_res_disp_req_status", "request_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    allocation_id: Mapped[str] = mapped_column(ForeignKey("resource_allocations.id"), index=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("resource_requests.id"), index=True)
    inventory_item_id: Mapped[str] = mapped_column(ForeignKey("resource_inventory_items.id"), index=True)
    destination_kind: Mapped[str] = mapped_column(String(40))
    destination_storage_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("resource_storage_locations.id", use_alter=True, name="fk_res_disp_dest_storage_id"),
        nullable=True,
    )
    destination_facility_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("medical_facilities.id", use_alter=True, name="fk_res_disp_dest_facility_id"),
        nullable=True,
    )
    destination_shelter_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("shelters_safe_zones.id", use_alter=True, name="fk_res_disp_dest_shelter_id"),
        nullable=True,
    )
    destination_task_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("rescue_tasks.id", use_alter=True, name="fk_res_disp_dest_task_id"),
        nullable=True,
    )
    destination_label: Mapped[str] = mapped_column(String(200))
    dispatched_quantity: Mapped[float] = mapped_column(Float)
    delivered_quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    damaged_in_transit_quantity: Mapped[float] = mapped_column(Float, default=0.0)
    shortage_quantity: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(32), default="dispatched", index=True)
    transport_reference: Mapped[str | None] = mapped_column(String(160), nullable=True)
    dispatched_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    dispatched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    in_transit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivery_notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    delivery_verified_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    delivery_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivery_verification_notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

