"""Reusable provider adapter protocol.

Adapters own provider-specific request construction and parsing only. They
return provider-neutral values. Registration, validation, deduplication,
transactions, health counters, and persistence belong to the shared ingestion
service.
"""

from __future__ import annotations

from app.ingestion.http import HttpClient, HttpResponse
from app.ingestion.models import ProviderBatch, ProviderMetadata


class ProviderAdapter:
    """Base adapter with a bounded feed request.

    Subclasses set ``provider_id``, ``metadata``, and ``feed_url`` and
    implement :meth:`parse`.
    """

    provider_id: str
    metadata: ProviderMetadata
    feed_url: str
    max_records: int = 250

    def fetch(self, client: HttpClient) -> HttpResponse:
        return client.get(self.feed_url)

    def parse(self, response: HttpResponse) -> ProviderBatch:
        raise NotImplementedError
