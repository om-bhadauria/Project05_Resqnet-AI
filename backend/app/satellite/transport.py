"""Satellite download transport abstraction.

This module provides the DownloadTransport protocol implementation for fetching
satellite product assets. The transport is responsible for:
- Selecting appropriate assets from a product's declared assets
- Streaming asset content with bounded memory usage
- Providing declared size and checksum for integrity validation

Phase 4A ships a mocked transport for deterministic testing. Real provider
transports (CDSE OData/S3, ASF signed URLs, MPC SAS tokens) are implemented
in later phases with explicit authorization.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import random
from threading import Lock
from typing import Any, Iterable, Mapping, Sequence
import hashlib
import ipaddress
import math
import re
import time
from urllib.parse import urlparse

import httpx

try:
    import rasterio
    from rasterio.crs import CRS
    from rasterio.warp import transform_bounds
    from rasterio.windows import Window, from_bounds, transform as window_transform
    from affine import Affine
    RASTERIO_AVAILABLE = True
except ImportError:
    rasterio = None
    CRS = None
    transform_bounds = None
    from_bounds = None
    Window = None
    window_transform = None
    Affine = None
    RASTERIO_AVAILABLE = False

from app.core.models import SatelliteProductModel
from app.satellite.provider import ProviderAsset
from app.satellite.retrieval import DownloadSource, DownloadTransport


_PRIVATE_IPV4_NETWORKS = (
    ipaddress.IPv4Network("10.0.0.0/8"),
    ipaddress.IPv4Network("172.16.0.0/12"),
    ipaddress.IPv4Network("192.168.0.0/16"),
    ipaddress.IPv4Network("127.0.0.0/8"),
    ipaddress.IPv4Network("169.254.0.0/16"),
    ipaddress.IPv4Network("100.64.0.0/10"),
)
_PRIVATE_IPV6_NETWORKS = (
    ipaddress.IPv6Network("::1/128"),
    ipaddress.IPv6Network("fc00::/7"),
    ipaddress.IPv6Network("fe80::/10"),
)


def _is_private_ip(hostname: str) -> bool:
    """Check if hostname resolves to a private/internal IP address."""
    try:
        ip = ipaddress.ip_address(hostname)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv4Address):
        return any(ip in net for net in _PRIVATE_IPV4_NETWORKS)
    return any(ip in net for net in _PRIVATE_IPV6_NETWORKS)


def _validate_download_url(url: str) -> None:
    """Validate that a download URL is safe to use.

    Checks:
    - HTTPS scheme only
    - No embedded credentials
    - Valid hostname
    - No localhost/private IPs (SSRF protection)
    - No metadata service IPs (169.254.169.254, etc.)
    """
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise TransportError("Download URL must use HTTPS.", category="invalid_url")
    if parsed.username or parsed.password:
        raise TransportError("Download URL must not embed credentials.", category="invalid_url")
    if not parsed.hostname:
        raise TransportError("Download URL must include a hostname.", category="invalid_url")
    hostname = parsed.hostname.lower()
    if hostname in {"localhost", "localhost.localdomain"}:
        raise TransportError("Download URL hostname not allowed.", category="invalid_url")
    if _is_private_ip(hostname):
        raise TransportError("Download URL hostname resolves to private IP range.", category="invalid_url")
    # Block cloud metadata service IP
    if hostname == "169.254.169.254":
        raise TransportError("Download URL hostname not allowed.", category="invalid_url")


class TransportError(Exception):
    """Base error for transport failures."""

    category = "transport_error"

    def __init__(self, message: str, *, category: str | None = None) -> None:
        super().__init__(message)
        if category is not None:
            self.category = category
        self.detail = message


class AssetSelectionError(TransportError):
    category = "asset_selection_failed"


class AssetUnavailableError(TransportError):
    category = "asset_unavailable"


class TransportTimeoutError(TransportError):
    category = "timeout"


class TransportRateLimitedError(TransportError):
    category = "rate_limited"

    def __init__(
        self,
        message: str,
        *,
        retry_after_seconds: int | None = None,
    ) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class TransportAuthenticationError(TransportError):
    category = "unauthorized"


class TransportUnavailableError(TransportError):
    category = "provider_unavailable"


@dataclass(frozen=True)
class AssetSelection:
    """Result of selecting downloadable assets from a product."""

    assets: tuple[ProviderAsset, ...]
    selection_reason: str


def _deserialize_asset(asset_dict: dict) -> ProviderAsset:
    """Deserialize a single asset dict from JSON storage to ProviderAsset."""
    expires_at = asset_dict.get("expires_at")
    if expires_at and isinstance(expires_at, str):
        expires_at = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
    return ProviderAsset(
        name=asset_dict.get("name", ""),
        href=asset_dict.get("href"),
        media_type=asset_dict.get("media_type"),
        roles=tuple(asset_dict.get("roles", ())),
        size_bytes=asset_dict.get("size_bytes"),
        checksum=asset_dict.get("checksum"),
        checksum_algorithm=asset_dict.get("checksum_algorithm"),
        requires_signing=asset_dict.get("requires_signing", False),
        expires_at=expires_at,
        title=asset_dict.get("title"),
        description=asset_dict.get("description"),
        asset_type=asset_dict.get("asset_type"),
        access_state=asset_dict.get("access_state"),
    )


def _deserialize_assets(asset_metadata: dict) -> tuple[ProviderAsset, ...]:
    """Deserialize asset_metadata JSON dict to tuple of ProviderAsset objects."""
    if not asset_metadata:
        return ()
    assets_list = asset_metadata.get("assets")
    if not isinstance(assets_list, list):
        return ()
    return tuple(_deserialize_asset(a) for a in assets_list if isinstance(a, dict))


def select_data_assets(product: SatelliteProductModel) -> AssetSelection:
    """Select primary data assets for download.

    Chooses assets with role 'data' and a valid href. Prefers assets that
    already carry signing parameters (requires_signing=True) but includes
    unsigned assets with a warning in the selection reason.

    Raises AssetSelectionError if no suitable data assets are found.
    """
    assets = _deserialize_assets(product.asset_metadata)
    if not assets:
        raise AssetSelectionError(
            "Product has no asset metadata; cannot select assets for download."
        )

    data_assets = [
        asset
        for asset in assets
        if "data" in asset.roles and asset.href
    ]

    if not data_assets:
        raise AssetSelectionError(
            "Product declares no downloadable data assets (role 'data' with href)."
        )

    signed_count = sum(1 for a in data_assets if a.requires_signing)
    reason = (
        f"Selected {len(data_assets)} data asset(s); "
        f"{signed_count} carry signing parameters."
    )
    return AssetSelection(assets=tuple(data_assets), selection_reason=reason)


class MockDownloadTransport:
    """Deterministic mock transport for testing the acquisition pipeline.

    This transport produces synthetic asset content with a genuine matching
    SHA-256 checksum. It makes no network requests and is safe for CI.
    """

    def __init__(
        self,
        *,
        chunk_size: int = 1024 * 1024,
        seed: bytes = b"resqnet-mock-seed",
    ) -> None:
        if not seed:
            raise ValueError("Seed must not be empty.")
        self._chunk_size = chunk_size
        self._seed = seed

    def _generate_content(self, size: int) -> bytes:
        """Generate deterministic content of exactly `size` bytes."""
        # Use a simple deterministic pattern based on the seed
        full_blocks = size // len(self._seed)
        remainder = size % len(self._seed)
        return self._seed * full_blocks + self._seed[:remainder]

    def open(self, product: SatelliteProductModel) -> DownloadSource:
        selection = select_data_assets(product)
        asset = selection.assets[0]

        size = asset.size_bytes or 1024
        content = self._generate_content(size)
        sha256 = hashlib.sha256(content).hexdigest()

        # If asset declares a checksum, verify our generated content matches
        if asset.checksum and asset.checksum.lower() != sha256:
            # Regenerate with a different pattern to match declared checksum
            # This is a test-only fallback; real providers must supply matching checksums
            raise AssetUnavailableError(
                f"Mock transport cannot generate content matching declared checksum "
                f"{asset.checksum}. Use a transport that fetches real data."
            )

        def chunks() -> Iterable[bytes]:
            remaining = size
            offset = 0
            while remaining > 0:
                yield_size = min(self._chunk_size, remaining)
                yield content[offset : offset + yield_size]
                offset += yield_size
                remaining -= yield_size

        return DownloadSource(chunks=chunks(), size_bytes=size, sha256=sha256)


class HttpDownloadTransport:
    """Generic HTTP transport for downloading assets via signed/presigned URLs.

    This transport uses an httpx client to stream asset content. It validates
    the response, enforces size limits, retries with exponential backoff, and
    verifies the checksum.

    Real provider implementations (CDSE, ASF, MPC) should subclass this and
    implement asset URL resolution/signing in `resolve_asset_url`.
    """

    def __init__(
        self,
        *,
        client: httpx.Client,
        timeout_seconds: float = 300.0,
        max_size_bytes: int = 10 * 1024 * 1024 * 1024,
        chunk_size: int = 1024 * 1024,
        max_retries: int = 3,
        base_retry_delay: float = 1.0,
        max_retry_delay: float = 60.0,
    ) -> None:
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Timeout must be a positive number.")
        if max_size_bytes <= 0:
            raise ValueError("Max size must be positive.")
        if max_retries < 0:
            raise ValueError("Max retries must be non-negative.")
        if base_retry_delay <= 0:
            raise ValueError("Base retry delay must be positive.")
        if max_retry_delay < base_retry_delay:
            raise ValueError("Max retry delay must be >= base retry delay.")
        self._client = client
        self._timeout_seconds = timeout_seconds
        self._max_size_bytes = max_size_bytes
        self._chunk_size = chunk_size
        self._max_retries = max_retries
        self._base_retry_delay = base_retry_delay
        self._max_retry_delay = max_retry_delay

    def open(self, product: SatelliteProductModel) -> DownloadSource:
        selection = select_data_assets(product)
        asset = selection.assets[0]

        if not asset.href:
            raise AssetUnavailableError("Selected asset has no download URL.")

        url = self.resolve_asset_url(asset, product)
        _validate_download_url(url)

        expected_sha256 = asset.checksum
        expected_size = asset.size_bytes

        if expected_size is not None and expected_size > self._max_size_bytes:
            raise AssetUnavailableError(
                f"Asset size {expected_size} exceeds maximum allowed "
                f"{self._max_size_bytes}."
            )

        if expected_sha256 is None:
            raise AssetSelectionError(
                "Asset declares no checksum; cannot verify integrity."
            )

        def chunks() -> Iterable[bytes]:
            last_exception: Exception | None = None
            for attempt in range(self._max_retries + 1):
                try:
                    with self._client.stream(
                        "GET",
                        url,
                        timeout=self._timeout_seconds,
                        follow_redirects=False,
                    ) as response:
                        if response.status_code in {401, 403}:
                            raise TransportAuthenticationError(
                                "Asset download rejected by provider."
                            )
                        if response.status_code == 429:
                            retry_after = response.headers.get("Retry-After")
                            wait_seconds = int(retry_after) if retry_after and retry_after.isdigit() else None
                            raise TransportRateLimitedError(
                                "Provider rate limit reached.",
                                retry_after_seconds=wait_seconds,
                            )
                        if response.status_code >= 400:
                            raise TransportUnavailableError(
                                f"Provider returned HTTP {response.status_code}."
                            )

                        content_length = response.headers.get("Content-Length")
                        if content_length is not None:
                            declared = int(content_length)
                            if expected_size is not None and declared != expected_size:
                                raise TransportError(
                                    f"Content-Length {declared} does not match "
                                    f"expected {expected_size}.",
                                    category="size_mismatch",
                                )

                        received = 0
                        hasher = hashlib.sha256()
                        for chunk in response.iter_bytes(chunk_size=self._chunk_size):
                            received += len(chunk)
                            if received > self._max_size_bytes:
                                raise TransportError(
                                    "Download exceeded maximum allowed size.",
                                    category="size_exceeded",
                                )
                            hasher.update(chunk)
                            yield chunk

                        if expected_size is not None and received != expected_size:
                            raise TransportError(
                                f"Received {received} bytes, expected {expected_size}.",
                                category="size_mismatch",
                            )

                        actual_sha256 = hasher.hexdigest()
                        if actual_sha256.lower() != expected_sha256.lower():
                            raise TransportError(
                                f"Checksum mismatch: expected {expected_sha256}, got {actual_sha256}.",
                                category="checksum_mismatch",
                            )
                        return  # Success

                except (httpx.TimeoutException, httpx.ConnectError, httpx.ReadError) as exc:
                    last_exception = exc
                    if attempt < self._max_retries:
                        delay = min(
                            self._base_retry_delay * (2 ** attempt),
                            self._max_retry_delay,
                        )
                        time.sleep(delay)
                        continue
                    raise TransportTimeoutError(
                        f"Download failed after {self._max_retries + 1} attempts: {exc}"
                    ) from exc
                except TransportError:
                    # Don't retry transport errors (auth, rate limit, checksum, etc.)
                    raise

            # If we exhausted retries without success
            raise TransportUnavailableError(
                f"Download failed after {self._max_retries + 1} attempts"
            ) from last_exception

        return DownloadSource(
            chunks=chunks(),
            size_bytes=expected_size or 0,
            sha256=expected_sha256,
        )

    def resolve_asset_url(self, asset: ProviderAsset, product: SatelliteProductModel) -> str:
        """Resolve the final download URL for an asset.

        Subclasses must implement provider-specific signing/SAS logic.
        The base implementation returns the raw href (unsigned).
        """
        if not asset.href:
            raise AssetUnavailableError("Asset has no href.")
        return asset.href


class CdseDownloadTransport(HttpDownloadTransport):
    """CDSE (Copernicus Data Space Ecosystem) download transport.

    This transport handles authentication and download of Sentinel products
    from the Copernicus Data Space Ecosystem using the OData API.

    Authentication uses OAuth2 client credentials flow against the CDSE
    identity service. The access token is cached and refreshed automatically.

    Download uses the CDSE OData API $value endpoint for product assets.
    """

    def __init__(
        self,
        *,
        client: httpx.Client,
        token_url: str,
        client_id: str,
        client_secret: str,
        odata_url: str,
        timeout_seconds: float = 600.0,
        max_size_bytes: int = 10 * 1024 * 1024 * 1024,
        chunk_size: int = 1024 * 1024,
        max_retries: int = 3,
        base_retry_delay: float = 1.0,
        max_retry_delay: float = 60.0,
    ) -> None:
        super().__init__(
            client=client,
            timeout_seconds=timeout_seconds,
            max_size_bytes=max_size_bytes,
            chunk_size=chunk_size,
            max_retries=max_retries,
            base_retry_delay=base_retry_delay,
            max_retry_delay=max_retry_delay,
        )
        if not token_url or not token_url.strip():
            raise ValueError("CDSE token URL is required.")
        if not client_id or not client_id.strip():
            raise ValueError("CDSE client ID is required.")
        if not client_secret or not client_secret.strip():
            raise ValueError("CDSE client secret is required.")
        if not odata_url or not odata_url.strip():
            raise ValueError("CDSE OData URL is required.")

        self._token_url = token_url.strip()
        self._client_id = client_id.strip()
        self._client_secret = client_secret.strip()
        self._odata_url = odata_url.strip().rstrip("/")
        self._token_lock = Lock()
        self._access_token: str | None = None
        self._access_token_expires_at: float = 0.0

    def _get_access_token(self) -> str:
        """Obtain or reuse an OAuth2 access token from the CDSE identity service."""
        now = time.monotonic()
        with self._token_lock:
            if self._access_token and now < self._access_token_expires_at:
                return self._access_token

            # Request new token
            try:
                response = self._client.post(
                    self._token_url,
                    data={
                        "grant_type": "client_credentials",
                        "client_id": self._client_id,
                        "client_secret": self._client_secret,
                    },
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    timeout=self._timeout_seconds,
                )
            except httpx.TimeoutException:
                raise TransportTimeoutError(
                    "CDSE token request timed out."
                ) from None
            except httpx.HTTPError:
                raise TransportUnavailableError(
                    "CDSE identity service is unreachable."
                ) from None

            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After")
                wait_seconds = int(retry_after) if retry_after and retry_after.isdigit() else None
                raise TransportRateLimitedError(
                    "CDSE identity service rate limit reached.",
                    retry_after_seconds=wait_seconds,
                )
            if response.status_code >= 500:
                raise TransportUnavailableError(
                    "CDSE identity service returned an error.",
                    status_code=response.status_code,
                )
            if response.status_code >= 400:
                raise TransportAuthenticationError(
                    "CDSE identity service rejected the credentials.",
                    status_code=response.status_code,
                )

            try:
                token_payload = response.json()
            except ValueError:
                raise TransportError(
                    "CDSE identity service returned invalid JSON.",
                    category="malformed_response",
                )

            token = token_payload.get("access_token")
            if not isinstance(token, str) or not token.strip():
                raise TransportError(
                    "CDSE identity service omitted access token.",
                    category="malformed_response",
                )

            expires_in = token_payload.get("expires_in", 300)
            if isinstance(expires_in, bool) or not isinstance(expires_in, (int, float)):
                expires_in = 300
            if not math.isfinite(float(expires_in)) or float(expires_in) <= 0:
                expires_in = 300

            lifetime = max(1.0, float(expires_in) - 60.0)
            self._access_token = token
            self._access_token_expires_at = time.monotonic() + lifetime
            return token

    def _get_headers(self) -> dict[str, str]:
        """Build headers with authorization token for download requests."""
        token = self._get_access_token()
        return {
            "Authorization": f"Bearer {self._get_access_token()}",
            "Accept": "application/octet-stream",
        }

    def resolve_asset_url(self, asset: ProviderAsset, product: SatelliteProductModel) -> str:
        """Resolve the CDSE OData download URL for a product asset.

        The CDSE OData API uses the $value endpoint for product downloads.
        The product ID is extracted from the asset href or product metadata.
        """
        # Try to extract product ID from asset href (CDSE OData format)
        # Asset href typically looks like: https://catalogue.dataspace.copernicus.eu/odata/v1/Products('<uuid>')/$value
        # or the product ID is in the product metadata
        product_id = None

        # First try to extract from asset href
        if asset.href:
            # Pattern: .../Products('uuid')/$value
            import re
            match = re.search(r"/Products\('([^']+)'\)", asset.href)
            if match:
                product_id = match.group(1)

        # Fallback to product metadata
        if not product_id:
            product_id = product.provider_product_id

        if not product_id:
            raise AssetUnavailableError(
                "Cannot determine product ID for CDSE download."
            )

        # Build the OData $value URL
        return f"{self._odata_url}('{product_id}')/$value"

    def open(self, product: SatelliteProductModel) -> DownloadSource:
        selection = select_data_assets(product)
        asset = selection.assets[0]

        if not asset.href:
            raise AssetUnavailableError("Selected asset has no download URL.")

        url = self.resolve_asset_url(asset, product)
        _validate_download_url(url)

        expected_sha256 = asset.checksum
        expected_size = asset.size_bytes

        if expected_size is not None and expected_size > self._max_size_bytes:
            raise AssetUnavailableError(
                f"Asset size {expected_size} exceeds maximum allowed "
                f"{self._max_size_bytes}."
            )

        if expected_sha256 is None:
            raise AssetSelectionError(
                "Asset declares no checksum; cannot verify integrity."
            )

        def chunks() -> Iterable[bytes]:
            last_exception: Exception | None = None
            for attempt in range(self._max_retries + 1):
                try:
                    headers = self._get_headers()
                    with self._client.stream(
                        "GET",
                        url,
                        headers=headers,
                        timeout=self._timeout_seconds,
                        follow_redirects=True,
                    ) as response:
                        if response.status_code in {401, 403}:
                            # Token might be expired, clear cache and retry once
                            if attempt == 0:
                                with self._token_lock:
                                    self._access_token = None
                                    self._access_token_expires_at = 0.0
                                continue
                            raise TransportAuthenticationError(
                                "Asset download rejected by CDSE."
                            )
                        if response.status_code == 429:
                            retry_after = response.headers.get("Retry-After")
                            wait_seconds = int(retry_after) if retry_after and retry_after.isdigit() else None
                            raise TransportRateLimitedError(
                                "CDSE rate limit reached.",
                                retry_after_seconds=wait_seconds,
                            )
                        if response.status_code >= 400:
                            raise TransportUnavailableError(
                                f"CDSE returned HTTP {response.status_code}."
                            )

                        content_length = response.headers.get("Content-Length")
                        if content_length is not None:
                            declared = int(content_length)
                            if expected_size is not None and declared != expected_size:
                                raise TransportError(
                                    f"Content-Length {declared} does not match "
                                    f"expected {expected_size}.",
                                    category="size_mismatch",
                                )

                        received = 0
                        hasher = hashlib.sha256()
                        for chunk in response.iter_bytes(chunk_size=self._chunk_size):
                            received += len(chunk)
                            if received > self._max_size_bytes:
                                raise TransportError(
                                    "Download exceeded maximum allowed size.",
                                    category="size_exceeded",
                                )
                            hasher.update(chunk)
                            yield chunk

                        if expected_size is not None and received != expected_size:
                            raise TransportError(
                                f"Received {received} bytes, expected {expected_size}.",
                                category="size_mismatch",
                            )

                        actual_sha256 = hasher.hexdigest()
                        if actual_sha256.lower() != expected_sha256.lower():
                            raise TransportError(
                                f"Checksum mismatch: expected {expected_sha256}, got {actual_sha256}.",
                                category="checksum_mismatch",
                            )
                        return  # Success

                except (httpx.TimeoutException, httpx.ConnectError, httpx.ReadError) as exc:
                    last_exception = exc
                    if attempt < self._max_retries:
                        delay = min(
                            self._base_retry_delay * (2 ** attempt),
                            self._max_retry_delay,
                        )
                        time.sleep(delay)
                        continue
                    raise TransportTimeoutError(
                        f"CDSE download failed after {self._max_retries + 1} attempts: {exc}"
                    ) from exc
                except TransportError:
                    # Don't retry transport errors (auth, rate limit, checksum, etc.)
                    raise

            # If we exhausted retries without success
            raise TransportUnavailableError(
                f"CDSE download failed after {self._max_retries + 1} attempts"
            ) from last_exception

        return DownloadSource(
            chunks=chunks(),
            size_bytes=expected_size or 0,
            sha256=expected_sha256,
        )


DEFAULT_MPC_SAS_URL = "https://planetarycomputer.microsoft.com/api/sas/v1/token"
DEFAULT_APPROVED_STORAGE_ROOT = Path("F:/RESQNET-DATA")


def _validate_storage_path(
    path: Path | str, approved_root: Path | str = DEFAULT_APPROVED_STORAGE_ROOT
) -> Path:
    """Ensure target path stays within approved storage root and never targets C:."""
    target = Path(path).resolve()
    if target.drive.upper() == "C:":
        raise TransportError(
            f"Writing satellite data or temp rasters to C: is strictly prohibited. Path: {target}",
            category="storage_prohibited",
        )
    approved = Path(approved_root).resolve()
    try:
        target.relative_to(approved)
    except ValueError:
        raise TransportError(
            f"Storage path {target} escapes approved storage root {approved}",
            category="path_traversal",
        )
    return target


class MpcDownloadTransport(HttpDownloadTransport):
    """Microsoft Planetary Computer (MPC) download transport with anonymous SAS tokens.

    Supports dynamic SAS token acquisition for sentinel-1-grd and sentinel-2-l2a,
    in-memory caching with pre-expiry refresh, bounded retries with jitter,
    single-acquisition concurrency limiting, raster format verification via rasterio,
    and AOI-bounded windowed cropping directly to approved storage on Drive F:.
    """

    def __init__(
        self,
        *,
        client: httpx.Client,
        token_url: str = DEFAULT_MPC_SAS_URL,
        timeout_seconds: float = 300.0,
        max_size_bytes: int = 10 * 1024 * 1024 * 1024,
        chunk_size: int = 1024 * 1024,
        max_retries: int = 3,
        base_retry_delay: float = 1.0,
        max_retry_delay: float = 60.0,
        token_refresh_margin_seconds: float = 300.0,
        storage_root: Path | str = DEFAULT_APPROVED_STORAGE_ROOT,
    ) -> None:
        super().__init__(
            client=client,
            timeout_seconds=timeout_seconds,
            max_size_bytes=max_size_bytes,
            chunk_size=chunk_size,
            max_retries=max_retries,
            base_retry_delay=base_retry_delay,
            max_retry_delay=max_retry_delay,
        )
        if not token_url or not token_url.strip():
            raise ValueError("MPC token URL is required.")
        self._token_url = token_url.strip().rstrip("/")
        self._token_refresh_margin_seconds = token_refresh_margin_seconds
        self._storage_root = Path(storage_root)
        self._token_lock = Lock()
        self._acquisition_lock = Lock()
        self._tokens: dict[str, tuple[str, float]] = {}

    def get_sas_token(self, collection: str, force_refresh: bool = False) -> str:
        """Obtain or refresh an anonymous SAS token for the specified STAC collection."""
        col = collection.strip().lower()
        if col not in {"sentinel-1-grd", "sentinel-2-l2a"}:
            if "sentinel-1" in col or "s1" in col:
                col = "sentinel-1-grd"
            elif "sentinel-2" in col or "s2" in col:
                col = "sentinel-2-l2a"
            else:
                raise TransportError(
                    f"Unsupported MPC collection for SAS token: {collection}",
                    category="unsupported_collection",
                )

        now_mono = time.monotonic()
        with self._token_lock:
            if not force_refresh and col in self._tokens:
                token, expires_mono = self._tokens[col]
                if now_mono < expires_mono:
                    return token

        target_url = f"{self._token_url}/{col}"
        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                resp = self._client.get(target_url, timeout=self._timeout_seconds)
                if resp.status_code in {401, 403}:
                    raise TransportAuthenticationError("MPC SAS token service rejected the request.")
                if resp.status_code == 429:
                    retry_after = resp.headers.get("Retry-After")
                    wait_sec = (
                        int(retry_after)
                        if retry_after and retry_after.isdigit()
                        else int(self._base_retry_delay * (2 ** attempt))
                    )
                    if attempt < self._max_retries:
                        time.sleep(wait_sec)
                        continue
                    raise TransportRateLimitedError(
                        "MPC token service rate limit reached.", retry_after_seconds=wait_sec
                    )
                if resp.status_code >= 500:
                    if attempt < self._max_retries:
                        delay = min(
                            self._base_retry_delay * (2 ** attempt) + random.uniform(0.1, 0.4),
                            self._max_retry_delay,
                        )
                        time.sleep(delay)
                        continue
                    raise TransportUnavailableError(
                        f"MPC token service returned HTTP {resp.status_code}."
                    )
                if resp.status_code >= 400:
                    raise TransportUnavailableError(
                        f"MPC token service returned HTTP {resp.status_code}."
                    )

                data = resp.json()
                token = data.get("token")
                if not token or not isinstance(token, str):
                    raise TransportError(
                        "MPC token service returned invalid token payload.",
                        category="malformed_response",
                    )

                expiry_str = data.get("msft:expiry")
                lifetime_seconds = 2700.0
                if expiry_str and isinstance(expiry_str, str):
                    try:
                        clean_exp = expiry_str.replace("Z", "+00:00")
                        exp_dt = datetime.fromisoformat(clean_exp)
                        now_dt = datetime.now(exp_dt.tzinfo)
                        diff = (exp_dt - now_dt).total_seconds()
                        if diff > 60:
                            lifetime_seconds = diff
                    except Exception:
                        pass

                usable_lifetime = max(60.0, lifetime_seconds - self._token_refresh_margin_seconds)
                with self._token_lock:
                    self._tokens[col] = (token, time.monotonic() + usable_lifetime)
                return token

            except (httpx.TimeoutException, httpx.ConnectError) as exc:
                last_exc = exc
                if attempt < self._max_retries:
                    delay = min(
                        self._base_retry_delay * (2 ** attempt) + random.uniform(0.1, 0.4),
                        self._max_retry_delay,
                    )
                    time.sleep(delay)
                    continue
                raise TransportTimeoutError(f"MPC token request timed out: {exc}") from exc

        raise TransportUnavailableError("Failed to obtain MPC SAS token after retries.") from last_exc

    def resolve_asset_url(
        self,
        asset: ProviderAsset,
        product: SatelliteProductModel | None = None,
        collection: str | None = None,
    ) -> str:
        """Append SAS token to asset href. Redacts sensitive parameters in errors."""
        if not asset.href:
            raise AssetUnavailableError("Asset has no download URL.")

        col = collection or (product.collection if product else None)
        if not col:
            if asset.name.lower() in {"vv", "vh"}:
                col = "sentinel-1-grd"
            else:
                col = "sentinel-2-l2a"

        sas_token = self.get_sas_token(col)
        delim = "&" if "?" in asset.href else "?"
        signed_url = f"{asset.href}{delim}{sas_token}"
        _validate_download_url(signed_url)
        return signed_url

    def _select_primary_asset(
        self, assets: Sequence[ProviderAsset], collection: str
    ) -> ProviderAsset:
        col = (collection or "").lower()
        if "sentinel-1" in col or "s1" in col:
            for name in ("vv", "vh"):
                for a in assets:
                    if a.name.lower() == name:
                        return a
        elif "sentinel-2" in col or "s2" in col:
            for name in ("b04", "visual", "rendered_preview", "b03", "b08"):
                for a in assets:
                    if a.name.lower() == name:
                        return a
        return assets[0]

    def _verify_raster_readability(self, file_path: Path) -> None:
        """Verify that downloaded file is a genuinely readable, valid raster using rasterio."""
        if not RASTERIO_AVAILABLE or rasterio is None:
            with open(file_path, "rb") as f:
                header = f.read(4)
                if header not in (b"II*\x00", b"MM\x00*"):
                    raise TransportError("File is not a valid TIFF image.", category="invalid_raster")
            return

        try:
            with rasterio.open(file_path) as src:
                if src.width <= 0 or src.height <= 0 or src.count < 1:
                    raise TransportError(
                        f"Raster dimensions invalid: {src.width}x{src.height}, count={src.count}",
                        category="invalid_raster",
                    )
                w = min(10, src.width)
                h = min(10, src.height)
                _ = src.read(1, window=Window(0, 0, w, h))
        except Exception as exc:
            raise TransportError(
                f"Raster failed verification and readability check: {exc}",
                category="invalid_raster",
            ) from exc

    def open(self, product: SatelliteProductModel) -> DownloadSource:
        """Open a bounded download stream for the primary data asset of product."""
        selection = select_data_assets(product)
        asset = self._select_primary_asset(selection.assets, product.collection)

        incoming_dir = self._storage_root / "incoming"
        incoming_dir.mkdir(parents=True, exist_ok=True)
        _validate_storage_path(incoming_dir, self._storage_root)

        tmp_filename = f"mpc_{product.provider_product_id}_{asset.name}_{int(time.time() * 1000)}.tmp"
        tmp_path = incoming_dir / tmp_filename
        _validate_storage_path(tmp_path, self._storage_root)

        with self._acquisition_lock:
            try:
                signed_url = self.resolve_asset_url(asset, product)
                hasher = hashlib.sha256()
                total_bytes = 0

                for attempt in range(self._max_retries + 1):
                    try:
                        with self._client.stream("GET", signed_url, timeout=self._timeout_seconds) as response:
                            if response.status_code in {401, 403}:
                                if attempt == 0:
                                    signed_url = self.resolve_asset_url(asset, product)
                                    continue
                                raise TransportAuthenticationError(
                                    "MPC download rejected (SAS token expired or unauthorized)."
                                )
                            if response.status_code == 429:
                                retry_after = response.headers.get("Retry-After")
                                wait_sec = int(retry_after) if retry_after and retry_after.isdigit() else 2
                                time.sleep(wait_sec)
                                continue
                            if response.status_code >= 400:
                                raise TransportUnavailableError(
                                    f"MPC returned HTTP {response.status_code}."
                                )

                            content_length = response.headers.get("Content-Length")
                            if content_length is not None:
                                declared = int(content_length)
                                if asset.size_bytes is not None and declared != asset.size_bytes:
                                    raise TransportError(
                                        f"Content-Length {declared} does not match expected {asset.size_bytes}.",
                                        category="size_mismatch",
                                    )

                            with open(tmp_path, "wb") as f_out:
                                for chunk in response.iter_bytes(chunk_size=self._chunk_size):
                                    total_bytes += len(chunk)
                                    if total_bytes > self._max_size_bytes:
                                        raise TransportError(
                                            f"Download exceeded maximum size {self._max_size_bytes} bytes.",
                                            category="size_exceeded",
                                        )
                                    hasher.update(chunk)
                                    f_out.write(chunk)
                        break
                    except (httpx.TimeoutException, httpx.ConnectError) as exc:
                        if attempt < self._max_retries:
                            time.sleep(self._base_retry_delay * (2 ** attempt))
                            continue
                        raise TransportTimeoutError(f"MPC download timed out: {exc}") from exc

                computed_sha256 = hasher.hexdigest()

                if asset.checksum and asset.checksum.lower() != computed_sha256.lower():
                    raise TransportError(
                        f"Checksum mismatch: expected {asset.checksum}, got {computed_sha256}",
                        category="checksum_mismatch",
                    )

                if (
                    asset.href
                    and (asset.href.lower().endswith((".tif", ".tiff")) or (asset.media_type and "tiff" in asset.media_type))
                ):
                    self._verify_raster_readability(tmp_path)

                def chunks_generator() -> Iterable[bytes]:
                    try:
                        with open(tmp_path, "rb") as f_in:
                            while True:
                                block = f_in.read(self._chunk_size)
                                if not block:
                                    break
                                yield block
                    finally:
                        if tmp_path.exists():
                            try:
                                tmp_path.unlink()
                            except OSError:
                                pass

                return DownloadSource(
                    chunks=chunks_generator(),
                    size_bytes=total_bytes,
                    sha256=computed_sha256,
                )

            except Exception:
                if tmp_path.exists():
                    try:
                        tmp_path.unlink()
                    except OSError:
                        pass
                raise

    def acquire_aoi_cropped(
        self,
        product: SatelliteProductModel,
        aoi_bbox: tuple[float, float, float, float],
        assets: Sequence[str] | None = None,
        output_dir: Path | None = None,
    ) -> dict[str, Any]:
        """Perform bounded AOI windowed reads from remote COGs, writing cropped GeoTIFFs to Drive F:."""
        min_lon, min_lat, max_lon, max_lat = aoi_bbox
        if not all(math.isfinite(x) for x in aoi_bbox):
            raise ValueError("AOI bounding box coordinates must be finite numbers.")
        if not (-180.0 <= min_lon < max_lon <= 180.0 and -90.0 <= min_lat < max_lat <= 90.0):
            raise ValueError(f"Invalid AOI bounding box coordinates: {aoi_bbox}")

        if not RASTERIO_AVAILABLE or rasterio is None:
            raise TransportError("Rasterio is required for AOI windowed cropping.", category="dependency_missing")

        target_dir = Path(output_dir) if output_dir else (self._storage_root / "raw" / product.provider_product_id)
        target_dir = _validate_storage_path(target_dir, self._storage_root)
        target_dir.mkdir(parents=True, exist_ok=True)

        all_assets = _deserialize_assets(product.asset_metadata)
        asset_map = {a.name.lower(): a for a in all_assets if a.href}

        col = (product.collection or "").lower()
        if assets:
            target_asset_names = [a.lower() for a in assets]
        elif "sentinel-1" in col or "s1" in col:
            target_asset_names = ["vv"]
            if "vh" in asset_map:
                target_asset_names.append("vh")
        else:
            target_asset_names = [k for k in ("b03", "b04", "b08", "b11", "scl") if k in asset_map]
            if not target_asset_names:
                target_asset_names = [a.name.lower() for a in all_assets if "data" in a.roles][:3]

        if not target_asset_names:
            raise AssetUnavailableError("No matching assets found for AOI cropping.")

        acquired_assets: list[dict[str, Any]] = []
        total_bytes = 0

        with self._acquisition_lock:
            for asset_key in target_asset_names:
                asset = asset_map.get(asset_key)
                if not asset:
                    raise AssetUnavailableError(
                        f"Requested asset '{asset_key}' not found in product {product.provider_product_id}"
                    )

                signed_url = self.resolve_asset_url(asset, product)
                out_file = target_dir / f"{product.provider_product_id}_{asset.name}_crop.tif"
                _validate_storage_path(out_file, self._storage_root)

                last_crop_exc = None
                for attempt in range(self._max_retries + 1):
                    try:
                        with rasterio.open(signed_url) as src:
                            src_crs = src.crs
                            src_transform = src.transform
                            if not src_crs:
                                meta = product.asset_metadata or {}
                                proj_code = meta.get("proj:code") or (f"EPSG:{meta.get('proj:epsg')}" if meta.get("proj:epsg") else "EPSG:4326")
                                try:
                                    src_crs = CRS.from_string(proj_code) if isinstance(proj_code, str) and CRS else proj_code
                                except Exception:
                                    src_crs = CRS.from_string("EPSG:4326") if CRS else None

                                proj_trans = meta.get("proj:transform")
                                if proj_trans and len(proj_trans) >= 6 and Affine:
                                    src_transform = Affine(*proj_trans[:6])
                                elif product.bbox_west is not None and product.bbox_east is not None and Affine:
                                    res_x = (product.bbox_east - product.bbox_west) / max(1, src.width)
                                    res_y = (product.bbox_north - product.bbox_south) / max(1, src.height)
                                    src_transform = Affine.translation(product.bbox_west, product.bbox_north) @ Affine.scale(res_x, -res_y)

                            aoi_x_min, aoi_y_min, aoi_x_max, aoi_y_max = transform_bounds(
                                "EPSG:4326", src_crs, min_lon, min_lat, max_lon, max_lat
                            )
                            if src.crs:
                                s_b = src.bounds
                                s_b_left, s_b_bottom, s_b_right, s_b_top = s_b.left, s_b.bottom, s_b.right, s_b.top
                            else:
                                corners_x = [src_transform.c, src_transform.c + src.width * src_transform.a]
                                corners_y = [src_transform.f, src_transform.f + src.height * src_transform.e]
                                s_b_left, s_b_right = min(corners_x), max(corners_x)
                                s_b_bottom, s_b_top = min(corners_y), max(corners_y)

                            crop_x_min = max(aoi_x_min, s_b_left)
                            crop_y_min = max(aoi_y_min, s_b_bottom)
                            crop_x_max = min(aoi_x_max, s_b_right)
                            crop_y_max = min(aoi_y_max, s_b_top)

                            if crop_x_min >= crop_x_max or crop_y_min >= crop_y_max:
                                raise TransportError(
                                    f"AOI does not intersect product footprint for asset {asset.name}.",
                                    category="no_intersection",
                                )

                            win = from_bounds(crop_x_min, crop_y_min, crop_x_max, crop_y_max, transform=src_transform)
                            col_off = max(0, min(src.width - 1, int(win.col_off)))
                            row_off = max(0, min(src.height - 1, int(win.row_off)))
                            w = max(1, min(src.width - col_off, int(win.width)))
                            h = max(1, min(src.height - row_off, int(win.height)))
                            clamped_win = Window(col_off, row_off, w, h)

                            data = src.read(window=clamped_win)
                            out_transform = window_transform(clamped_win, src_transform)

                            with rasterio.open(
                                out_file,
                                "w",
                                driver="GTiff",
                                height=h,
                                width=w,
                                count=data.shape[0],
                                dtype=data.dtype,
                                crs=src_crs,
                                transform=out_transform,
                                nodata=src.nodata,
                                compress="deflate",
                            ) as dst:
                                dst.write(data)

                        self._verify_raster_readability(out_file)
                        sha256 = self._file_sha256(out_file)
                        size_bytes = out_file.stat().st_size
                        total_bytes += size_bytes

                        acquired_assets.append({
                            "name": asset.name,
                            "file_path": str(out_file),
                            "width": w,
                            "height": h,
                            "crs": str(src_crs),
                            "resolution": (abs(src_transform.a), abs(src_transform.e)),
                            "size_bytes": size_bytes,
                            "sha256": sha256,
                        })
                        break

                    except Exception as exc:
                        last_crop_exc = exc
                        if out_file.exists():
                            try:
                                out_file.unlink()
                            except OSError:
                                pass
                        if isinstance(exc, (TransportError, AssetUnavailableError)):
                            raise
                        if attempt < self._max_retries:
                            time.sleep(self._base_retry_delay * (2 ** attempt))
                            continue
                        raise TransportError(f"Failed to acquire AOI crop for asset {asset.name}: {exc}") from exc

        return {
            "product_id": product.provider_product_id,
            "collection": product.collection,
            "aoi_bbox": aoi_bbox,
            "acquired_assets": acquired_assets,
            "total_bytes": total_bytes,
        }

    def _file_sha256(self, path: Path) -> str:
        hasher = hashlib.sha256()
        with open(path, "rb") as f:
            while chunk := f.read(self._chunk_size):
                hasher.update(chunk)
        return hasher.hexdigest()


__all__ = [
    "TransportError",
    "AssetSelectionError",
    "AssetUnavailableError",
    "TransportTimeoutError",
    "TransportRateLimitedError",
    "TransportAuthenticationError",
    "TransportUnavailableError",
    "AssetSelection",
    "select_data_assets",
    "MockDownloadTransport",
    "HttpDownloadTransport",
    "CdseDownloadTransport",
    "MpcDownloadTransport",
    "_validate_download_url",
    "_validate_storage_path",
    "_deserialize_assets",
]