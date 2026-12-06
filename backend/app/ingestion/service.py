"""Shared ingestion service.

Provider-specific parsing is isolated in adapters. This module owns the
provider registry, source registration, canonical validation, idempotent
upsert, per-record isolation, transaction boundaries, health counters, and
execution summaries.

Failure isolation rules:

* A network, HTTP, or parse failure for one provider never stops another.
* One invalid provider record is rolled back to a savepoint and counted as
  rejected while valid records in the same provider batch still commit.
* A transaction failure rolls back the whole provider batch and is recorded in
  a fresh transaction, leaving previously ingested data untouched.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable
import json

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.core.database import Database, TransactionCommitError, commit_or_raise
from app.core.models import (
    DataSourceModel,
    DisasterEventModel,
    EventSourceRecordModel,
)
from app.core.timeutil import ensure_utc
from app.events.dedupe import (
    DUPLICATE_MAX_TIME_DELTA,
    load_duplicate_candidate_pool,
)
from app.events.repository import (
    apply_existing_event_update,
    build_new_event_models,
    upsert_event,
)
from app.events.schemas import EventCreate, SourceRecordInput
from app.ingestion.adapter import ProviderAdapter
from app.ingestion.errors import ProviderConfigurationError, ProviderError
from app.ingestion.http import HttpClient
from app.ingestion.models import NormalizedEvent, ProviderMetadata
from app.ingestion.parsing import content_hash
from app.ingestion.registry import build_all_adapters
from app.sources.repository import create_source, record_sync_attempt
from app.sources.schemas import (
    SourceAuthentication,
    SourceCreate,
    SourceErrorCategory,
)


@dataclass(frozen=True)
class ProviderRunSummary:
    provider_id: str
    status: str  # succeeded | partial | failed
    received: int
    accepted: int
    rejected: int
    inserted: int
    updated: int
    duplicates: int
    error_category: str | None
    error_detail: str | None
    started_at: datetime
    finished_at: datetime

    def as_dict(self) -> dict[str, object]:
        return {
            "provider_id": self.provider_id,
            "status": self.status,
            "received": self.received,
            "accepted": self.accepted,
            "rejected": self.rejected,
            "inserted": self.inserted,
            "updated": self.updated,
            "duplicates": self.duplicates,
            "error_category": self.error_category,
            "error_detail": self.error_detail,
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat(),
        }


class IngestionService:
    def __init__(
        self,
        database: Database,
        *,
        http_client: HttpClient,
        adapters: Iterable[ProviderAdapter] | None = None,
        now_factory: Callable[[], datetime] | None = None,
        commit: Callable[[object], None] | None = None,
    ) -> None:
        adapter_list = list(adapters) if adapters is not None else build_all_adapters()
        self._database = database
        self._http = http_client
        self._adapters = {adapter.provider_id: adapter for adapter in adapter_list}
        self._now = now_factory or (lambda: datetime.now(timezone.utc))
        self._commit = commit or commit_or_raise

    @property
    def provider_ids(self) -> tuple[str, ...]:
        return tuple(self._adapters)

    def register_providers(self) -> list[str]:
        """Create or refresh code-owned provider metadata without polling."""

        with self._database.transaction() as session:
            for adapter in self._adapters.values():
                _ensure_source(session, adapter.metadata)
        return list(self._adapters)

    def enabled_provider_ids(self) -> list[str]:
        with self._database.session() as session:
            enabled = set(
                session.scalars(
                    select(DataSourceModel.id).where(DataSourceModel.enabled.is_(True))
                ).all()
            )
        return [provider_id for provider_id in self._adapters if provider_id in enabled]

    def run_enabled(self) -> list[ProviderRunSummary]:
        return [self.run(provider_id) for provider_id in self.enabled_provider_ids()]

    def run_many(self, provider_ids: Iterable[str]) -> list[ProviderRunSummary]:
        summaries: list[ProviderRunSummary] = []
        for provider_id in provider_ids:
            try:
                summaries.append(self.run(provider_id))
            except Exception:  # pragma: no cover - run() is defensive
                moment = self._now()
                summaries.append(
                    ProviderRunSummary(
                        provider_id=str(provider_id),
                        status="failed",
                        received=0,
                        accepted=0,
                        rejected=0,
                        inserted=0,
                        updated=0,
                        duplicates=0,
                        error_category=SourceErrorCategory.unknown.value,
                        error_detail="unexpected ingestion error",
                        started_at=moment,
                        finished_at=moment,
                    )
                )
        return summaries

    def run(self, provider_id: str) -> ProviderRunSummary:
        started = self._now()
        adapter = self._adapters.get(provider_id)
        if adapter is None:
            return ProviderRunSummary(
                provider_id=provider_id,
                status="failed",
                received=0,
                accepted=0,
                rejected=0,
                inserted=0,
                updated=0,
                duplicates=0,
                error_category=SourceErrorCategory.configuration.value,
                error_detail="provider is not enabled for Phase 1B ingestion",
                started_at=started,
                finished_at=self._now(),
            )

        try:
            response = adapter.fetch(self._http)
            batch = adapter.parse(response)
        except ProviderError as exc:
            return self._record_failure(
                adapter,
                started,
                category=exc.category,
                detail=exc.detail,
            )
        except Exception:
            return self._record_failure(
                adapter,
                started,
                category=SourceErrorCategory.unknown,
                detail="unexpected provider error",
            )

        inserted = 0
        updated = 0
        duplicates = 0
        rejected = len(batch.rejections)
        rejected_details = list(batch.rejections)
        storage_error = False

        try:
            with self._database.session() as session:
                source_model = _ensure_source(session, adapter.metadata)
                session.flush()
                if _persist_event is _DEFAULT_PERSIST_EVENT and upsert_event is _DEFAULT_UPSERT_EVENT:
                    (
                        inserted,
                        updated,
                        duplicates,
                        batch_rejected,
                        batch_rejection_details,
                        storage_error,
                    ) = self._persist_batch_fast(
                        session,
                        batch.events,
                        source_model=source_model,
                        metadata=adapter.metadata,
                        retrieved_at=response.retrieved_at,
                    )
                    rejected += batch_rejected
                    rejected_details.extend(batch_rejection_details)
                else:
                    for event in batch.events:
                        try:
                            outcome = self._persist_record(
                                session,
                                event,
                                adapter.metadata,
                                response.retrieved_at,
                            )
                        except SQLAlchemyError:
                            storage_error = True
                            rejected += 1
                            rejected_details.append(
                                _rejection(event, "record could not be persisted")
                            )
                            continue
                        except Exception:
                            rejected += 1
                            rejected_details.append(
                                _rejection(event, "record could not be persisted")
                            )
                            continue
                        if outcome.created:
                            inserted += 1
                        elif outcome.updated:
                            updated += 1
                        else:
                            duplicates += 1

                accepted = inserted + updated + duplicates
                usable = batch.received == 0 or accepted > 0
                failure_category = (
                    SourceErrorCategory.unknown
                    if storage_error
                    else SourceErrorCategory.invalid_response
                )
                record_sync_attempt(
                    session,
                    adapter.provider_id,
                    succeeded=usable,
                    attempted_at=started,
                    error_category=None if usable else failure_category,
                    ingestion_attempted=True,
                    ingestion_succeeded=usable,
                    received_records=batch.received,
                    accepted_records=accepted,
                    rejected_records=rejected,
                    updated_records=updated,
                    duplicate_records=duplicates,
                )
                self._commit(session)
        except TransactionCommitError:
            return self._record_failure(
                adapter,
                started,
                category=SourceErrorCategory.unknown,
                detail="ingestion transaction could not be committed",
                received=batch.received,
                rejected=rejected,
                rejection_details=rejected_details,
            )
        except Exception:
            return self._record_failure(
                adapter,
                started,
                category=SourceErrorCategory.unknown,
                detail="ingestion transaction failed",
                received=batch.received,
                rejected=rejected,
                rejection_details=rejected_details,
            )

        accepted = inserted + updated + duplicates
        if accepted and rejected:
            status = "partial"
        elif accepted or batch.received == 0:
            status = "succeeded"
        else:
            status = "failed"

        failure_category = (
            SourceErrorCategory.unknown
            if storage_error
            else SourceErrorCategory.invalid_response
        )
        return ProviderRunSummary(
            provider_id=adapter.provider_id,
            status=status,
            received=batch.received,
            accepted=accepted,
            rejected=rejected,
            inserted=inserted,
            updated=updated,
            duplicates=duplicates,
            error_category=(
                None if status != "failed" else failure_category.value
            ),
            error_detail=(
                None
                if status != "failed"
                else _first_detail(rejected_details, "no valid provider records")
            ),
            started_at=started,
            finished_at=self._now(),
        )

    def _persist_record(
        self,
        session,
        event: NormalizedEvent,
        metadata: ProviderMetadata,
        retrieved_at: datetime,
    ):
        """Persist one record inside a savepoint.

        A unique-constraint conflict means a concurrent run inserted the same
        ``(source_id, external_event_id)`` first. The savepoint is rolled back
        and the upsert is retried once so the concurrent row is treated as an
        idempotent duplicate rather than a rejection.
        """

        try:
            with session.begin_nested():
                return _persist_event(
                    session,
                    event,
                    metadata,
                    retrieved_at,
                    self._now(),
                )
        except IntegrityError:
            with session.begin_nested():
                return _persist_event(
                    session,
                    event,
                    metadata,
                    retrieved_at,
                    self._now(),
                )

    def _fallback_persist_items(
        self,
        session,
        items: Sequence[tuple[NormalizedEvent, EventCreate]],
        metadata: ProviderMetadata,
        retrieved_at: datetime,
    ) -> tuple[int, int, int, int, list[object], bool]:
        inserted = 0
        updated = 0
        duplicates = 0
        rejected = 0
        details: list[object] = []
        storage_error = False
        for event, _ in items:
            try:
                outcome = self._persist_record(
                    session,
                    event,
                    metadata,
                    retrieved_at,
                )
            except SQLAlchemyError:
                storage_error = True
                rejected += 1
                details.append(_rejection(event, "record could not be persisted"))
            except Exception:
                rejected += 1
                details.append(_rejection(event, "record could not be persisted"))
            else:
                if outcome.created:
                    inserted += 1
                elif outcome.updated:
                    updated += 1
                else:
                    duplicates += 1
        return inserted, updated, duplicates, rejected, details, storage_error

    def _persist_batch_fast(
        self,
        session,
        events: Sequence[NormalizedEvent],
        *,
        source_model: DataSourceModel,
        metadata: ProviderMetadata,
        retrieved_at: datetime,
    ) -> tuple[int, int, int, int, list[object], bool]:
        """Batch-prefetch existing rows and dedupe candidates to avoid N+1 RTTs."""

        moment = self._now()
        inserted = 0
        updated = 0
        duplicates = 0
        rejected = 0
        rejected_details: list[object] = []
        storage_error = False

        valid_items: list[tuple[NormalizedEvent, EventCreate]] = []
        for event in events:
            try:
                payload = _build_event_payload(event, metadata, retrieved_at)
            except Exception:
                rejected += 1
                rejected_details.append(_rejection(event, "record could not be persisted"))
                continue
            valid_items.append((event, payload))

        if not valid_items:
            return 0, 0, 0, rejected, rejected_details, False

        existing_map: dict[str, tuple[EventSourceRecordModel, DisasterEventModel]] = {}
        ext_ids = [payload.source.external_event_id for _, payload in valid_items]
        for start_idx in range(0, len(ext_ids), 500):
            chunk_ids = ext_ids[start_idx : start_idx + 500]
            rows = session.execute(
                select(EventSourceRecordModel, DisasterEventModel)
                .join(
                    DisasterEventModel,
                    DisasterEventModel.id == EventSourceRecordModel.event_id,
                )
                .where(
                    EventSourceRecordModel.source_id == metadata.provider_id,
                    EventSourceRecordModel.external_event_id.in_(chunk_ids),
                )
            ).all()
            for record_row, event_row in rows:
                existing_map[record_row.external_event_id] = (record_row, event_row)

        fast_touch_ids: list[str] = []
        existing_updates: list[
            tuple[NormalizedEvent, EventCreate, EventSourceRecordModel, DisasterEventModel]
        ] = []
        new_items: list[tuple[NormalizedEvent, EventCreate]] = []

        for event, payload in valid_items:
            pair = existing_map.get(payload.source.external_event_id)
            if pair is None:
                new_items.append((event, payload))
                continue
            rec, evt = pair
            same_hash = (
                payload.source.raw_payload_hash is not None
                and rec.raw_payload_hash is not None
                and payload.source.raw_payload_hash == rec.raw_payload_hash
            )
            same_links = (
                (payload.source.source_url is None or payload.source.source_url == rec.source_url)
                and (
                    payload.source.raw_reference is None
                    or payload.source.raw_reference == rec.raw_reference
                )
            )
            if same_hash and same_links:
                fast_touch_ids.append(rec.id)
            else:
                existing_updates.append((event, payload, rec, evt))

        if fast_touch_ids:
            for start_idx in range(0, len(fast_touch_ids), 500):
                chunk_record_ids = fast_touch_ids[start_idx : start_idx + 500]
                session.execute(
                    update(EventSourceRecordModel)
                    .where(EventSourceRecordModel.id.in_(chunk_record_ids))
                    .values(retrieved_at=retrieved_at, ingested_at=moment)
                    .execution_options(synchronize_session=False)
                )
            duplicates += len(fast_touch_ids)

        for start_idx in range(0, len(existing_updates), 100):
            chunk = existing_updates[start_idx : start_idx + 100]
            chunk_updated = 0
            chunk_dupes = 0
            try:
                with session.begin_nested():
                    for _, payload, rec, evt in chunk:
                        if apply_existing_event_update(rec, evt, payload, moment):
                            chunk_updated += 1
                        else:
                            chunk_dupes += 1
                    session.flush()
            except SQLAlchemyError:
                (
                    fb_ins,
                    fb_upd,
                    fb_dup,
                    fb_rej,
                    fb_det,
                    fb_err,
                ) = self._fallback_persist_items(
                    session,
                    [(event, payload) for event, payload, _, _ in chunk],
                    metadata,
                    retrieved_at,
                )
                inserted += fb_ins
                updated += fb_upd
                duplicates += fb_dup
                rejected += fb_rej
                rejected_details.extend(fb_det)
                storage_error = storage_error or fb_err
            else:
                updated += chunk_updated
                duplicates += chunk_dupes

        if new_items:
            comparable = [
                payload
                for _, payload in new_items
                if (
                    payload.occurrence_at is not None
                    and payload.latitude is not None
                    and payload.longitude is not None
                )
            ]
            duplicate_pool = None
            if comparable:
                occ_times = [ensure_utc(payload.occurrence_at) for payload in comparable]
                duplicate_pool = load_duplicate_candidate_pool(
                    session,
                    hazard_categories={payload.hazard for payload in comparable},
                    window_start=min(occ_times) - DUPLICATE_MAX_TIME_DELTA,
                    window_end=max(occ_times) + DUPLICATE_MAX_TIME_DELTA,
                    exclude_source_id=metadata.provider_id,
                )

            for start_idx in range(0, len(new_items), 100):
                chunk = new_items[start_idx : start_idx + 100]
                try:
                    with session.begin_nested():
                        event_models = []
                        record_models = []
                        for _, payload in chunk:
                            event_model, record_model = build_new_event_models(
                                payload,
                                source=source_model,
                                moment=moment,
                                duplicate_pool=duplicate_pool,
                            )
                            event_models.append(event_model)
                            record_models.append(record_model)
                        session.add_all(event_models)
                        session.add_all(record_models)
                        session.flush()
                except SQLAlchemyError:
                    (
                        fb_ins,
                        fb_upd,
                        fb_dup,
                        fb_rej,
                        fb_det,
                        fb_err,
                    ) = self._fallback_persist_items(
                        session,
                        chunk,
                        metadata,
                        retrieved_at,
                    )
                    inserted += fb_ins
                    updated += fb_upd
                    duplicates += fb_dup
                    rejected += fb_rej
                    rejected_details.extend(fb_det)
                    storage_error = storage_error or fb_err
                else:
                    inserted += len(chunk)

        return inserted, updated, duplicates, rejected, rejected_details, storage_error

    def _record_failure(
        self,
        adapter: ProviderAdapter,
        started: datetime,
        *,
        category: SourceErrorCategory,
        detail: str,
        received: int = 0,
        rejected: int = 0,
        rejection_details: list[object] | None = None,
    ) -> ProviderRunSummary:
        try:
            with self._database.transaction() as session:
                _ensure_source(session, adapter.metadata)
                record_sync_attempt(
                    session,
                    adapter.provider_id,
                    succeeded=False,
                    attempted_at=started,
                    error_category=category,
                    ingestion_attempted=True,
                    ingestion_succeeded=False,
                    received_records=received,
                    accepted_records=0,
                    rejected_records=rejected,
                    updated_records=0,
                    duplicate_records=0,
                )
        except Exception:
            # Health recording must not turn one provider failure into a crash
            # that prevents the remaining providers from running.
            pass

        if rejection_details:
            detail = _first_detail(rejection_details, detail)

        return ProviderRunSummary(
            provider_id=adapter.provider_id,
            status="failed",
            received=received,
            accepted=0,
            rejected=rejected,
            inserted=0,
            updated=0,
            duplicates=0,
            error_category=category.value,
            error_detail=detail[:200],
            started_at=started,
            finished_at=self._now(),
        )


def _ensure_source(session, metadata: ProviderMetadata) -> DataSourceModel:
    """Create the registry row or refresh its code-owned descriptive metadata.

    Health fields and the operator's ``enabled`` choice are never overwritten.
    """

    existing = session.get(DataSourceModel, metadata.provider_id)
    if existing is None:
        payload = SourceCreate(
            id=metadata.provider_id,
            name=metadata.name,
            category=metadata.category,
            documentation_url=metadata.documentation_url,
            data_format=metadata.data_format,
            geographic_coverage=metadata.geographic_coverage,
            supported_hazards=list(metadata.supported_hazards),
            authentication=SourceAuthentication(
                required=metadata.authentication_required,
                note=metadata.authentication_note,
            ),
            attribution=metadata.attribution,
            license_url=metadata.license_url,
            enabled=metadata.enabled,
            expected_update_interval_minutes=metadata.expected_update_interval_minutes,
        )
        try:
            return create_source(session, payload)
        except ValueError:
            existing = session.get(DataSourceModel, metadata.provider_id)
            if existing is None:
                raise

    existing.name = metadata.name
    existing.category = metadata.category
    existing.documentation_url = metadata.documentation_url
    existing.data_format = metadata.data_format
    existing.geographic_coverage = metadata.geographic_coverage
    existing.supported_hazards = list(metadata.supported_hazards)
    existing.authentication_required = metadata.authentication_required
    existing.authentication_note = metadata.authentication_note
    existing.attribution = metadata.attribution
    existing.license_url = metadata.license_url
    existing.expected_update_interval_minutes = (
        metadata.expected_update_interval_minutes
    )
    return existing


def _build_event_payload(
    event: NormalizedEvent,
    metadata: ProviderMetadata,
    retrieved_at: datetime,
) -> EventCreate:
    source = SourceRecordInput(
        source_id=metadata.provider_id,
        external_event_id=event.external_event_id,
        source_url=event.source_url,
        source_severity=event.source_severity,
        source_status=event.source_status,
        retrieved_at=retrieved_at,
        source_updated_at=event.source_updated_at,
        attribution=metadata.attribution,
        raw_reference=event.raw_reference,
        raw_payload_hash=_event_hash(event),
        attributes=event.attributes or None,
    )
    return EventCreate(
        hazard=event.hazard,
        title=event.title,
        description=event.description,
        location_label=event.location_label,
        latitude=event.latitude,
        longitude=event.longitude,
        geometry=event.geometry,
        occurrence_at=event.occurrence_at,
        last_updated_at=event.source_updated_at or retrieved_at,
        source=source,
    )


def _persist_event(
    session,
    event: NormalizedEvent,
    metadata: ProviderMetadata,
    retrieved_at: datetime,
    now: datetime,
):
    payload = _build_event_payload(event, metadata, retrieved_at)
    return upsert_event(session, payload, now=now)


_DEFAULT_PERSIST_EVENT = _persist_event
_DEFAULT_UPSERT_EVENT = upsert_event


def _event_hash(event: NormalizedEvent) -> str:
    return content_hash(
        {
            "external_event_id": event.external_event_id,
            "hazard": event.hazard,
            "title": event.title,
            "description": event.description,
            "location_label": event.location_label,
            "latitude": event.latitude,
            "longitude": event.longitude,
            "geometry": event.geometry,
            "occurrence_at": (
                event.occurrence_at.isoformat() if event.occurrence_at else None
            ),
            "source_updated_at": (
                event.source_updated_at.isoformat()
                if event.source_updated_at
                else None
            ),
            "source_severity": event.source_severity,
            "source_status": event.source_status,
            "attributes": dict(sorted(event.attributes.items())),
        }
    )


def _rejection(event: NormalizedEvent, detail: str):
    from app.ingestion.models import RejectedRecord

    return RejectedRecord(
        external_event_id=event.external_event_id,
        category="invalid_event",
        detail=detail,
    )


def _first_detail(values: list[object], fallback: str) -> str:
    for value in values:
        detail = getattr(value, "detail", None)
        if isinstance(detail, str) and detail:
            return detail
    return fallback


def summary_json(summaries: Iterable[ProviderRunSummary]) -> str:
    return json.dumps(
        [summary.as_dict() for summary in summaries],
        indent=2,
        sort_keys=True,
    )
