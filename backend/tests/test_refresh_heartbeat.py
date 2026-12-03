"""Deterministic tests for manual-worker lease heartbeats and orphan recovery."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import threading

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.core.database import Database
from app.core.models import Base, RefreshJobModel
from app.core.timeutil import ensure_utc
from app.ingestion.leasing import JobFence, JobKind, LeaseStore, WriteAuthority, instance_lease_name
from app.ingestion.refresh import (
    RefreshConflictError,
    RefreshExecution,
    RefreshJobStore,
    RefreshService,
)
from app.ingestion.service import IngestionService, ProviderRunSummary
from app.sources.schemas import SourceErrorCategory
from tests.ingestion_reliability_support import build_service
from tests.phase1b_support import FakeHttpClient, eonet_document, eonet_event, gdacs_item, gdacs_rss, http_response, usgs_collection, usgs_feature
from tests.test_refresh_phase1c2 import Clock, RecordingExecutor


@pytest.fixture
def database(tmp_path: Path) -> Database:
    db = Database("sqlite:///" + (tmp_path / "heartbeat.db").as_posix())
    Base.metadata.create_all(db.engine)
    try:
        yield db
    finally:
        db.engine.dispose()


def _wall_summary(provider_id: str, started: datetime, finished: datetime) -> ProviderRunSummary:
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
        started_at=started,
        finished_at=finished,
    )


def test_long_running_provider_renews_lease_and_finishes_cleanly(database: Database) -> None:
    entered = threading.Event()
    proceed = threading.Event()

    class SlowIngestion:
        def run(self, provider_id: str) -> ProviderRunSummary:
            now = datetime.now(timezone.utc)
            if provider_id == "gdacs":
                entered.set()
                assert proceed.wait(timeout=5.0)
            return _wall_summary(provider_id, now, datetime.now(timezone.utc))

    # Use liveness_ttl_seconds=3 on SQLite (1s CURRENT_TIMESTAMP precision).
    service = RefreshService(
        database,
        ingestion_factory=lambda: SlowIngestion(),  # type: ignore[return-value]
        provider_ids=("gdacs", "usgs"),
        cooldown_seconds=0,
        liveness_ttl_seconds=3,
        heartbeat_interval_seconds=0.05,
    )
    try:
        job = service.start()
        assert entered.wait(timeout=5.0)

        lease_name = instance_lease_name(service._store.instance_id)
        initial_lease = service._store.leases.get(lease_name)
        assert initial_lease is not None

        # Wait past SQLite's 1-second timestamp tick so heartbeat renewal advances expires_at.
        deadline = datetime.now(timezone.utc) + timedelta(seconds=2.5)
        renewed = False
        while datetime.now(timezone.utc) < deadline:
            current_lease = service._store.leases.get(lease_name)
            if current_lease and current_lease.expires_at > initial_lease.expires_at:
                renewed = True
                break
            threading.Event().wait(0.05)
        assert renewed is True
        assert current_lease.version == initial_lease.version

        # Active worker with live lease must never be marked interrupted by recovery or status().
        assert service.recover_interrupted() == 0
        assert service.status()["active_job"]["id"] == job["id"]

        proceed.set()
        service._executor.shutdown(wait=True)

        finished = service.get(job["id"])
        assert finished["status"] == "succeeded"
        assert [p["provider_id"] for p in finished["providers"]] == ["gdacs", "usgs"]
        assert all(p["status"] == "succeeded" for p in finished["providers"])
        assert not any(t.name.startswith("resqnet-heartbeat-") for t in threading.enumerate())
    finally:
        proceed.set()
        service.close()


def test_stale_worker_cannot_renew_after_epoch_transfer(database: Database) -> None:
    entered = threading.Event()
    proceed = threading.Event()
    ran: list[str] = []

    class ContestedIngestion:
        def run(self, provider_id: str) -> ProviderRunSummary:
            ran.append(provider_id)
            if provider_id == "gdacs":
                entered.set()
                assert proceed.wait(timeout=5.0)
            now = datetime.now(timezone.utc)
            return _wall_summary(provider_id, now, now)

    service = RefreshService(
        database,
        ingestion_factory=lambda: ContestedIngestion(),  # type: ignore[return-value]
        provider_ids=("gdacs", "usgs"),
        cooldown_seconds=0,
        liveness_ttl_seconds=1,
        heartbeat_interval_seconds=0.05,
    )
    try:
        job = service.start()
        assert entered.wait(timeout=5.0)

        # Simulate ownership transfer: release old lease and acquire a higher epoch.
        lease_name = instance_lease_name(service._store.instance_id)
        lease = service._store.leases.get(lease_name)
        assert lease is not None
        assert service._store.leases.release(lease_name, service._store.instance_id, version=lease.version)
        new_lease = service._store.leases.acquire(lease_name, "replacement-instance", ttl_seconds=90)
        assert new_lease is not None and new_lease.version == lease.version + 1

        # Stale worker's beat_liveness must return False and leave new lease untouched.
        stale_exec = RefreshExecution(
            job_id=job["id"],
            fence=JobFence.manual(owner_id=service._store.instance_id, owner_epoch=lease.version),
            authority=WriteAuthority.manual(instance_id=service._store.instance_id, liveness_epoch=lease.version),
        )
        assert service._store.beat_liveness(stale_exec) is False
        assert service._store.leases.get(lease_name) == new_lease

        proceed.set()
        service._executor.shutdown(wait=True)

        # Worker fenced out before running usgs; job not marked succeeded.
        assert ran == ["gdacs"]
        row = service.get(job["id"])
        assert row["status"] != "succeeded"
        assert row["providers"][1]["status"] == "pending"
        assert not any(t.name.startswith("resqnet-heartbeat-") for t in threading.enumerate())
    finally:
        proceed.set()
        service.close()


def test_heartbeat_failure_fences_worker_safely_and_stops_thread(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered = threading.Event()
    proceed = threading.Event()
    ran: list[str] = []

    class FailingHeartbeatIngestion:
        def run(self, provider_id: str) -> ProviderRunSummary:
            ran.append(provider_id)
            if provider_id == "gdacs":
                entered.set()
                assert proceed.wait(timeout=5.0)
            now = datetime.now(timezone.utc)
            return _wall_summary(provider_id, now, now)

    service = RefreshService(
        database,
        ingestion_factory=lambda: FailingHeartbeatIngestion(),  # type: ignore[return-value]
        provider_ids=("gdacs", "usgs"),
        cooldown_seconds=0,
        liveness_ttl_seconds=1,
        heartbeat_interval_seconds=0.04,
    )

    def broken_beat(_execution):
        raise OperationalError("heartbeat write", {}, Exception("simulated lock error"))

    monkeypatch.setattr(service._store, "beat_liveness", broken_beat)
    try:
        job = service.start()
        assert entered.wait(timeout=5.0)
        # Allow heartbeat thread one tick to encounter failure and set fence_lost.
        threading.Event().wait(0.12)
        proceed.set()
        service._executor.shutdown(wait=True)

        assert ran == ["gdacs"]
        assert service.get(job["id"])["status"] != "succeeded"
        assert not any(t.name.startswith("resqnet-heartbeat-") for t in threading.enumerate())
    finally:
        proceed.set()
        service.close()


def test_worker_exception_outside_provider_run_cleans_up_heartbeat_and_fails_job(
    database: Database,
) -> None:
    class CrashingService(RefreshService):
        pass

    service = CrashingService(
        database,
        ingestion_factory=lambda: build_service(database, gdacs=gdacs_rss([])),
        provider_ids=("gdacs", "usgs"),
        cooldown_seconds=0,
        liveness_ttl_seconds=5,
        heartbeat_interval_seconds=0.04,
    )

    def crash_mark(_execution, _provider_id):
        raise RuntimeError("boom in progress update")

    service._store.mark_provider_running = crash_mark  # type: ignore[method-assign]
    try:
        job = service.start()
        service._executor.shutdown(wait=True)

        finished = service.get(job["id"])
        assert finished["status"] == "failed"
        assert finished["error_detail"] == "unexpected refresh worker error"
        assert not any(t.name.startswith("resqnet-heartbeat-") for t in threading.enumerate())
    finally:
        service.close()


def test_status_and_start_recover_orphaned_job_after_grace_and_continue_providers(
    database: Database,
) -> None:
    clock = Clock()
    executor = RecordingExecutor()
    html_block = "<!DOCTYPE html><html><head><script>var a=1;</script></head></html>"

    def factory() -> IngestionService:
        return IngestionService(
            database,
            http_client=FakeHttpClient(
                {
                    "https://provider.test/gdacs": http_response(html_block, url="https://provider.test/gdacs"),
                    "https://provider.test/eonet": http_response(
                        eonet_document([eonet_event()]), url="https://provider.test/eonet"
                    ),
                    "https://provider.test/usgs": http_response(
                        usgs_collection([usgs_feature()]), url="https://provider.test/usgs"
                    ),
                }
            ),
            now_factory=clock,
        )

    service = RefreshService(
        database,
        ingestion_factory=factory,
        provider_ids=("gdacs", "eonet", "usgs"),
        cooldown_seconds=0,
        now_factory=clock,
        lease_clock=clock,
        executor=executor,
    )
    # 1. Start and immediately advance past 180s grace + 90s lease TTL so the job is orphaned.
    orphaned = service.start()
    clock.advance(181)

    # Repeated status() calls recover the orphan cleanly and idempotently.
    status = service.status()
    assert status["active_job"] is None
    assert status["latest_job"]["id"] == orphaned["id"]
    assert status["latest_job"]["status"] == "interrupted"
    assert service.recover_interrupted() == 0

    # 2. A fresh orphaned job blocking start() is also swept before creating the new job.
    orphaned2 = service.start()
    clock.advance(181)
    fresh = service.start()
    assert fresh["id"] != orphaned2["id"]
    assert service.get(orphaned2["id"])["status"] == "interrupted"

    # Drop the unexecuted orphaned tasks from RecordingExecutor and run only the fresh job.
    executor.calls = [call for call in executor.calls if call[1][0].job_id == fresh["id"]]
    # Patch feed URLs on adapters for the fresh run via build_service-like adapters:
    from app.ingestion.providers.eonet import EonetAdapter
    from app.ingestion.providers.gdacs import GdacsAdapter
    from app.ingestion.providers.usgs import UsgsAdapter

    service._ingestion_factory = lambda: IngestionService(
        database,
        http_client=FakeHttpClient(
            {
                "https://provider.test/gdacs": http_response(html_block, url="https://provider.test/gdacs"),
                "https://provider.test/eonet": http_response(
                    eonet_document([eonet_event()]), url="https://provider.test/eonet"
                ),
                "https://provider.test/usgs": http_response(
                    usgs_collection([usgs_feature()]), url="https://provider.test/usgs"
                ),
            }
        ),
        adapters=[
            GdacsAdapter(feed_url="https://provider.test/gdacs"),
            EonetAdapter(feed_url="https://provider.test/eonet"),
            UsgsAdapter(feed_url="https://provider.test/usgs"),
        ],
        now_factory=clock,
    )
    executor.run_next()
    completed = service.get(fresh["id"])
    assert completed["status"] == "partial"
    by_provider = {p["provider_id"]: p for p in completed["providers"]}
    assert by_provider["gdacs"]["status"] == "failed"
    assert by_provider["gdacs"]["error_category"] == "unavailable"
    assert by_provider["eonet"]["status"] == "succeeded"
    assert by_provider["eonet"]["inserted"] == 1
    assert by_provider["usgs"]["status"] == "succeeded"
    assert by_provider["usgs"]["inserted"] == 1
