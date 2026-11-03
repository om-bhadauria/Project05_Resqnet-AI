"""Official disaster-data ingestion (Phase 1B).

The package is deliberately not imported by the API application at startup.
Ingestion runs through an explicit local command, so normal backend startup
never polls an external provider.
"""

from app.ingestion.adapter import ProviderAdapter
from app.ingestion.errors import (
    ProviderConfigurationError,
    ProviderError,
    ProviderFetchError,
    ProviderParseError,
)
from app.ingestion.models import (
    NormalizedEvent,
    ProviderBatch,
    ProviderMetadata,
    RejectedRecord,
)
from app.ingestion.registry import (
    PROVIDER_IDS,
    build_adapter,
    build_all_adapters,
)
from app.ingestion.service import IngestionService, ProviderRunSummary


__all__ = [
    "IngestionService",
    "NormalizedEvent",
    "PROVIDER_IDS",
    "ProviderAdapter",
    "ProviderBatch",
    "ProviderConfigurationError",
    "ProviderError",
    "ProviderFetchError",
    "ProviderMetadata",
    "ProviderParseError",
    "ProviderRunSummary",
    "RejectedRecord",
    "build_adapter",
    "build_all_adapters",
]
