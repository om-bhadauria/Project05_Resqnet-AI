"""Phase 2B.2C offline MPC STAC adapter, asset, and identity tests.

Every HTTP call is a mocked ``httpx.MockTransport``. No live MPC, ASF, or CDSE
request is made, no token is read or generated, and no image is downloaded.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.models import Base
from app.main import create_app
from app.satellite.assets import (
    AssetSigningUnavailable,
    UnavailableAssetAccessProvider,
    has_signing_parameters,
    normalize_asset,
    redact_asset_href,
)
from app.satellite.asf import AsfCatalogProvider
from app.satellite.identity import identity_from_product
from app.satellite.planetary_computer import (
    DEFAULT_MPC_STAC_URL,
    MAX_MPC_PAGES,
    MpcSearchFilters,
    PlanetaryComputerCatalogProvider,
    normalize_assets,
)
from app.satellite.provider import (
    ASF_PROVIDER,
    COPERNICUS_PROVIDER,
    MPC_PROVIDER,
    ProviderAsset,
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
    UnknownProviderError,
    build_provider_registry,
)
from tests.conftest import settings_for


UTC = timezone.utc
START = datetime(2024, 3, 25, 5, 50, 38, tzinfo=UTC)
END = datetime(2024, 3, 25, 5, 51, 3, tzinfo=UTC)
MIDPOINT = datetime(2024, 3, 25, 5, 50, 50, tzinfo=UTC)
BBOX = (77.5, 12.9, 77.7, 13.1)
ITEM_ID = "S1A_IW_GRDH_1SDV_20240325T055038_20240325T055103_053134_066FC4"
BASE_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"


def _settings(tmp_path: Path, **overrides):
    return replace(settings_for(tmp_path / "mpc.db"), **overrides)


def _geometry() -> dict:
    return {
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


def _item(
    item_id: str = ITEM_ID,
    *,
    collection: str = "sentinel-1-grd",
    properties: dict | None = None,
    assets: dict | None = None,
) -> dict:
    defaults = {
        "datetime": "2024-03-25T05:50:50Z",
        "platform": "sentinel-1a",
        "sat:relative_orbit": 123,
        "sat:absolute_orbit": 45678,
        "sar:instrument_mode": "IW",
        "sar:polarizations": ["VV", "VH"],
        "sar:product_type": "GRD",
        "processing:level": "GRD_HD",
        "sat:orbit_state": "descending",
        "sar:frequency_band": "C",
        "s1:datatake_id": "053134",
        "created": "2024-03-26T00:00:00Z",
        "updated": "2024-03-27T00:00:00Z",
    }
    if properties is not None:
        defaults.update(properties)
    return {
        "type": "Feature",
        "id": item_id,
        "collection": collection,
        "bbox": list(BBOX),
        "geometry": _geometry(),
        "properties": defaults,
        "assets": assets
        if assets is not None
        else {
            "vv": {
                "href": "https://sentinel1euwest.blob.core.windows.net/x/vv.tif",
                "type": "image/tiff",
                "roles": ["data"],
                "file:size": 734003200,
            },
            "thumbnail": {
                "href": "https://sentinel1euwest.blob.core.windows.net/x/thumb.png",
                "type": "image/png",
                "roles": ["thumbnail"],
            },
        },
    }


def _provider(handler) -> tuple[PlanetaryComputerCatalogProvider, httpx.Client]:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return (
        PlanetaryComputerCatalogProvider(
            base_url=BASE_URL,
            timeout_seconds=2.0,
            client=client,
        ),
        client,
    )


def _search(provider, *, limit: int = 10, filters=None):
    return provider.search(
        bbox=BBOX,
        start=datetime(2024, 3, 1, tzinfo=UTC),
        end=datetime(2024, 3, 31, tzinfo=UTC),
        collections=("sentinel-1-grd",),
        limit=limit,
        filters=filters,
    )


# Registry and configuration ---------------------------------------------


def test_mpc_registration_is_independent_and_honest(tmp_path: Path) -> None:
    settings = _settings(tmp_path, satellite_provider=MPC_PROVIDER)
    adapter = build_satellite_provider(settings)
    assert isinstance(adapter, PlanetaryComputerCatalogProvider)
    registry = build_provider_registry(settings, active_adapter=adapter)

    mpc = registry.resolve(MPC_PROVIDER)
    capabilities = mpc.capabilities
    assert capabilities.discovery_implemented is True
    assert capabilities.discovery_configured is True
    assert capabilities.authentication_required is False
    assert capabilities.authentication_verified is False
    assert capabilities.asset_metadata_implemented is True
    assert capabilities.asset_signing_implemented is False
    assert capabilities.asset_access_implemented is False
    assert capabilities.download_implemented is False
    assert capabilities.processing_available is False
    assert capabilities.readiness == "configured_not_verified"
    assert mpc.adapter is adapter
    assert mpc.unavailable_reason is None

    assert registry.adapter(MPC_PROVIDER) is adapter
    assert registry.resolve(ASF_PROVIDER).adapter is None
    assert registry.resolve(COPERNICUS_PROVIDER).adapter is None
    assert registry.resolve(ASF_PROVIDER).capabilities.readiness == "configured_not_verified"
    assert registry.resolve(COPERNICUS_PROVIDER).capabilities.discovery_configured is False

    with pytest.raises(UnknownProviderError):
        registry.resolve("mpc-not-real")
    with pytest.raises(DuplicateProviderError):
        registry.register(mpc)

    adapter.close()


def test_mpc_configuration_requires_no_credentials(tmp_path: Path) -> None:
    settings = _settings(tmp_path, satellite_provider=MPC_PROVIDER)
    assert satellite_configuration_status(settings) == "configured"
    adapter = build_satellite_provider(settings)
    assert adapter is not None
    adapter.close()

    with pytest.raises(RuntimeError):
        build_satellite_provider(
            _settings(
                tmp_path,
                satellite_provider=MPC_PROVIDER,
                satellite_mpc_catalog_url="",
            )
        )

    with pytest.raises(ValueError):
        PlanetaryComputerCatalogProvider(base_url="http://insecure.example.test/v1")


# STAC search ------------------------------------------------------------


def test_mpc_search_builds_a_bounded_stac_request_and_normalizes_item() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={"type": "FeatureCollection", "features": [_item()], "links": []},
            request=request,
        )

    provider, client = _provider(handler)
    result = _search(provider)
    client.close()

    assert len(captured) == 1
    request = captured[0]
    assert request.method == "POST"
    assert str(request.url) == f"{BASE_URL}/search"
    assert "authorization" not in request.headers
    body = json.loads(request.content)
    assert body["collections"] == ["sentinel-1-grd"]
    assert body["bbox"] == [77.5, 12.9, 77.7, 13.1]
    assert body["datetime"] == "2024-03-01T00:00:00Z/2024-03-31T00:00:00Z"
    assert body["limit"] == 10
    assert "query" not in body

    assert result.skipped == 0
    assert result.truncated is False
    assert result.completeness == "complete"
    assert result.returned_rows == 1

    product = result.products[0]
    assert product.provider_product_id == ITEM_ID
    assert product.collection == "sentinel-1-grd"
    assert product.mission == "sentinel-1"
    assert product.platform == "sentinel-1a"
    assert product.product_type == "GRD"
    assert product.processing_level == "GRD_HD"
    assert product.instrument_mode == "IW"
    assert product.polarisation == "VV,VH"
    assert product.orbit_direction == "descending"
    assert product.relative_orbit == 123
    assert product.absolute_orbit == 45678
    # The STAC midpoint (05:50:50) is not the acquisition start.
    assert product.acquired_at == START
    assert product.acquisition_start == START
    assert product.acquisition_end == END
    assert product.metadata["mpc_item_id"] == ITEM_ID
    assert product.metadata["mpc_platform"] == "sentinel-1a"
    assert product.metadata["mpc_sar_frequency_band"] == "C"
    assert product.metadata["mpc_datatake_id"] == "053134"
    assert product.metadata["mpc_asset_count"] == 2
    assert "blob.core.windows.net" not in str(product.metadata)
    assert "href" not in str(product.metadata).lower()


def test_mpc_search_prefers_explicit_bounds_over_id_and_midpoint() -> None:
    explicit_start = "2024-03-25T06:00:00Z"
    explicit_end = "2024-03-25T06:00:30Z"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "features": [
                    _item(
                        properties={
                            "start_datetime": explicit_start,
                            "end_datetime": explicit_end,
                            "datetime": "2024-03-25T06:00:15Z",
                        }
                    )
                ]
            },
            request=request,
        )

    provider, client = _provider(handler)
    result = _search(provider)
    client.close()

    product = result.products[0]
    assert product.acquisition_start == datetime(2024, 3, 25, 6, 0, 0, tzinfo=UTC)
    assert product.acquisition_end == datetime(2024, 3, 25, 6, 0, 30, tzinfo=UTC)


def test_mpc_search_maps_optional_filters_to_stac_query() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"features": []}, request=request)

    provider, client = _provider(handler)
    _search(
        provider,
        filters=MpcSearchFilters(
            platform="Sentinel-1A",
            instrument_mode="iw",
            orbit_direction="DESCENDING",
            polarisation=("VH", "VV"),
        ),
    )
    client.close()

    body = json.loads(captured[0].content)
    assert body["query"] == {
        "platform": {"eq": "sentinel-1a"},
        "sar:instrument_mode": {"eq": "IW"},
        "sat:orbit_state": {"eq": "descending"},
        "sar:polarizations": {"contains": ["VV", "VH"]},
    }


def test_mpc_search_returns_empty_results_as_complete() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"features": [], "links": []}, request=request)

    provider, client = _provider(handler)
    result = _search(provider)
    client.close()

    assert result.products == ()
    assert result.skipped == 0
    assert result.truncated is False
    assert result.completeness == "complete"
    assert result.returned_rows == 0


def test_mpc_search_skips_malformed_items_and_preserves_missing_fields() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "features": [
                    "not-an-item",
                    {"id": "no-bbox", "properties": {"datetime": "2024-03-25T05:50:50Z"}},
                    {
                        "id": "bad-bbox",
                        "bbox": [0, 0, 0, 0],
                        "properties": {"datetime": "2024-03-25T05:50:50Z"},
                    },
                    _item("S2_ITEM", collection="sentinel-2-l2a"),
                    {"id": "no-time", "bbox": list(BBOX), "properties": {}},
                    _item(
                        "S1A_IW_GRDH_1SDV_20240325T055038_20240325T055103_000001_000002",
                        properties={
                            "platform": None,
                            "sar:polarizations": None,
                            "processing:level": None,
                        },
                    ),
                    _item(),
                ]
            },
            request=request,
        )

    provider, client = _provider(handler)
    result = _search(provider)
    client.close()

    assert result.skipped == 5
    assert len(result.products) == 2
    incomplete = result.products[0]
    assert incomplete.platform is None
    assert incomplete.product_type == "GRD"
    identity = identity_from_product(incomplete)
    assert identity.key is None
    assert "platform" in identity.missing
    assert result.products[1].platform == "sentinel-1a"


def test_mpc_search_rejects_unsupported_collections_and_invalid_inputs() -> None:
    provider = PlanetaryComputerCatalogProvider(
        base_url=DEFAULT_MPC_STAC_URL,
        timeout_seconds=1.0,
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={"features": []})
            )
        ),
    )
    with pytest.raises(ValueError):
        provider.search(
            bbox=BBOX,
            start=datetime(2024, 3, 1, tzinfo=UTC),
            end=datetime(2024, 3, 31, tzinfo=UTC),
            collections=("sentinel-2-l2a",),
            limit=5,
        )
    with pytest.raises(ValueError):
        provider.search(
            bbox=BBOX,
            start=datetime(2024, 1, 1, tzinfo=UTC),
            end=datetime(2024, 5, 1, tzinfo=UTC),
            collections=("sentinel-1-grd",),
            limit=5,
        )
    with pytest.raises(ValueError):
        provider.search(
            bbox=BBOX,
            start=datetime(2024, 3, 1),
            end=datetime(2024, 3, 31, tzinfo=UTC),
            collections=("sentinel-1-grd",),
            limit=5,
        )
    with pytest.raises(ValueError):
        provider.search(
            bbox=BBOX,
            start=datetime(2024, 3, 1, tzinfo=UTC),
            end=datetime(2024, 3, 31, tzinfo=UTC),
            collections=("sentinel-1-grd",),
            limit=0,
        )
    provider.close()


def test_mpc_search_accepts_120_days_and_rejects_121() -> None:
    """The documented discovery window is 120 days (API schema and ASF parity)."""

    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"features": []}, request=request)

    provider = PlanetaryComputerCatalogProvider(
        base_url=DEFAULT_MPC_STAC_URL,
        timeout_seconds=1.0,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    accepted = provider.search(
        bbox=BBOX,
        start=datetime(2024, 1, 1, tzinfo=UTC),
        end=datetime(2024, 4, 30, tzinfo=UTC),
        collections=("sentinel-1-grd",),
        limit=5,
    )
    assert accepted.products == ()
    assert len(requests) == 1

    with pytest.raises(ValueError, match="120 days"):
        provider.search(
            bbox=BBOX,
            start=datetime(2024, 1, 1, tzinfo=UTC),
            end=datetime(2024, 5, 1, tzinfo=UTC),
            collections=("sentinel-1-grd",),
            limit=5,
        )
    assert len(requests) == 1
    provider.close()


@pytest.mark.parametrize(
    ("status_code", "headers", "expected", "retry_after"),
    [
        (401, {}, SatelliteAuthenticationError, None),
        (403, {}, SatelliteAuthenticationError, None),
        (429, {"Retry-After": "7"}, SatelliteRateLimited, 7),
        (500, {}, SatelliteProviderUnavailable, None),
        (404, {}, SatelliteProviderUnavailable, None),
    ],
)
def test_mpc_search_maps_http_failures(
    status_code: int,
    headers: dict[str, str],
    expected,
    retry_after: int | None,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, headers=headers, request=request)

    provider, client = _provider(handler)
    with pytest.raises(expected) as error:
        _search(provider)
    client.close()
    if retry_after is not None:
        assert error.value.retry_after_seconds == retry_after


def test_mpc_search_maps_timeout_and_connection_failure() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow MPC", request=request)

    provider, client = _provider(timeout_handler)
    with pytest.raises(SatelliteProviderTimeout):
        _search(provider)
    client.close()

    def connection_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=request)

    provider, client = _provider(connection_handler)
    with pytest.raises(SatelliteProviderUnavailable):
        _search(provider)
    client.close()


def test_mpc_search_rejects_malformed_documents() -> None:
    for payload in (
        {"features": "not-a-list"},
        {"type": "FeatureCollection"},
        [],
    ):
        def handler(request: httpx.Request, payload=payload) -> httpx.Response:
            return httpx.Response(200, json=payload, request=request)

        provider, client = _provider(handler)
        with pytest.raises(SatelliteMalformedResponse):
            _search(provider)
        client.close()

    def text_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not-json", request=request)

    provider, client = _provider(text_handler)
    with pytest.raises(SatelliteMalformedResponse):
        _search(provider)
    client.close()


# Pagination -------------------------------------------------------------


def test_mpc_search_follows_next_link_body_until_complete() -> None:
    captured: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        captured.append(body)
        if len(captured) == 1:
            return httpx.Response(
                200,
                json={
                    "features": [_item("S1A_A"), _item("S1A_B")],
                    "links": [
                        {
                            "rel": "next",
                            "method": "POST",
                            "body": {"next": "page-2"},
                        }
                    ],
                },
                request=request,
            )
        return httpx.Response(
            200,
            json={"features": [_item("S1A_C")], "links": []},
            request=request,
        )

    provider, client = _provider(handler)
    result = _search(provider, limit=10)
    client.close()

    assert len(captured) == 2
    assert captured[1]["next"] == "page-2"
    assert captured[1]["collections"] == ["sentinel-1-grd"]
    assert captured[1]["bbox"] == [77.5, 12.9, 77.7, 13.1]
    assert [item.provider_product_id for item in result.products] == [
        "S1A_A",
        "S1A_B",
        "S1A_C",
    ]
    assert result.returned_rows == 3
    assert result.truncated is False
    assert result.completeness == "complete"


def test_mpc_search_follows_get_next_link_on_the_same_origin() -> None:
    methods: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        methods.append(request.method)
        if request.method == "POST":
            return httpx.Response(
                200,
                json={
                    "features": [_item("S1A_A")],
                    "links": [
                        {
                            "rel": "next",
                            "href": f"{BASE_URL}/search?token=abc",
                        }
                    ],
                },
                request=request,
            )
        return httpx.Response(
            200,
            json={"features": [_item("S1A_B")], "links": []},
            request=request,
        )

    provider, client = _provider(handler)
    result = _search(provider, limit=10)
    client.close()

    assert methods == ["POST", "GET"]
    assert len(result.products) == 2
    assert result.truncated is False


def test_mpc_search_stops_at_the_requested_limit_and_reports_truncation() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"features": [_item("S1A_A"), _item("S1A_B"), _item("S1A_C")]},
            request=request,
        )

    provider, client = _provider(handler)
    result = _search(provider, limit=2)
    client.close()

    assert len(result.products) == 2
    assert result.returned_rows == 3
    assert result.truncated is True
    assert result.completeness == "possibly_truncated"


def test_mpc_search_refuses_a_cross_origin_next_link() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "features": [_item("S1A_A")],
                "links": [
                    {
                        "rel": "next",
                        "href": "https://evil.example.test/api/stac/v1/search?token=steal",
                    }
                ],
            },
            request=request,
        )

    provider, client = _provider(handler)
    result = _search(provider, limit=10)
    client.close()

    assert len(result.products) == 1
    assert result.truncated is True
    assert result.completeness == "possibly_truncated"


def test_mpc_search_breaks_a_repeated_next_token() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(
            200,
            json={
                "features": [_item("S1A_A")],
                "links": [
                    {"rel": "next", "method": "POST", "body": {"next": "same"}}
                ],
            },
            request=request,
        )

    provider, client = _provider(handler)
    result = _search(provider, limit=10)
    client.close()

    assert len(calls) == 2
    assert result.truncated is True


def test_mpc_search_caps_the_number_of_pages() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(
            200,
            json={
                "features": [_item(f"S1A_{len(calls)}")],
                "links": [
                    {
                        "rel": "next",
                        "method": "POST",
                        "body": {"next": f"page-{len(calls) + 1}"},
                    }
                ],
            },
            request=request,
        )

    provider, client = _provider(handler)
    result = _search(provider, limit=100)
    client.close()

    assert len(calls) == MAX_MPC_PAGES
    assert len(result.products) == MAX_MPC_PAGES
    assert result.truncated is True


# Asset metadata ---------------------------------------------------------


def test_mpc_item_assets_are_normalized_without_guessing_access() -> None:
    result = normalize_assets(_item())
    assert [asset.key for asset in result] == ["vv", "thumbnail"]
    data, thumbnail = result

    assert data.media_type == "image/tiff"
    assert data.roles == ("data",)
    assert data.asset_type == "data"
    assert data.size_bytes == 734003200
    assert data.signed is False
    assert data.accessible is None
    assert data.to_provider_asset().access_state == "unverified"

    assert thumbnail.media_type == "image/png"
    assert thumbnail.roles == ("thumbnail",)
    assert thumbnail.asset_type == "thumbnail"
    assert thumbnail.signed is False


def test_mpc_asset_mapping_handles_missing_and_unusual_fields() -> None:
    href_only = normalize_asset("asset-key", {"href": "https://example.test/a.tif"})
    assert href_only is not None
    assert href_only.media_type is None
    assert href_only.roles == ()
    assert href_only.title is None
    assert href_only.description is None
    assert href_only.asset_type == "other"
    assert href_only.signed is False

    metadata_asset = normalize_asset(
        "metadata",
        {
            "href": "https://example.test/item.json",
            "type": "application/json",
            "roles": ["metadata"],
            "title": " Item metadata ",
            "description": " STAC item ",
        },
    )
    assert metadata_asset is not None
    assert metadata_asset.asset_type == "metadata"
    assert metadata_asset.title == "Item metadata"
    assert metadata_asset.description == "STAC item"

    assert normalize_asset("", {"href": "https://example.test/a"}) is None
    assert normalize_asset("bad", "not-a-dict") is None
    assert normalize_assets({"assets": "not-a-mapping"}) == ()
    assert normalize_assets({}) == ()


def test_signed_asset_is_detected_and_redacted_with_expiration() -> None:
    href = (
        "https://sentinel1euwest.blob.core.windows.net/x/vv.tif"
        "?sv=2024-11-01&sig=TOPSECRET&se=2024-03-25T06%3A00%3A00Z"
    )
    asset = normalize_asset("vv", {"href": href, "type": "image/tiff"})
    assert asset is not None
    assert asset.signed is True
    assert asset.expires_at == datetime(2024, 3, 25, 6, 0, 0, tzinfo=UTC)
    assert asset.redacted_href() == (
        "https://sentinel1euwest.blob.core.windows.net/x/vv.tif"
    )
    summary = asset.safe_summary()
    assert "TOPSECRET" not in str(summary)
    assert summary["href_redacted"] == asset.redacted_href()

    provider_asset = asset.to_provider_asset()
    assert isinstance(provider_asset, ProviderAsset)
    assert provider_asset.requires_signing is True
    assert provider_asset.access_state == "token_bearing"
    assert provider_asset.expires_at == asset.expires_at

    assert has_signing_parameters(href) is True
    assert has_signing_parameters("https://example.test/a.tif") is False
    assert redact_asset_href("https://user:pass@example.test:8443/a.tif?x=1#f") == (
        "https://example.test:8443/a.tif"
    )


def test_unsigned_asset_is_not_download_authorization() -> None:
    asset = normalize_asset(
        "vv",
        {"href": "https://sentinel1euwest.blob.core.windows.net/x/vv.tif"},
    )
    assert asset is not None
    assert asset.signed is False
    # Public discovery cannot prove access; the value stays unknown.
    assert asset.accessible is None
    assert asset.to_provider_asset().access_state == "unverified"

    with pytest.raises(AssetSigningUnavailable):
        UnavailableAssetAccessProvider().sign_asset(asset)


# Identity compatibility -------------------------------------------------


def _identity_product(item: dict):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"features": [item]}, request=request)

    provider, client = _provider(handler)
    result = _search(provider)
    client.close()
    assert len(result.products) == 1
    return result.products[0]


def _asf_equivalent_product():
    feature = {
        "type": "Feature",
        "id": ITEM_ID,
        "bbox": list(BBOX),
        "geometry": _geometry(),
        "properties": {
            "granuleName": ITEM_ID,
            "platform": "Sentinel-1A",
            "startTime": "2024-03-25T05:50:38Z",
            "stopTime": "2024-03-25T05:51:03Z",
            "flightDirection": "DESCENDING",
            "polarization": "VH+VV",
            "relativeOrbit": 123,
            "absoluteOrbit": 45678,
            "beamModeType": "IW",
            "processingLevel": "GRD_HD",
            "instrument": "C-SAR",
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"features": [feature]}, request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = AsfCatalogProvider(
        base_url="https://asf.test/services/search/param",
        timeout_seconds=2.0,
        client=client,
    )
    result = provider.search(
        bbox=BBOX,
        start=datetime(2024, 3, 1, tzinfo=UTC),
        end=datetime(2024, 3, 31, tzinfo=UTC),
        collections=("sentinel-1-grd",),
        limit=10,
    )
    client.close()
    return result.products[0]


def test_equivalent_asf_and_mpc_acquisitions_share_one_identity() -> None:
    mpc_product = _identity_product(_item())
    asf_product = _asf_equivalent_product()

    mpc_identity = identity_from_product(mpc_product)
    asf_identity = identity_from_product(asf_product)

    assert mpc_identity.complete is True
    assert asf_identity.complete is True
    assert mpc_identity.key == asf_identity.key
    assert mpc_identity.key is not None
    assert mpc_identity.key.startswith("sar-acquisition-v1:")
    # Provider identifiers stay independent aliases.
    assert mpc_product.provider_product_id == asf_product.provider_product_id


def test_mpc_identity_does_not_merge_different_acquisitions() -> None:
    base = identity_from_product(_identity_product(_item())).key
    assert base is not None

    different_orbit = identity_from_product(
        _identity_product(_item(properties={"sat:relative_orbit": 124}))
    )
    assert different_orbit.key != base

    different_platform = identity_from_product(
        _identity_product(_item(properties={"platform": "sentinel-1b"}))
    )
    assert different_platform.key != base

    different_interval = identity_from_product(
        _identity_product(
            _item(
                "S1A_IW_GRDH_1SDV_20240325T055038_20240325T055104_000001_000001"
            )
        )
    )
    assert different_interval.key != base

    shifted_start = identity_from_product(
        _identity_product(
            _item(
                "S1A_IW_GRDH_1SDV_20240325T055039_20240325T055103_000001_000001"
            )
        )
    )
    assert shifted_start.key != base


def test_mpc_polarization_order_is_deterministic() -> None:
    ordered = _identity_product(_item(properties={"sar:polarizations": ["vh", "vv"]}))
    assert ordered.polarisation == "VV,VH"
    first = identity_from_product(ordered).key

    reversed_values = _identity_product(
        _item(properties={"sar:polarizations": ["VV", "VH"]})
    )
    assert reversed_values.polarisation == "VV,VH"
    assert identity_from_product(reversed_values).key == first


def test_mpc_missing_timing_or_platform_yields_an_incomplete_identity() -> None:
    # No explicit bounds and an ID without the Sentinel-1 interval. The STAC
    # midpoint is retained for display only and must not become an identity.
    no_interval = _item("mpc-item-without-timestamps")
    product = _identity_product(no_interval)
    assert product.acquired_at == MIDPOINT
    assert product.acquisition_start is None
    assert product.acquisition_end is None

    identity = identity_from_product(product)
    assert identity.key is None
    assert identity.complete is False
    assert {"start", "end"}.issubset(set(identity.missing))

    no_platform = _identity_product(
        _item(properties={"platform": None})
    )
    identity = identity_from_product(no_platform)
    assert identity.key is None
    assert "platform" in identity.missing


def test_identity_from_product_never_uses_acquired_at_as_start() -> None:
    """``acquired_at`` is display-only and must not be promoted to start."""

    product = _identity_product(_item("mpc-item-without-interval"))
    assert product.acquired_at == MIDPOINT
    assert product.acquisition_start is None

    identity = identity_from_product(product)
    assert identity.key is None
    assert identity.complete is False
    assert "start" in identity.missing
    assert "end" in identity.missing
    assert "start" not in identity.components

    explicit_start = _identity_product(_item())
    assert explicit_start.acquisition_start is not None
    explicit_identity = identity_from_product(explicit_start)
    assert explicit_identity.key is not None
    assert explicit_identity.complete is True


# API integration --------------------------------------------------------


def test_mpc_selection_reports_configured_not_verified(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path, satellite_provider=MPC_PROVIDER))
    Base.metadata.create_all(app.state.database.engine)
    assert isinstance(app.state.satellite_provider, PlanetaryComputerCatalogProvider)
    with TestClient(app) as client:
        response = client.get("/api/v1/satellite/provider")

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["provider"] == MPC_PROVIDER
    assert data["enabled"] is True
    assert data["configuration"] == "configured"
    assert data["collections"] == ["sentinel-1-grd"]
    assert data["download_enabled"] is False
    assert data["processing_enabled"] is False

    providers = {item["provider"]: item for item in data["providers"]}
    mpc = providers[MPC_PROVIDER]
    assert mpc["selected"] is True
    assert mpc["discovery_implemented"] is True
    assert mpc["discovery_configured"] is True
    assert mpc["authentication_required"] is False
    assert mpc["authentication_verified"] is False
    assert mpc["asset_metadata_implemented"] is True
    assert mpc["asset_signing_implemented"] is False
    assert mpc["asset_access_implemented"] is False
    assert mpc["download_implemented"] is False
    assert mpc["processing_available"] is False
    assert mpc["readiness"] == "configured_not_verified"
    assert mpc["readiness"] != "healthy"
    assert not any(
        "signature" in limitation.lower() and "signed" not in limitation.lower()
        for limitation in mpc["limitations"]
    )
    assert any("SAS" in limitation for limitation in mpc["limitations"])
