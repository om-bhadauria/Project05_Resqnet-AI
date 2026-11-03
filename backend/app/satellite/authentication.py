"""One-shot CDSE OAuth2 client-credentials verification (Phase 2B.1B).

The module reuses :class:`CopernicusCatalogProvider` for the token request so
there is one authentication implementation. It makes exactly one request to
the configured token endpoint and never calls the catalog, OData, S3, or a
download endpoint.

The access token is never returned, logged, or persisted. A verification is a
current-process observation only: it is not written to the database or a file,
and it does not authorize catalog discovery.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from typing import Callable
from urllib.parse import urlparse

import httpx

from app.core.config import Settings
from app.satellite.provider import (
    COPERNICUS_PROVIDER,
    CopernicusCatalogProvider,
    SatelliteAuthenticationError,
    SatelliteMalformedResponse,
    SatelliteProviderError,
    SatelliteProviderNotConfigured,
    SatelliteProviderTimeout,
    SatelliteProviderUnavailable,
    SatelliteRateLimited,
)


OUTCOME_NOT_AUTHORIZED = "not_authorized"
OUTCOME_NOT_CONFIGURED = "not_configured"
OUTCOME_VERIFIED = "verified"
OUTCOME_INVALID_CREDENTIALS = "invalid_credentials"
OUTCOME_FORBIDDEN = "forbidden"
OUTCOME_AUTHENTICATION_REJECTED = "authentication_rejected"
OUTCOME_RATE_LIMITED = "rate_limited"
OUTCOME_TIMEOUT = "timeout"
OUTCOME_NETWORK_ERROR = "network_error"
OUTCOME_PROVIDER_ERROR = "provider_error"
OUTCOME_MALFORMED_RESPONSE = "malformed_response"
OUTCOME_INVALID_CONFIGURATION = "invalid_configuration"

PLACEHOLDER_CREDENTIALS = frozenset(
    {
        "changeme",
        "change-me",
        "placeholder",
        "your-client-id",
        "your-client-secret",
        "client-id",
        "client-secret",
    }
)


def credential_issue(value: str, label: str) -> str | None:
    """Describe why a credential is unusable, without echoing its value."""

    if not value:
        return f"{label} is missing."
    if any(character.isspace() for character in value):
        return f"{label} contains whitespace."
    if value.lower() in PLACEHOLDER_CREDENTIALS or (
        value.startswith("<") and value.endswith(">")
    ):
        return f"{label} looks like a placeholder value."
    return None


@dataclass(frozen=True)
class AuthenticationVerification:
    """Safe, redacted result of one authentication attempt.

    There is deliberately no field for an access token, authorization header,
    client secret, or provider response body.
    """

    attempted: bool
    authorized: bool
    verified: bool
    outcome: str
    detail: str
    retry_after_seconds: int | None = None
    expires_in_seconds: int | None = None
    performed_at: datetime | None = None

    def as_dict(self) -> dict:
        performed = (
            self.performed_at.astimezone(timezone.utc)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z")
            if self.performed_at is not None
            else None
        )
        return {
            "attempted": self.attempted,
            "authorized": self.authorized,
            "verified": self.verified,
            "outcome": self.outcome,
            "detail": self.detail,
            "retry_after_seconds": self.retry_after_seconds,
            "expires_in_seconds": self.expires_in_seconds,
            "performed_at": performed,
        }


def _credential_blocker(settings: Settings) -> str | None:
    issue = credential_issue(settings.satellite_client_id, "Copernicus client ID")
    if issue is None:
        issue = credential_issue(
            settings.satellite_client_secret, "Copernicus client secret"
        )
    if issue is None and settings.satellite_client_id == settings.satellite_client_secret:
        issue = "Copernicus client secret must differ from the client ID."
    return issue


def _transport_configuration_issue(settings: Settings) -> str | None:
    """Reject unsafe transport settings before any credential leaves the host."""

    try:
        parsed = urlparse(settings.satellite_token_url)
    except ValueError:
        return "the CDSE token URL is not valid."
    if parsed.scheme != "https":
        return "the CDSE token URL must use HTTPS."
    if not parsed.hostname:
        return "the CDSE token URL must include a host."
    if parsed.username or parsed.password:
        return "the CDSE token URL must not embed credentials."
    timeout = settings.satellite_timeout_seconds
    if not math.isfinite(timeout) or timeout <= 0:
        return "the CDSE request timeout must be a positive number."
    return None


def _result(
    *,
    attempted: bool,
    authorized: bool,
    verified: bool,
    outcome: str,
    detail: str,
    now: datetime,
    retry_after_seconds: int | None = None,
    expires_in_seconds: int | None = None,
) -> AuthenticationVerification:
    return AuthenticationVerification(
        attempted=attempted,
        authorized=authorized,
        verified=verified,
        outcome=outcome,
        detail=detail,
        retry_after_seconds=retry_after_seconds,
        expires_in_seconds=expires_in_seconds,
        performed_at=now if attempted else None,
    )


def verify_cdse_authentication(
    settings: Settings,
    *,
    client: httpx.Client | None = None,
    clock: Callable[[], datetime] | None = None,
) -> AuthenticationVerification:
    """Verify CDSE OAuth client credentials with at most one token request.

    The request is made only when ``RESQNET_SATELLITE_LIVE_AUTH_AUTHORIZED`` is
    true, the provider is ``copernicus_cdse``, and both credentials are present
    and well shaped. Every other path returns without touching the network.
    """

    now = (clock or (lambda: datetime.now(timezone.utc)))()
    authorized = settings.satellite_live_auth_authorized

    if not authorized:
        return _result(
            attempted=False,
            authorized=False,
            verified=False,
            outcome=OUTCOME_NOT_AUTHORIZED,
            detail=(
                "Live CDSE authentication testing is not authorized. Set "
                "RESQNET_SATELLITE_LIVE_AUTH_AUTHORIZED=true only for an "
                "approved verification window."
            ),
            now=now,
        )

    if settings.satellite_provider != COPERNICUS_PROVIDER:
        return _result(
            attempted=False,
            authorized=True,
            verified=False,
            outcome=OUTCOME_NOT_CONFIGURED,
            detail="The Copernicus provider is not enabled, so no authentication was attempted.",
            now=now,
        )

    issue = _credential_blocker(settings)
    if issue is not None:
        return _result(
            attempted=False,
            authorized=True,
            verified=False,
            outcome=OUTCOME_NOT_CONFIGURED,
            detail=f"CDSE OAuth credentials are not usable: {issue} No request was made.",
            now=now,
        )

    transport_issue = _transport_configuration_issue(settings)
    if transport_issue is not None:
        return _result(
            attempted=False,
            authorized=True,
            verified=False,
            outcome=OUTCOME_INVALID_CONFIGURATION,
            detail=f"CDSE authentication configuration is not usable: {transport_issue} No request was made.",
            now=now,
        )

    provider: CopernicusCatalogProvider | None = None
    try:
        provider = CopernicusCatalogProvider(
            catalog_url=settings.satellite_catalog_url,
            token_url=settings.satellite_token_url,
            client_id=settings.satellite_client_id,
            client_secret=settings.satellite_client_secret,
            timeout_seconds=settings.satellite_timeout_seconds,
            client=client,
        )
        expires_in = provider.authenticate()
    except SatelliteProviderNotConfigured:
        return _result(
            attempted=False,
            authorized=True,
            verified=False,
            outcome=OUTCOME_NOT_CONFIGURED,
            detail="CDSE OAuth credentials are incomplete, so no request was made.",
            now=now,
        )
    except SatelliteRateLimited as exc:
        return _result(
            attempted=True,
            authorized=True,
            verified=False,
            outcome=OUTCOME_RATE_LIMITED,
            detail="The CDSE identity service rate limit was reached.",
            now=now,
            retry_after_seconds=exc.retry_after_seconds,
        )
    except SatelliteAuthenticationError as exc:
        status = exc.status_code
        if status == 403:
            outcome = OUTCOME_FORBIDDEN
            detail = "The CDSE identity service refused the OAuth client (HTTP 403)."
        elif status in {400, 401}:
            outcome = OUTCOME_INVALID_CREDENTIALS
            detail = "The CDSE identity service rejected the OAuth client credentials."
        else:
            outcome = OUTCOME_AUTHENTICATION_REJECTED
            detail = "The CDSE identity service rejected the authentication request."
        return _result(
            attempted=True,
            authorized=True,
            verified=False,
            outcome=outcome,
            detail=detail,
            now=now,
        )
    except SatelliteProviderTimeout:
        return _result(
            attempted=True,
            authorized=True,
            verified=False,
            outcome=OUTCOME_TIMEOUT,
            detail="The CDSE identity service did not respond before the timeout.",
            now=now,
        )
    except SatelliteProviderUnavailable as exc:
        if exc.status_code is not None and exc.status_code >= 500:
            outcome = OUTCOME_PROVIDER_ERROR
            detail = "The CDSE identity service returned a server error."
        else:
            outcome = OUTCOME_NETWORK_ERROR
            detail = "The CDSE identity service is unreachable from this host."
        return _result(
            attempted=True,
            authorized=True,
            verified=False,
            outcome=outcome,
            detail=detail,
            now=now,
        )
    except SatelliteMalformedResponse:
        return _result(
            attempted=True,
            authorized=True,
            verified=False,
            outcome=OUTCOME_MALFORMED_RESPONSE,
            detail="The CDSE identity service response was not a usable OAuth token response.",
            now=now,
        )
    except SatelliteProviderError:
        return _result(
            attempted=True,
            authorized=True,
            verified=False,
            outcome=OUTCOME_PROVIDER_ERROR,
            detail="The CDSE identity service returned an unexpected provider error.",
            now=now,
        )
    finally:
        if provider is not None:
            provider.close()

    return _result(
        attempted=True,
        authorized=True,
        verified=True,
        outcome=OUTCOME_VERIFIED,
        detail=(
            "CDSE issued an OAuth access token for the configured client. "
            "No catalog, OData, S3, or download request was made."
        ),
        now=now,
        expires_in_seconds=expires_in,
    )
