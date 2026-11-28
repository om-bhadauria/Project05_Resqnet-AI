"""Phase 3 storage infrastructure tests.

Everything runs against temporary directories and a mocked disk-capacity
function. No satellite imagery is downloaded, no Copernicus request is made,
and no real user data is touched. The fake download transport used by the API
tests produces in-memory bytes only.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
import sqlite3
import subprocess
import sys
import time
from typing import Iterable
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError

from app.core.config import GIB, Settings
from app.core.database import Database, SQLITE_BUSY_TIMEOUT_MS
from app.core.models import (
    AuditEventModel,
    Base,
    SatelliteProductModel,
)
from app.main import create_app
from app.satellite.retrieval import (
    DownloadSource,
    SatelliteRetrievalService,
    stored_storage_paths,
)
from app.storage.config import RetentionPolicy, StorageConfig, STORAGE_DIRECTORIES
from app.storage.downloads import DownloadManager, DownloadState
from app.storage.errors import (
    ChecksumMismatchError,
    DownloadInProgressError,
    DuplicateDownloadError,
    InsufficientVolumeSpaceError,
    ManifestError,
    ProductTooLargeError,
    QuotaExceededError,
    RetentionConfirmationError,
    StorageConfigurationError,
    StorageIntegrityError,
    StorageRootError,
    UnsafeStoragePathError,
    WorkspaceLimitExceededError,
)
from app.storage.instance import StorageInstanceLock
from app.storage.paths import product_relative_path, product_storage_key
from app.storage.retention import RetentionService
from app.storage.service import StorageService
from tests.conftest import settings_for
from tests.test_satellite_foundation import (
    DISCOVERY_WINDOW,
    StubCatalogProvider,
    create_aoi,
    discover,
    login,
    make_product,
    verifier_headers,
)


UTC = timezone.utc
MIB = 1024**2
PAYLOAD = (b"resqnet-sentinel-1-grd-storage-test-" * 64)[:2048]
PAYLOAD_SHA = hashlib.sha256(PAYLOAD).hexdigest()


def _service(
    tmp_path: Path,
    *,
    free: int = 1024 * MIB,
    quota: int = 10 * MIB,
    reserve: int = 1 * MIB,
    max_product: int = 5 * MIB,
    work_cap: int = 4 * MIB,
    layout: bool = True,
) -> StorageService:
    config = StorageConfig(
        enabled=True,
        root=tmp_path / "data",
        quota_bytes=quota,
        reserve_bytes=reserve,
        max_product_bytes=max_product,
        work_cap_bytes=work_cap,
        max_concurrent_downloads=1,
    ).validate()
    # Capacity validation requires quota + reserve to fit the volume total.
    # Tests still control free space independently to exercise the per-
    # allocation gates.
    volume_total = max(free + 1, quota + reserve)
    service = StorageService(
        config,
        disk_usage=lambda path: SimpleNamespace(
            total=volume_total, free=free, used=1
        ),
    )
    if layout:
        service.ensure_layout()
    return service


# 1. Configuration validation -------------------------------------------------


def test_storage_defaults_and_configuration_validation(tmp_path: Path) -> None:
    settings = settings_for(tmp_path / "settings.db")
    assert settings.storage_enabled is True
    assert settings.storage_quota_bytes == 20 * GIB
    assert settings.storage_reserve_bytes == 10 * GIB
    assert settings.storage_max_product_bytes == 3 * GIB
    assert settings.storage_work_cap_bytes == 12 * GIB
    assert settings.storage_max_concurrent_downloads == 1

    base = StorageConfig(
        enabled=True,
        root=tmp_path / "data",
        quota_bytes=10,
        reserve_bytes=1,
        max_product_bytes=5,
        work_cap_bytes=5,
    ).validate()

    with pytest.raises(StorageConfigurationError):
        replace(base, quota_bytes=0).validate()
    with pytest.raises(StorageConfigurationError):
        replace(base, root=Path("relative/path")).validate()
    with pytest.raises(StorageConfigurationError):
        replace(base, max_product_bytes=11).validate()
    with pytest.raises(StorageConfigurationError):
        replace(base, work_cap_bytes=11).validate()
    with pytest.raises(StorageConfigurationError):
        replace(base, max_concurrent_downloads=0).validate()
    with pytest.raises(StorageConfigurationError):
        replace(base, max_concurrent_downloads=2).validate()


def test_quota_and_reserve_must_fit_the_volume_capacity(tmp_path: Path) -> None:
    # The approved F: volume reports 42,949,668,864 bytes. The former
    # 30 GiB + 10 GiB allocation exceeded that by 4,096 bytes.
    f_volume_bytes = 40 * GIB - 4096
    config = StorageConfig(
        enabled=True,
        root=tmp_path / "data",
        quota_bytes=20 * GIB,
        reserve_bytes=10 * GIB,
        max_product_bytes=3 * GIB,
        work_cap_bytes=10 * GIB,
    ).validate()

    assert config.validate_capacity(f_volume_bytes) is config
    with pytest.raises(StorageConfigurationError, match="exceed the volume capacity"):
        replace(config, quota_bytes=30 * GIB).validate_capacity(f_volume_bytes)
    with pytest.raises(StorageConfigurationError, match="positive integer"):
        config.validate_capacity(0)


def test_service_rejects_quota_above_volume_and_reports_not_ready(
    tmp_path: Path,
) -> None:
    config = StorageConfig(
        enabled=True,
        root=tmp_path / "data",
        quota_bytes=10 * MIB,
        reserve_bytes=1 * MIB,
        max_product_bytes=5 * MIB,
        work_cap_bytes=4 * MIB,
    ).validate()
    service = StorageService(
        config,
        disk_usage=lambda path: SimpleNamespace(
            total=5 * MIB, free=4 * MIB, used=1
        ),
    )
    service.root.mkdir()

    with pytest.raises(StorageConfigurationError, match="exceed the volume capacity"):
        service.validate(require_directories=False)

    snapshot = service.snapshot()
    assert snapshot.ready is False
    assert snapshot.configuration_error is not None
    assert "exceed the volume capacity" in snapshot.configuration_error


# 2. Missing root -------------------------------------------------------------


def test_missing_storage_root_is_rejected(tmp_path: Path) -> None:
    config = StorageConfig(
        enabled=True,
        root=tmp_path / "missing",
        quota_bytes=10 * MIB,
        reserve_bytes=1,
        max_product_bytes=5 * MIB,
        work_cap_bytes=4 * MIB,
    ).validate()
    service = StorageService(config)
    with pytest.raises(StorageRootError):
        service.validate()
    with pytest.raises(StorageRootError):
        service.check_download(1024)
    snapshot = service.snapshot()
    assert snapshot.ready is False
    assert snapshot.root_exists is False


# 3-7. Capacity gates ---------------------------------------------------------


def test_insufficient_volume_free_space(tmp_path: Path) -> None:
    service = _service(tmp_path, free=1_000, quota=10 * MIB, reserve=0)
    with pytest.raises(InsufficientVolumeSpaceError):
        service.check_download(2_000)


def test_application_quota_is_enforced(tmp_path: Path) -> None:
    service = _service(tmp_path, free=1024 * MIB, quota=1_000, reserve=0, max_product=1_000, work_cap=1_000)
    (service.root / "raw" / "existing.bin").write_bytes(b"x" * 900)
    assert service.used_bytes() == 900
    with pytest.raises(QuotaExceededError):
        service.check_download(200)


def test_product_size_limit_is_enforced(tmp_path: Path) -> None:
    service = _service(
        tmp_path,
        free=1024 * MIB,
        quota=10_000,
        reserve=0,
        max_product=1_000,
        work_cap=10_000,
    )
    with pytest.raises(ProductTooLargeError):
        service.check_download(1_001)
    service.check_download(1_000)


def test_processing_workspace_limit_is_enforced(tmp_path: Path) -> None:
    service = _service(
        tmp_path,
        free=1024 * MIB,
        quota=10_000,
        reserve=0,
        max_product=10_000,
        work_cap=1_000,
    )
    with pytest.raises(WorkspaceLimitExceededError):
        service.check_workspace(1_001)
    service.check_workspace(1_000)


def test_minimum_free_space_reserve_is_enforced(tmp_path: Path) -> None:
    service = _service(
        tmp_path,
        free=1_000,
        quota=10_000,
        reserve=500,
        max_product=10_000,
        work_cap=10_000,
    )
    with pytest.raises(InsufficientVolumeSpaceError) as excinfo:
        service.check_download(600)
    assert excinfo.value.category == "insufficient_volume_space"
    # 600 bytes fit on the volume and inside the quota, but leave only 400
    # bytes of actual free space, below the 500-byte reserve.
    service.check_download(500)


# 8-9. Atomic writes and checksums -------------------------------------------


def test_atomic_write_and_sha256_verification(tmp_path: Path) -> None:
    service = _service(tmp_path)
    stored = service.store_stream(
        "raw/sentinel-1-grd/2026/S1A_TEST.zip",
        [PAYLOAD[:1000], PAYLOAD[1000:]],
        expected_sha256=PAYLOAD_SHA,
        expected_size=len(PAYLOAD),
    )
    assert stored.path.read_bytes() == PAYLOAD
    assert stored.sha256 == PAYLOAD_SHA
    assert service.sha256_file(stored.path) == PAYLOAD_SHA
    assert not list((service.root / "incoming").glob("*.part"))


def test_checksum_mismatch_quarantines_and_never_creates_target(tmp_path: Path) -> None:
    service = _service(tmp_path)
    bad_sha = "0" * 64
    with pytest.raises(ChecksumMismatchError):
        service.store_stream(
            "raw/sentinel-1-grd/2026/BAD.zip",
            [PAYLOAD],
            expected_sha256=bad_sha,
            expected_size=len(PAYLOAD),
        )
    assert not (service.root / "raw" / "sentinel-1-grd" / "2026" / "BAD.zip").exists()
    quarantined = list((service.root / "quarantine").glob("*.part"))
    assert len(quarantined) == 1
    assert quarantined[0].read_bytes() == PAYLOAD


def test_existing_target_is_never_overwritten(tmp_path: Path) -> None:
    service = _service(tmp_path)
    target = "raw/sentinel-1-grd/2026/DUP.zip"
    service.store_stream(
        target,
        [b"first"],
        expected_sha256=hashlib.sha256(b"first").hexdigest(),
        expected_size=5,
    )
    with pytest.raises(DuplicateDownloadError):
        service.store_stream(
            target,
            [b"second"],
            expected_sha256=hashlib.sha256(b"second").hexdigest(),
            expected_size=6,
        )
    assert (service.root / target).read_bytes() == b"first"


def test_stream_failure_leaves_no_target_or_temp_file(tmp_path: Path) -> None:
    service = _service(tmp_path)

    def broken() -> Iterable[bytes]:
        yield b"partial"
        raise ConnectionError("simulated interruption")

    with pytest.raises(ConnectionError):
        service.store_stream(
            "raw/sentinel-1-grd/2026/BROKEN.zip",
            broken(),
            expected_sha256=PAYLOAD_SHA,
            expected_size=len(PAYLOAD),
        )
    assert not (service.root / "raw" / "sentinel-1-grd" / "2026" / "BROKEN.zip").exists()
    assert not list((service.root / "incoming").glob("*.part"))


def test_path_escape_is_rejected(tmp_path: Path) -> None:
    service = _service(tmp_path)
    with pytest.raises(UnsafeStoragePathError):
        service.resolve("../outside.bin")
    with pytest.raises(UnsafeStoragePathError):
        service.store_stream(
            "../outside.bin",
            [PAYLOAD],
            expected_sha256=PAYLOAD_SHA,
            expected_size=len(PAYLOAD),
        )


# 10. Interrupted recovery ----------------------------------------------------


def test_partial_download_discovery_and_safe_discard(tmp_path: Path) -> None:
    service = _service(tmp_path)
    key = "S1A_PARTIAL"
    part = service.root / "incoming" / f"{key}.part"
    part.write_bytes(PAYLOAD[:500])
    service.write_partial_metadata(
        key,
        {
            "expected_sha256": PAYLOAD_SHA,
            "expected_size": len(PAYLOAD),
            "started_at": "2026-11-01T10:00:00Z",
        },
    )

    partials = service.scan_partials()
    assert len(partials) == 1
    assert partials[0].key == key
    assert partials[0].size_bytes == 500
    assert partials[0].expected_sha256 == PAYLOAD_SHA

    manager = DownloadManager(max_concurrent=1)
    manager.acquire(key)
    interrupted = manager.mark_interrupted(key, partial_bytes=500)
    assert interrupted.state is DownloadState.interrupted
    assert manager.acquire(key).state is DownloadState.pending
    manager.cancel(key)

    trash_path = service.discard_partial(f"incoming/{key}.part")
    assert not part.exists()
    assert (service.root / trash_path).read_bytes() == PAYLOAD[:500]
    assert not service.partial_metadata_path(key).exists()


def test_database_stale_download_is_recovered(tmp_path: Path, demo_password: str) -> None:
    with _phase3_client(tmp_path, demo_password) as (client, app, _transport, provider):
        verifier = verifier_headers(client, demo_password)
        product = _product(client, provider, verifier)
        with app.state.database.session() as session:
            row = session.get(SatelliteProductModel, product["id"])
            row.storage_status = "downloading"
            row.download_started_at = datetime.now(UTC) - timedelta(hours=2)
            session.commit()
        with app.state.database.transaction() as session:
            from app.satellite.retrieval import SatelliteRetrievalService

            retrieval = SatelliteRetrievalService(
                session,
                settings=app.state.settings,
                storage=app.state.storage_service,
                downloads=app.state.satellite_download_manager,
                transport=None,
            )
            assert retrieval.recover_interrupted_downloads() == 1
        with app.state.database.session() as session:
            row = session.get(SatelliteProductModel, product["id"])
            assert row.storage_status == "interrupted"
            assert row.download_error_category == "download_interrupted"


# 11-12. Duplicate and concurrency -------------------------------------------


def test_download_manager_serializes_and_deduplicates() -> None:
    manager = DownloadManager(max_concurrent=1)
    first = manager.acquire("A", total_bytes=100)
    assert first.state is DownloadState.pending
    with pytest.raises(DownloadInProgressError):
        manager.acquire("A")
    with pytest.raises(DownloadInProgressError):
        manager.acquire("B")
    manager.update("A", received_bytes=50, state=DownloadState.downloading)
    assert manager.get("A").progress_percent == 50
    manager.finish("A")
    second = manager.acquire("B")
    assert second.key == "B"


@dataclass
class FakeTransport:
    payload: bytes
    sha256: str
    chunks_factory: object = None
    calls: int = 0

    def open(self, product: SatelliteProductModel) -> DownloadSource:
        self.calls += 1
        chunks = (
            self.chunks_factory()
            if self.chunks_factory is not None
            else (self.payload,)
        )
        return DownloadSource(
            chunks=chunks,
            size_bytes=len(self.payload),
            sha256=self.sha256,
        )


@contextmanager
def _phase3_client(
    tmp_path: Path,
    demo_password: str,
    *,
    transport: FakeTransport | None = None,
):
    settings = replace(
        settings_for(tmp_path / "phase3.db"),
        satellite_provider="copernicus_cdse",
        satellite_client_id="test-client-id",
        satellite_client_secret="test-client-secret",
        storage_root=str(tmp_path / "data"),
        storage_quota_bytes=10 * MIB,
        storage_reserve_bytes=1 * MIB,
        storage_max_product_bytes=5 * MIB,
        storage_work_cap_bytes=4 * MIB,
    )
    app = create_app(settings)
    app.state.storage_service.ensure_layout()
    Base.metadata.create_all(app.state.database.engine)
    real_provider = app.state.satellite_provider
    if hasattr(real_provider, "close"):
        real_provider.close()
    provider = StubCatalogProvider()
    app.state.satellite_provider = provider
    fake = transport or FakeTransport(PAYLOAD, PAYLOAD_SHA)
    app.state.satellite_download_transport = fake
    # Entering the TestClient context runs the application lifespan, which
    # seeds the demo accounts used by the authorization checks below.
    with TestClient(app) as client:
        assert demo_password
        yield client, app, fake, provider


def _product(client: TestClient, provider: StubCatalogProvider, headers: dict[str, str]) -> dict:
    aoi = create_aoi(client, headers)
    provider.result = provider.result.__class__(
        products=(
            make_product(
                "S1A_STORAGE_TEST",
                datetime(2026, 10, 20, 5, 30, tzinfo=UTC),
            ),
        ),
        skipped=0,
        truncated=False,
    )
    response = discover(client, headers, aoi["data"]["id"])
    assert response.status_code == 200, response.text
    return response.json()["data"]["products"][0]


def test_http_download_persists_verified_metadata_and_prevents_duplicates(
    tmp_path: Path, demo_password: str
) -> None:
    transport = FakeTransport(PAYLOAD, PAYLOAD_SHA)
    with _phase3_client(
        tmp_path, demo_password, transport=transport
    ) as (client, app, fake, provider):
        verifier = verifier_headers(client, demo_password)
        product = _product(client, provider, verifier)

        response = client.post(
            f"/api/v1/satellite/products/{product['id']}/download",
            headers=verifier,
            json={"reason": "Bounded pilot download of the event scene."},
        )
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        assert data["status"] == "stored"
        assert data["checksum_verified"] is True
        assert data["file_present"] is True
        assert data["sha256"] == PAYLOAD_SHA
        assert data["file_size_bytes"] == len(PAYLOAD)
        assert data["progress_percent"] == 100

        stored = app.state.storage_service.resolve(data["locator"])
        assert stored.read_bytes() == PAYLOAD
        assert fake.calls == 1

        with app.state.database.session() as session:
            row = session.get(SatelliteProductModel, product["id"])
            assert row.storage_status == "stored"
            assert row.storage_sha256 == PAYLOAD_SHA
            assert row.storage_size_bytes == len(PAYLOAD)
            assert row.storage_verified_at is not None
            assert row.download_completed_at is not None
            audit = session.scalar(
                select(AuditEventModel).where(
                    AuditEventModel.action == "satellite.download_completed"
                )
            )
            assert audit is not None

        manifest = json.loads(
            (
                app.state.storage_service.root
                / "manifests"
                / "S1A_STORAGE_TEST.json"
            ).read_text(encoding="utf-8")
        )
        assert manifest["file"]["sha256"] == PAYLOAD_SHA
        assert manifest["provider_product_id"] == "S1A_STORAGE_TEST"

        readback = client.get(
            f"/api/v1/satellite/products/{product['id']}/storage",
            headers=verifier,
        )
        assert readback.status_code == 200
        assert readback.json()["data"]["status"] == "stored"

        duplicate = client.post(
            f"/api/v1/satellite/products/{product['id']}/download",
            headers=verifier,
            json={"reason": "Repeat the same bounded download."},
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["error"]["code"] == "duplicate_download"
        assert fake.calls == 1
        assert stored.read_bytes() == PAYLOAD

        status = client.get("/api/v1/satellite/storage", headers=verifier)
        assert status.status_code == 200
        status_data = status.json()["data"]
        assert status_data["ready"] is True
        assert status_data["root_label"] == "data"
        assert status_data["used_bytes"] >= len(PAYLOAD)

        catalogue = client.get(
            f"/api/v1/satellite/products/{product['id']}", headers=verifier
        )
        assert "storage" not in catalogue.json()["data"]
        assert catalogue.json()["data"]["size_bytes"] == 734003200


def test_fresh_active_download_is_rejected(tmp_path: Path, demo_password: str) -> None:
    with _phase3_client(tmp_path, demo_password) as (client, app, fake, provider):
        verifier = verifier_headers(client, demo_password)
        product = _product(client, provider, verifier)
        with app.state.database.session() as session:
            row = session.get(SatelliteProductModel, product["id"])
            row.storage_status = "downloading"
            row.download_started_at = datetime.now(UTC)
            session.commit()
        response = client.post(
            f"/api/v1/satellite/products/{product['id']}/download",
            headers=verifier,
            json={"reason": "Attempt a concurrent download."},
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "download_in_progress"
        assert fake.calls == 0


def test_checksum_mismatch_is_reported_and_not_stored(
    tmp_path: Path, demo_password: str
) -> None:
    bad = FakeTransport(PAYLOAD, "f" * 64)
    with _phase3_client(tmp_path, demo_password, transport=bad) as (
        client,
        app,
        _fake,
        provider,
    ):
        verifier = verifier_headers(client, demo_password)
        product = _product(client, provider, verifier)
        response = client.post(
            f"/api/v1/satellite/products/{product['id']}/download",
            headers=verifier,
            json={"reason": "Verify checksum failure handling."},
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "checksum_mismatch"
        with app.state.database.session() as session:
            row = session.get(SatelliteProductModel, product["id"])
            assert row.storage_status == "failed"
            assert row.download_error_category == "checksum_mismatch"
            assert row.storage_sha256 is None
        stored = client.get(
            f"/api/v1/satellite/products/{product['id']}/storage", headers=verifier
        )
        assert stored.json()["data"]["file_present"] is False


def test_interrupted_transport_records_interrupted_state(
    tmp_path: Path, demo_password: str
) -> None:
    def broken():
        yield b"partial"
        raise ConnectionError("simulated interruption")

    bad = FakeTransport(PAYLOAD, PAYLOAD_SHA, chunks_factory=broken)
    with _phase3_client(tmp_path, demo_password, transport=bad) as (
        client,
        app,
        _fake,
        provider,
    ):
        verifier = verifier_headers(client, demo_password)
        product = _product(client, provider, verifier)
        response = client.post(
            f"/api/v1/satellite/products/{product['id']}/download",
            headers=verifier,
            json={"reason": "Verify interrupted download recovery state."},
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "download_interrupted"
        with app.state.database.session() as session:
            row = session.get(SatelliteProductModel, product["id"])
            assert row.storage_status == "interrupted"
            assert row.download_error_category == "download_interrupted"


def test_download_requires_analyst_role_and_configured_transport(
    tmp_path: Path, demo_password: str
) -> None:
    with _phase3_client(tmp_path, demo_password) as (client, app, _fake, provider):
        verifier = verifier_headers(client, demo_password)
        product = _product(client, provider, verifier)
        citizen = login(client, "citizen@demo.resqnet.local", demo_password)
        denied = client.post(
            f"/api/v1/satellite/products/{product['id']}/download",
            headers=citizen,
            json={"reason": "Citizen attempts a download."},
        )
        assert denied.status_code == 403

        # Remove the download transport to simulate unconfigured transport
        app.state.satellite_download_transport = None
        unavailable = client.post(
            f"/api/v1/satellite/products/{product['id']}/download",
            headers=verifier,
            json={"reason": "No transport is configured."},
        )
        assert unavailable.status_code == 503
        assert unavailable.json()["error"]["code"] == "download_unavailable"


# 13. Safe cleanup ------------------------------------------------------------


def test_retention_moves_expired_files_to_trash_and_never_touches_recent(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path, quota=1024 * MIB, max_product=1024 * MIB, work_cap=1024 * MIB)
    derived = service.root / "derived"
    old = derived / "old_extent.geojson"
    recent = derived / "recent_extent.geojson"
    old.write_text("old", encoding="utf-8")
    recent.write_text("recent", encoding="utf-8")
    now = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    old_time = (now - timedelta(days=40)).timestamp()
    os.utime(old, (old_time, old_time))
    os.utime(recent, (now.timestamp(), now.timestamp()))

    retention = RetentionService(
        service,
        protected_paths=lambda: (),
        policy=RetentionPolicy(derived_days=30, trash_days=7),
        clock=lambda: now,
    )
    plan = retention.plan()
    assert [item.relative_path for item in plan] == ["derived/old_extent.geojson"]

    dry = retention.apply(dry_run=True, candidates=plan)
    assert dry.moved == ()
    assert old.exists()

    from app.storage.errors import RetentionConfirmationError

    with pytest.raises(RetentionConfirmationError):
        retention.apply(dry_run=False, candidates=plan)

    result = retention.apply(dry_run=False, confirm=True, candidates=plan)
    assert result.moved == ("derived/old_extent.geojson",)
    assert result.skipped_protected == ()
    assert not old.exists()
    assert recent.read_text(encoding="utf-8") == "recent"
    assert result.manifest_path is not None
    assert (service.root / result.manifest_path).is_file()

    manifest = json.loads((service.root / result.manifest_path).read_text(encoding="utf-8"))
    assert manifest["status"] == "completed"
    assert manifest["confirmed"] is True
    assert manifest["moved"] == ["derived/old_extent.geojson"]

    moved = list((service.root / ".trash" / "retention").rglob("old_extent.geojson"))
    assert len(moved) == 1

    purged = retention.purge_trash()
    assert purged.dry_run is True
    assert purged.purged == ()

    with pytest.raises(RetentionConfirmationError):
        retention.purge_trash(dry_run=False)

    result_dir = moved[0].parents[2]
    old_time = (datetime(2026, 11, 1, 12, 0, tzinfo=UTC) - timedelta(days=10)).timestamp()
    os.utime(result_dir, (old_time, old_time))
    purged = retention.purge_trash(dry_run=False, confirm=True)
    assert any("retention" in item for item in purged.purged)


# 15. Phase 2 contract preservation and migration ----------------------------


def test_catalogue_contract_and_provider_status_are_unchanged(
    client: TestClient,
) -> None:
    response = client.get("/api/v1/satellite/provider")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["download_enabled"] is False
    assert data["processing_enabled"] is False
    product_fields = set(
        __import__("app.satellite.schemas", fromlist=["ProductResponse"])
        .ProductResponse.model_fields.keys()
    )
    assert "storage_status" not in product_fields
    assert "storage_locator" not in product_fields


def test_migration_chain_adds_storage_columns(tmp_path: Path) -> None:
    database_path = (tmp_path / "migration.db").as_posix()
    env = {
        **os.environ,
        "RESQNET_DATABASE_URL": "sqlite:///" + database_path,
        "RESQNET_ENV": "test",
        "RESQNET_TOKEN_SECRET": "migration-test-secret",
    }
    backend = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    import sqlite3

    with sqlite3.connect(database_path) as connection:
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(satellite_products)")
        }
        evidence_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(incident_evidence)")
        }
        evidence_indexes = {
            row[1] for row in connection.execute("PRAGMA index_list(incident_evidence)")
        }
        unique_evidence_indexes = [
            row
            for row in connection.execute("PRAGMA index_list(incident_evidence)")
            if row[2]
        ]
        revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    # The head revision should include the asset_metadata migration
    assert revision in ("20261106_0008", "e94585164f89", "20261126_0009")
    assert {
        "storage_status",
        "storage_locator",
        "storage_size_bytes",
        "storage_sha256",
        "download_started_at",
        "download_completed_at",
        "storage_verified_at",
        "download_progress_percent",
        "download_error_category",
        "download_error_detail",
        "asset_metadata",
    } <= columns
    assert {
        "id",
        "incident_id",
        "organization_id",
        "uploaded_by_user_id",
        "media_type",
        "byte_size",
        "sha256",
        "storage_locator",
        "created_at",
    } <= evidence_columns
    assert "ix_incident_evidence_incident_id" in evidence_indexes
    assert "ix_incident_evidence_organization" in evidence_indexes
    # The primary key plus the one-evidence-per-incident unique constraint.
    assert len(unique_evidence_indexes) >= 2


def test_storage_migration_preserves_existing_catalogue_rows(tmp_path: Path) -> None:
    """The storage migration is additive: existing catalogue rows survive."""
    database_path = (tmp_path / "preserve.db").as_posix()
    env = {
        **os.environ,
        "RESQNET_DATABASE_URL": "sqlite:///" + database_path,
        "RESQNET_ENV": "test",
        "RESQNET_TOKEN_SECRET": "migration-test-secret",
    }
    backend = Path(__file__).resolve().parents[1]

    def alembic(*arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "alembic", *arguments],
            cwd=backend,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )

    baseline = alembic("upgrade", "20261101_0005")
    assert baseline.returncode == 0, baseline.stderr

    import sqlite3

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO satellite_products (
                id, organization_id, provider, collection, provider_product_id,
                mission, product_type, acquired_at,
                bbox_west, bbox_south, bbox_east, bbox_north,
                footprint, provider_metadata, discovered_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "11111111-1111-1111-1111-111111111111",
                "22222222-2222-2222-2222-222222222222",
                "copernicus_cdse",
                "sentinel-1-grd",
                "S1A_PREEXISTING",
                "sentinel-1",
                "GRD",
                "2026-10-20T05:30:00Z",
                30.0,
                1.0,
                31.0,
                2.0,
                "{}",
                "{}",
                "2026-10-21T00:00:00Z",
                "2026-10-21T00:00:00Z",
            ),
        )
        connection.commit()

    upgrade = alembic("upgrade", "head")
    assert upgrade.returncode == 0, upgrade.stderr

    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT provider_product_id, storage_status, download_progress_percent
            FROM satellite_products WHERE id = ?
            """,
            ("11111111-1111-1111-1111-111111111111",),
        ).fetchone()
    assert row == ("S1A_PREEXISTING", "not_stored", 0)


