from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.freshness import EVENT_STALE_AFTER_MINUTES, freshness_from_timestamps
from app.core.geo import parse_bbox
from app.core.models import DataSourceModel, DisasterEventModel, EventSourceRecordModel
from app.core.spatial import build_bounding_box_filter, is_postgis_available
from app.core.timeutil import ensure_utc, require_timezone
from app.events.dedupe import (
    DUPLICATE_MAX_TIME_DELTA,
    find_duplicate_candidates,
    load_duplicate_candidate_pool,
    match_duplicate_candidates,
)
from app.events.schemas import (
    DisasterEventResponse,
    DuplicateInfo,
    DuplicateStatus,
    EventCreate,
    EventFreshness,
    EventLocation,
    EventSourceResponse,
    EventVerificationStatus,
    InvalidEventQueryError,
)
from app.hazards.taxonomy import UnknownHazardError, hazard_label, normalize_hazard_id


class EventNotFoundError(LookupError):
    pass


class UnknownSourceError(ValueError):
    pass


@dataclass(frozen=True)
class EventUpsertResult:
    """Outcome of one provider-record ingestion.

    ``created`` and ``updated`` are mutually exclusive. A record whose content
    hash is unchanged is neither: its retrieval timestamp is refreshed so
    provider freshness stays accurate, but canonical content is not rewritten.
    """

    event: DisasterEventResponse
    created: bool = False
    updated: bool = False


_STARTABLE_VERIFICATION = {
    EventVerificationStatus.unverified,
    EventVerificationStatus.unknown,
}


def create_event(
    session: Session,
    payload: EventCreate,
    *,
    now: datetime | None = None,
) -> DisasterEventResponse:
    """Persist one provider record as a canonical event.

    The write path is internal (no public route). It is idempotent per
    ``(source_id, external_event_id)``: a retry returns the existing event and
    does not mutate it. New events must start ``unverified`` or ``unknown``;
    promotion requires the future review workflow. Near-matches from other
    providers are flagged ``suspected`` and kept as separate rows. The caller
    owns the transaction and must commit.
    """

    if payload.verification_status not in _STARTABLE_VERIFICATION:
        raise ValueError(
            "New events must start as unverified or unknown; "
            "verification requires the review workflow."
        )

    source = session.get(DataSourceModel, payload.source.source_id)
    if source is None:
        raise UnknownSourceError(
            f"Data source {payload.source.source_id!r} is not registered."
        )

    existing = session.scalar(
        select(EventSourceRecordModel).where(
            EventSourceRecordModel.source_id == payload.source.source_id,
            EventSourceRecordModel.external_event_id
            == payload.source.external_event_id,
        )
    )
    if existing is not None:
        event = session.get(DisasterEventModel, existing.event_id)
        if event is None:  # pragma: no cover - defensive for corrupt data
            raise EventNotFoundError(existing.event_id)
        moment = now or datetime.now(timezone.utc)
        return _event_response(event, _records_for_events(session, [event.id]), moment)

    moment = now or datetime.now(timezone.utc)
    return _create_event_with_source(session, payload, source=source, moment=moment)


