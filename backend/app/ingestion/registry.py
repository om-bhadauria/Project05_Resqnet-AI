"""Adapter registry.

Only the three providers authorized for Phase 1B are registered. Enabling a
source here means "eligible for an explicit manual ingestion run", not
"scheduled" and not "connected".
"""

from __future__ import annotations

from collections.abc import Iterable

from app.ingestion.adapter import ProviderAdapter
from app.ingestion.errors import ProviderConfigurationError
from app.ingestion.providers.eonet import EonetAdapter
from app.ingestion.providers.gdacs import GdacsAdapter
from app.ingestion.providers.usgs import UsgsAdapter
from app.sources.schemas import SourceErrorCategory


PROVIDER_IDS: tuple[str, ...] = ("gdacs", "eonet", "usgs")

_FACTORIES = {
    "gdacs": GdacsAdapter,
    "eonet": EonetAdapter,
    "usgs": UsgsAdapter,
}


def build_adapter(
    provider_id: str,
    *,
    max_records: int | None = None,
) -> ProviderAdapter:
    factory = _FACTORIES.get(provider_id)
    if factory is None:
        raise ProviderConfigurationError(
            SourceErrorCategory.configuration,
            f"Unknown provider {provider_id!r}; expected one of "
            f"{', '.join(PROVIDER_IDS)}.",
        )
    if max_records is None:
        return factory()
    if max_records < 1:
        raise ProviderConfigurationError(
            SourceErrorCategory.configuration,
            "max_records must be at least 1.",
        )
    return factory(max_records=max_records)


def build_all_adapters(
    *,
    max_records: int | None = None,
    provider_ids: Iterable[str] = PROVIDER_IDS,
) -> list[ProviderAdapter]:
    return [
        build_adapter(provider_id, max_records=max_records)
        for provider_id in provider_ids
    ]
