"""Sanitized provider error classification.

Messages are written for logs and health records. They never include response
bodies, headers, credentials, or full provider URLs with query parameters.
"""

from __future__ import annotations

from app.sources.schemas import SourceErrorCategory


class ProviderError(RuntimeError):
    def __init__(self, category: SourceErrorCategory, detail: str) -> None:
        super().__init__(detail)
        self.category = category
        self.detail = detail[:200]


class ProviderFetchError(ProviderError):
    """The provider could not be reached or returned an unusable HTTP response."""


class ProviderParseError(ProviderError):
    """The provider response was reached but could not be parsed or validated."""


class ProviderConfigurationError(ProviderError):
    """The adapter is misconfigured or unknown."""
