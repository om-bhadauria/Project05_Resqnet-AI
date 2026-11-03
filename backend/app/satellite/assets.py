"""Safe, provider-neutral STAC asset metadata and a signing boundary.

Phase 2B.2C implements **asset metadata only**. No asset is requested, no SAS
token is generated, and no link is persisted. A discovered asset href can be a
bearer URL, so this module follows three rules:

1. ``href`` stays in memory. Nothing here writes it, logs it, or serializes it.
2. Any diagnostic or API-facing value uses :func:`redact_asset_href`, which
   removes userinfo, the query string, and the fragment.
3. An unsigned href is **not** evidence of download authorization. Access is
   reported as unverified unless a caller has separate, explicit evidence.

Signing is deliberately an interface with no implementation. A future phase
may provide a provider implementation that appends short-lived SAS parameters;
this phase only ships :class:`UnavailableAssetAccessProvider`, which fails
closed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Mapping, Protocol, Sequence
from urllib.parse import parse_qsl, urlparse, urlunparse

from app.satellite.provider import ProviderAsset


ASSET_TYPES = ("data", "thumbnail", "metadata", "other")

# Query parameter names that indicate a bearer or pre-signed link. The list is
# intentionally conservative: a false positive only marks a link as signed and
# causes its query string to be redacted, which is the safe direction.
_SIGNING_PARAMETERS = frozenset(
    {
        "sig",
        "signature",
        "token",
        "access_token",
        "id_token",
        "x-amz-signature",
        "x-amz-credential",
        "x-amz-security-token",
        "sv",
        "se",
        "sp",
        "st",
        "spr",
        "sr",
        "skoid",
        "sktid",
        "skt",
        "ske",
        "sks",
        "skv",
        "sip",
        "signedtoken",
    }
)

_THUMBNAIL_KEYS = frozenset({"thumbnail", "rendered_preview", "preview", "overview"})
_METADATA_KEYS = frozenset({"metadata", "item", "stac", "manifest"})
_METADATA_MEDIA_TYPES = ("application/json", "application/xml", "text/xml")
_THUMBNAIL_MEDIA_TYPES = ("image/png", "image/jpeg", "image/webp", "image/gif")


class AssetSigningUnavailable(Exception):
    """Raised when asset signing is requested but not configured."""

    reason = "asset_signing_unavailable"


class AssetAccessProvider(Protocol):
    """Interface for a future provider-specific asset signer.

    A signer must return a short-lived link *in memory*. It must never log,
    persist, or include the signed URL in an API response. ``sign_asset`` is
    synchronous on purpose: Phase 2B.2C ships no implementation, and an HTTP
    call belongs to a later, explicitly authorized phase.
    """

    def sign_asset(self, asset: "NormalizedAsset") -> str: ...


class UnavailableAssetAccessProvider:
    """Fail-closed signer used until SAS signing is authorized."""

    def sign_asset(self, asset: "NormalizedAsset") -> str:
        raise AssetSigningUnavailable(
            "Asset signing is not implemented; no download authorization is available."
        )


@dataclass(frozen=True)
class NormalizedAsset:
    """Normalized STAC asset metadata that is safe to inspect in memory.

    ``href`` is the original provider link and must never be serialized.
    ``accessible`` is ``None`` because discovery cannot prove that a link is
    usable: it may require signing, expiry, or an account entitlement.
    """

    key: str
    href: str | None
    title: str | None = None
    description: str | None = None
    media_type: str | None = None
    roles: tuple[str, ...] = ()
    asset_type: str = "other"
    signed: bool = False
    accessible: bool | None = None
    expires_at: datetime | None = None
    size_bytes: int | None = None
    checksum: str | None = None
    provider_metadata: dict[str, str | int | float | bool | None] = field(
        default_factory=dict
    )

    def redacted_href(self) -> str | None:
        return redact_asset_href(self.href)

    def safe_summary(self) -> dict[str, object]:
        """Return a log/response-safe view without the original href."""

        return {
            "key": self.key,
            "title": self.title,
            "media_type": self.media_type,
            "roles": list(self.roles),
            "asset_type": self.asset_type,
            "signed": self.signed,
            "accessible": self.accessible,
            "expires_at": _isoformat(self.expires_at),
            "href_redacted": self.redacted_href(),
        }

    def to_provider_asset(self) -> ProviderAsset:
        return ProviderAsset(
            name=self.key,
            href=self.href,
            media_type=self.media_type,
            roles=self.roles,
            size_bytes=self.size_bytes,
            checksum=self.checksum,
            # True only when this href already carries signing parameters. It
            # still does not prove that the link is valid or authorized.
            requires_signing=self.signed,
            expires_at=self.expires_at,
            title=self.title,
            description=self.description,
            asset_type=self.asset_type,
            access_state="token_bearing" if self.signed else "unverified",
        )


def normalize_asset(
    key: object,
    document: object,
    *,
    provider_metadata: Mapping[str, str | int | float | bool | None] | None = None,
) -> NormalizedAsset | None:
    """Normalize one STAC asset object without inventing absent fields."""

    if not isinstance(key, str) or not key.strip():
        return None
    if not isinstance(document, dict):
        return None

    href = _text(document.get("href"))
    media_type = _text(document.get("type"))
    roles = _roles(document.get("roles"))
    title = _text(document.get("title"))
    description = _text(document.get("description"))

    signed, expires_at = _signing_state(href)
    asset_type = _asset_type(key.strip(), roles, media_type)
    metadata: dict[str, str | int | float | bool | None] = {
        "href_redacted": redact_asset_href(href),
        "signed": signed,
    }
    if provider_metadata:
        metadata.update(provider_metadata)

    return NormalizedAsset(
        key=key.strip(),
        href=href,
        title=title,
        description=description,
        media_type=media_type,
        roles=roles,
        asset_type=asset_type,
        signed=signed,
        # Discovery never proves access. A signed link is still unverified.
        accessible=None,
        expires_at=expires_at,
        size_bytes=_int(document.get("file:size")),
        checksum=_text(document.get("file:checksum")),
        provider_metadata=metadata,
    )


def has_signing_parameters(href: str | None) -> bool:
    if not href:
        return False
    query = urlparse(href).query
    if not query:
        return False
    names = {name.strip().lower() for name, _ in parse_qsl(query, keep_blank_values=True)}
    return bool(names & _SIGNING_PARAMETERS)


def redact_asset_href(href: str | None) -> str | None:
    """Return scheme://host/path only, with credentials and query removed."""

    if not isinstance(href, str) or not href.strip():
        return None
    try:
        parsed = urlparse(href.strip())
    except ValueError:
        return None
    if not parsed.scheme or not parsed.hostname:
        return None
    # Rebuild the host without any userinfo. Keep the port only when the URL
    # declared one, so the value remains a faithful origin.
    host = parsed.hostname
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    netloc = host
    if parsed.port is not None:
        netloc = f"{host}:{parsed.port}"
    return urlunparse((parsed.scheme, netloc, parsed.path or "", "", "", ""))