# 16. Phase 3.2: partial sidecars (S-03) --------------------------------------


def test_interrupted_managed_download_keeps_paired_sidecar(tmp_path: Path) -> None:
    service = _service(tmp_path)
    key = "S1A_INTERRUPTED"

    def broken() -> Iterable[bytes]:
        yield PAYLOAD[:100]
        raise ConnectionError("simulated interruption")

    with pytest.raises(ConnectionError):
        service.store_stream(
            "raw/sentinel-1-grd/2026/INTERRUPTED.zip",
            broken(),
            expected_sha256=PAYLOAD_SHA,
            expected_size=len(PAYLOAD),
            partial_key=key,
        )

    parts = list((service.root / "incoming").glob("*.part"))
    assert len(parts) == 1
    sidecar = parts[0].with_name(parts[0].name + ".json")
    assert sidecar.is_file()
    metadata = json.loads(sidecar.read_text(encoding="utf-8"))
    assert metadata["key"] == key
    assert metadata["partial_name"] == parts[0].name
    assert metadata["expected_sha256"] == PAYLOAD_SHA

    partials = service.scan_partials()
    assert len(partials) == 1
    assert partials[0].key == key
    assert partials[0].size_bytes == 100
    assert partials[0].metadata_present is True
    assert partials[0].metadata_orphaned is False

    trash = service.discard_partial(partials[0].relative_path)
    assert not parts[0].exists()
    assert not sidecar.exists()
    assert (service.root / trash).read_bytes() == PAYLOAD[:100]


