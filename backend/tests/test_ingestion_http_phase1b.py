"""Deterministic HTTP-boundary tests for provider fetching and retries."""

from __future__ import annotations

import httpx
import pytest

from app.ingestion.errors import ProviderFetchError
from app.ingestion.http import HttpxHttpClient
from app.sources.schemas import SourceErrorCategory


URL = "https://provider.test/feed"


def _client(handler, **kwargs) -> HttpxHttpClient:
    return HttpxHttpClient(
        timeout_seconds=1,
        max_retries=kwargs.pop("max_retries", 2),
        backoff_seconds=0.5,
        sleep=kwargs.pop("sleep", lambda _seconds: None),
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


def test_successful_response_is_returned_with_lowercase_headers() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=b"<rss/>", headers={"X-Test": "yes"}, request=request
        )

    with _client(handler) as client:
        response = client.get(URL)

    assert response.status_code == 200
    assert response.content == b"<rss/>"
    assert response.headers["x-test"] == "yes"
    assert response.retrieved_at.tzinfo is not None
    assert response.url == URL


def test_server_error_is_retried_then_reported_unavailable() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(503, content=b"down", request=request)

    with _client(handler, max_retries=2) as client:
        with pytest.raises(ProviderFetchError) as raised:
            client.get(URL)

    assert raised.value.category is SourceErrorCategory.unavailable
    assert len(calls) == 3


def test_rate_limit_is_retried_then_classified() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(429, request=request)

    with _client(handler, max_retries=1) as client:
        with pytest.raises(ProviderFetchError) as raised:
            client.get(URL)

    assert raised.value.category is SourceErrorCategory.rate_limited
    assert len(calls) == 2


@pytest.mark.parametrize(
    ("status", "category"),
    [
        (404, SourceErrorCategory.unavailable),
        (400, SourceErrorCategory.invalid_response),
        (401, SourceErrorCategory.unauthorized),
        (403, SourceErrorCategory.unauthorized),
    ],
)
def test_non_retryable_statuses_are_classified(status, category) -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(status, request=request)

    with _client(handler) as client:
        with pytest.raises(ProviderFetchError) as raised:
            client.get(URL)

    assert raised.value.category is category
    assert len(calls) == 1


def test_timeout_is_retried_with_exponential_backoff_then_classified() -> None:
    calls: list[int] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        raise httpx.ReadTimeout("too slow", request=request)

    with _client(
        handler,
        max_retries=2,
        sleep=lambda seconds: sleeps.append(seconds),
    ) as client:
        with pytest.raises(ProviderFetchError) as raised:
            client.get(URL)

    assert raised.value.category is SourceErrorCategory.timeout
    assert len(calls) == 3
    assert sleeps == [0.5, 1.0]


def test_connection_error_is_retried_then_unavailable() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        raise httpx.ConnectError("no route", request=request)

    with _client(handler, max_retries=1) as client:
        with pytest.raises(ProviderFetchError) as raised:
            client.get(URL)

    assert raised.value.category is SourceErrorCategory.unavailable
    assert len(calls) == 2


def test_oversized_response_is_rejected_without_retry() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(200, content=b"x" * 100, request=request)

    with _client(handler, max_retries=2, max_response_bytes=16) as client:
        with pytest.raises(ProviderFetchError) as raised:
            client.get(URL)

    assert raised.value.category is SourceErrorCategory.invalid_response
    assert len(calls) == 1


def test_invalid_client_configuration_is_rejected() -> None:
    with pytest.raises(ValueError):
        HttpxHttpClient(timeout_seconds=0)
    with pytest.raises(ValueError):
        HttpxHttpClient(max_retries=6)
    with pytest.raises(ValueError):
        HttpxHttpClient(max_response_bytes=0)
