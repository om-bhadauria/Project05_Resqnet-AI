"""Isolated PostgreSQL 18 integration tests for deduplication, ingestion, leases, and recovery.

Unlike SQLite, PostgreSQL rejects ``SELECT DISTINCT`` over ORM entities that
include a ``json`` column (``disaster_events.geometry``) and returns
``rowcount == -1`` for ``INSERT ... ON CONFLICT DO NOTHING``. This suite spins
up a disposable local PostgreSQL 18 instance (zero production DB contact) to
verify all repaired SQL queries, savepoint isolation, 200-event ingestion,
heartbeat fencing, and orphan recovery end-to-end.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import socket
import subprocess
import threading

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError, ProgrammingError

from app.core.database import Database
from app.core.models import Base, DataSourceModel, DisasterEventModel, EventSourceRecordModel
from app.events.dedupe import find_duplicate_candidates
from app.events.repository import upsert_event
from app.events.schemas import EventCreate, SourceRecordInput
from app.ingestion.http import HttpResponse
from app.ingestion.providers.eonet import EonetAdapter
from app.ingestion.providers.gdacs import GdacsAdapter
from app.ingestion.providers.usgs import UsgsAdapter
from app.ingestion.recovery import RecoveryOutcome, RefreshJobRecovery
from app.ingestion.refresh import RefreshService
from app.ingestion.service import IngestionService, ProviderRunSummary
from app.sources.schemas import SourceErrorCategory
from tests.phase1b_support import FakeHttpClient, eonet_document, eonet_event, http_response, usgs_collection, usgs_feature


NOW = datetime(2026, 12, 3, 6, 30, tzinfo=timezone.utc)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def pg_database_url(tmp_path_factory: pytest.TempPathFactory):
    if shutil.which("initdb") is None or shutil.which("pg_ctl") is None:
        pytest.skip("PostgreSQL initdb/pg_ctl binaries are required for PostgreSQL tests.")

    root = tmp_path_factory.mktemp("pg18_cluster")
    pgdata = root / "pgdata"
    port = _free_port()

    init = subprocess.run(
        ["initdb", "-D", str(pgdata), "-U", "postgres", "-A", "trust", "--encoding=UTF8", "--no-locale"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    assert init.returncode == 0, f"initdb failed: {init.stderr}"

    start = subprocess.run(
        [
            "pg_ctl",
            "-D",
            str(pgdata),
            "-l",
            str(root / "postgres.log"),
            "-o",
            f"-h 127.0.0.1 -p {port} -F",
            "start",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    assert start.returncode == 0, "pg_ctl start failed"

    url = f"postgresql+psycopg://postgres@127.0.0.1:{port}/postgres"
    try:
        yield url
    finally:
        subprocess.run(
            ["pg_ctl", "-D", str(pgdata), "stop", "-m", "immediate"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


@pytest.fixture
def pg_db(pg_database_url: str) -> Database:
    db = Database(pg_database_url)
    Base.metadata.drop_all(db.engine)
    Base.metadata.create_all(db.engine)
    try:
        yield db
    finally:
        Base.metadata.drop_all(db.engine)
        db.engine.dispose()


def test_postgresql_json_distinct_reproduction_and_exists_dedupe_fix(pg_db: Database) -> None:
    with pg_db.transaction() as session:
        session.add_all(
            [
                DataSourceModel(
                    id="gdacs",
                    name="GDACS",
                    category="official_agency",
                    supported_hazards=["flood"],
                    enabled=True,
                ),
                DataSourceModel(
                    id="eonet",
                    name="NASA EONET",
                    category="official_agency",
                    supported_hazards=["flood"],
                    enabled=True,
                ),
                DataSourceModel(
                    id="usgs",
                    name="USGS",
                    category="official_agency",
                    supported_hazards=["earthquake"],
                    enabled=True,
                ),
            ]
        )
        session.flush()
        created = upsert_event(
            session,
            EventCreate(
                hazard="flood",
                title="Flood in River Basin",
                latitude=12.97,
                longitude=77.59,
                geometry={"type": "Point", "coordinates": [77.59, 12.97]},
                occurrence_at=NOW,
                last_updated_at=NOW,
                source=SourceRecordInput(
                    source_id="gdacs",
                    external_event_id="FL1",
                    retrieved_at=NOW,
                ),
            ),
            now=NOW,
        )
        # Add a second source record referencing the same event to test multi-source join fanout.
        session.add(
            EventSourceRecordModel(
                event_id=created.event.id,
                source_id="usgs",
                external_event_id="USGS-LINK-1",
                retrieved_at=NOW,
                ingested_at=NOW,
                is_primary=False,
            )
        )
        session.flush()

    with pg_db.session() as session:
        # 1. Confirm the legacy SELECT DISTINCT query still fails on PostgreSQL json columns.
        with pytest.raises(ProgrammingError, match="could not identify an equality operator for type json"):
            session.scalars(
                select(DisasterEventModel)
                .join(EventSourceRecordModel, EventSourceRecordModel.event_id == DisasterEventModel.id)
                .where(
                    DisasterEventModel.hazard_category == "flood",
                    EventSourceRecordModel.source_id != "eonet",
                )
                .distinct()
            ).all()
        session.rollback()

        # 2. Confirm repaired find_duplicate_candidates succeeds and returns the match once.
        candidates = find_duplicate_candidates(
            session,
            hazard_category="flood",
            occurrence_at=NOW + timedelta(minutes=20),
            latitude=12.98,
            longitude=77.60,
            source_id="eonet",
        )
        assert [c.event_id for c in candidates] == [str(created.event.id)]

        # 3. Same provider never matches itself when no other non-matching source qualifies.
        same_only = find_duplicate_candidates(
            session,
            hazard_category="flood",
            occurrence_at=NOW,
            latitude=12.97,
            longitude=77.59,
            source_id="gdacs",
        )
        # Event also has a usgs source record, so it matches once (not twice).
        assert [c.event_id for c in same_only] == [str(created.event.id)]


def test_postgresql_end_to_end_refresh_200_eonet_100_usgs_gdacs_html_and_idempotency(
    pg_db: Database,
) -> None:
    from tests.phase1b_support import iso_timestamp

    gdacs_url = "https://provider.test/gdacs"
    eonet_url = "https://provider.test/eonet"
    usgs_url = "https://provider.test/usgs"

    eonet_items = [
        eonet_event(
            event_id=f"EONET_{idx}",
            title=f"Wildfire #{idx}",
            geometry=[
                {
                    "date": iso_timestamp(NOW - timedelta(minutes=idx % 60)),
                    "type": "Point",
                    "coordinates": [20.0 + (idx // 40) * 0.5, 10.0 + (idx % 40) * 0.5],
                }
            ],
        )
        for idx in range(200)
    ]
    usgs_items = [
        usgs_feature(
            event_id=f"us_pg_{idx}",
            place=f"10 km N of PG Quake #{idx}",
            coordinates=[-20.0 - (idx // 20) * 0.5, -10.0 - (idx % 20) * 0.5, 10.0],
        )
        for idx in range(100)
    ]
    html_interstitial = (
        "<!DOCTYPE html>\r\n<html><head><meta http-equiv='Pragma' content='no-cache'/>"
        "<script>function LL(){}</script></head><body>Blocked</body></html>"
    )

    def make_ingestion() -> IngestionService:
        return IngestionService(
            pg_db,
            http_client=FakeHttpClient(
                {
                    gdacs_url: HttpResponse(
                        url=gdacs_url,
                        status_code=200,
                        content=html_interstitial.encode("utf-8"),
                        headers={"content-type": "text/html"},
                        retrieved_at=NOW,
                    ),
                    eonet_url: http_response(eonet_document(eonet_items), url=eonet_url),
                    usgs_url: http_response(usgs_collection(usgs_items), url=usgs_url),
                }
            ),
            adapters=(
                GdacsAdapter(feed_url=gdacs_url),
                EonetAdapter(feed_url=eonet_url),
                UsgsAdapter(feed_url=usgs_url),
            ),
            now_factory=lambda: NOW,
        )

    service = RefreshService(
        pg_db,
        ingestion_factory=make_ingestion,
        provider_ids=("gdacs", "eonet", "usgs"),
        cooldown_seconds=0,
    )
    try:
        service.register_providers()
        job = service.start()
        service._executor.shutdown(wait=True)

        result = service.get(job["id"])
        assert result["status"] == "partial"
        by_provider = {p["provider_id"]: p for p in result["providers"]}
        assert by_provider["gdacs"]["status"] == "failed"
        assert by_provider["gdacs"]["error_category"] == "unavailable"
        assert "<script>" not in (by_provider["gdacs"]["error_detail"] or "")
        assert by_provider["eonet"]["status"] == "succeeded"
        assert by_provider["eonet"]["inserted"] == 200
        assert by_provider["eonet"]["rejected"] == 0
        assert by_provider["usgs"]["status"] == "succeeded"
        assert by_provider["usgs"]["inserted"] == 100
        assert by_provider["usgs"]["rejected"] == 0

        # Verify database state and idempotent second run.
        second = make_ingestion().run("eonet")
        assert second.status == "succeeded"
        assert second.duplicates == 200
        assert second.inserted == 0

        with pg_db.session() as session:
            assert session.scalar(select(func.count()).select_from(DisasterEventModel)) == 300
            assert session.scalar(select(func.count()).select_from(EventSourceRecordModel)) == 300
            assert session.get(DataSourceModel, "gdacs").last_successful_ingestion_at is None
            assert session.get(DataSourceModel, "eonet").last_successful_ingestion_at is not None
            assert session.get(DataSourceModel, "usgs").last_successful_ingestion_at is not None
    finally:
        service.close()


def test_postgresql_savepoint_error_isolation_classifies_storage_failure(
    pg_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.ingestion.service as service_mod

    eonet_url = "https://provider.test/eonet"
    ingestion = IngestionService(
        pg_db,
        http_client=FakeHttpClient(
            {
                eonet_url: http_response(
                    eonet_document([eonet_event(event_id="E1"), eonet_event(event_id="E2")]),
                    url=eonet_url,
                )
            }
        ),
        adapters=(EonetAdapter(feed_url=eonet_url),),
        now_factory=lambda: NOW,
    )
    ingestion.register_providers()

    def failing_upsert(*_args, **_kwargs):
        raise OperationalError("SELECT", {}, Exception("simulated pg error"))

    monkeypatch.setattr(service_mod, "upsert_event", failing_upsert)
    summary = ingestion.run("eonet")

    assert summary.status == "failed"
    assert summary.rejected == 2
    assert summary.accepted == 0
    assert summary.error_category == SourceErrorCategory.unknown.value
    with pg_db.session() as session:
        # Outer transaction committed cleanly despite rolled-back savepoints.
        src = session.get(DataSourceModel, "eonet")
        assert src is not None
        assert src.last_rejected_records == 2
        assert src.last_error_category == SourceErrorCategory.unknown.value


def test_postgresql_worker_heartbeat_keeps_lease_alive_and_recovery_clears_orphans(
    pg_db: Database,
) -> None:
    entered = threading.Event()
    proceed = threading.Event()

    class SlowPgIngestion:
        def run(self, provider_id: str) -> ProviderRunSummary:
            now = datetime.now(timezone.utc)
            if provider_id == "usgs":
                entered.set()
                assert proceed.wait(timeout=5.0)
            return ProviderRunSummary(
                provider_id=provider_id,
                status="succeeded",
                received=1,
                accepted=1,
                rejected=0,
                inserted=1,
                updated=0,
                duplicates=0,
                error_category=None,
                error_detail=None,
                started_at=now,
                finished_at=datetime.now(timezone.utc),
            )

    service = RefreshService(
        pg_db,
        ingestion_factory=lambda: SlowPgIngestion(),  # type: ignore[return-value]
        provider_ids=("usgs",),
        cooldown_seconds=0,
        liveness_ttl_seconds=1,
        heartbeat_interval_seconds=0.15,
    )
    try:
        job = service.start()
        assert entered.wait(timeout=5.0)
        # Sleep longer than 1s lease TTL while heartbeat is active.
        threading.Event().wait(1.3)
        proceed.set()
        service._executor.shutdown(wait=True)

        assert service.get(job["id"])["status"] == "succeeded"

        # Verify PostgreSQL orphan recovery path cleanly handles an old abandoned job.
        with pg_db.transaction() as session:
            from app.core.models import RefreshJobModel, SchedulerLeaseModel

            old_time = datetime.now(timezone.utc) - timedelta(seconds=300)
            session.add(
                RefreshJobModel(
                    id="00000000-0000-4000-8000-000000000099",
                    status="running",
                    trigger="manual",
                    owner_kind="manual",
                    owner_id="dead-pg-owner",
                    owner_epoch=1,
                    scheduler_epoch=None,
                    requested_providers=["usgs"],
                    providers=[
                        {
                            "provider_id": "usgs",
                            "status": "running",
                            "received": 0,
                            "accepted": 0,
                            "rejected": 0,
                            "inserted": 0,
                            "updated": 0,
                            "duplicates": 0,
                            "error_category": None,
                            "error_detail": None,
                            "started_at": "2026-12-03T06:00:00Z",
                            "finished_at": None,
                        }
                    ],
                    totals={"providers_total": 1, "providers_completed": 0, "providers_succeeded": 0, "providers_failed": 0, "received": 0, "accepted": 0, "rejected": 0, "inserted": 0, "updated": 0, "duplicates": 0},
                    active_key="global",
                    heartbeat_at=old_time,
                    requested_at=old_time,
                    started_at=old_time,
                    created_at=old_time,
                    updated_at=old_time,
                )
            )
            session.add(
                SchedulerLeaseModel(
                    name="instance:dead-pg-owner",
                    owner_id="dead-pg-owner",
                    acquired_at=old_time,
                    heartbeat_at=old_time,
                    expires_at=old_time + timedelta(seconds=90),
                    version=1,
                )
            )

        assert service.recover_interrupted() == 1
        assert service.recover_interrupted() == 0
        recovered = service.get("00000000-0000-4000-8000-000000000099")
        assert recovered["status"] == "interrupted"
        assert recovered["providers"][0]["status"] == "failed"
    finally:
        proceed.set()
        service.close()
