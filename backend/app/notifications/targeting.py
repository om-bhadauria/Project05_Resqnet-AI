"""Geographic targeting and candidate selection for disaster alerts.

Uses the Haversine formula in pure Python with no external GIS or GDAL dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Sequence

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.models import AlertModel, CitizenNotificationPreferenceModel, UserModel


EARTH_RADIUS_KM = 6371.0


def haversine_distance_km(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    """Calculate the Great-Circle distance in kilometers between two WGS84 points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_KM * c


@dataclass(frozen=True)
class TargetedRecipient:
    user_id: str
    contact: str
    channel: str  # "sms" or "push"
    distance_km: float | None


def mask_contact(contact: str, channel: str) -> str:
    """Safely mask private contact identifier for privacy-preserving logs and audits."""
    if not contact:
        return "[redacted]"
    if channel == "sms":
        # E.164 phone: show first 3 and last 4 chars, mask middle
        if len(contact) > 7:
            return f"{contact[:3]}****{contact[-4:]}"
        return f"{contact[:2]}***"
    if channel == "push":
        # FCM token: show first 6 and last 4 chars
        if len(contact) > 10:
            return f"fcm:{contact[:6]}...{contact[-4:]}"
        return "fcm:[token]"
    return "[redacted]"


def resolve_targeted_recipients(
    session: Session,
    alert: AlertModel,
) -> list[TargetedRecipient]:
    """Find eligible, consented citizens within the alert's geographic target area.

    Applies:
    1. Organization tenant boundary.
    2. Explicit citizen consent (SMS consent or Push consent).
    3. Active user account check.
    4. Geographic distance filter (Haversine calculation).
    5. Channel-specific recipient deduplication.
    """
    allowed_channels = set(alert.channels or ["sms", "push"])

    # Query consented citizen preferences within the alert's organization
    stmt = (
        select(CitizenNotificationPreferenceModel, UserModel)
        .join(UserModel, UserModel.id == CitizenNotificationPreferenceModel.user_id)
        .where(
            CitizenNotificationPreferenceModel.organization_id == alert.organization_id,
            UserModel.is_active.is_(True),
            or_(
                CitizenNotificationPreferenceModel.sms_consent.is_(True),
                CitizenNotificationPreferenceModel.push_consent.is_(True),
            ),
        )
    )
    candidates = session.execute(stmt).all()

    recipients: list[TargetedRecipient] = []
    seen_keys: set[tuple[str, str]] = set()

    for pref, user in candidates:
        distance: float | None = None
        in_target_area = False

        if alert.target_area_type == "citywide":
            in_target_area = True
        elif alert.target_area_type == "radius":
            if (
                alert.center_latitude is not None
                and alert.center_longitude is not None
                and pref.home_latitude is not None
                and pref.home_longitude is not None
            ):
                distance = haversine_distance_km(
                    alert.center_latitude,
                    alert.center_longitude,
                    pref.home_latitude,
                    pref.home_longitude,
                )
                effective_radius = (alert.radius_km or 10.0) + (pref.monitoring_radius_km or 0.0)
                in_target_area = distance <= effective_radius
            elif alert.center_latitude is None and alert.center_longitude is None:
                # Alert has no explicit center; treated as broad
                in_target_area = True
        else:
            # Other area types (e.g. zone)
            in_target_area = True

        if not in_target_area:
            continue

        # Add SMS candidate if consented and channel requested
        if (
            "sms" in allowed_channels
            and pref.sms_consent
            and pref.phone_number
        ):
            key = (user.id, "sms")
            if key not in seen_keys:
                seen_keys.add(key)
                recipients.append(
                    TargetedRecipient(
                        user_id=user.id,
                        contact=pref.phone_number,
                        channel="sms",
                        distance_km=distance,
                    )
                )

        # Add Push candidate if consented and channel requested
        if (
            "push" in allowed_channels
            and pref.push_consent
            and pref.fcm_token
        ):
            key = (user.id, "push")
            if key not in seen_keys:
                seen_keys.add(key)
                recipients.append(
                    TargetedRecipient(
                        user_id=user.id,
                        contact=pref.fcm_token,
                        channel="push",
                        distance_km=distance,
                    )
                )

    return recipients