def test_finalized_sidecar_survives_until_caller_clears_it(tmp_path: Path) -> None:
    service = _service(tmp_path)
    key = "S1A_FINALIZED"
    stored = service.store_stream(
        "raw/sentinel-1-grd/2026/FINALIZED.zip",
        [PAYLOAD],
        expected_sha256=PAYLOAD_SHA,
        expected_size=len(PAYLOAD),
        partial_key=key,
    )
    assert stored.path.read_bytes() == PAYLOAD

    metadata = service.recovery_metadata_for(key)
    assert metadata is not None
    assert metadata["phase"] == "finalized"
    assert metadata["sha256"] == PAYLOAD_SHA
    assert metadata["size_bytes"] == len(PAYLOAD)
    assert metadata["final_relative_path"] == stored.relative_path

    # The temporary file is gone; the sidecar is reported as an orphan until
    # the caller commits and clears it.
    orphaned = service.scan_partials()
    assert len(orphaned) == 1
    assert orphaned[0].metadata_orphaned is True

    service.clear_partial_metadata(key)
    assert service.recovery_metadata_for(key) is None
    assert not list((service.root / "incoming").glob("*.part.json"))


def test_orphaned_sidecar_is_detected_and_safely_discarded(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.write_partial_metadata(
        "S1A_ORPHAN",
        {"expected_sha256": PAYLOAD_SHA, "expected_size": len(PAYLOAD)},
        partial_name=".orphan-123.part",
    )
    partials = service.scan_partials()
    assert len(partials) == 1
    assert partials[0].key == "S1A_ORPHAN"
    assert partials[0].metadata_orphaned is True
    assert partials[0].relative_path.endswith(".part.json")

    trash = service.discard_partial(partials[0].relative_path)
    assert (service.root / trash).is_file()
    assert service.scan_partials() == []


# 17. Phase 3.2: database-aware retention (S-02) ------------------------------


def _write_old_file(path: Path, now: datetime, age: timedelta, data: bytes = b"old") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    stamp = (now - age).timestamp()
    os.utime(path, (stamp, stamp))
    return path


def test_retention_skips_referenced_files_and_writes_audit_manifest(
    tmp_path: Path,
) -> None:
    now = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    service = _service(
        tmp_path, quota=1024 * MIB, max_product=1024 * MIB, work_cap=1024 * MIB
    )
    protected = _write_old_file(service.root / "raw" / "protected.bin", now, timedelta(days=30))
    derived = _write_old_file(service.root / "derived" / "old.geojson", now, timedelta(days=40))
    quarantined = _write_old_file(
        service.root / "quarantine" / "bad.part", now, timedelta(days=40)
    )

    retention = RetentionService(
        service,
        protected_paths=lambda: {"raw/protected.bin"},
        policy=RetentionPolicy(raw_hours=1, derived_days=30, quarantine_days=30, trash_days=7),
        clock=lambda: now,
    )
    plan = {item.relative_path for item in retention.plan()}
    assert plan == {
        "raw/protected.bin",
        "derived/old.geojson",
        "quarantine/bad.part",
    }

    dry = retention.apply(dry_run=True)
    assert dry.moved == ()
    assert protected.exists() and derived.exists() and quarantined.exists()

    with pytest.raises(RetentionConfirmationError):
        retention.apply(dry_run=False)

    result = retention.apply(dry_run=False, confirm=True)
    assert set(result.moved) == {"derived/old.geojson", "quarantine/bad.part"}
    assert result.skipped_protected == ("raw/protected.bin",)
    assert protected.read_bytes() == b"old"
    assert not derived.exists()
    assert not quarantined.exists()

    manifest = json.loads(
        (service.root / result.manifest_path).read_text(encoding="utf-8")
    )
    assert manifest["status"] == "completed"
    assert manifest["confirmed"] is True
    assert manifest["skipped_protected"] == ["raw/protected.bin"]
    assert set(manifest["moved"]) == {"derived/old.geojson", "quarantine/bad.part"}


def test_retention_rechecks_protection_immediately_before_moving(
    tmp_path: Path,
) -> None:
    now = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    service = _service(
        tmp_path, quota=1024 * MIB, max_product=1024 * MIB, work_cap=1024 * MIB
    )
    old = _write_old_file(service.root / "derived" / "old.geojson", now, timedelta(days=40))
    calls = {"count": 0}

    def provider() -> set[str]:
        calls["count"] += 1
        # The first snapshot was taken before the row became ``stored``.
        return set() if calls["count"] == 1 else {"derived/old.geojson"}

    retention = RetentionService(
        service,
        protected_paths=provider,
        policy=RetentionPolicy(derived_days=30),
        clock=lambda: now,
    )
    result = retention.apply(dry_run=False, confirm=True)
    assert result.moved == ()
    assert result.skipped_protected == ("derived/old.geojson",)
    assert old.exists()


def test_purge_trash_is_dry_by_default_and_protects_referenced_paths(
    tmp_path: Path,
) -> None:
    now = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    service = _service(tmp_path)
    protected_file = _write_old_file(
        service.root / ".trash" / "partials" / "20200101" / "x.part",
        now,
        timedelta(days=30),
    )
    other_dir = service.root / ".trash" / "locks" / "20200101"
    other_file = _write_old_file(other_dir / "old.lock", now, timedelta(days=30))
    stamp = (now - timedelta(days=30)).timestamp()
    os.utime(protected_file.parent, (stamp, stamp))
    os.utime(other_dir.parent, (stamp, stamp))

    retention = RetentionService(
        service,
        protected_paths=lambda: {".trash/partials/20200101/x.part"},
        policy=RetentionPolicy(trash_days=7),
        clock=lambda: now,
    )

    dry = retention.purge_trash()
    assert dry.dry_run is True
    # The dry run reports what would be removed without deleting anything.
    assert dry.purged == (".trash/locks",)
    assert protected_file.exists() and other_file.exists()

    with pytest.raises(RetentionConfirmationError):
        retention.purge_trash(dry_run=False)

    result = retention.purge_trash(dry_run=False, confirm=True)
    assert ".trash/partials" in result.skipped_protected
    assert protected_file.exists()
    assert not other_file.exists()
    assert result.purged == (".trash/locks",)


# 18. Phase 3.2: file/database reconciliation (S-01) --------------------------


def _rewind_committed_download(
    app,
    product_id: str,
    *,
    hours_ago: int = 2,
) -> str:
    with app.state.database.session() as session:
        row = session.get(SatelliteProductModel, product_id)
        assert row is not None and row.storage_locator
        row.storage_status = "downloading"
        row.download_started_at = datetime.now(UTC) - timedelta(hours=hours_ago)
        row.storage_size_bytes = None
        row.storage_sha256 = None
        row.storage_verified_at = None
        row.download_completed_at = None
        row.download_progress_percent = 10
        session.commit()
        return row.storage_locator


def test_reconciliation_adopts_verified_orphan_after_crash_before_commit(
    tmp_path: Path, demo_password: str
) -> None:
    with _phase3_client(tmp_path, demo_password) as (client, app, fake, provider):
        verifier = verifier_headers(client, demo_password)
        product = _product(client, provider, verifier)
        first = client.post(
            f"/api/v1/satellite/products/{product['id']}/download",
            headers=verifier,
            json={"reason": "Store the file before simulating a crash."},
        )
        assert first.status_code == 200, first.text
        locator = first.json()["data"]["locator"]
        stored_path = app.state.storage_service.resolve(locator)

        _rewind_committed_download(app, product["id"])

        with app.state.database.transaction() as session:
            retrieval = SatelliteRetrievalService(
                session,
                settings=app.state.settings,
                storage=app.state.storage_service,
                downloads=app.state.satellite_download_manager,
                transport=None,
            )
            assert retrieval.recover_interrupted_downloads() == 1

        with app.state.database.session() as session:
            row = session.get(SatelliteProductModel, product["id"])
            assert row.storage_status == "stored"
            assert row.storage_sha256 == PAYLOAD_SHA
            assert row.storage_size_bytes == len(PAYLOAD)
            assert row.storage_verified_at is not None
            audit = session.scalar(
                select(AuditEventModel).where(
                    AuditEventModel.action == "satellite.storage_reconciled"
                )
            )
            assert audit is not None
            assert audit.actor_user_id is None
            assert audit.details["outcome"] == "adopted"

        assert stored_path.read_bytes() == PAYLOAD

        retry = client.post(
            f"/api/v1/satellite/products/{product['id']}/download",
            headers=verifier,
            json={"reason": "Retry after reconciliation."},
        )
        assert retry.status_code == 409
        assert retry.json()["error"]["code"] == "duplicate_download"
        assert fake.calls == 1


def test_reconciliation_adopts_from_finalized_sidecar_without_manifest(
    tmp_path: Path, demo_password: str
) -> None:
    with _phase3_client(tmp_path, demo_password) as (client, app, _fake, provider):
        verifier = verifier_headers(client, demo_password)
        product = _product(client, provider, verifier)
        first = client.post(
            f"/api/v1/satellite/products/{product['id']}/download",
            headers=verifier,
            json={"reason": "Create a finalized file and sidecar."},
        )
        assert first.status_code == 200, first.text
        locator = first.json()["data"]["locator"]
        key = product_storage_key("S1A_STORAGE_TEST")

        # Simulate a crash between finalization and manifest write.
        manifest = app.state.storage_service.root / "manifests" / f"{key}.json"
        manifest.unlink()
        app.state.storage_service.write_partial_metadata(
            key,
            {
                "phase": "finalized",
                "final_relative_path": locator,
                "size_bytes": len(PAYLOAD),
                "sha256": PAYLOAD_SHA,
            },
            partial_name=".crash-window.part",
        )
        _rewind_committed_download(app, product["id"])

        with app.state.database.transaction() as session:
            retrieval = SatelliteRetrievalService(
                session,
                settings=app.state.settings,
                storage=app.state.storage_service,
                downloads=app.state.satellite_download_manager,
                transport=None,
            )
            retrieval.recover_interrupted_downloads()

        with app.state.database.session() as session:
            row = session.get(SatelliteProductModel, product["id"])
            assert row.storage_status == "stored"
            assert row.storage_sha256 == PAYLOAD_SHA
        assert app.state.storage_service.recovery_metadata_for(key) is None


def test_unverifiable_orphan_is_quarantined_and_retry_succeeds(
    tmp_path: Path, demo_password: str
) -> None:
    with _phase3_client(tmp_path, demo_password) as (client, app, fake, provider):
        verifier = verifier_headers(client, demo_password)
        product = _product(client, provider, verifier)
        acquired = datetime.fromisoformat(
            product["acquired_at"].replace("Z", "+00:00")
        )
        locator = product_relative_path("sentinel-1-grd", "S1A_STORAGE_TEST", acquired)
        target = app.state.storage_service.resolve(locator)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"leftover-from-a-crash")

        with app.state.database.session() as session:
            row = session.get(SatelliteProductModel, product["id"])
            row.storage_status = "interrupted"
            row.storage_locator = locator
            row.download_started_at = datetime.now(UTC) - timedelta(hours=2)
            session.commit()

        retry = client.post(
            f"/api/v1/satellite/products/{product['id']}/download",
            headers=verifier,
            json={"reason": "Retry after a leftover unverifiable file."},
        )
        assert retry.status_code == 200, retry.text
        assert fake.calls == 1
        assert target.read_bytes() == PAYLOAD
        quarantined = [
            item.read_bytes()
            for item in (app.state.storage_service.root / "quarantine").glob("*")
        ]
        assert b"leftover-from-a-crash" in quarantined