def _create_event_with_source(
    session: Session,
    payload: EventCreate,
    *,
    source: DataSourceModel,
    moment: datetime,
) -> DisasterEventResponse:
    candidates = find_duplicate_candidates(
        session,
        hazard_category=payload.hazard,
        occurrence_at=payload.occurrence_at,
        latitude=payload.latitude,
        longitude=payload.longitude,
        source_id=payload.source.source_id,
    )
    duplicate = candidates[0] if candidates else None

    event = DisasterEventModel(
        hazard_category=payload.hazard,
        title=payload.title,
        description=payload.description,
        location_label=payload.location_label,
        latitude=payload.latitude,
        longitude=payload.longitude,
        geometry=payload.geometry,
        occurrence_at=payload.occurrence_at,
        first_detected_at=payload.first_detected_at or moment,
        last_updated_at=(
            payload.last_updated_at
            or payload.source.source_updated_at
            or payload.source.retrieved_at
            or moment
        ),
        verification_status=payload.verification_status.value,
        duplicate_status=(DuplicateStatus.suspected if duplicate else DuplicateStatus.none).value,
        duplicate_of_event_id=duplicate.event_id if duplicate else None,
        duplicate_reason=duplicate.reason()[:300] if duplicate else None,
    )
    session.add(event)
    session.flush()

    source_record = EventSourceRecordModel(
        event_id=event.id,
        source_id=payload.source.source_id,
        external_event_id=payload.source.external_event_id,
        source_url=payload.source.source_url,
        source_severity=payload.source.source_severity,
        source_status=payload.source.source_status,
        retrieved_at=payload.source.retrieved_at,
        source_updated_at=payload.source.source_updated_at,
        ingested_at=moment,
        attribution=payload.source.attribution or source.attribution,
        raw_reference=payload.source.raw_reference,
        raw_payload_hash=payload.source.raw_payload_hash,
        source_attributes=payload.source.attributes,
        is_primary=True,
    )
    session.add(source_record)
    session.flush()
    return _event_response(event, {event.id: [(source_record, source)]}, moment)


def upsert_event(
    session: Session,
    payload: EventCreate,
    *,
    now: datetime | None = None,
) -> EventUpsertResult:
    """Create or safely update the canonical event for one provider record.

    Existing events keep their verification state, duplicate flag, and first
    detection time. Provider fields are updated only when the new record
    supplies a value; a missing provider field never erases a previously known
    value. When the normalized content hash is unchanged, only retrieval
    metadata is refreshed and the record is reported as an idempotent match
    rather than an update.

    The caller owns the transaction. The unique ``(source_id,
    external_event_id)`` constraint remains the final guard against concurrent
    inserts.
    """

    if payload.verification_status not in _STARTABLE_VERIFICATION:
        raise ValueError(
            "New events must start as unverified or unknown; "
            "verification requires the review workflow."
        )

    source = session.get(DataSourceModel, payload.source.source_id)
    if source is None:
        raise UnknownSourceError(
            f"Data source {payload.source.source_id!r} is not registered."
        )

    moment = now or datetime.now(timezone.utc)
    existing = session.scalar(
        select(EventSourceRecordModel).where(
            EventSourceRecordModel.source_id == payload.source.source_id,
            EventSourceRecordModel.external_event_id
            == payload.source.external_event_id,
        )
    )
    if existing is None:
        created = _create_event_with_source(
            session, payload, source=source, moment=moment
        )
        return EventUpsertResult(event=created, created=True)

    event = session.get(DisasterEventModel, existing.event_id)
    if event is None:  # pragma: no cover - defensive for corrupt data
        raise EventNotFoundError(existing.event_id)

    _refresh_record_metadata(existing, payload, moment)
    unchanged_hash = (
        payload.source.raw_payload_hash is not None
        and existing.raw_payload_hash is not None
        and payload.source.raw_payload_hash == existing.raw_payload_hash
    )
    if not unchanged_hash:
        _apply_provider_update(event, payload, moment)
        existing.raw_payload_hash = payload.source.raw_payload_hash
        if payload.source.attributes is not None:
            existing.source_attributes = payload.source.attributes
        session.flush()
        return EventUpsertResult(
            event=_event_response(
                event,
                _records_for_events(session, [event.id]),
                moment,
            ),
            updated=True,
        )

    session.flush()
    return EventUpsertResult(
        event=_event_response(
            event,
            _records_for_events(session, [event.id]),
            moment,
        )
    )


