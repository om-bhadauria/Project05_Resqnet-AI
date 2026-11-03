"""Offline CDSE readiness preflight.

This module answers one question without contacting any external service: is
the local configuration, authorization flag, and storage repository ready for
a later *authorized* Sentinel-1 catalog discovery session?

It never authenticates, never requests a token, never calls STAC/OData/S3, and
never downloads imagery. A complete configuration shape is reported as
``CONFIGURED_NOT_VERIFIED`` until a real authentication test is completed in a
later authorized phase. Secret values are never included in the report.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
import re
from typing import Callable
from urllib.parse import urlparse

from app.core.config import Settings
from app.satellite.authentication import (
    AuthenticationVerification,
    credential_issue,
)
from app.satellite.provider import SUPPORTED_COLLECTIONS, satellite_configuration_status
from app.storage.config import StorageConfig
from app.storage.errors import StorageConfigurationError
from app.storage.service import StorageService


class ReadinessStatus(str, Enum):
    NOT_CONFIGURED = "NOT_CONFIGURED"
    CONFIGURED_NOT_VERIFIED = "CONFIGURED_NOT_VERIFIED"
    AUTHENTICATED_NOT_AUTHORIZED = "AUTHENTICATED_NOT_AUTHORIZED"
    READY_FOR_AUTHORIZED_DISCOVERY = "READY_FOR_AUTHORIZED_DISCOVERY"
    BLOCKED = "BLOCKED"


READINESS_LIMITATIONS = (
    "Offline preflight only unless --verify-auth is used; it makes no STAC, OData, S3, or download request.",
    "Credential presence and shape do not prove the credentials are valid or that the CDSE account is verified.",
    "A verification makes one OAuth token request. It is held in memory for this run only and is never stored.",
    "Verified authentication does not authorize catalog discovery; that requires its own operator flag.",
    "Storage checks read existing capacity only; they create no files and delete nothing.",
    "Catalog discovery remains read-only: no imagery is downloaded and no raster processing is enabled.",
)

_URL_CREDENTIALS = re.compile(r"(?i)(https?://)[^/@\s]+@")
_BEARER = re.compile(r"(?i)(authorization\s*:\s*bearer\s+)[^\s,;]+")
_NAMED_SECRET = re.compile(
    r"(?i)((?:access_token|refresh_token|client_secret|client_id|password|secret)"
    r"\s*[=:]\s*)[^\s,;&]+"
)


def redact_text(text: str, settings: Settings | None = None) -> str:
    """Return ``text`` with configured credentials and token-like values hidden.

    The configured client ID and secret are replaced literally before generic
    patterns run, so even a short or unusual value cannot survive in an error
    message. This function is safe to call when settings could not be loaded.
    """

    redacted = str(text)
    if settings is not None:
        for value in (
            settings.satellite_client_secret,
            settings.satellite_client_id,
        ):
            if value and value.strip():
                redacted = redacted.replace(value, "[REDACTED]")
    redacted = _URL_CREDENTIALS.sub(r"\1[REDACTED]@", redacted)
    redacted = _BEARER.sub(r"\1[REDACTED]", redacted)
    redacted = _NAMED_SECRET.sub(r"\1[REDACTED]", redacted)
    return redacted


@dataclass(frozen=True)
class AuthenticationReadiness:
    configured: bool
    verified: bool
    live_test_authorized: bool
    verification_attempted: bool
    outcome: str
    detail: str
    expires_in_seconds: int | None = None
    retry_after_seconds: int | None = None
    verified_at: datetime | None = None


@dataclass(frozen=True)
class CatalogAdapterReadiness:
    available: bool
    catalog_url_configured: bool
    token_url_configured: bool
    catalog_url_shape_valid: bool
    token_url_shape_valid: bool
    collections: tuple[str, ...]
    detail: str


@dataclass(frozen=True)
class StorageReadiness:
    enabled: bool
    root_configured: bool
    root_label: str | None
    root_exists: bool
    root_writable: bool
    layout_complete: bool
    volume_total_bytes: int | None
    volume_free_bytes: int | None
    quota_bytes: int
    reserve_bytes: int
    used_bytes: int
    quota_remaining_bytes: int
    max_product_bytes: int
    free_above_reserve_bytes: int
    capacity_fits_volume: bool
    reserve_satisfied: bool
    product_headroom_satisfied: bool
    quota_headroom_satisfied: bool
    ready: bool
    detail: str
    blockers: tuple[str, ...]

    def as_dict(self) -> dict:
        return {
            "enabled": self.enabled,
            "root_configured": self.root_configured,
            "root_label": self.root_label,
            "root_exists": self.root_exists,
            "root_writable": self.root_writable,
            "layout_complete": self.layout_complete,
            "volume_total_bytes": self.volume_total_bytes,
            "volume_free_bytes": self.volume_free_bytes,
            "quota_bytes": self.quota_bytes,
            "reserve_bytes": self.reserve_bytes,
            "used_bytes": self.used_bytes,
            "quota_remaining_bytes": self.quota_remaining_bytes,
            "max_product_bytes": self.max_product_bytes,
            "free_above_reserve_bytes": self.free_above_reserve_bytes,
            "capacity_fits_volume": self.capacity_fits_volume,
            "reserve_satisfied": self.reserve_satisfied,
            "product_headroom_satisfied": self.product_headroom_satisfied,
            "quota_headroom_satisfied": self.quota_headroom_satisfied,
            "ready": self.ready,
            "detail": self.detail,
            "blockers": list(self.blockers),
        }


@dataclass(frozen=True)
class CdseReadinessReport:
    status: ReadinessStatus
    generated_at: datetime
    provider: str
    configuration_status: str
    authentication: AuthenticationReadiness
    catalog_adapter: CatalogAdapterReadiness
    live_discovery_authorized: bool
    live_discovery_detail: str
    storage: StorageReadiness
    blockers: tuple[str, ...]
    limitations: tuple[str, ...]
    network_calls_made: bool = False

    def as_dict(self) -> dict:
        return {
            "status": self.status.value,
            "generated_at": self.generated_at.astimezone(timezone.utc)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z"),
            "network_calls_made": self.network_calls_made,
            "provider": self.provider,
            "configuration_status": self.configuration_status,
            "authentication": {
                "configured": self.authentication.configured,
                "verified": self.authentication.verified,
                "live_test_authorized": self.authentication.live_test_authorized,
                "verification_attempted": self.authentication.verification_attempted,
                "outcome": self.authentication.outcome,
                "detail": self.authentication.detail,
                "expires_in_seconds": self.authentication.expires_in_seconds,
                "retry_after_seconds": self.authentication.retry_after_seconds,
                "verified_at": (
                    self.authentication.verified_at.astimezone(timezone.utc)
                    .isoformat(timespec="seconds")
                    .replace("+00:00", "Z")
                    if self.authentication.verified_at is not None
                    else None
                ),
            },
            "catalog_adapter": {
                "available": self.catalog_adapter.available,
                "catalog_url_configured": self.catalog_adapter.catalog_url_configured,
                "token_url_configured": self.catalog_adapter.token_url_configured,
                "catalog_url_shape_valid": self.catalog_adapter.catalog_url_shape_valid,
                "token_url_shape_valid": self.catalog_adapter.token_url_shape_valid,
                "collections": list(self.catalog_adapter.collections),
                "detail": self.catalog_adapter.detail,
            },
            "live_discovery": {
                "authorized": self.live_discovery_authorized,
                "detail": self.live_discovery_detail,
            },
            "storage": self.storage.as_dict(),
            "blockers": list(self.blockers),
            "limitations": list(self.limitations),
        }


def _url_issue(value: str, label: str) -> str | None:
    if not value:
        return f"{label} is missing."
    try:
        parsed = urlparse(value)
    except ValueError:
        return f"{label} is not a valid URL."
    if parsed.scheme != "https":
        return f"{label} must use https."
    if not parsed.hostname:
        return f"{label} must include a host."
    if parsed.username or parsed.password:
        return f"{label} must not embed credentials."
    return None


def _storage_readiness(
    settings: Settings,
    storage_service: StorageService | None,
) -> StorageReadiness:
    root = Path(settings.storage_root)
    root_configured = bool(str(settings.storage_root).strip())
    root_label = root.name or None
    try:
        config = StorageConfig.from_settings(settings)
        service = storage_service or StorageService(config)
        snapshot = service.snapshot()
    except StorageConfigurationError as exc:
        return StorageReadiness(
            enabled=settings.storage_enabled,
            root_configured=root_configured,
            root_label=root_label,
            root_exists=False,
            root_writable=False,
            layout_complete=False,
            volume_total_bytes=None,
            volume_free_bytes=None,
            quota_bytes=settings.storage_quota_bytes,
            reserve_bytes=settings.storage_reserve_bytes,
            used_bytes=0,
            quota_remaining_bytes=settings.storage_quota_bytes,
            max_product_bytes=settings.storage_max_product_bytes,
            free_above_reserve_bytes=0,
            capacity_fits_volume=False,
            reserve_satisfied=False,
            product_headroom_satisfied=False,
            quota_headroom_satisfied=False,
            ready=False,
            detail=redact_text(f"Storage configuration is invalid: {exc}", settings),
            blockers=("storage_configuration_invalid",),
        )

    blockers: list[str] = []
    if not snapshot.enabled:
        blockers.append("storage_disabled")
    if not snapshot.root_exists:
        blockers.append("storage_root_missing")
    elif not snapshot.root_writable:
        blockers.append("storage_root_not_writable")
    if snapshot.missing_directories:
        blockers.append("storage_layout_incomplete")

    total = snapshot.volume_total_bytes
    free = snapshot.volume_free_bytes
    capacity_fits = (
        total is not None and snapshot.quota_bytes + snapshot.reserve_bytes <= total
    )
    if total is None:
        blockers.append("storage_capacity_unreadable")
    elif not capacity_fits:
        blockers.append("storage_quota_reserve_exceed_volume")

    reserve_satisfied = free is not None and free >= snapshot.reserve_bytes
    free_above_reserve = max(0, (free or 0) - snapshot.reserve_bytes)
    product_headroom = (
        free is not None and free_above_reserve >= snapshot.max_product_bytes
    )
    quota_headroom = snapshot.quota_remaining_bytes >= snapshot.max_product_bytes
    if free is None:
        pass
    elif not reserve_satisfied:
        blockers.append("storage_free_below_reserve")
    elif not product_headroom:
        blockers.append("storage_insufficient_product_headroom")
    if not quota_headroom:
        blockers.append("storage_quota_headroom_too_small")
    if snapshot.configuration_error:
        blockers.append("storage_configuration_invalid")

    ready = (
        snapshot.ready
        and capacity_fits
        and reserve_satisfied
        and product_headroom
        and quota_headroom
    )
    if ready:
        detail = "Storage root is accessible and one maximum-size product fits above the reserve."
    elif not snapshot.root_exists:
        detail = "The configured storage root does not exist."
    elif not snapshot.root_writable:
        detail = "The configured storage root is not writable."
    elif snapshot.missing_directories:
        detail = "The storage layout is incomplete."
    elif not capacity_fits:
        detail = "Quota plus reserve exceed the actual volume capacity."
    elif not reserve_satisfied:
        detail = "Free space is below the configured reserve."
    elif not product_headroom:
        detail = "Free space above the reserve cannot fit one maximum-size product."
    elif not quota_headroom:
        detail = "The remaining logical quota cannot fit one maximum-size product."
    else:
        detail = "Storage is not ready."

    return StorageReadiness(
        enabled=snapshot.enabled,
        root_configured=root_configured,
        root_label=root_label,
        root_exists=snapshot.root_exists,
        root_writable=snapshot.root_writable,
        layout_complete=not snapshot.missing_directories,
        volume_total_bytes=total,
        volume_free_bytes=free,
        quota_bytes=snapshot.quota_bytes,
        reserve_bytes=snapshot.reserve_bytes,
        used_bytes=snapshot.used_bytes,
        quota_remaining_bytes=snapshot.quota_remaining_bytes,
        max_product_bytes=snapshot.max_product_bytes,
        free_above_reserve_bytes=free_above_reserve,
        capacity_fits_volume=capacity_fits,
        reserve_satisfied=reserve_satisfied,
        product_headroom_satisfied=product_headroom,
        quota_headroom_satisfied=quota_headroom,
        ready=ready,
        detail=detail,
        blockers=tuple(blockers),
    )


def build_cdse_readiness(
    settings: Settings,
    *,
    storage_service: StorageService | None = None,
    verification: AuthenticationVerification | None = None,
    clock: Callable[[], datetime] | None = None,
) -> CdseReadinessReport:
    """Build a truthful readiness report.

    Without ``verification`` the report is strictly offline. A verification
    supplied by the CLI was produced by one authorized OAuth token request; it
    is used only to describe this run and is never treated as discovery
    authorization.
    """

    now = (clock or (lambda: datetime.now(timezone.utc)))()
    provider = settings.satellite_provider
    client_id_issue = credential_issue(
        settings.satellite_client_id, "Copernicus client ID"
    )
    client_secret_issue = credential_issue(
        settings.satellite_client_secret, "Copernicus client secret"
    )
    if (
        not client_id_issue
        and not client_secret_issue
        and settings.satellite_client_id == settings.satellite_client_secret
    ):
        client_secret_issue = "Copernicus client secret must differ from the client ID."

    catalog_url_issue = _url_issue(
        settings.satellite_catalog_url, "Satellite catalog URL"
    )
    token_url_issue = _url_issue(settings.satellite_token_url, "Satellite token URL")
    settings_issues: list[str] = []
    if settings.satellite_timeout_seconds <= 0:
        settings_issues.append("Satellite timeout must be positive.")
    if not 1 <= settings.satellite_max_results <= 200:
        settings_issues.append("Satellite max results must be between 1 and 200.")

    blockers: list[str] = []
    if provider == "disabled":
        blockers.append("satellite_provider_disabled")
    elif provider != "copernicus_cdse":
        blockers.append("satellite_provider_unsupported")
    if client_id_issue:
        blockers.append("copernicus_client_id_missing_or_invalid")
    if client_secret_issue:
        blockers.append("copernicus_client_secret_missing_or_invalid")
    if catalog_url_issue:
        blockers.append("satellite_catalog_url_invalid")
    if token_url_issue:
        blockers.append("satellite_token_url_invalid")
    if settings_issues:
        blockers.append("satellite_settings_invalid")

    storage = _storage_readiness(settings, storage_service)
    blockers.extend(storage.blockers)

    credentials_complete = not client_id_issue and not client_secret_issue
    credentials_absent = (
        not settings.satellite_client_id and not settings.satellite_client_secret
    )
    configured = credentials_complete and provider == "copernicus_cdse"
    verification_attempted = bool(verification and verification.attempted)
    verified = bool(verification and verification.verified)
    if verification is not None and verification_attempted and not verified:
        blockers.append("cdse_authentication_failed")
    if verification is not None:
        auth_detail = verification.detail
        auth_outcome = verification.outcome
        auth_expires_in = verification.expires_in_seconds
        auth_retry_after = verification.retry_after_seconds
        verified_at = verification.performed_at if verified else None
    else:
        auth_outcome = "not_attempted"
        auth_expires_in = None
        auth_retry_after = None
        verified_at = None
        if configured:
            auth_detail = (
                "CDSE OAuth client credentials are present with a valid shape; "
                "authentication has not been verified in this run."
            )
        else:
            auth_detail = "CDSE authentication is not configured for use."
    authentication = AuthenticationReadiness(
        configured=configured,
        verified=verified,
        live_test_authorized=settings.satellite_live_auth_authorized,
        verification_attempted=verification_attempted,
        outcome=auth_outcome,
        detail=auth_detail,
        expires_in_seconds=auth_expires_in,
        retry_after_seconds=auth_retry_after,
        verified_at=verified_at,
    )
    adapter_available = (
        provider == "copernicus_cdse"
        and credentials_complete
        and not catalog_url_issue
        and not token_url_issue
        and not settings_issues
    )
    catalog_adapter = CatalogAdapterReadiness(
        available=adapter_available,
        catalog_url_configured=bool(settings.satellite_catalog_url.strip()),
        token_url_configured=bool(settings.satellite_token_url.strip()),
        catalog_url_shape_valid=catalog_url_issue is None,
        token_url_shape_valid=token_url_issue is None,
        collections=tuple(SUPPORTED_COLLECTIONS),
        detail=(
            "The offline-configured catalog adapter is available; no catalog request was made."
            if adapter_available
            else "The catalog adapter is not available until provider configuration is complete and valid."
        ),
    )

    if provider == "disabled":
        status = ReadinessStatus.NOT_CONFIGURED
    elif provider != "copernicus_cdse" or credentials_absent:
        status = ReadinessStatus.NOT_CONFIGURED
    elif blockers:
        status = ReadinessStatus.BLOCKED
    elif verified and settings.satellite_live_discovery_authorized:
        status = ReadinessStatus.READY_FOR_AUTHORIZED_DISCOVERY
    elif verified:
        status = ReadinessStatus.AUTHENTICATED_NOT_AUTHORIZED
    else:
        status = ReadinessStatus.CONFIGURED_NOT_VERIFIED

    if verified and settings.satellite_live_discovery_authorized:
        live_detail = (
            "Live CDSE discovery is explicitly authorized and authentication "
            "was verified in this run. This report does not itself make a "
            "catalog request."
        )
    elif verified:
        live_detail = (
            "Authentication was verified in this run, but live CDSE discovery "
            "is not authorized. Set RESQNET_SATELLITE_LIVE_DISCOVERY_AUTHORIZED=true "
            "only for an approved discovery window."
        )
    elif settings.satellite_live_discovery_authorized:
        live_detail = (
            "Live CDSE discovery is explicitly authorized by configuration, "
            "but authentication is unverified. This flag alone makes no request."
        )
    else:
        live_detail = (
            "Live CDSE discovery is not authorized. Set "
            "RESQNET_SATELLITE_LIVE_DISCOVERY_AUTHORIZED=true only after operator approval."
        )

    return CdseReadinessReport(
        status=status,
        generated_at=now,
        provider=provider,
        configuration_status=satellite_configuration_status(settings),
        authentication=authentication,
        catalog_adapter=catalog_adapter,
        live_discovery_authorized=settings.satellite_live_discovery_authorized,
        live_discovery_detail=live_detail,
        storage=storage,
        blockers=tuple(dict.fromkeys(blockers)),
        limitations=READINESS_LIMITATIONS,
        network_calls_made=verification_attempted,
    )


if __name__ == "__main__":  # pragma: no cover - thin CLI entry point
    from app.satellite.preflight_cli import main

    raise SystemExit(main())