def test_missing_stored_file_becomes_retryable(
    tmp_path: Path, demo_password: str
) -> None:
    with _phase3_client(tmp_path, demo_password) as (client, app, fake, provider):
        verifier = verifier_headers(client, demo_password)
        product = _product(client, provider, verifier)
        first = client.post(
            f"/api/v1/satellite/products/{product['id']}/download",
            headers=verifier,
            json={"reason": "Store once, then remove the file."},
        )
        assert first.status_code == 200, first.text
        app.state.storage_service.resolve(first.json()["data"]["locator"]).unlink()

        retry = client.post(
            f"/api/v1/satellite/products/{product['id']}/download",
            headers=verifier,
            json={"reason": "Retry because the recorded file is missing."},
        )
        assert retry.status_code == 200, retry.text
        assert fake.calls == 2


def test_manifest_failure_after_finalization_is_reconciled_without_redownload(
    tmp_path: Path, demo_password: str
) -> None:
    with _phase3_client(tmp_path, demo_password) as (client, app, fake, provider):
        verifier = verifier_headers(client, demo_password)
        product = _product(client, provider, verifier)
        service = app.state.storage_service
        with patch.object(
            service,
            "write_manifest",
            side_effect=ManifestError("simulated crash before the manifest write"),
        ):
            response = client.post(
                f"/api/v1/satellite/products/{product['id']}/download",
                headers=verifier,
                json={"reason": "Simulate a manifest write failure."},
            )
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "storage_error"

        key = product_storage_key("S1A_STORAGE_TEST")
        assert service.recovery_metadata_for(key) is not None

        with app.state.database.session() as session:
            row = session.get(SatelliteProductModel, product["id"])
            assert row.storage_status == "failed"
            assert row.storage_locator is not None

        retry = client.post(
            f"/api/v1/satellite/products/{product['id']}/download",
            headers=verifier,
            json={"reason": "Retry after the manifest failure."},
        )
        assert retry.status_code == 409
        assert retry.json()["error"]["code"] == "duplicate_download"
        assert fake.calls == 1

        with app.state.database.session() as session:
            row = session.get(SatelliteProductModel, product["id"])
            assert row.storage_status == "stored"
            assert row.storage_sha256 == PAYLOAD_SHA
        assert service.recovery_metadata_for(key) is None