def build_new_event_models(
    payload: EventCreate,
    *,
    source: DataSourceModel,
    moment: datetime,
    duplicate_pool=None,
) -> tuple[DisasterEventModel, EventSourceRecordModel]:
    """Construct ORM rows for a validated new event without issuing extra queries."""

    if payload.verification_status not in _STARTABLE_VERIFICATION:
        raise ValueError(
            "New events must start as unverified or unknown; "
            "verification requires the review workflow."
        )
    duplicate = None
    if duplicate_pool is not None:
        matches = match_duplicate_candidates(
            duplicate_pool,
            hazard_category=payload.hazard,
            occurrence_at=payload.occurrence_at,
            latitude=payload.latitude,
            longitude=payload.longitude,
        )
        duplicate = matches[0] if matches else None

    event_id = str(uuid4())
    event = DisasterEventModel(
        id=event_id,
        hazard_category=payload.hazard,
        title=payload.title,
        description=payload.description,
        location_label=payload.location_label,
        latitude=payload.latitude,
        longitude=payload.longitude,
        geometry=payload.geometry,
        occurrence_at=payload.occurrence_at,
        first_detected_at=payload.first_detected_at or moment,
        last_updated_at=(
            payload.last_updated_at
            or payload.source.source_updated_at
            or payload.source.retrieved_at
            or moment
        ),
        verification_status=payload.verification_status.value,
        duplicate_status=(
            DuplicateStatus.suspected if duplicate else DuplicateStatus.none
        ).value,
        duplicate_of_event_id=duplicate.event_id if duplicate else None,
        duplicate_reason=duplicate.reason()[:300] if duplicate else None,
    )
    source_record = EventSourceRecordModel(
        id=str(uuid4()),
        event_id=event_id,
        source_id=payload.source.source_id,
        external_event_id=payload.source.external_event_id,
        source_url=payload.source.source_url,
        source_severity=payload.source.source_severity,
        source_status=payload.source.source_status,
        retrieved_at=payload.source.retrieved_at,
        source_updated_at=payload.source.source_updated_at,
        ingested_at=moment,
        attribution=payload.source.attribution or source.attribution,
        raw_reference=payload.source.raw_reference,
        raw_payload_hash=payload.source.raw_payload_hash,
        source_attributes=payload.source.attributes,
        is_primary=True,
    )
    return event, source_record


def apply_existing_event_update(
    existing: EventSourceRecordModel,
    event: DisasterEventModel,
    payload: EventCreate,
    moment: datetime,
) -> bool:
    """Apply in-memory refresh or update to preloaded existing ORM objects.

    Returns True when canonical content changed, False when unchanged duplicate.
    """

    _refresh_record_metadata(existing, payload, moment)
    unchanged_hash = (
        payload.source.raw_payload_hash is not None
        and existing.raw_payload_hash is not None
        and payload.source.raw_payload_hash == existing.raw_payload_hash
    )
    if not unchanged_hash:
        _apply_provider_update(event, payload, moment)
        existing.raw_payload_hash = payload.source.raw_payload_hash
        if payload.source.attributes is not None:
            existing.source_attributes = payload.source.attributes
        return True
    return False


def _refresh_record_metadata(
    record: EventSourceRecordModel,
    payload: EventCreate,
    moment: datetime,
) -> None:
    incoming = payload.source
    if incoming.retrieved_at is not None:
        record.retrieved_at = incoming.retrieved_at
    if incoming.source_updated_at is not None:
        record.source_updated_at = incoming.source_updated_at
    if incoming.source_url is not None:
        record.source_url = incoming.source_url
    if incoming.source_severity is not None:
        record.source_severity = incoming.source_severity
    if incoming.source_status is not None:
        record.source_status = incoming.source_status
    if incoming.attribution is not None:
        record.attribution = incoming.attribution
    if incoming.raw_reference is not None:
        record.raw_reference = incoming.raw_reference
    record.ingested_at = moment


def _apply_provider_update(
    event: DisasterEventModel,
    payload: EventCreate,
    moment: datetime,
) -> None:
    event.title = payload.title
    if payload.description is not None:
        event.description = payload.description
    if payload.location_label is not None:
        event.location_label = payload.location_label
    if payload.latitude is not None and payload.longitude is not None:
        event.latitude = payload.latitude
        event.longitude = payload.longitude
    if payload.geometry is not None:
        event.geometry = payload.geometry
    if payload.occurrence_at is not None:
        event.occurrence_at = payload.occurrence_at

    candidate = ensure_utc(
        payload.last_updated_at
        or payload.source.source_updated_at
        or payload.source.retrieved_at
        or moment
    )
    current = ensure_utc(event.last_updated_at) if event.last_updated_at else None
    if current is None or candidate > current:
        event.last_updated_at = candidate


