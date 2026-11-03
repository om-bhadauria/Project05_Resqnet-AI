"""Satellite provider registry and capability descriptors.

The registry separates three things that were previously one setting:

1. **Registration** — a provider is known to the application.
2. **Capability** — what that provider can actually do, stated independently.
3. **Selection** — which adapter the current discovery request uses.

Registration never implies authentication, download readiness, or health. No
capability here is derived from a live request in Phase 2B.2B, so every
configured provider reports ``configured_not_verified`` rather than healthy.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import Settings
from app.satellite.provider import (
    ASF_PROVIDER,
    COPERNICUS_PROVIDER,
    MPC_PROVIDER,
    PROVIDER_LIMITATIONS,
    SUPPORTED_COLLECTIONS,
    CatalogProvider,
)


CDSE_DISPLAY_NAME = "Copernicus Data Space Ecosystem"
ASF_DISPLAY_NAME = "Alaska Satellite Facility"
MPC_DISPLAY_NAME = "Microsoft Planetary Computer"

CDSE_LIMITATIONS = tuple(PROVIDER_LIMITATIONS)
ASF_LIMITATIONS = (
    "ASF catalog discovery is public and read-only; no imagery is downloaded.",
    "ASF product download requires NASA Earthdata Login and is not implemented "
    "in Phase 2B.2B.",
    "A discovered granule is not evidence of flooding, usable pixels, or scene "
    "quality.",
    "ASF exposes no documented page or offset keyword; a result count at the "
    "requested bound is reported as possibly truncated, never exhaustive.",
)
MPC_LIMITATIONS = (
    "MPC STAC discovery is public and read-only; no imagery is downloaded.",
    "Only the sentinel-1-grd collection is requested in Phase 2B.2C.",
    "Asset metadata is normalized from STAC item assets. Asset signing, SAS "
    "token issuance, authenticated asset access, and download are not "
    "implemented.",
    "An asset href is held in memory only. It is never logged, persisted, or "
    "returned by the API, and an unsigned href is not download authorization.",
    "A discovered item is not evidence of flooding, usable pixels, or scene "
    "quality.",
)


class ProviderRegistryError(Exception):
    """Base class for safe, structured registry failures."""


class UnknownProviderError(ProviderRegistryError):
    reason = "unknown_provider"

    def __init__(self, provider_id: str) -> None:
        # The identifier is bounded and stored for diagnostics; the message is
        # generic so an untrusted value is never echoed into a response.
        self.provider_id = str(provider_id)[:64]
        super().__init__("The requested satellite provider is not registered.")


class DuplicateProviderError(ProviderRegistryError):
    reason = "duplicate_provider"

    def __init__(self, provider_id: str) -> None:
        self.provider_id = str(provider_id)[:64]
        super().__init__("A satellite provider with this identifier is already registered.")


class ProviderAdapterUnavailable(ProviderRegistryError):
    reason = "provider_unavailable"

    def __init__(self, provider_id: str) -> None:
        self.provider_id = str(provider_id)[:64]
        super().__init__("The satellite provider has no available discovery adapter.")


@dataclass(frozen=True)
class ProviderCapabilities:
    discovery_implemented: bool
    discovery_configured: bool
    authentication_required: bool
    authentication_verified: bool = False
    asset_access_implemented: bool = False
    # Additive in Phase 2B.2C. Metadata extraction does not imply that an asset
    # can be signed, opened, or downloaded.
    asset_metadata_implemented: bool = False
    asset_signing_implemented: bool = False
    download_implemented: bool = False
    processing_available: bool = False

    @property
    def readiness(self) -> str:
        if not self.discovery_implemented:
            return "not_implemented"
        if not self.discovery_configured:
            return "not_configured"
        # Configured is not verified. Phase 2B.2B performs no live request, so
        # claiming health or authentication success would be false.
        return "configured_not_verified"


@dataclass(frozen=True)
class ProviderRegistration:
    provider_id: str
    display_name: str
    capabilities: ProviderCapabilities
    collections: tuple[str, ...]
    limitations: tuple[str, ...]
    adapter: CatalogProvider | None = None
    unavailable_reason: str | None = None


class ProviderRegistry:
    """Registration and resolution only; it never executes a provider call."""

    def __init__(self) -> None:
        self._registrations: dict[str, ProviderRegistration] = {}

    def register(self, registration: ProviderRegistration) -> None:
        provider_id = registration.provider_id
        if not isinstance(provider_id, str) or not provider_id.strip():
            raise ValueError("A satellite provider identifier is required.")
        if provider_id in self._registrations:
            raise DuplicateProviderError(provider_id)
        self._registrations[provider_id] = registration

    def resolve(self, provider_id: str) -> ProviderRegistration:
        key = provider_id.strip().lower() if isinstance(provider_id, str) else ""
        registration = self._registrations.get(key)
        if registration is None:
            raise UnknownProviderError(key)
        return registration

    def adapter(self, provider_id: str) -> CatalogProvider:
        registration = self.resolve(provider_id)
        if registration.adapter is None:
            raise ProviderAdapterUnavailable(provider_id)
        return registration.adapter

    def registrations(self) -> tuple[ProviderRegistration, ...]:
        return tuple(self._registrations.values())

    def __contains__(self, provider_id: object) -> bool:
        return (
            isinstance(provider_id, str)
            and provider_id.strip().lower() in self._registrations
        )

    def __len__(self) -> int:
        return len(self._registrations)


def build_provider_registry(
    settings: Settings,
    *,
    active_adapter: CatalogProvider | None = None,
) -> ProviderRegistry:
    """Describe every known provider and attach the explicitly selected adapter.

    ``active_adapter`` is the adapter already built by
    :func:`build_satellite_provider`. The registry does not construct adapters
    itself, so construction and execution stay separate and no extra HTTP
    client is created for a provider the operator did not select.
    """

    selected = settings.satellite_provider
    registry = ProviderRegistry()

    cdse_configured = bool(
        settings.satellite_client_id and settings.satellite_client_secret
    )
    registry.register(
        ProviderRegistration(
            provider_id=COPERNICUS_PROVIDER,
            display_name=CDSE_DISPLAY_NAME,
            capabilities=ProviderCapabilities(
                discovery_implemented=True,
                discovery_configured=cdse_configured,
                authentication_required=True,
                # A one-shot CLI verification from Phase 2B.1B is not a
                # runtime session and is not treated as current verification.
                authentication_verified=False,
            ),
            collections=SUPPORTED_COLLECTIONS,
            limitations=CDSE_LIMITATIONS,
            adapter=(
                active_adapter
                if selected == COPERNICUS_PROVIDER and active_adapter is not None
                else None
            ),
            unavailable_reason=(
                None if cdse_configured else "Copernicus OAuth credentials are not configured."
            ),
        )
    )

    registry.register(
        ProviderRegistration(
            provider_id=ASF_PROVIDER,
            display_name=ASF_DISPLAY_NAME,
            capabilities=ProviderCapabilities(
                discovery_implemented=True,
                # Public catalog search needs no credential; this reflects the
                # configured endpoint, not a successful contact.
                discovery_configured=True,
                authentication_required=False,
            ),
            collections=("sentinel-1-grd",),
            limitations=ASF_LIMITATIONS,
            adapter=(
                active_adapter
                if selected == ASF_PROVIDER and active_adapter is not None
                else None
            ),
        )
    )

    registry.register(
        ProviderRegistration(
            provider_id=MPC_PROVIDER,
            display_name=MPC_DISPLAY_NAME,
            capabilities=ProviderCapabilities(
                discovery_implemented=True,
                # The public STAC endpoint is configured by default. No live
                # contact was made, so readiness stays configured_not_verified.
                discovery_configured=True,
                authentication_required=False,
                authentication_verified=False,
                asset_access_implemented=False,
                asset_metadata_implemented=True,
                asset_signing_implemented=False,
            ),
            collections=("sentinel-1-grd",),
            limitations=MPC_LIMITATIONS,
            adapter=(
                active_adapter
                if selected == MPC_PROVIDER and active_adapter is not None
                else None
            ),
        )
    )

    return registry
