"""Phase 2B.2B offline multi-provider contract and ASF adapter tests.

Every provider call here is a mocked ``httpx.MockTransport``. No live ASF,
MPC, or CDSE request is made, no credential is used, and no imagery is
downloaded.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.models import Base
from app.main import create_app
from app.satellite.asf import (
    AsfCatalogProvider,
    AsfSearchFilters,
    DEFAULT_ASF_BASE_URL,
)
from app.satellite.identity import (
    canonical_acquisition_key,
    identity_from_product,
    normalize_polarisation,
)
from app.satellite.provider import (
    ASF_PROVIDER,
    COPERNICUS_PROVIDER,
    MPC_PROVIDER,
    ProviderAsset,
    ProviderProduct,
    SatelliteAuthenticationError,
    SatelliteMalformedResponse,
    SatelliteProviderTimeout,
    SatelliteProviderUnavailable,
    SatelliteRateLimited,
    build_satellite_provider,
    satellite_configuration_status,
)
from app.satellite.registry import (
    DuplicateProviderError,
    ProviderAdapterUnavailable,
    ProviderCapabilities,
    ProviderRegistration,
    ProviderRegistry,
    UnknownProviderError,
    build_provider_registry,
)
from tests.conftest import settings_for


UTC = timezone.utc
START = datetime(2026, 10, 27, 5, 30, 0, tzinfo=UTC)
END = datetime(2026, 10, 27, 5, 30, 25, tzinfo=UTC)
BBOX = (77.5, 12.9, 77.7, 13.1)


def _settings(tmp_path: Path, **overrides):
    return replace(settings_for(tmp_path / "multi-provider.db"), **overrides)


def _asf_feature(
    granule: str = "S1A_IW_GRDH_1SDV_20261027T053000_20261027T053025_000001_000001",
    *,
    platform: str = "Sentinel-1A",
    start: str = "2026-10-27T05:30:00Z",
    stop: str = "2026-10-27T05:30:25Z",
    processing_level: str = "GRD_HD",
    polarization: str = "VV+VH",
    flight: str = "DESCENDING",
    relative_orbit: object = 123,
    absolute_orbit: object = 45678,
) -> dict:
    return {
        "type": "Feature",
        "id": granule,
        "bbox": list(BBOX),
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
            "granuleName": granule,
            "platform": platform,
            "startTime": start,
            "stopTime": stop,
            "flightDirection": flight,
            "polarization": polarization,
            "relativeOrbit": relative_orbit,
            "absoluteOrbit": absolute_orbit,
            "beamModeType": "IW",
            "processingLevel": processing_level,
            "instrument": "C-SAR",
            "bytes": 734003200,
            "downloadUrl": "https://download.example.test/secret-product.zip",
        },
    }


def _asf_provider(handler) -> tuple[AsfCatalogProvider, httpx.Client]:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return (
        AsfCatalogProvider(
            base_url="https://asf.test/services/search/param",
            timeout_seconds=2.0,
            client=client,
        ),
        client,
    )


def _search(provider: AsfCatalogProvider, *, limit: int = 10, filters=None):
    return provider.search(
        bbox=BBOX,
        start=datetime(2026, 10, 1, tzinfo=UTC),
        end=datetime(2026, 10, 31, tzinfo=UTC),
        collections=("sentinel-1-grd",),
        limit=limit,
        filters=filters,
    )


# Registry ---------------------------------------------------------------


def test_registry_resolves_asf_cdse_and_mpc_independently(tmp_path: Path) -> None:
    settings = _settings(tmp_path, satellite_provider=ASF_PROVIDER)
    adapter = build_satellite_provider(settings)
    assert isinstance(adapter, AsfCatalogProvider)
    registry = build_provider_registry(settings, active_adapter=adapter)

    assert len(registry) == 3
    assert [item.provider_id for item in registry.registrations()] == [
        COPERNICUS_PROVIDER,
        ASF_PROVIDER,
        MPC_PROVIDER,
    ]
    assert registry.adapter(ASF_PROVIDER) is adapter
    assert registry.resolve(ASF_PROVIDER).capabilities.discovery_implemented is True
    assert registry.resolve(ASF_PROVIDER).capabilities.readiness == "configured_not_verified"

    cdse = registry.resolve(COPERNICUS_PROVIDER)
    assert cdse.capabilities.authentication_required is True
    assert cdse.capabilities.discovery_configured is False
    assert cdse.adapter is None

    mpc = registry.resolve(MPC_PROVIDER)
    assert mpc.capabilities.discovery_implemented is True
    assert mpc.capabilities.readiness == "configured_not_verified"
    assert mpc.capabilities.asset_metadata_implemented is True
    assert mpc.capabilities.asset_signing_implemented is False
    assert mpc.capabilities.asset_access_implemented is False
    assert mpc.capabilities.download_implemented is False
    assert mpc.capabilities.processing_available is False
    assert mpc.adapter is None
    assert mpc.unavailable_reason is None

    adapter.close()


def test_registry_attaches_only_the_selected_adapter(tmp_path: Path) -> None:
    class StubAdapter:
        def search(self, **kwargs):  # pragma: no cover - never called here
            raise AssertionError("registry must not execute a provider")

    stub = StubAdapter()
    settings = _settings(
        tmp_path,
        satellite_provider=COPERNICUS_PROVIDER,
        satellite_client_id="client-id",
        satellite_client_secret="client-secret",
    )
    registry = build_provider_registry(settings, active_adapter=stub)
    assert registry.adapter(COPERNICUS_PROVIDER) is stub
    assert registry.resolve(COPERNICUS_PROVIDER).capabilities.discovery_configured is True
    assert registry.resolve(ASF_PROVIDER).adapter is None
    with pytest.raises(ProviderAdapterUnavailable):
        registry.adapter(ASF_PROVIDER)


def test_registry_rejects_unknown_and_duplicate_registrations(tmp_path: Path) -> None:
    registry = build_provider_registry(_settings(tmp_path))
    with pytest.raises(UnknownProviderError) as unknown:
        registry.resolve("not-a-provider")
    assert unknown.value.provider_id == "not-a-provider"
    assert "not-a-provider" not in str(unknown.value)

    with pytest.raises(UnknownProviderError):
        registry.resolve("  ASF-NOT-REAL ")

    duplicate = ProviderRegistration(
        provider_id=MPC_PROVIDER,
        display_name="Duplicate",
        capabilities=ProviderCapabilities(
            discovery_implemented=False,
            discovery_configured=False,
            authentication_required=False,
        ),
        collections=(),
        limitations=(),
    )
    with pytest.raises(DuplicateProviderError):
        registry.register(duplicate)


def test_registry_capabilities_never_claim_authentication_or_processing(
    tmp_path: Path,
) -> None:
    settings = _settings(
        tmp_path,
        satellite_provider=COPERNICUS_PROVIDER,
        satellite_client_id="client-id",
        satellite_client_secret="client-secret",
    )
    registry = build_provider_registry(settings)
    for registration in registry.registrations():
        capabilities = registration.capabilities
        assert capabilities.authentication_verified is False
        assert capabilities.asset_access_implemented is False
        assert capabilities.download_implemented is False
        assert capabilities.processing_available is False
        assert capabilities.readiness != "healthy"


def test_asf_configuration_needs_no_credentials(tmp_path: Path) -> None:
    settings = _settings(tmp_path, satellite_provider=ASF_PROVIDER)
    assert satellite_configuration_status(settings) == "configured"
    adapter = build_satellite_provider(settings)
    assert isinstance(adapter, AsfCatalogProvider)
    adapter.close()

    disabled = build_satellite_provider(_settings(tmp_path))
    assert disabled is None


# ASF adapter ------------------------------------------------------------


def test_asf_search_normalizes_metadata_and_bounds_the_request() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={"type": "FeatureCollection", "features": [_asf_feature()]},
            request=request,
        )

    provider, client = _asf_provider(handler)
    result = _search(provider, limit=10)
    client.close()

    assert len(result.products) == 1
    assert result.skipped == 0
    assert result.truncated is False
    assert result.completeness == "complete"
    assert result.returned_rows == 1

    product = result.products[0]
    assert product.provider_product_id.startswith("S1A_IW_GRDH")
    assert product.collection == "sentinel-1-grd"
    assert product.mission == "sentinel-1"
    assert product.product_type == "GRD"
    assert product.processing_level == "GRD_HD"
    assert product.platform == "sentinel-1a"
    assert product.instrument_mode == "IW"
    assert product.acquired_at == START
    assert product.acquisition_start == START
    assert product.acquisition_end == END
    assert product.relative_orbit == 123
    assert product.absolute_orbit == 45678
    assert product.polarisation == "VV,VH"
    assert product.orbit_direction == "descending"
    assert product.size_bytes == 734003200
    assert product.footprint["type"] == "Polygon"
    assert product.metadata["asf_has_download_url"] is True
    assert "download.example.test" not in str(product.metadata)

    assert len(requests) == 1
    request = requests[0]
    assert request.method == "GET"
    assert request.url.host == "asf.test"
    assert request.url.path == "/services/search/param"
    assert "authorization" not in request.headers
    params = dict(request.url.params)
    assert params["dataset"] == "SENTINEL-1"
    assert params["platform"] == "Sentinel-1"
    assert params["processingLevel"] == "GRD"
    assert params["beamMode"] == "IW"
    assert params["bbox"] == "77.5,12.9,77.7,13.1"
    assert params["start"] == "2026-10-01T00:00:00Z"
    assert params["end"] == "2026-10-31T00:00:00Z"
    assert params["maxResults"] == "10"
    assert params["output"] == "json"


def test_asf_search_maps_optional_filters() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"features": []}, request=request)

    provider, client = _asf_provider(handler)
    _search(
        provider,
        filters=AsfSearchFilters(
            platform="Sentinel-1B",
            processing_level="GRD_MD",
            beam_mode="EW",
            polarisation=("VH", "VV"),
            relative_orbit=42,
            absolute_orbit=9001,
            flight_direction="ascending",
            instrument="C-SAR",
        ),
    )
    client.close()

    params = dict(captured[0].url.params)
    assert params["platform"] == "Sentinel-1B"
    assert params["processingLevel"] == "GRD_MD"
    assert params["beamMode"] == "EW"
    assert params["polarization"] == "VV,VH"
    assert params["relativeOrbit"] == "42"
    assert params["absoluteOrbit"] == "9001"
    assert params["flightDirection"] == "ASCENDING"
    assert params["instrument"] == "C-SAR"


def test_asf_search_returns_empty_results_without_claiming_truncation() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"features": []}, request=request)

    provider, client = _asf_provider(handler)
    result = _search(provider, limit=5)
    client.close()

    assert result.products == ()
    assert result.skipped == 0
    assert result.truncated is False
    assert result.completeness == "complete"
    assert result.returned_rows == 0


def test_asf_search_skips_malformed_records_instead_of_inventing_values() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "features": [
                    {"id": "missing-times", "properties": {}},
                    {
                        "id": "bad-bbox",
                        "bbox": [0, 0, 0, 0],
                        "properties": {
                            "startTime": "2026-10-27T05:30:00Z",
                            "stopTime": "2026-10-27T05:30:25Z",
                        },
                    },
                    {
                        "bbox": list(BBOX),
                        "properties": {
                            "startTime": "2026-10-27T05:30:00Z",
                            "stopTime": "2026-10-27T05:30:25Z",
                        },
                    },
                    "not-a-feature",
                    _asf_feature(),
                ]
            },
            request=request,
        )

    provider, client = _asf_provider(handler)
    result = _search(provider, limit=10)
    client.close()

    assert len(result.products) == 1
    assert result.skipped == 4
    assert result.truncated is False


def test_asf_search_rejects_an_unreadable_document() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not-json", request=request)

    provider, client = _asf_provider(handler)
    with pytest.raises(SatelliteMalformedResponse):
        _search(provider)
    client.close()


@pytest.mark.parametrize(
    ("status_code", "headers", "expected", "retry_after"),
    [
        (401, {}, SatelliteAuthenticationError, None),
        (403, {}, SatelliteAuthenticationError, None),
        (429, {"Retry-After": "9"}, SatelliteRateLimited, 9),
        (500, {}, SatelliteProviderUnavailable, None),
        (404, {}, SatelliteProviderUnavailable, None),
    ],
)
def test_asf_search_maps_http_failures(
    status_code: int,
    headers: dict[str, str],
    expected,
    retry_after: int | None,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, headers=headers, request=request)

    provider, client = _asf_provider(handler)
    with pytest.raises(expected) as error:
        _search(provider)
    client.close()
    if retry_after is not None:
        assert error.value.retry_after_seconds == retry_after


def test_asf_search_maps_timeout_and_connection_failure() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow ASF", request=request)

    provider, client = _asf_provider(timeout_handler)
    with pytest.raises(SatelliteProviderTimeout):
        _search(provider)
    client.close()

    def connection_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=request)

    provider, client = _asf_provider(connection_handler)
    with pytest.raises(SatelliteProviderUnavailable):
        _search(provider)
    client.close()


def test_asf_search_caps_results_and_reports_possible_truncation() -> None:
    features = [
        _asf_feature(f"S1A_GRD_{index:03d}") for index in range(5)
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"features": features}, request=request)

    provider, client = _asf_provider(handler)
    result = _search(provider, limit=2)
    client.close()

    assert len(result.products) == 2
    assert result.returned_rows == 5
    assert result.truncated is True
    assert result.completeness == "possibly_truncated"


def test_asf_search_reports_truncation_when_the_bound_is_exactly_reached() -> None:
    features = [_asf_feature("S1A_GRD_A"), _asf_feature("S1A_GRD_B")]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"features": features}, request=request)

    provider, client = _asf_provider(handler)
    exact = _search(provider, limit=2)
    client.close()

    assert len(exact.products) == 2
    assert exact.truncated is True
    assert exact.completeness == "possibly_truncated"


def test_asf_search_normalizes_offsets_and_platform_product_variants() -> None:
    feature = _asf_feature(
        "S1B_GRD_MD",
        platform="Sentinel-1B",
        start="2026-10-27T07:30:00+02:00",
        stop="2026-10-27T07:30:25+02:00",
        processing_level="GRD_MD",
        polarization="VH+VV",
        flight="ASCENDING",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"features": [feature]}, request=request)

    provider, client = _asf_provider(handler)
    result = _search(provider)
    client.close()

    product = result.products[0]
    assert product.acquired_at == START
    assert product.acquisition_start == START
    assert product.acquisition_end == END
    assert product.platform == "sentinel-1b"
    assert product.product_type == "GRD"
    assert product.polarisation == "VV,VH"
    assert product.orbit_direction == "ascending"


def test_asf_search_rejects_unsupported_collections_and_long_windows() -> None:
    http_client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"features": []})
        )
    )
    provider = AsfCatalogProvider(
        base_url=DEFAULT_ASF_BASE_URL,
        timeout_seconds=1.0,
        client=http_client,
    )
    with pytest.raises(ValueError):
        provider.search(
            bbox=BBOX,
            start=datetime(2026, 10, 1, tzinfo=UTC),
            end=datetime(2026, 10, 31, tzinfo=UTC),
            collections=("sentinel-2-l2a",),
            limit=5,
        )
    with pytest.raises(ValueError):
        provider.search(
            bbox=BBOX,
            start=datetime(2026, 1, 1, tzinfo=UTC),
            end=datetime(2026, 10, 31, tzinfo=UTC),
            collections=("sentinel-1-grd",),
            limit=5,
        )
    with pytest.raises(ValueError):
        provider.search(
            bbox=BBOX,
            start=datetime(2026, 10, 1, tzinfo=UTC),
            end=datetime(2026, 10, 31, tzinfo=UTC),
            collections=("sentinel-1-grd",),
            limit=0,
        )
    provider.close()
    http_client.close()


# Canonical identity -----------------------------------------------------


def _identity(**overrides):
    values = {
        "platform": "Sentinel-1A",
        "start": START,
        "end": END,
        "relative_orbit": 123,
        "mode": "IW",
        "product_type": "GRD_HD",
        "polarisation": "VV+VH",
    }
    values.update(overrides)
    return canonical_acquisition_key(**values)


def test_same_acquisition_from_asf_and_mpc_has_one_key() -> None:
    asf_style = _identity(
        platform="Sentinel-1A",
        product_type="GRD_HD",
        polarisation="VV+VH",
    )
    mpc_style = _identity(
        platform="sentinel-1a",
        product_type="GRD",
        polarisation=["vh", "vv"],
    )
    assert asf_style.complete is True
    assert mpc_style.complete is True
    assert asf_style.key == mpc_style.key
    assert asf_style.key is not None
    assert asf_style.key.startswith("sar-acquisition-v1:")


def test_identity_does_not_merge_different_orbits_intervals_or_platforms() -> None:
    base = _identity()
    assert base.key != _identity(relative_orbit=124).key
    assert base.key != _identity(end=END + timedelta(seconds=1)).key
    assert base.key != _identity(start=START - timedelta(seconds=1)).key
    assert base.key != _identity(platform="Sentinel-1B").key


def test_polarization_normalization_is_deterministic() -> None:
    assert normalize_polarisation("VV+VH") == "VV,VH"
    assert normalize_polarisation(["vh", "vv"]) == "VV,VH"
    assert normalize_polarisation("VH,VV,HH,HV") == "VV,VH,HH,HV"
    assert normalize_polarisation("VV,VV") == "VV"
    assert normalize_polarisation("") is None

    assert _identity(polarisation="VH+VV").key == _identity(
        polarisation=["VV", "VH"]
    ).key
    assert _identity(polarisation="HH").key != _identity(polarisation="VV").key


def test_missing_critical_fields_produce_no_key() -> None:
    for field in ("platform", "start", "end", "product_type"):
        identity = _identity(**{field: None})
        assert identity.key is None
        assert identity.complete is False
        assert field in identity.missing

    naive = _identity(start=datetime(2026, 10, 27, 5, 30))
    assert naive.key is None
    assert "start" in naive.missing


def test_missing_optional_fields_are_marked_uncertain() -> None:
    identity = _identity(relative_orbit=None, mode=None, polarisation=None)
    assert identity.key is not None
    assert identity.complete is False
    assert set(identity.missing) == {"relative_orbit", "mode", "polarisation"}


def test_identity_is_repeatable_and_footprint_is_opt_in() -> None:
    footprint = {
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
    }
    first = _identity()
    second = _identity()
    assert first.key == second.key
    assert first.components == second.components

    without = canonical_acquisition_key(
        platform="Sentinel-1A",
        start=START,
        end=END,
        relative_orbit=123,
        mode="IW",
        product_type="GRD",
        polarisation="VV,VH",
        footprint=footprint,
    )
    with_footprint = canonical_acquisition_key(
        platform="Sentinel-1A",
        start=START,
        end=END,
        relative_orbit=123,
        mode="IW",
        product_type="GRD",
        polarisation="VV,VH",
        footprint=footprint,
        include_footprint=True,
    )
    assert without.key != with_footprint.key
    assert without.footprint_digest == with_footprint.footprint_digest
    assert with_footprint.footprint_digest is not None


def test_identity_from_product_uses_explicit_acquisition_bounds() -> None:
    product = ProviderProduct(
        provider_product_id="S1A_GRD",
        collection="sentinel-1-grd",
        mission="sentinel-1",
        product_type="GRD",
        platform="sentinel-1a",
        instrument="c-sar",
        acquired_at=START,
        bbox=BBOX,
        footprint={"type": "Polygon", "coordinates": [[[77.5, 12.9], [77.7, 12.9], [77.7, 13.1], [77.5, 13.1], [77.5, 12.9]]]},
        polarisation="VV,VH",
        orbit_direction="descending",
        relative_orbit=123,
        size_bytes=None,
        online=None,
        cloud_cover_percent=None,
        metadata={},
        acquisition_start=START,
        acquisition_end=END,
        instrument_mode="IW",
        processing_level="GRD_HD",
    )
    identity = identity_from_product(product)
    assert identity.complete is True
    assert identity.key == _identity(
        platform="sentinel-1a",
        product_type="GRD",
        polarisation="VV,VH",
    ).key


def test_asset_contract_can_represent_mpc_signed_and_unsigned_assets() -> None:
    signed = ProviderAsset(
        name="vv",
        href="https://assets.example.test/vv.tif?sig=not-a-real-token",
        media_type="image/tiff",
        roles=("data",),
        requires_signing=True,
        expires_at=START,
    )
    unsigned = ProviderAsset(
        name="thumbnail",
        href="https://assets.example.test/thumbnail.png",
        media_type="image/png",
        roles=("thumbnail",),
    )
    product = ProviderProduct(
        provider_product_id="S1A_IW_GRDH_1SDV_20261027T053000_20261027T053025_000001_000001",
        collection="sentinel-1-grd",
        mission="sentinel-1",
        product_type="GRD",
        platform="sentinel-1a",
        instrument="c-sar",
        acquired_at=START,
        bbox=BBOX,
        footprint={"type": "Polygon", "coordinates": [[[77.5, 12.9], [77.7, 12.9], [77.7, 13.1], [77.5, 13.1], [77.5, 12.9]]]},
        polarisation="VV,VH",
        orbit_direction="descending",
        relative_orbit=123,
        size_bytes=None,
        online=None,
        cloud_cover_percent=None,
        metadata={},
        acquisition_start=START,
        acquisition_end=END,
        instrument_mode="IW",
        processing_level="GRD",
        assets=(signed, unsigned),
    )

    assert len(product.assets) == 2
    assert product.assets[0].requires_signing is True
    assert product.assets[0].expires_at == START
    assert product.assets[1].requires_signing is False
    assert product.assets[1].expires_at is None
    # Nothing in the API or database persists these hrefs in Phase 2B.2B.
    assert identity_from_product(product).key is not None


# API integration --------------------------------------------------------


def test_provider_status_lists_every_provider_without_claiming_health(
    tmp_path: Path,
) -> None:
    app = create_app(_settings(tmp_path))
    Base.metadata.create_all(app.state.database.engine)
    with TestClient(app) as client:
        response = client.get("/api/v1/satellite/provider")

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["provider"] == "disabled"
    assert data["enabled"] is False
    assert data["configuration"] == "disabled"
    assert data["download_enabled"] is False
    assert data["processing_enabled"] is False

    providers = {item["provider"]: item for item in data["providers"]}
    assert set(providers) == {COPERNICUS_PROVIDER, ASF_PROVIDER, MPC_PROVIDER}
    for item in providers.values():
        assert item["download_implemented"] is False
        assert item["processing_available"] is False
        assert item["authentication_verified"] is False
        assert item["readiness"] != "healthy"
    assert providers[MPC_PROVIDER]["readiness"] == "configured_not_verified"
    assert providers[MPC_PROVIDER]["discovery_implemented"] is True
    assert providers[MPC_PROVIDER]["asset_metadata_implemented"] is True
    assert providers[MPC_PROVIDER]["asset_signing_implemented"] is False
    assert providers[MPC_PROVIDER]["asset_access_implemented"] is False
    assert providers[ASF_PROVIDER]["readiness"] == "configured_not_verified"
    assert providers[ASF_PROVIDER]["discovery_implemented"] is True
    assert providers[ASF_PROVIDER]["authentication_required"] is False


def test_asf_selection_builds_a_public_discovery_provider(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path, satellite_provider=ASF_PROVIDER))
    Base.metadata.create_all(app.state.database.engine)
    assert isinstance(app.state.satellite_provider, AsfCatalogProvider)
    with TestClient(app) as client:
        response = client.get("/api/v1/satellite/provider")

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["provider"] == ASF_PROVIDER
    assert data["enabled"] is True
    assert data["configuration"] == "configured"
    assert data["collections"] == ["sentinel-1-grd"]
    assert data["download_enabled"] is False
    assert data["processing_enabled"] is False

    asf = next(
        item for item in data["providers"] if item["provider"] == ASF_PROVIDER
    )
    assert asf["selected"] is True
    assert asf["discovery_configured"] is True
    assert asf["authentication_required"] is False
    assert asf["readiness"] == "configured_not_verified"