def get_event(
    session: Session,
    event_id: UUID | str,
    *,
    now: datetime | None = None,
) -> DisasterEventResponse:
    event = session.get(DisasterEventModel, str(event_id))
    if event is None:
        raise EventNotFoundError(str(event_id))
    moment = now or datetime.now(timezone.utc)
    return _event_response(event, _records_for_events(session, [event.id]), moment)


def list_events(
    session: Session,
    *,
    hazard: str | None = None,
    bbox: str | None = None,
    provider_id: str | None = None,
    country: str | None = None,
    severity: str | None = None,
    occurred_from: datetime | None = None,
    occurred_to: datetime | None = None,
    verification_status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    now: datetime | None = None,
) -> tuple[list[DisasterEventResponse], int]:
    """Return a bounded, deterministic page of canonical events."""

    filters = []

    if hazard is not None:
        try:
            filters.append(
                DisasterEventModel.hazard_category == normalize_hazard_id(hazard)
            )
        except UnknownHazardError as exc:
            raise InvalidEventQueryError(
                f"Unknown hazard category: {hazard!r}."
            ) from exc

    if bbox is not None:
        try:
            bounds = parse_bbox(bbox)
        except ValueError as exc:
            raise InvalidEventQueryError(str(exc)) from exc
        min_longitude, min_latitude, max_longitude, max_latitude = bounds  # type: ignore[misc]
        use_postgis = is_postgis_available(session)
        filters.append(
            build_bounding_box_filter(
                min_longitude,
                min_latitude,
                max_longitude,
                max_latitude,
                lat_col=DisasterEventModel.latitude,
                lon_col=DisasterEventModel.longitude,
                use_postgis=use_postgis,
            )
        )

    if provider_id is not None:
        filters.append(
            DisasterEventModel.id.in_(
                select(EventSourceRecordModel.event_id).where(
                    EventSourceRecordModel.source_id == provider_id
                )
            )
        )

    if country is not None and country.strip():
        filters.append(
            DisasterEventModel.location_label.ilike(f"%{country.strip()}%")
        )

    if severity is not None and severity.strip():
        filters.append(
            DisasterEventModel.id.in_(
                select(EventSourceRecordModel.event_id).where(
                    EventSourceRecordModel.source_severity.ilike(severity.strip())
                )
            )
        )

    if occurred_from is not None:
        filters.append(
            _event_time() >= _query_time(occurred_from, "occurred_from")
        )
    if occurred_to is not None:
        filters.append(
            _event_time() <= _query_time(occurred_to, "occurred_to")
        )
    if (
        occurred_from is not None
        and occurred_to is not None
        and _query_time(occurred_from, "occurred_from")
        > _query_time(occurred_to, "occurred_to")
    ):
        raise InvalidEventQueryError("occurred_from must not be later than occurred_to.")

    if verification_status is not None:
        try:
            state = EventVerificationStatus(verification_status)
        except ValueError as exc:
            raise InvalidEventQueryError(
                f"Unknown verification status: {verification_status!r}."
            ) from exc
        filters.append(DisasterEventModel.verification_status == state.value)

    total = (
        session.scalar(
            select(func.count()).select_from(DisasterEventModel).where(*filters)
        )
        or 0
    )

    events = session.scalars(
        select(DisasterEventModel)
        .where(*filters)
        .order_by(_event_time().desc(), DisasterEventModel.id.asc())
        .limit(limit)
        .offset(offset)
    ).all()

    moment = now or datetime.now(timezone.utc)
    records = _records_for_events(session, [event.id for event in events])
    return [_event_response(event, records, moment) for event in events], total