def test_retention_uses_database_provider_to_protect_stored_files(
    tmp_path: Path, demo_password: str
) -> None:
    with _phase3_client(tmp_path, demo_password) as (client, app, _fake, provider):
        verifier = verifier_headers(client, demo_password)
        product = _product(client, provider, verifier)
        stored = client.post(
            f"/api/v1/satellite/products/{product['id']}/download",
            headers=verifier,
            json={"reason": "Protect this stored file from retention."},
        )
        assert stored.status_code == 200, stored.text
        locator = stored.json()["data"]["locator"]
        path = app.state.storage_service.resolve(locator)
        old_time = (datetime.now(UTC) - timedelta(days=30)).timestamp()
        os.utime(path, (old_time, old_time))

        with app.state.database.session() as session:
            assert locator in stored_storage_paths(session)
            retention = RetentionService(
                app.state.storage_service,
                protected_paths=lambda: stored_storage_paths(session),
                policy=RetentionPolicy(raw_hours=1),
            )
            plan = {candidate.relative_path for candidate in retention.plan()}
            assert locator in plan
            result = retention.apply(dry_run=False, confirm=True)

        assert result.moved == ()
        assert result.skipped_protected == (locator,)
        assert path.read_bytes() == PAYLOAD


# 19. Phase 3.2: capacity/finalization races (S-05, S-06) --------------------


