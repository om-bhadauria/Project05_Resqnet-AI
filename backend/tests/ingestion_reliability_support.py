"""Reusable fixtures for the Phase 3A.1 provider-reliability harness.

Every document here is either a literal or built by ``tests.phase1b_support``
helpers. ``build_service`` serves them through ``FakeHttpClient``, so no test
in this harness can reach the network.

``ZERO_RECORD_DOCUMENTS`` and ``MALFORMED_DOCUMENTS`` are keyed by provider id
so the same test body can assert the "empty but valid" versus "unparseable"
distinction for all three providers.
"""

from __future__ import annotations

from app.ingestion.providers.eonet import EonetAdapter
from app.ingestion.providers.gdacs import GdacsAdapter
from app.ingestion.providers.usgs import UsgsAdapter
from app.ingestion.service import IngestionService
from tests.phase1b_support import (
    NOW,
    FakeHttpClient,
    eonet_document,
    http_response,
    usgs_collection,
)

GDACS_URL = "https://provider.test/gdacs"
EONET_URL = "https://provider.test/eonet"
USGS_URL = "https://provider.test/usgs"

PROVIDER_URLS = {"gdacs": GDACS_URL, "eonet": EONET_URL, "usgs": USGS_URL}

_ADAPTERS = {"gdacs": GdacsAdapter, "eonet": EonetAdapter, "usgs": UsgsAdapter}

# A syntactically valid RSS document whose channel simply has no items.
EMPTY_GDACS_RSS = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<rss version="2.0" xmlns:gdacs="http://www.gdacs.org">'
    "<channel><title>GDACS</title></channel></rss>"
)

# Valid documents that legitimately contain zero records.
ZERO_RECORD_DOCUMENTS = {
    "gdacs": EMPTY_GDACS_RSS,
    "eonet": eonet_document([]),
    "usgs": usgs_collection([]),
}

# HTTP 200 responses whose body cannot be parsed at all.
MALFORMED_DOCUMENTS = {
    "gdacs": "<rss><channel>",
    "eonet": "{not json",
    "usgs": "<xml/>",
}


def build_adapter(provider_id: str):
    return _ADAPTERS[provider_id](feed_url=PROVIDER_URLS[provider_id])


def build_service(database, **documents: object) -> IngestionService:
    """Build an ingestion service serving the supplied per-provider documents.

    Each keyword is a provider id mapped to a feed body, or to an exception the
    fake client should raise for that provider. Providers that are not supplied
    are not registered with the service at all.
    """

    responses: dict[str, object] = {}
    adapters = []
    for provider_id, value in documents.items():
        if provider_id not in _ADAPTERS:
            raise AssertionError(f"unexpected provider in test setup: {provider_id}")
        url = PROVIDER_URLS[provider_id]
        responses[url] = (
            value if isinstance(value, Exception) else http_response(value, url=url)
        )
        adapters.append(build_adapter(provider_id))
    return IngestionService(
        database,
        http_client=FakeHttpClient(responses),  # type: ignore[arg-type]
        adapters=adapters,
        now_factory=lambda: NOW,
    )
