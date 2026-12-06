from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.freshness import freshness_from_timestamps, source_stale_after_minutes
from app.core.models import DataSourceModel
from app.sources.schemas import (
    SourceAuthentication,
    SourceAvailabilityStatus,
    SourceCreate,
    SourceErrorCategory,
    SourceResponse,
)


class SourceNotFoundError(LookupError):
    pass


def create_source(session: Session, payload: SourceCreate) -> DataSourceModel:
    """Register provider metadata. Never stores credentials."""

    existing = session.get(DataSourceModel, payload.id)
    if existing is not None:
        raise ValueError(f"Data source {payload.id!r} is already registered.")
    source = DataSourceModel(
        id=payload.id,
        name=payload.name,
        category=payload.category,
        documentation_url=payload.documentation_url,
        data_format=payload.data_format,
        geographic_coverage=payload.geographic_coverage,
        supported_hazards=list(payload.supported_hazards),
        authentication_required=payload.authentication.required,
        authentication_note=payload.authentication.note,
        attribution=payload.attribution,
        license_url=payload.license_url,
        enabled=payload.enabled,
        expected_update_interval_minutes=payload.expected_update_interval_minutes,
    )
    session.add(source)
    session.flush()
    return source


def get_source_model(session: Session, source_id: str) -> DataSourceModel:
    source = session.get(DataSourceModel, source_id)
    if source is None:
        raise SourceNotFoundError(source_id)
    return source


def record_sync_attempt(
    session: Session,
    source_id: str,
    *,
    succeeded: bool,
    attempted_at: datetime | None = None,
    error_category: SourceErrorCategory | None = None,
    ingestion_attempted: bool = False,
    ingestion_succeeded: bool = False,
    received_records: int | None = None,
    accepted_records: int | None = None,
    rejected_records: int | None = None,
    updated_records: int | None = None,
    duplicate_records: int | None = None,
) -> DataSourceModel:
    """Update source health without performing any external call.

    ``succeeded`` means the provider returned a usable document. An HTTP 200
    response that fails parsing or yields no valid records must pass
    ``succeeded=False`` with ``invalid_response``; source freshness is not
    refreshed in that case.

    ``ingestion_attempted`` distinguishes a real Phase 1B ingestion run from a
    bare health probe, so a never-succeeded provider can report ``unavailable``
    without changing the Phase 1A probe behaviour. The caller owns the
    transaction.
    """

    counters = {
        "last_received_records": received_records,
        "last_accepted_records": accepted_records,
        "last_rejected_records": rejected_records,
        "last_updated_records": updated_records,
        "last_duplicate_records": duplicate_records,
    }
    for name, value in counters.items():
        if value is not None and (not isinstance(value, int) or value < 0):
            raise ValueError(f"{name} must be a non-negative integer")

    source = get_source_model(session, source_id)
    moment = attempted_at or datetime.now(timezone.utc)
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("attempted_at must include a timezone offset")
    moment = moment.astimezone(timezone.utc)

    source.last_attempted_update_at = moment
    if ingestion_succeeded:
        ingestion_attempted = True
    if ingestion_attempted:
        source.last_ingestion_attempted_at = moment
    if ingestion_succeeded:
        source.last_successful_ingestion_at = moment

    for name, value in counters.items():
        if value is not None:
            setattr(source, name, value)

    if succeeded:
        if error_category is not None:
            raise ValueError("a successful attempt cannot carry an error category")
        source.last_successful_update_at = moment
        source.last_error_category = None
    else:
        source.last_error_category = (error_category or SourceErrorCategory.unknown).value
    session.flush()
    return source


def list_sources(
    session: Session,
    *,
    enabled: bool | None = None,
    limit: int = 100,
    offset: int = 0,
    now: datetime | None = None,
) -> tuple[list[SourceResponse], int]:
    filters = []
    if enabled is not None:
        filters.append(DataSourceModel.enabled.is_(enabled))

    total = session.scalar(select(func.count()).select_from(DataSourceModel).where(*filters)) or 0
    records = session.scalars(
        select(DataSourceModel)
        .where(*filters)
        .order_by(DataSourceModel.name.asc(), DataSourceModel.id.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    moment = now or datetime.now(timezone.utc)
    return [_source_response(record, moment) for record in records], total


def get_source(
    session: Session,
    source_id: str,
    *,
    now: datetime | None = None,
) -> SourceResponse:
    return _source_response(get_source_model(session, source_id), now or datetime.now(timezone.utc))


def _last_inserted_records(source: DataSourceModel) -> int | None:
    if (
        source.last_accepted_records is None
        or source.last_updated_records is None
        or source.last_duplicate_records is None
    ):
        return None
    return max(
        0,
        source.last_accepted_records
        - source.last_updated_records
        - source.last_duplicate_records,
    )


def _source_status(
    source: DataSourceModel,
    freshness: str,
) -> SourceAvailabilityStatus:
    if not source.enabled:
        return SourceAvailabilityStatus.disabled
    if source.last_error_category and source.last_successful_update_at is None:
        return SourceAvailabilityStatus.unavailable
    if source.last_successful_update_at is None:
        return SourceAvailabilityStatus.unknown
    if (
        source.last_error_category is not None
        or (source.last_rejected_records is not None and source.last_rejected_records > 0)
        or freshness == "stale"
    ):
        return SourceAvailabilityStatus.degraded
    return SourceAvailabilityStatus.healthy


def _source_response(source: DataSourceModel, now: datetime) -> SourceResponse:
    freshness = _source_freshness(source, now)
    return SourceResponse(
        id=source.id,
        name=source.name,
        category=source.category,
        documentation_url=source.documentation_url,
        data_format=source.data_format,
        geographic_coverage=source.geographic_coverage,
        supported_hazards=list(source.supported_hazards or []),
        authentication=SourceAuthentication(
            required=source.authentication_required,
            note=source.authentication_note,
        ),
        attribution=source.attribution,
        license_url=source.license_url,
        enabled=source.enabled,
        expected_update_interval_minutes=source.expected_update_interval_minutes,
        last_successful_update_at=source.last_successful_update_at,
        last_attempted_update_at=source.last_attempted_update_at,
        last_successful_ingestion_at=source.last_successful_ingestion_at,
        last_ingestion_attempted_at=source.last_ingestion_attempted_at,
        last_received_records=source.last_received_records,
        last_accepted_records=source.last_accepted_records,
        last_inserted_records=_last_inserted_records(source),
        last_rejected_records=source.last_rejected_records,
        last_updated_records=source.last_updated_records,
        last_duplicate_records=source.last_duplicate_records,
        last_error_category=(
            SourceErrorCategory(source.last_error_category)
            if source.last_error_category
            else None
        ),
        freshness=freshness,
        status=_source_status(source, freshness),
        created_at=source.created_at,
        updated_at=source.updated_at,
    )


def _source_freshness(source: DataSourceModel, now: datetime) -> str:
    if source.last_successful_update_at is None:
        if (
            source.last_ingestion_attempted_at is not None
            and source.last_error_category
        ):
            return "unavailable"
        return "unknown"
    return freshness_from_timestamps(
        [source.last_successful_update_at],
        now=now,
        stale_after_minutes=source_stale_after_minutes(
            source.expected_update_interval_minutes
        ),
    )