def test_finalize_rechecks_capacity_after_streaming(tmp_path: Path) -> None:
    free = {"value": 1024 * MIB}
    config = StorageConfig(
        enabled=True,
        root=tmp_path / "capacity",
        quota_bytes=10 * MIB,
        reserve_bytes=1 * MIB,
        max_product_bytes=5 * MIB,
        work_cap_bytes=4 * MIB,
        max_concurrent_downloads=1,
    ).validate()
    service = StorageService(
        config,
        disk_usage=lambda path: SimpleNamespace(
            total=free["value"] + 1, free=free["value"], used=1
        ),
    )
    service.ensure_layout()

    def draining() -> Iterable[bytes]:
        yield PAYLOAD[:100]
        free["value"] = 0
        yield PAYLOAD[100:]

    with pytest.raises(InsufficientVolumeSpaceError):
        service.store_stream(
            "raw/sentinel-1-grd/2026/CAPACITY.zip",
            draining(),
            expected_sha256=PAYLOAD_SHA,
            expected_size=len(PAYLOAD),
            partial_key="S1A_CAPACITY",
        )
    assert not (service.root / "raw" / "sentinel-1-grd" / "2026" / "CAPACITY.zip").exists()
    assert not list((service.root / "incoming").glob("*.part"))
    assert not list((service.root / "incoming").glob("*.part.json"))


