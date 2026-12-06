"""Shared, conservative provider parsing helpers.

Missing or malformed provider values become ``None`` rather than a fabricated
value. In particular, timestamps are never replaced with the current time and
coordinates are never guessed from a bounding box or centroid.
"""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
import math
import re

from app.ingestion.models import ProviderAttribute


_WHITESPACE = re.compile(r"\s+")
_HTML_BODY_MARKERS = (
    b"<head",
    b"<meta",
    b"<script",
    b"<link",
    b"<style",
    b"<noscript",
    b"captcha",
    b"challenge",
)


def header_value(headers: dict[str, str], name: str) -> str:
    target = name.lower()
    for key, value in headers.items():
        if key.lower() == target:
            return value
    return ""


def looks_like_html_document(content: bytes, headers: dict[str, str]) -> bool:
    """Detect HTTP 200 HTML error/challenge pages without rejecting mislabelled XML/JSON feeds."""

    head = content.lstrip(b"\xef\xbb\xbf \t\r\n")[:512].lower()
    if not head:
        return False
    if head.startswith((b"<?xml", b"<rss", b"<feed", b"{", b"[")):
        return False
    if head.startswith(b"<!doctype"):
        return True
    media_type = header_value(headers, "content-type").split(";", 1)[0].strip().lower()
    if media_type in {"text/html", "application/xhtml+xml"}:
        return True
    if head.startswith(b"<html") and any(marker in head for marker in _HTML_BODY_MARKERS):
        return True
    return False


def clip_text(value: object, limit: int) -> str | None:
    if value is None:
        return None
    text = _WHITESPACE.sub(" ", str(value)).strip()
    if not text:
        return None
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 3)].rstrip() + "..."


def finite_float(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def finite_int(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number


def parse_iso8601(value: object) -> datetime | None:
    """Parse a timezone-aware ISO-8601 provider timestamp.

    A naive value is rejected rather than assumed to be UTC; provider feeds
    used in Phase 1B all supply a zone.
    """

    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def parse_rfc822(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = parsedate_to_datetime(value.strip())
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def parse_epoch_milliseconds(value: object) -> datetime | None:
    number = finite_float(value)
    if number is None:
        return None
    try:
        return datetime.fromtimestamp(number / 1000.0, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def valid_coordinates(latitude: object, longitude: object) -> tuple[float, float] | None:
    lat = finite_float(latitude)
    lon = finite_float(longitude)
    if lat is None or lon is None:
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    return lat, lon


def point_geometry(
    latitude: object,
    longitude: object,
) -> dict[str, object] | None:
    pair = valid_coordinates(latitude, longitude)
    if pair is None:
        return None
    lat, lon = pair
    return {"type": "Point", "coordinates": [lon, lat]}


def http_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text.startswith(("https://", "http://")):
        return None
    if len(text) > 1000:
        return None
    return text


def clean_attributes(
    values: dict[str, object],
) -> dict[str, ProviderAttribute]:
    """Drop absent values and keep only bounded scalars.

    The pydantic boundary validates keys and lengths again; this helper keeps
    adapter output small and readable.
    """

    cleaned: dict[str, ProviderAttribute] = {}
    for key, value in values.items():
        if value is None:
            continue
        if isinstance(value, bool):
            cleaned[key] = value
        elif isinstance(value, int):
            cleaned[key] = value
        elif isinstance(value, float):
            if math.isfinite(value):
                cleaned[key] = value
        elif isinstance(value, str):
            text = _WHITESPACE.sub(" ", value).strip()
            if text:
                cleaned[key] = text[:500]
    return cleaned


def content_hash(payload: dict[str, object]) -> str:
    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()
