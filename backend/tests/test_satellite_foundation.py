"""Phase 2A satellite intelligence foundation.

These tests use a mocked catalog provider. No imagery is downloaded and no
external request is made. They verify the AOI boundary, discovery persistence,
candidate pairing, job lifecycle, organization isolation, and that Phase 2A
never fabricates an analysis result or flood extent.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.auth.security import hash_password
from app.core.models import (
    Base,
    IncidentModel,
    OrganizationModel,
    SatelliteAnalysisResultModel,
    SatelliteFloodExtentModel,
    UserModel,
)
from app.main import create_app
from app.satellite.provider import (
    CopernicusCatalogProvider,
    ProviderProduct,
    ProviderSearchResult,
    SatelliteAuthenticationError,
    SatelliteMalformedResponse,
    SatelliteProviderNotConfigured,
    SatelliteProviderTimeout,
    SatelliteRateLimited,
    build_satellite_provider,
    satellite_configuration_status,
)
from app.satellite.jobs import ProcessingEngineError
from tests.conftest import settings_for
from tests.contract_validation import validate


UTC = timezone.utc
AOI_GEOMETRY = {
    "type": "Polygon",
    "coordinates": [
        [
            [77.5500, 12.9500],
            [77.6000, 12.9500],
            [77.6000, 13.0000],
            [77.5500, 13.0000],
            [77.5500, 12.9500],
        ]
    ],
}
DISCOVERY_WINDOW = {
    "start": "2026-10-01T00:00:00Z",
    "end": "2026-10-31T23:59:59Z",
}


def login(client: TestClient, email: str, password: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def verifier_headers(client: TestClient, demo_password: str) -> dict[str, str]:
    return login(client, "verifier@demo.resqnet.local", demo_password)


def make_product(
    product_id: str,
    acquired_at: datetime,
    *,
    collection: str = "sentinel-1-grd",
    bbox: tuple[float, float, float, float] = (77.50, 12.90, 77.70, 13.10),
) -> ProviderProduct:
    mission, product_type = (
        ("sentinel-1", "GRD")
        if collection == "sentinel-1-grd"
        else ("sentinel-2", "L2A")
    )
    west, south, east, north = bbox
    return ProviderProduct(
        provider_product_id=product_id,
        collection=collection,
        mission=mission,
        product_type=product_type,
        platform="sentinel-1a" if mission == "sentinel-1" else "sentinel-2a",
        instrument="c-sar" if mission == "sentinel-1" else "msi",
        acquired_at=acquired_at,
        bbox=bbox,
        footprint={
            "type": "Polygon",
            "coordinates": [
                [
                    [west, south],
                    [east, south],
                    [east, north],
                    [west, north],
                    [west, south],
                ]
            ],
        },
        polarisation="VV,VH" if mission == "sentinel-1" else None,
        orbit_direction="descending" if mission == "sentinel-1" else None,
        relative_orbit=123 if mission == "sentinel-1" else None,
        size_bytes=734003200,
        online=True,
        cloud_cover_percent=None if mission == "sentinel-1" else 12.5,
        metadata={"collection": collection},
    )


class StubCatalogProvider:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.result = ProviderSearchResult(products=(), skipped=0, truncated=False)
        self.error: Exception | None = None

    def search(
        self,
        *,
        bbox: tuple[float, float, float, float],
        start: datetime,
        end: datetime,
        collections: tuple[str, ...],
        limit: int,
        cloud_cover_max: float | None = None,
        tile_id: str | None = None,
        polarisation: tuple[str, ...] | None = None,
        orbit_direction: str | None = None,
        relative_orbit: int | None = None,
    ) -> ProviderSearchResult:
        self.calls.append(
            {
                "bbox": bbox,
                "start": start,
                "end": end,
                "collections": collections,
                "limit": limit,
                "cloud_cover_max": cloud_cover_max,
                "tile_id": tile_id,
                "polarisation": polarisation,
                "orbit_direction": orbit_direction,
                "relative_orbit": relative_orbit,
            }
        )
        if self.error is not None:
            raise self.error
        return self.result


@pytest.fixture
def satellite_app(tmp_path: Path, demo_password: str):
    settings = replace(
        settings_for(tmp_path / "satellite.db"),
        satellite_provider="copernicus_cdse",
        satellite_client_id="test-client-id",
        satellite_client_secret="test-client-secret",
    )
    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)
    real_provider = app.state.satellite_provider
    if hasattr(real_provider, "close"):
        real_provider.close()
    provider = StubCatalogProvider()
    app.state.satellite_provider = provider
    with TestClient(app) as client:
        yield client, provider


def create_aoi(client: TestClient, headers: dict[str, str], name: str = "North basin"):
    response = client.post(
        "/api/v1/satellite/aois",
        headers=headers,
        json={"name": name, "description": "Flood analysis area", "geometry": AOI_GEOMETRY},
    )
    assert response.status_code == 201, response.text
    return response.json()


def discover(
    client: TestClient,
    headers: dict[str, str],
    aoi_id: str,
    *,
    collections: list[str] | None = None,
    limit: int = 10,
):
    payload = {
        "aoi_id": aoi_id,
        **DISCOVERY_WINDOW,
        "collections": collections or ["sentinel-1-grd"],
        "limit": limit,
    }
    return client.post("/api/v1/satellite/discovery", headers=headers, json=payload)


def prepare_pair(
    client: TestClient,
    provider: StubCatalogProvider,
    headers: dict[str, str],
) -> tuple[dict, dict, dict]:
    aoi = create_aoi(client, headers)["data"]
    baseline_at = datetime(2026, 10, 20, 5, 30, tzinfo=UTC)
    event_at = datetime(2026, 10, 27, 5, 30, tzinfo=UTC)
    provider.result = ProviderSearchResult(
        products=(
            make_product("S1A_BASELINE", baseline_at),
            make_product("S1A_EVENT", event_at),
        ),
        skipped=0,
        truncated=False,
    )
    response = discover(client, headers, aoi["id"])
    assert response.status_code == 200, response.text
    products = response.json()["data"]["products"]
    by_id = {product["provider_product_id"]: product for product in products}
    return aoi, by_id["S1A_BASELINE"], by_id["S1A_EVENT"]


def create_acquisition(
    client: TestClient,
    headers: dict[str, str],
    aoi_id: str,
    baseline_id: str,
    event_id: str,
):
    return client.post(
        "/api/v1/satellite/acquisitions",
        headers=headers,
        json={
            "aoi_id": aoi_id,
            "baseline_product_id": baseline_id,
            "event_product_id": event_id,
            "reason": "Candidate pre/post event pair for flood analysis.",
        },
    )


def create_job(client: TestClient, headers: dict[str, str], acquisition_id: str):
    return client.post(
        "/api/v1/satellite/jobs",
        headers=headers,
        json={
            "acquisition_id": acquisition_id,
            "parameters": {"threshold_db": -16.0, "speckle_filter": "lee"},
            "reason": "Request a bounded flood analysis run.",
        },
    )


class FailingEngine:
    def run(self, job) -> None:
        raise ProcessingEngineError(
            "engine_failure", "The processing engine rejected the scene."
        )


class SilentEngine:
    def run(self, job) -> None:
        return None


# Provider adapter -------------------------------------------------------


def _provider_with(handler, *, client_id="test-client-id", secret="test-secret"):
    transport = httpx.MockTransport(handler)
    http_client = httpx.Client(transport=transport)
    provider = CopernicusCatalogProvider(
        catalog_url="https://catalog.test/search",
        token_url="https://identity.test/token",
        client_id=client_id,
        client_secret=secret,
        timeout_seconds=2.0,
        client=http_client,
    )
    return provider, http_client


def _feature(
    product_id: str = "S1A_NORTH",
    *,
    collection: str = "sentinel-1-grd",
    acquired: str = "2026-10-27T05:30:00Z",
) -> dict:
    return {
        "id": product_id,
        "collection": collection,
        "datetime": acquired,
        "bbox": [77.5, 12.9, 77.7, 13.1],
        "geometry": {
            "type": "Polygon",
            "coordinates": [
                [
                    [77.5, 12.9],
                    [77.7, 12.9],
                    [77.7, 13.1],
                    [77.5, 13.1],
                    [77.5, 12.9],
                ]
            ],
        },
        "properties": {
            "platform": "sentinel-1a",
            "instruments": ["c-sar"],
            "sar:polarizations": ["VV", "VH"],
            "sat:orbit_state": "DESCENDING",
            "sat:relative_orbit": 123,
            "file:size": 512000000,
            "order:status": "available",
            "sar:frequency_band": "C",
            "sar:instrument_mode": "IW",
            "processing:level": "GRD",
        },
    }


def test_catalog_provider_parses_stac_metadata_and_caches_token() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.host == "identity.test":
            return httpx.Response(
                200,
                json={"access_token": "test-token-value", "expires_in": 300},
                request=request,
            )
        return httpx.Response(
            200,
            json={
                "type": "FeatureCollection",
                "features": [_feature(), {"id": "broken"}],
                "context": {"next": 2},
            },
            request=request,
        )

    provider, http_client = _provider_with(handler)
    result = provider.search(
        bbox=(77.5, 12.9, 77.7, 13.1),
        start=datetime(2026, 10, 1, tzinfo=UTC),
        end=datetime(2026, 10, 31, tzinfo=UTC),
        collections=("sentinel-1-grd",),
        limit=10,
    )
    provider.search(
        bbox=(77.5, 12.9, 77.7, 13.1),
        start=datetime(2026, 10, 1, tzinfo=UTC),
        end=datetime(2026, 10, 31, tzinfo=UTC),
        collections=("sentinel-1-grd",),
        limit=10,
    )
    http_client.close()

    assert len(result.products) == 1
    assert result.skipped == 1
    assert result.truncated is True
    product = result.products[0]
    assert product.provider_product_id == "S1A_NORTH"
    assert product.mission == "sentinel-1"
    assert product.product_type == "GRD"
    assert product.polarisation == "VV,VH"
    assert product.orbit_direction == "descending"
    assert product.relative_orbit == 123
    assert product.online is True
    assert product.acquired_at == datetime(2026, 10, 27, 5, 30, tzinfo=UTC)

    token_requests = [item for item in requests if item.url.host == "identity.test"]
    catalog_requests = [item for item in requests if item.url.host == "catalog.test"]
    assert len(token_requests) == 1
    assert len(catalog_requests) == 2
    assert catalog_requests[0].headers["Authorization"] == "Bearer test-token-value"
    body = json.loads(catalog_requests[0].content)
    assert body["collections"] == ["sentinel-1-grd"]
    assert body["bbox"] == [77.5, 12.9, 77.7, 13.1]
    assert body["datetime"] == "2026-10-01T00:00:00Z/2026-10-31T00:00:00Z"


@pytest.mark.parametrize(
    ("status_code", "headers", "expected"),
    [
        (401, {}, SatelliteAuthenticationError),
        (403, {}, SatelliteAuthenticationError),
        (429, {"Retry-After": "17"}, SatelliteRateLimited),
    ],
)
def test_catalog_provider_maps_http_failures(status_code, headers, expected) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "identity.test":
            return httpx.Response(
                200,
                json={"access_token": "test-token-value", "expires_in": 300},
                request=request,
            )
        return httpx.Response(status_code, headers=headers, request=request)

    provider, http_client = _provider_with(handler)
    with pytest.raises(expected) as error:
        provider.search(
            bbox=(77.5, 12.9, 77.7, 13.1),
            start=datetime(2026, 10, 1, tzinfo=UTC),
            end=datetime(2026, 10, 31, tzinfo=UTC),
            collections=("sentinel-1-grd",),
            limit=5,
        )
    http_client.close()
    assert "test-secret" not in str(error.value)
    assert "test-token-value" not in str(error.value)
    if expected is SatelliteRateLimited:
        assert error.value.retry_after_seconds == 17


def test_catalog_provider_timeout_and_malformed_payloads() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "identity.test":
            return httpx.Response(
                200,
                json={"access_token": "test-token-value", "expires_in": 300},
                request=request,
            )
        raise httpx.ReadTimeout("slow provider", request=request)

    provider, http_client = _provider_with(timeout_handler)
    with pytest.raises(SatelliteProviderTimeout):
        provider.search(
            bbox=(77.5, 12.9, 77.7, 13.1),
            start=datetime(2026, 10, 1, tzinfo=UTC),
            end=datetime(2026, 10, 31, tzinfo=UTC),
            collections=("sentinel-1-grd",),
            limit=5,
        )
    http_client.close()

    def malformed_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "identity.test":
            return httpx.Response(
                200,
                json={"access_token": "test-token-value", "expires_in": 300},
                request=request,
            )
        return httpx.Response(200, text="not-json", request=request)

    provider, http_client = _provider_with(malformed_handler)
    with pytest.raises(SatelliteMalformedResponse):
        provider.search(
            bbox=(77.5, 12.9, 77.7, 13.1),
            start=datetime(2026, 10, 1, tzinfo=UTC),
            end=datetime(2026, 10, 31, tzinfo=UTC),
            collections=("sentinel-1-grd",),
            limit=5,
        )
    http_client.close()


def test_provider_configuration_fails_closed_without_credentials() -> None:
    base = _provider_test_settings()
    assert build_satellite_provider(base) is None
    assert satellite_configuration_status(base) == "disabled"

    enabled = replace(base, satellite_provider="copernicus_cdse")
    assert satellite_configuration_status(enabled) == "missing_credentials"
    with pytest.raises(RuntimeError) as error:
        build_satellite_provider(enabled)
    assert "RESQNET_COPERNICUS_CLIENT_ID" in str(error.value)
    assert "test-client-secret" not in str(error.value)


def _provider_test_settings():
    return replace(
        settings_for(Path("unused.db")),
        satellite_provider="disabled",
    )


# HTTP foundation --------------------------------------------------------


def test_provider_status_is_public_and_reports_no_processing(
    client: TestClient,
) -> None:
    response = client.get("/api/v1/satellite/provider")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["provider"] == "disabled"
    assert data["enabled"] is False
    assert data["configuration"] == "disabled"
    assert data["download_enabled"] is False
    assert data["processing_enabled"] is False
    assert data["collections"] == ["sentinel-1-grd", "sentinel-2-l2a"]
    assert any("no imagery is downloaded" in item.lower() for item in data["limitations"])


def test_aoi_is_server_validated_and_organization_scoped(
    satellite_app, demo_password: str
) -> None:
    client, _provider = satellite_app
    verifier = verifier_headers(client, demo_password)
    citizen = login(client, "citizen@demo.resqnet.local", demo_password)

    denied = client.get("/api/v1/satellite/aois", headers=citizen)
    assert denied.status_code == 403

    created = create_aoi(client, verifier)
    data = created["data"]
    validate(created, "satellite_aoi.v1.json")
    assert data["name"] == "North basin"
    assert data["bbox"]["west"] == 77.55
    assert data["bbox"]["south"] == 12.95
    assert 25 < data["area_km2"] < 35
    assert data["centroid"]["latitude"] == 12.975
    assert data["geometry"]["type"] == "Polygon"

    duplicate = client.post(
        "/api/v1/satellite/aois",
        headers=verifier,
        json={"name": "North basin", "geometry": AOI_GEOMETRY},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "workflow_conflict"

    open_ring = {
        "type": "Polygon",
        "coordinates": [AOI_GEOMETRY["coordinates"][0][:-1]],
    }
    invalid = client.post(
        "/api/v1/satellite/aois",
        headers=verifier,
        json={"name": "Open ring", "geometry": open_ring},
    )
    assert invalid.status_code == 422

    tiny = {
        "type": "Polygon",
        "coordinates": [
            [
                [77.5, 12.9],
                [77.50001, 12.9],
                [77.50001, 12.90001],
                [77.5, 12.90001],
                [77.5, 12.9],
            ]
        ],
    }
    too_small = client.post(
        "/api/v1/satellite/aois",
        headers=verifier,
        json={"name": "Tiny", "geometry": tiny},
    )
    assert too_small.status_code == 422

    listed = client.get("/api/v1/satellite/aois", headers=verifier)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["data"]] == [data["id"]]


def test_discovery_requires_a_configured_provider(client: TestClient, demo_password: str) -> None:
    verifier = verifier_headers(client, demo_password)
    aoi = create_aoi(client, verifier)["data"]
    response = discover(client, verifier, aoi["id"])
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "satellite_not_configured"


def test_discovery_persists_catalog_metadata_and_deduplicates(
    satellite_app, demo_password: str
) -> None:
    client, provider = satellite_app
    verifier = verifier_headers(client, demo_password)
    aoi = create_aoi(client, verifier)["data"]
    baseline_at = datetime(2026, 10, 20, 5, 30, tzinfo=UTC)
    provider.result = ProviderSearchResult(
        products=(
            make_product("S1A_BASELINE", baseline_at),
            make_product("S2A_EVENT", baseline_at + timedelta(days=7), collection="sentinel-2-l2a"),
        ),
        skipped=2,
        truncated=True,
    )

    first = discover(
        client,
        verifier,
        aoi["id"],
        collections=["sentinel-1-grd", "sentinel-2-l2a"],
    )
    assert first.status_code == 200, first.text
    validate(first.json(), "satellite_discovery.v1.json")
    data = first.json()["data"]
    assert data["provider"] == "copernicus_cdse"
    assert data["returned_count"] == 2
    assert data["created_count"] == 2
    assert data["updated_count"] == 0
    assert data["skipped_count"] == 2
    assert data["truncated"] is True
    assert data["window_start"] == "2026-10-01T00:00:00.000000Z"
    assert data["products"][0]["provider_product_id"] == "S1A_BASELINE"
    assert any("No imagery was downloaded" in item for item in data["limitations"])
    assert provider.calls[0]["bbox"] == (77.55, 12.95, 77.6, 13.0)

    second = discover(
        client,
        verifier,
        aoi["id"],
        collections=["sentinel-1-grd", "sentinel-2-l2a"],
    )
    assert second.status_code == 200
    second_data = second.json()["data"]
    assert second_data["created_count"] == 0
    assert second_data["unchanged_count"] == 2

    products = client.get("/api/v1/satellite/products", headers=verifier)
    assert products.status_code == 200
    assert len(products.json()["data"]) == 2
    single = client.get(
        f"/api/v1/satellite/products/{data['products'][0]['id']}",
        headers=verifier,
    )
    assert single.status_code == 200
    validate(single.json(), "satellite_product.v1.json")

    s2_only = client.get(
        "/api/v1/satellite/products?collection=sentinel-2-l2a", headers=verifier
    )
    assert s2_only.status_code == 200
    assert [item["mission"] for item in s2_only.json()["data"]] == ["sentinel-2"]


def test_discovery_rejects_duplicate_collections_and_long_windows(
    satellite_app, demo_password: str
) -> None:
    client, _provider = satellite_app
    verifier = verifier_headers(client, demo_password)
    aoi = create_aoi(client, verifier)["data"]

    duplicate = client.post(
        "/api/v1/satellite/discovery",
        headers=verifier,
        json={
            "aoi_id": aoi["id"],
            **DISCOVERY_WINDOW,
            "collections": ["sentinel-1-grd", "sentinel-1-grd"],
            "limit": 5,
        },
    )
    assert duplicate.status_code == 422

    long_window = client.post(
        "/api/v1/satellite/discovery",
        headers=verifier,
        json={
            "aoi_id": aoi["id"],
            "start": "2026-01-01T00:00:00Z",
            "end": "2026-10-31T00:00:00Z",
            "collections": ["sentinel-1-grd"],
            "limit": 5,
        },
    )
    assert long_window.status_code == 422


def test_acquisition_pair_is_metadata_only_and_validated(
    satellite_app, demo_password: str
) -> None:
    client, provider = satellite_app
    verifier = verifier_headers(client, demo_password)
    aoi, baseline, event = prepare_pair(client, provider, verifier)

    response = create_acquisition(
        client, verifier, aoi["id"], baseline["id"], event["id"]
    )
    assert response.status_code == 201, response.text
    validate(response.json(), "satellite_acquisition.v1.json")
    data = response.json()["data"]
    assert data["status"] == "candidate"
    assert data["time_gap_hours"] == 168.0
    assert set(data["quality_flags"]) == {
        "metadata_only_validation",
        "no_pixel_quality_check",
        "no_terrain_or_water_mask_check",
    }

    duplicate = create_acquisition(
        client, verifier, aoi["id"], baseline["id"], event["id"]
    )
    assert duplicate.status_code == 409

    reversed_pair = create_acquisition(
        client, verifier, aoi["id"], event["id"], baseline["id"]
    )
    assert reversed_pair.status_code == 422
    assert "after the baseline" in reversed_pair.json()["error"]["message"]

    same = create_acquisition(
        client, verifier, aoi["id"], baseline["id"], baseline["id"]
    )
    assert same.status_code == 422


def test_job_lifecycle_blocks_without_a_processor_and_never_fabricates_results(
    satellite_app, demo_password: str
) -> None:
    client, provider = satellite_app
    verifier = verifier_headers(client, demo_password)
    aoi, baseline, event = prepare_pair(client, provider, verifier)
    acquisition = create_acquisition(
        client, verifier, aoi["id"], baseline["id"], event["id"]
    ).json()["data"]

    with client.app.state.database.session() as session:
        incidents_before = session.scalar(select(func.count(IncidentModel.id)))

    created = create_job(client, verifier, acquisition["id"])
    assert created.status_code == 201, created.text
    validate(created.json(), "satellite_job.v1.json")
    job = created.json()["data"]
    assert job["status"] == "queued"
    assert job["algorithm"] == "sar-change"
    assert job["method_version"] == "sar-change-v0.1"
    assert job["processor_available"] is False
    assert job["parameters"] == {"threshold_db": -16.0, "speckle_filter": "lee"}

    started = client.post(
        f"/api/v1/satellite/jobs/{job['id']}/start",
        headers=verifier,
        json={"reason": "Start the queued analysis."},
    )
    assert started.status_code == 200, started.text
    blocked = started.json()["data"]
    assert blocked["status"] == "blocked"
    assert blocked["error_category"] == "processor_unavailable"
    assert "no analysis result" in blocked["error_detail"]
    assert blocked["finished_at"] is not None

    again = client.post(
        f"/api/v1/satellite/jobs/{job['id']}/start",
        headers=verifier,
        json={"reason": "Start again."},
    )
    assert again.status_code == 409

    cancelled = client.post(
        f"/api/v1/satellite/jobs/{job['id']}/cancel",
        headers=verifier,
        json={"reason": "Close the blocked job."},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["data"]["status"] == "cancelled"

    cancelled_again = client.post(
        f"/api/v1/satellite/jobs/{job['id']}/cancel",
        headers=verifier,
        json={"reason": "Close again."},
    )
    assert cancelled_again.status_code == 409

    results = client.get("/api/v1/satellite/results", headers=verifier)
    assert results.status_code == 200
    assert results.json()["data"] == []

    audit = client.get(f"/api/v1/satellite/jobs/{job['id']}/audit", headers=verifier)
    assert audit.status_code == 200
    actions = [item["action"] for item in audit.json()["data"]]
    assert actions == [
        "satellite_job.created",
        "satellite_job.status_changed",
        "satellite_job.status_changed",
    ]

    with client.app.state.database.session() as session:
        incidents_after = session.scalar(select(func.count(IncidentModel.id)))
        result_rows = session.scalar(
            select(func.count(SatelliteAnalysisResultModel.id))
        )
        extent_rows = session.scalar(select(func.count(SatelliteFloodExtentModel.id)))
    assert incidents_after == incidents_before
    assert result_rows == 0
    assert extent_rows == 0


def test_processing_engine_failures_are_reported_without_results(
    satellite_app, demo_password: str
) -> None:
    client, provider = satellite_app
    verifier = verifier_headers(client, demo_password)
    aoi, baseline, event = prepare_pair(client, provider, verifier)
    acquisition = create_acquisition(
        client, verifier, aoi["id"], baseline["id"], event["id"]
    ).json()["data"]

    client.app.state.satellite_processing_engine = FailingEngine()
    failing_job = create_job(client, verifier, acquisition["id"]).json()["data"]
    started = client.post(
        f"/api/v1/satellite/jobs/{failing_job['id']}/start",
        headers=verifier,
        json={"reason": "Run the failing engine."},
    )
    assert started.status_code == 200
    assert started.json()["data"]["status"] == "failed"
    assert started.json()["data"]["error_category"] == "engine_failure"

    client.app.state.satellite_processing_engine = SilentEngine()
    silent_job = create_job(client, verifier, acquisition["id"]).json()["data"]
    silent = client.post(
        f"/api/v1/satellite/jobs/{silent_job['id']}/start",
        headers=verifier,
        json={"reason": "Run the silent engine."},
    )
    assert silent.status_code == 200
    assert silent.json()["data"]["status"] == "failed"
    assert silent.json()["data"]["error_category"] == "missing_result"

    client.app.state.satellite_processing_engine = None
    results = client.get("/api/v1/satellite/results", headers=verifier)
    assert results.json()["data"] == []


def test_satellite_records_are_isolated_by_organization(
    satellite_app, demo_password: str
) -> None:
    client, provider = satellite_app
    verifier = verifier_headers(client, demo_password)
    aoi = create_aoi(client, verifier)["data"]

    other_org_id = "90000000-0000-4000-8000-000000000101"
    other_user_id = "90000000-0000-4000-8000-000000000102"
    with client.app.state.database.transaction() as session:
        session.add(
            OrganizationModel(
                id=other_org_id,
                name="Other Satellite Organization",
                is_demo=False,
            )
        )
        session.add(
            UserModel(
                id=other_user_id,
                organization_id=other_org_id,
                email="other.verifier@example.test",
                password_hash=hash_password("other-test-passphrase"),
                role="verifier",
                is_active=True,
            )
        )
    other = login(client, "other.verifier@example.test", "other-test-passphrase")

    assert client.get(f"/api/v1/satellite/aois/{aoi['id']}", headers=other).status_code == 404
    assert discover(client, other, aoi["id"]).status_code == 404
    assert provider.calls == []

    listed = client.get("/api/v1/satellite/aois", headers=other)
    assert listed.status_code == 200
    assert listed.json()["data"] == []


def test_catalog_provider_errors_map_to_safe_http_responses(
    satellite_app, demo_password: str
) -> None:
    client, provider = satellite_app
    verifier = verifier_headers(client, demo_password)
    aoi = create_aoi(client, verifier)["data"]

    for error, status_code, code in (
        (
            SatelliteAuthenticationError("rejected", retry_after_seconds=None),
            503,
            "satellite_authentication_failed",
        ),
        (
            SatelliteRateLimited("limited", retry_after_seconds=9),
            429,
            "satellite_rate_limited",
        ),
        (
            SatelliteProviderTimeout("timed out"),
            504,
            "satellite_timeout",
        ),
        (
            SatelliteMalformedResponse("bad payload"),
            502,
            "satellite_provider_error",
        ),
    ):
        provider.error = error
        response = discover(client, verifier, aoi["id"])
        assert response.status_code == status_code
        assert response.json()["error"]["code"] == code
        if status_code == 429:
            assert response.headers["Retry-After"] == "9"
        assert "test-secret" not in response.text
        assert "test-token-value" not in response.text

    provider.error = SatelliteProviderNotConfigured("not configured")
    response = discover(client, verifier, aoi["id"])
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "satellite_not_configured"