def test_target_created_during_stream_is_never_overwritten(tmp_path: Path) -> None:
    service = _service(tmp_path)
    relative = "raw/sentinel-1-grd/2026/RACE.zip"
    target = service.root / "raw" / "sentinel-1-grd" / "2026" / "RACE.zip"

    def racing() -> Iterable[bytes]:
        yield PAYLOAD[:10]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"winner")
        yield PAYLOAD[10:]

    with pytest.raises(DuplicateDownloadError):
        service.store_stream(
            relative,
            racing(),
            expected_sha256=PAYLOAD_SHA,
            expected_size=len(PAYLOAD),
            partial_key="S1A_RACE",
        )
    assert target.read_bytes() == b"winner"
    assert not list((service.root / "incoming").glob("*.part"))
    assert not list((service.root / "incoming").glob("*.part.json"))


def test_placement_failure_cleans_temp_file_and_sidecar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.storage.service as storage_service_module

    service = _service(tmp_path)

    def fail_placement(temp_path: Path, target: Path) -> None:
        raise StorageIntegrityError("simulated finalization failure")

    monkeypatch.setattr(storage_service_module, "_place_without_overwrite", fail_placement)
    with pytest.raises(StorageIntegrityError):
        service.store_stream(
            "raw/sentinel-1-grd/2026/PLACE.zip",
            [PAYLOAD],
            expected_sha256=PAYLOAD_SHA,
            expected_size=len(PAYLOAD),
            partial_key="S1A_PLACE",
        )
    assert not (service.root / "raw" / "sentinel-1-grd" / "2026" / "PLACE.zip").exists()
    assert not list((service.root / "incoming").glob("*.part"))
    assert not list((service.root / "incoming").glob("*.part.json"))