def _signing_state(href: str | None) -> tuple[bool, datetime | None]:
    if not href:
        return False, None
    try:
        parsed = urlparse(href)
    except ValueError:
        return False, None
    pairs = {
        name.strip().lower(): value
        for name, value in parse_qsl(parsed.query, keep_blank_values=True)
    }
    signed = bool(set(pairs) & _SIGNING_PARAMETERS)
    expires_at = None
    raw_expiry = pairs.get("se")
    if raw_expiry:
        expires_at = _parse_timestamp(raw_expiry)
    return signed, expires_at


def _asset_type(key: str, roles: Sequence[str], media_type: str | None) -> str:
    lowered_roles = {role.lower() for role in roles}
    lowered_key = key.lower()
    if "data" in lowered_roles:
        return "data"
    if "thumbnail" in lowered_roles or "overview" in lowered_roles:
        return "thumbnail"
    if "metadata" in lowered_roles:
        return "metadata"
    if lowered_key in _THUMBNAIL_KEYS:
        return "thumbnail"
    if lowered_key in _METADATA_KEYS:
        return "metadata"
    if media_type:
        lowered_media = media_type.lower()
        if lowered_media.startswith(_THUMBNAIL_MEDIA_TYPES):
            return "thumbnail"
        if lowered_media.startswith(_METADATA_MEDIA_TYPES):
            return "metadata"
    return "other"


def _roles(value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        candidates = [value]
    elif isinstance(value, (list, tuple)):
        candidates = [item for item in value if isinstance(item, str)]
    else:
        return ()
    seen: list[str] = []
    for item in candidates:
        text = item.strip().lower()
        if text and text not in seen:
            seen.append(text)
    return tuple(seen)


def _text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def _int(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _parse_timestamp(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _isoformat(value: datetime | None) -> str | None:
    if value is None:
        return None
    return (
        value.astimezone(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )
