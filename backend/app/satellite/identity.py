"""Deterministic cross-provider acquisition identity.

A provider product identifier is an alias, not an acquisition identity. ASF,
MPC and CDSE name the same Sentinel-1 acquisition differently, and MPC's STAC
``datetime`` is usually the acquisition midpoint rather than the start. The
canonical key therefore uses acquisition fields that all providers can supply:

* platform (for example ``sentinel-1a``),
* acquisition start and stop timestamps in UTC,
* relative orbit,
* instrument mode (for example ``IW``),
* product-type family (``GRD_HD`` and ``GRD_MD`` both normalize to ``GRD``),
* polarisation set in a fixed order.

Platform, start, stop and product type are required. If any is missing the
identity has **no key** and is marked incomplete, because inventing a value
would risk merging unrelated acquisitions. A missing optional field still
produces a key for exact diagnostics but marks the identity incomplete, so a
deduplication layer must not treat it as a confident match.

The key is a SHA-256 digest over canonical JSON. It is deterministic across
processes and runs. The footprint is intentionally excluded by default:
provider geometries can differ slightly for the same acquisition. A caller may
include a normalized footprint digest explicitly when comparing two records
that lack acquisition timing.

The current database has no canonical-key column. Nothing in this module
persists a key, and no migration is introduced in Phase 2B.2B.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from typing import Mapping, Sequence

from app.satellite.provider import ProviderProduct


IDENTITY_ALGORITHM = "sar-acquisition-v1"
CRITICAL_FIELDS = ("platform", "start", "end", "product_type")
OPTIONAL_FIELDS = ("relative_orbit", "mode", "polarisation")

_POLARISATION_ORDER = ("VV", "VH", "HH", "HV")
_POLARISATION_SEPARATORS = ",+;/| "


@dataclass(frozen=True)
class AcquisitionIdentity:
    """Result of canonical identity normalization.

    ``key`` is ``None`` when a critical field is absent. ``complete`` is only
    true when every identity field was available. ``missing`` names the absent
    fields so a caller can explain why deduplication was refused.
    """

    algorithm: str
    key: str | None
    complete: bool
    missing: tuple[str, ...]
    components: dict[str, str]
    footprint_digest: str | None


def normalize_platform(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip().lower().replace("_", "-").replace(" ", "-")
    while "--" in text:
        text = text.replace("--", "-")
    text = text.strip("-")
    return text or None


def normalize_product_type(value: str | None) -> str | None:
    """Collapse a Sentinel-1 processing level to its stable family.

    ``GRD_HD``, ``GRD_MD`` and ``GRD_HS`` are all GRD products; ``SLC`` stays
    SLC. A family is what makes an ASF and MPC observation comparable without
    pretending their assets are interchangeable.
    """

    if not isinstance(value, str):
        return None
    text = value.strip().upper()
    if not text:
        return None
    family = text.split("_", 1)[0].strip()
    return family or None


def normalize_mode(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip().upper()
    return text or None


def normalize_polarisation(
    value: str | Sequence[str] | None,
) -> str | None:
    """Return a deterministic polarisation set.

    ASF commonly emits ``VV+VH``, MPC emits a list, and CDSE emits ``VV,VH``.
    All become ``VV,VH`` through a fixed conventional order rather than
    lexical sorting.
    """

    if value is None:
        return None
    if isinstance(value, str):
        raw_items = [value]
    elif isinstance(value, (list, tuple)):
        raw_items = [item for item in value if isinstance(item, str)]
    else:
        return None

    tokens: set[str] = set()
    for item in raw_items:
        for token in _split_polarisation(item):
            normalized = token.strip().upper()
            if normalized:
                tokens.add(normalized)
    if not tokens:
        return None

    ordered = [token for token in _POLARISATION_ORDER if token in tokens]
    ordered.extend(sorted(tokens.difference(_POLARISATION_ORDER)))
    return ",".join(ordered)


def canonical_acquisition_key(
    *,
    platform: str | None,
    start: datetime | None,
    end: datetime | None,
    relative_orbit: int | None,
    mode: str | None,
    product_type: str | None,
    polarisation: str | Sequence[str] | None,
    footprint: Mapping | None = None,
    include_footprint: bool = False,
) -> AcquisitionIdentity:
    """Build a deterministic identity from normalized acquisition fields."""

    normalized: dict[str, str] = {}
    missing: list[str] = []

    platform_value = normalize_platform(platform)
    if platform_value is None:
        missing.append("platform")
    else:
        normalized["platform"] = platform_value

    start_value = _normalize_timestamp(start)
    if start_value is None:
        missing.append("start")
    else:
        normalized["start"] = start_value

    end_value = _normalize_timestamp(end)
    if end_value is None:
        missing.append("end")
    else:
        normalized["end"] = end_value

    product_type_value = normalize_product_type(product_type)
    if product_type_value is None:
        missing.append("product_type")
    else:
        normalized["product_type"] = product_type_value

    orbit_value = _normalize_orbit(relative_orbit)
    if orbit_value is None:
        missing.append("relative_orbit")
    else:
        normalized["relative_orbit"] = orbit_value

    mode_value = normalize_mode(mode)
    if mode_value is None:
        missing.append("mode")
    else:
        normalized["mode"] = mode_value

    polarisation_value = normalize_polarisation(polarisation)
    if polarisation_value is None:
        missing.append("polarisation")
    else:
        normalized["polarisation"] = polarisation_value

    footprint_digest = _footprint_digest(footprint)

    critical_missing = any(field in missing for field in CRITICAL_FIELDS)
    key: str | None = None
    if not critical_missing:
        payload: dict[str, str] = {
            "algorithm": IDENTITY_ALGORITHM,
            **normalized,
        }
        if include_footprint:
            payload["footprint"] = footprint_digest or "unknown"
        encoded = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        )
        digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        key = f"{IDENTITY_ALGORITHM}:{digest}"

    return AcquisitionIdentity(
        algorithm=IDENTITY_ALGORITHM,
        key=key,
        complete=not missing,
        missing=tuple(missing),
        components=normalized,
        footprint_digest=footprint_digest,
    )


def identity_from_product(product: ProviderProduct) -> AcquisitionIdentity:
    """Convenience wrapper for a normalized provider product.

    Only ``acquisition_start`` is used as the start. ``acquired_at`` is
    display-only: for MPC it can be the STAC item midpoint, and substituting
    it would fabricate a start that the provider never supplied. A provider
    that exposes a single instant therefore yields an incomplete identity.
    """

    return canonical_acquisition_key(
        platform=product.platform,
        start=product.acquisition_start,
        end=product.acquisition_end,
        relative_orbit=product.relative_orbit,
        mode=product.instrument_mode,
        product_type=product.product_type,
        polarisation=product.polarisation,
        footprint=product.footprint,
    )


def _normalize_timestamp(value: datetime | None) -> str | None:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        # A naive timestamp has no safe interpretation; do not assume UTC.
        return None
    return (
        value.astimezone(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _normalize_orbit(value: int | None) -> str | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if value < 0:
        return None
    return str(value)


def _split_polarisation(value: str) -> list[str]:
    tokens = [value]
    for separator in _POLARISATION_SEPARATORS:
        next_tokens: list[str] = []
        for token in tokens:
            next_tokens.extend(token.split(separator))
        tokens = next_tokens
    return tokens


def _footprint_digest(footprint: Mapping | None) -> str | None:
    if not isinstance(footprint, Mapping):
        return None
    if footprint.get("type") not in {"Polygon", "MultiPolygon"}:
        return None
    coordinates = footprint.get("coordinates")
    if not isinstance(coordinates, (list, tuple)):
        return None
    try:
        encoded = json.dumps(
            {"type": footprint["type"], "coordinates": coordinates},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        )
    except (TypeError, ValueError):
        return None
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def finite_number(value: object) -> float | None:
    """Small shared guard used by adapters when normalizing geometry values."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None
