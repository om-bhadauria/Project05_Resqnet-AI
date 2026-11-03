from __future__ import annotations

from datetime import datetime, timezone

from app.core.models import IncidentModel
from app.incidents.schemas import (
    IncidentCategory,
    PublicIncidentLocation,
    PublicIncidentResponse,
    PublicLocationPrecision,
    VerificationStatus,
)


def _as_utc(value: datetime) -> datetime:
    """Attach UTC to SQLite's naive datetimes and normalize aware values."""
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _category_label(category: str) -> str:
    if category == IncidentCategory.flood.value:
        return "flood"
    if category == IncidentCategory.urban_waterlogging.value:
        return "urban waterlogging"
    return "incident"


def _public_summary(category: str, status: VerificationStatus) -> str:
    label = _category_label(category)
    if status is VerificationStatus.unverified:
        return (
            f"Unverified {label} report. Exact location and free-text details "
            "are withheld from the public feed."
        )
    if status is VerificationStatus.under_review:
        return (
            f"A {label} report is under verification review. Exact location and "
            "free-text details are withheld from the public feed."
        )
    if status is VerificationStatus.corroborated:
        return f"Corroborated {label} observation in the local demo area."
    if status is VerificationStatus.verified:
        return f"Verified {label} observation in the local demo area."
    return f"Rejected {label} report."


def _public_label(incident: IncidentModel, status: VerificationStatus) -> str:
    label = _category_label(incident.category)
    if status is VerificationStatus.corroborated:
        return f"Approximate area — corroborated {label} observation"
    if status is VerificationStatus.verified:
        return f"Approximate area — verified {label} observation"
    return f"Approximate area — {label} report"


def _public_coordinates(
    incident: IncidentModel,
    status: VerificationStatus,
) -> tuple[float | None, float | None, PublicLocationPrecision, int | None]:
    if incident.latitude is None or incident.longitude is None:
        return None, None, PublicLocationPrecision.unavailable, None

    if status in {VerificationStatus.unverified, VerificationStatus.under_review}:
        decimals = 2
        precision = PublicLocationPrecision.coarse
        precision_meters = 1100
    else:
        decimals = 3
        precision = PublicLocationPrecision.approximate
        precision_meters = 110

    return (
        round(incident.latitude, decimals),
        round(incident.longitude, decimals),
        precision,
        precision_meters,
    )


def build_public_incident(incident: IncidentModel) -> PublicIncidentResponse:
    status = VerificationStatus(incident.verification_status)
    latitude, longitude, precision, precision_meters = _public_coordinates(
        incident,
        status,
    )
    return PublicIncidentResponse(
        id=incident.id,
        category=incident.category,
        summary=_public_summary(incident.category, status),
        location=PublicIncidentLocation(
            label=_public_label(incident, status),
            latitude=latitude,
            longitude=longitude,
            precision=precision,
            precision_meters=precision_meters,
        ),
        observed_at=_as_utc(incident.observed_at),
        reported_at=_as_utc(incident.reported_at),
        observed_status=incident.observed_status,
        estimated_risk=incident.estimated_risk,
        verification_status=status,
        is_demo=incident.is_demo,
        data_classification="demo" if incident.is_demo else "operational",
    )