# 20. Phase 3.2: single-process enforcement (S-04) ----------------------------


def test_storage_instance_lock_is_exclusive(tmp_path: Path) -> None:
    root = tmp_path / "data"
    root.mkdir()
    first = StorageInstanceLock(root)
    first.acquire()
    try:
        second = StorageInstanceLock(root)
        with pytest.raises(StorageConfigurationError):
            second.acquire()
    finally:
        first.release()

    second.acquire()
    second.release()


# 21. Phase 3.2: SQLite pragmas, foreign keys, contention (S-08) -------------


def test_sqlite_pragmas_enable_foreign_keys_and_busy_timeout(tmp_path: Path) -> None:
    database_path = tmp_path / "pragma.db"
    database = Database(
        "sqlite:///" + database_path.as_posix(),
        sqlite_busy_timeout_ms=250,
    )
    Base.metadata.create_all(database.engine)
    with database.engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        assert connection.exec_driver_sql("PRAGMA busy_timeout").scalar() == 250

    with pytest.raises(IntegrityError):
        with database.engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO audit_events (
                        id, organization_id, actor_user_id, action, entity_type,
                        entity_id, reason, details, created_at
                    ) VALUES (
                        'audit-1', NULL, 'missing-user', 'test.action', 'test',
                        'entity-1', 'reason', '{}', '2026-11-01T00:00:00Z'
                    )
                    """
                )
            )

    default_database = Database("sqlite:///" + database_path.as_posix())
    with default_database.engine.connect() as connection:
        assert (
            connection.exec_driver_sql("PRAGMA busy_timeout").scalar()
            == SQLITE_BUSY_TIMEOUT_MS
        )


def test_sqlite_busy_timeout_bounds_write_contention(tmp_path: Path) -> None:
    database_path = tmp_path / "busy.db"
    database = Database(
        "sqlite:///" + database_path.as_posix(),
        sqlite_busy_timeout_ms=100,
    )
    Base.metadata.create_all(database.engine)

    holder = sqlite3.connect(str(database_path), timeout=0)
    try:
        holder.execute("BEGIN IMMEDIATE")
        holder.execute(
            """
            INSERT INTO data_sources (
                id, name, category, supported_hazards,
                authentication_required, enabled, created_at, updated_at
            ) VALUES (
                'holder', 'Holder', 'test', '[]', 0, 0,
                '2026-11-01T00:00:00Z', '2026-11-01T00:00:00Z'
            )
            """
        )
        started = time.monotonic()
        with pytest.raises(OperationalError):
            with database.engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO data_sources (
                            id, name, category, supported_hazards,
                            authentication_required, enabled, created_at, updated_at
                        ) VALUES (
                            'contender', 'Contender', 'test', '[]', 0, 0,
                            '2026-11-01T00:00:00Z', '2026-11-01T00:00:00Z'
                        )
                        """
                    )
                )
        assert time.monotonic() - started < 5
        holder.rollback()
    finally:
        holder.close()

    with database.engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO data_sources (
                    id, name, category, supported_hazards,
                    authentication_required, enabled, created_at, updated_at
                ) VALUES (
                    'contender', 'Contender', 'test', '[]', 0, 0,
                    '2026-11-01T00:00:00Z', '2026-11-01T00:00:00Z'
                )
                """
            )
        )
