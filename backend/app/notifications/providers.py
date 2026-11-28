"""SMS and Push Notification Provider abstraction and implementations.

Implements MockNotificationProvider, TwilioSmsProvider, and FcmPushProvider with strict
simulation guards: simulations are never sent to external networks regardless of settings.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import base64
from dataclasses import dataclass
import logging
from typing import Any
import uuid

import httpx

from app.core.config import Settings


logger = logging.getLogger("resqnet.notifications")


@dataclass(frozen=True)
class DeliveryResult:
    success: bool
    status: str  # "delivered", "failed", "skipped_simulation"
    provider: str
    provider_message_id: str | None = None
    error_code: str | None = None
    error_detail: str | None = None


class NotificationProvider(ABC):
    @abstractmethod
    def send_sms(
        self,
        to_phone: str,
        message: str,
        is_simulation: bool,
    ) -> DeliveryResult:
        """Send an SMS alert to a recipient phone number."""

    @abstractmethod
    def send_push(
        self,
        to_token: str,
        title: str,
        message: str,
        is_simulation: bool,
        data: dict[str, str] | None = None,
    ) -> DeliveryResult:
        """Send a mobile push notification to an FCM device token."""


class SimulatedNotificationProvider(NotificationProvider):
    """Zero-cost in-memory simulated notification provider for local, test, and demo workflows.

    Guarantees ₹0 expenditure: never calls external SMS/Push gateways, never incurs billing.
    Produces honest 'simulated' status (or 'skipped_simulation' for simulation-flagged incidents)
    rather than claiming false carrier delivery.
    """

    def __init__(self, *, fail_next: bool = False, error_code: str | None = None) -> None:
        self.sent_sms: list[dict[str, Any]] = []
        self.sent_push: list[dict[str, Any]] = []
        self.fail_next = fail_next
        self.error_code = error_code

    def send_sms(
        self,
        to_phone: str,
        message: str,
        is_simulation: bool,
    ) -> DeliveryResult:
        msg_id = f"sim-sms-{uuid.uuid4().hex[:12]}"
        self.sent_sms.append({
            "to": to_phone,
            "message": message,
            "is_simulation": is_simulation,
            "id": msg_id,
        })
        if self.fail_next:
            return DeliveryResult(
                success=False,
                status="failed",
                provider="simulated",
                error_code=self.error_code or "mock_provider_failure",
                error_detail="Injected failure in simulated notification provider.",
            )
        status = "skipped_simulation" if is_simulation else "simulated"
        return DeliveryResult(
            success=True,
            status=status,
            provider="simulated",
            provider_message_id=msg_id,
        )

    def send_push(
        self,
        to_token: str,
        title: str,
        message: str,
        is_simulation: bool,
        data: dict[str, str] | None = None,
    ) -> DeliveryResult:
        msg_id = f"sim-push-{uuid.uuid4().hex[:12]}"
        self.sent_push.append({
            "to": to_token,
            "title": title,
            "message": message,
            "data": data,
            "is_simulation": is_simulation,
            "id": msg_id,
        })
        if self.fail_next:
            return DeliveryResult(
                success=False,
                status="failed",
                provider="simulated",
                error_code=self.error_code or "mock_provider_failure",
                error_detail="Injected push failure in simulated notification provider.",
            )
        status = "skipped_simulation" if is_simulation else "simulated"
        return DeliveryResult(
            success=True,
            status=status,
            provider="simulated",
            provider_message_id=msg_id,
        )


class MockNotificationProvider(NotificationProvider):
    """In-memory mock provider for local development, demo sessions, and automated testing."""

    def __init__(self, *, fail_next: bool = False, error_code: str | None = None) -> None:
        self.sent_sms: list[dict[str, Any]] = []
        self.sent_push: list[dict[str, Any]] = []
        self.fail_next = fail_next
        self.error_code = error_code

    def send_sms(
        self,
        to_phone: str,
        message: str,
        is_simulation: bool,
    ) -> DeliveryResult:
        msg_id = f"mock-sms-{uuid.uuid4().hex[:12]}"
        self.sent_sms.append({
            "to": to_phone,
            "message": message,
            "is_simulation": is_simulation,
            "id": msg_id,
        })
        if self.fail_next:
            return DeliveryResult(
                success=False,
                status="failed",
                provider="mock",
                error_code=self.error_code or "mock_provider_failure",
                error_detail="Simulated delivery failure in mock provider.",
            )
        status = "skipped_simulation" if is_simulation else "delivered"
        return DeliveryResult(
            success=True,
            status=status,
            provider="mock",
            provider_message_id=msg_id,
        )

    def send_push(
        self,
        to_token: str,
        title: str,
        message: str,
        is_simulation: bool,
        data: dict[str, str] | None = None,
    ) -> DeliveryResult:
        msg_id = f"mock-fcm-{uuid.uuid4().hex[:12]}"
        self.sent_push.append({
            "to": to_token,
            "title": title,
            "message": message,
            "data": data,
            "is_simulation": is_simulation,
            "id": msg_id,
        })
        if self.fail_next:
            return DeliveryResult(
                success=False,
                status="failed",
                provider="mock",
                error_code=self.error_code or "mock_provider_failure",
                error_detail="Simulated push failure in mock provider.",
            )
        status = "skipped_simulation" if is_simulation else "delivered"
        return DeliveryResult(
            success=True,
            status=status,
            provider="mock",
            provider_message_id=msg_id,
        )


class TwilioSmsProvider(NotificationProvider):
    """Twilio SMS delivery adapter with bounded timeouts and simulation safeguards."""

    def __init__(
        self,
        account_sid: str,
        auth_token: str,
        from_number: str,
        *,
        timeout_seconds: float = 10.0,
        enabled: bool = True,
    ) -> None:
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number
        self.timeout_seconds = timeout_seconds
        self.enabled = enabled

    def send_sms(
        self,
        to_phone: str,
        message: str,
        is_simulation: bool,
    ) -> DeliveryResult:
        # HARD RULE: Test or simulation incidents must NEVER deliver real SMS
        if is_simulation:
            logger.info("Blocked real SMS delivery for simulated alert.")
            return DeliveryResult(
                success=True,
                status="skipped_simulation",
                provider="twilio",
                provider_message_id=f"sim-skipped-{uuid.uuid4().hex[:8]}",
            )

        if not self.enabled or not self.account_sid or not self.auth_token:
            return DeliveryResult(
                success=False,
                status="failed",
                provider="twilio",
                error_code="twilio_unconfigured",
                error_detail="Twilio credentials are not configured or notifications disabled.",
            )

        endpoint = f"https://api.twilio.com/2010-04-01/Accounts/{self.account_sid}/Messages.json"
        auth = (self.account_sid, self.auth_token)
        data = {
            "From": self.from_number,
            "To": to_phone,
            "Body": message,
        }

        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.post(endpoint, data=data, auth=auth)
                if resp.status_code in (200, 201):
                    body = resp.json()
                    return DeliveryResult(
                        success=True,
                        status="delivered",
                        provider="twilio",
                        provider_message_id=body.get("sid"),
                    )
                return DeliveryResult(
                    success=False,
                    status="failed",
                    provider="twilio",
                    error_code=f"twilio_error_{resp.status_code}",
                    error_detail=f"Twilio rejected message: {resp.text[:200]}",
                )
        except httpx.TimeoutException:
            return DeliveryResult(
                success=False,
                status="failed",
                provider="twilio",
                error_code="twilio_timeout",
                error_detail="Twilio request timed out.",
            )
        except Exception as exc:
            return DeliveryResult(
                success=False,
                status="failed",
                provider="twilio",
                error_code="twilio_network_error",
                error_detail=f"Twilio transport error: {type(exc).__name__}",
            )

    def send_push(
        self,
        to_token: str,
        title: str,
        message: str,
        is_simulation: bool,
        data: dict[str, str] | None = None,
    ) -> DeliveryResult:
        # Twilio provider does not handle FCM push
        return DeliveryResult(
            success=False,
            status="failed",
            provider="twilio",
            error_code="channel_unsupported",
            error_detail="Push notifications are not supported by the Twilio SMS adapter.",
        )


class FcmPushProvider(NotificationProvider):
    """Firebase Cloud Messaging (FCM) v1 HTTP API push provider."""

    def __init__(
        self,
        project_id: str,
        credentials_path: str,
        *,
        timeout_seconds: float = 10.0,
        enabled: bool = True,
    ) -> None:
        self.project_id = project_id
        self.credentials_path = credentials_path
        self.timeout_seconds = timeout_seconds
        self.enabled = enabled

    def send_sms(
        self,
        to_phone: str,
        message: str,
        is_simulation: bool,
    ) -> DeliveryResult:
        return DeliveryResult(
            success=False,
            status="failed",
            provider="fcm",
            error_code="channel_unsupported",
            error_detail="SMS alerts are not supported by the FCM push adapter.",
        )

    def send_push(
        self,
        to_token: str,
        title: str,
        message: str,
        is_simulation: bool,
        data: dict[str, str] | None = None,
    ) -> DeliveryResult:
        if is_simulation:
            logger.info("Blocked real FCM push for simulated alert.")
            return DeliveryResult(
                success=True,
                status="skipped_simulation",
                provider="fcm",
                provider_message_id=f"sim-skipped-{uuid.uuid4().hex[:8]}",
            )

        if not self.enabled or not self.project_id:
            return DeliveryResult(
                success=False,
                status="failed",
                provider="fcm",
                error_code="fcm_unconfigured",
                error_detail="FCM project_id or credentials are not configured.",
            )

        # In local/test mode without credentials, fail safely
        return DeliveryResult(
            success=False,
            status="failed",
            provider="fcm",
            error_code="fcm_auth_pending",
            error_detail="FCM requires service account token exchange.",
        )


class CompositeNotificationProvider(NotificationProvider):
    """Routes SMS to an SMS provider and Push to a Push provider."""

    def __init__(
        self,
        sms_provider: NotificationProvider,
        push_provider: NotificationProvider,
    ) -> None:
        self.sms_provider = sms_provider
        self.push_provider = push_provider

    def send_sms(
        self,
        to_phone: str,
        message: str,
        is_simulation: bool,
    ) -> DeliveryResult:
        return self.sms_provider.send_sms(to_phone, message, is_simulation)

    def send_push(
        self,
        to_token: str,
        title: str,
        message: str,
        is_simulation: bool,
        data: dict[str, str] | None = None,
    ) -> DeliveryResult:
        return self.push_provider.send_push(to_token, title, message, is_simulation, data)


def get_notification_provider(settings: Settings) -> NotificationProvider:
    """Build the configured notification provider based on environment settings."""
    provider_name = settings.notification_provider.lower()
    if provider_name == "twilio":
        sms = TwilioSmsProvider(
            settings.twilio_account_sid,
            settings.twilio_auth_token,
            settings.twilio_from_number,
            enabled=settings.notifications_enabled,
        )
        return CompositeNotificationProvider(sms, MockNotificationProvider())
    elif provider_name == "fcm":
        push = FcmPushProvider(
            settings.fcm_project_id,
            settings.fcm_credentials_path,
            enabled=settings.notifications_enabled,
        )
        return CompositeNotificationProvider(MockNotificationProvider(), push)
    elif provider_name in ("simulated", "zero_cost"):
        return SimulatedNotificationProvider()
    # Default is mock
    return MockNotificationProvider()