def _event_time():
    """Sort and filter key: occurrence time, falling back to detection time."""

    return func.coalesce(
        DisasterEventModel.occurrence_at,
        DisasterEventModel.first_detected_at,
    )


def _query_time(value: datetime, field_name: str) -> datetime:
    try:
        return require_timezone(value, field_name)
    except ValueError as exc:
        raise InvalidEventQueryError(str(exc)) from exc


def _records_for_events(
    session: Session,
    event_ids: list[str],
) -> dict[str, list[tuple[EventSourceRecordModel, DataSourceModel]]]:
    if not event_ids:
        return {}
    rows = session.execute(
        select(EventSourceRecordModel, DataSourceModel)
        .join(DataSourceModel, DataSourceModel.id == EventSourceRecordModel.source_id)
        .where(EventSourceRecordModel.event_id.in_(event_ids))
    ).all()
    grouped: dict[str, list[tuple[EventSourceRecordModel, DataSourceModel]]] = {}
    for record, source in rows:
        grouped.setdefault(record.event_id, []).append((record, source))
    return grouped


def _event_response(
    event: DisasterEventModel,
    grouped: dict[str, list[tuple[EventSourceRecordModel, DataSourceModel]]],
    now: datetime,
) -> DisasterEventResponse:
    pairs = sorted(
        grouped.get(event.id, []),
        key=lambda pair: (
            not pair[0].is_primary,
            pair[1].name.lower(),
            pair[1].id,
        ),
    )
    sources = [
        EventSourceResponse(
            provider_id=source.id,
            provider_name=source.name,
            external_event_id=record.external_event_id,
            source_url=record.source_url,
            source_severity=record.source_severity,
            source_status=record.source_status,
            retrieved_at=record.retrieved_at,
            source_updated_at=record.source_updated_at,
            ingested_at=record.ingested_at or event.created_at,
            attribution=record.attribution,
            license_url=source.license_url,
            raw_reference=record.raw_reference,
            raw_payload_hash=record.raw_payload_hash,
            attributes=record.source_attributes,
            is_primary=record.is_primary,
        )
        for record, source in pairs
    ]
    primary = next((source for source in sources if source.is_primary), None)
    if primary is None and sources:
        primary = sources[0]

    # Only provider-supplied update timestamps feed event freshness. Retrieval
    # time records when RESQNET fetched the record; using it as a freshness
    # signal would make a just-fetched but old provider record look current.
    # When no provider timestamp exists the event is ``unknown``, never current.
    freshness_timestamps = [
        record.source_updated_at
        for record, _source in pairs
        if record.source_updated_at is not None
    ]

    return DisasterEventResponse(
        id=event.id,
        hazard=event.hazard_category,
        hazard_label=_safe_hazard_label(event.hazard_category),
        title=event.title,
        description=event.description,
        location=EventLocation(
            label=event.location_label,
            latitude=event.latitude,
            longitude=event.longitude,
        ),
        geometry=event.geometry,
        occurrence_at=event.occurrence_at,
        first_detected_at=event.first_detected_at,
        last_updated_at=event.last_updated_at,
        verification_status=EventVerificationStatus(event.verification_status),
        freshness=EventFreshness(
            freshness_from_timestamps(
                freshness_timestamps,
                now=now,
                stale_after_minutes=EVENT_STALE_AFTER_MINUTES,
            )
        ),
        source_severity=primary.source_severity if primary else None,
        source_status=primary.source_status if primary else None,
        sources=sources,
        duplicate=DuplicateInfo(
            status=DuplicateStatus(event.duplicate_status),
            of_event_id=event.duplicate_of_event_id,
            reason=event.duplicate_reason,
        ),
        created_at=event.created_at,
        updated_at=event.updated_at,
    )


def _safe_hazard_label(value: str) -> str:
    try:
        return hazard_label(value)
    except UnknownHazardError:  # pragma: no cover - defensive for manual edits
        return "Unknown hazard"
