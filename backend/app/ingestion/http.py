"""Bounded HTTP access for public provider feeds.

The client is injectable so deterministic tests never touch the network. Real
requests use one explicit timeout, a small retry budget for transient
conditions, a response-size ceiling, and a descriptive User-Agent. No API key
or secret is handled here: all three Phase 1B providers are public.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
import random
import time

import httpx

from app.ingestion.errors import ProviderFetchError
from app.sources.schemas import SourceErrorCategory


DEFAULT_USER_AGENT = (
    "RESQNET-AI/0.2 (disaster-data-ingestion; "
    "public-feed reader; manual operator-triggered)"
)
DEFAULT_MAX_RESPONSE_BYTES = 5 * 1024 * 1024
DEFAULT_TIMEOUT_SECONDS = 20.0
DEFAULT_MAX_RETRIES = 2


@dataclass(frozen=True)
class HttpResponse:
    url: str
    status_code: int
    content: bytes
    headers: dict[str, str]
    retrieved_at: datetime


class HttpClient:
    """Minimal protocol implemented by the real and test clients."""

    def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> HttpResponse:  # pragma: no cover - protocol definition
        raise NotImplementedError


def _classify_status(status_code: int) -> SourceErrorCategory:
    if status_code in {401, 403}:
        return SourceErrorCategory.unauthorized
    if status_code == 429:
        return SourceErrorCategory.rate_limited
    if status_code == 404:
        return SourceErrorCategory.unavailable
    if status_code >= 500:
        return SourceErrorCategory.unavailable
    if status_code >= 400:
        return SourceErrorCategory.invalid_response
    return SourceErrorCategory.unknown


def _retryable_status(status_code: int) -> bool:
    return status_code in {408, 425, 429} or status_code >= 500


class HttpxHttpClient:
    def __init__(
        self,
        *,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        max_retries: int = DEFAULT_MAX_RETRIES,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
        user_agent: str = DEFAULT_USER_AGENT,
        backoff_seconds: float = 0.5,
        jitter: bool = False,
        jitter_fn: Callable[[], float] | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] | None = None,
        now_factory: Callable[[], datetime] | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if max_retries < 0 or max_retries > 5:
            raise ValueError("max_retries must be between 0 and 5")
        if max_response_bytes <= 0:
            raise ValueError("max_response_bytes must be positive")
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._max_response_bytes = max_response_bytes
        self._user_agent = user_agent
        self._backoff_seconds = max(0.0, backoff_seconds)
        self._jitter = jitter
        self._jitter_fn = jitter_fn
        self._sleep = sleep or time.sleep
        self._now = now_factory or (lambda: datetime.now(timezone.utc))
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout_seconds),
            follow_redirects=True,
            transport=transport,
        )

    def _calculate_sleep(self, attempt: int) -> float:
        base = self._backoff_seconds * (2 ** (attempt - 1))
        if self._jitter_fn is not None:
            return base * self._jitter_fn()
        if self._jitter:
            return base * random.uniform(0.8, 1.2)
        return base

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "HttpxHttpClient":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> HttpResponse:
        request_headers = {
            "User-Agent": self._user_agent,
            "Accept": "application/json, application/xml, text/xml;q=0.9, */*;q=0.5",
            "Accept-Encoding": "identity",
        }
        if headers:
            request_headers.update(headers)

        last_category = SourceErrorCategory.unavailable
        last_detail = "provider request failed"
        attempts = self._max_retries + 1

        for attempt in range(1, attempts + 1):
            try:
                response = self._client.get(url, headers=request_headers)
            except httpx.TimeoutException:
                last_category = SourceErrorCategory.timeout
                last_detail = "provider request timed out"
                if attempt < attempts:
                    self._sleep(self._calculate_sleep(attempt))
                    continue
                raise ProviderFetchError(last_category, last_detail)
            except httpx.HTTPError:
                last_category = SourceErrorCategory.unavailable
                last_detail = "provider connection failed"
                if attempt < attempts:
                    self._sleep(self._calculate_sleep(attempt))
                    continue
                raise ProviderFetchError(last_category, last_detail)

            status_code = response.status_code
            if 200 <= status_code < 300:
                content = response.content
                if len(content) > self._max_response_bytes:
                    response.close()
                    raise ProviderFetchError(
                        SourceErrorCategory.invalid_response,
                        "provider response exceeded the configured size limit",
                    )
                headers_map = {
                    key.lower(): value for key, value in response.headers.items()
                }
                moment = self._now()
                if moment.tzinfo is None or moment.utcoffset() is None:
                    moment = moment.replace(tzinfo=timezone.utc)
                moment = moment.astimezone(timezone.utc)
                result = HttpResponse(
                    url=str(response.url),
                    status_code=status_code,
                    content=content,
                    headers=headers_map,
                    retrieved_at=moment,
                )
                response.close()
                return result

            last_category = _classify_status(status_code)
            last_detail = f"provider returned HTTP {status_code}"
            response.close()
            if _retryable_status(status_code) and attempt < attempts:
                self._sleep(self._calculate_sleep(attempt))
                continue
            raise ProviderFetchError(last_category, last_detail)

        raise ProviderFetchError(last_category, last_detail)
