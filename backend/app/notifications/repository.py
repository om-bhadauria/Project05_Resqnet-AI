"""Alert repository, eligibility validation, dispatch engine, and preference storage.

Enforces:
1. Strict eligibility: only corroborated or verified incidents can support an alert.
2. Unverified citizen reports are NEVER automatically converted to disaster alerts.
3. Multi-tenant isolation: alerts and deliveries belong strictly to the owning organization.
4. Simulation protection: test alerts block live delivery and record simulation skips.
5. Idempotent dispatch: duplicate deliveries to the same recipient are prevented.
"""

from __future__ import annotations

from datetime import datetime, timezone
import uuid
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.models import (
    AlertDeliveryAttemptModel,
    AlertModel,
    AuditEventModel,
    CitizenNotificationPreferenceModel,
    IncidentModel,
    UserModel,
    utc_now,
)
from app.incidents.repository import IncidentNotFoundError
from app.incidents.schemas import VerificationStatus
from app.notifications.providers import DeliveryResult, NotificationProvider
from app.notifications.schemas import (
    AlertCreate,
    AlertDeliveryStatus,
    AlertResponse,
    AlertStatus,
    CitizenPreferenceResponse,
    CitizenPreferenceUpdate,
    DeliveryAttemptResponse,
    DeliveryStatsResponse,
    IntentStatusUpdate,
)
from app.notifications.targeting import mask_contact, resolve_targeted_recipients


MAX_DELIVERY_RETRIES = 3
PERMANENT_ERROR_CODES = frozenset({
    "opted_out",
    "invalid_recipient",
    "number_unreachable_permanent",
    "permanent_unreachable",
    "channel_unsupported",
    "simulation_blocked",
    "unverified_incident",
    "consent_missing",
    "user_cancelled",
})


class AlertNotFoundError(LookupError):
    pass


class AlertEligibilityError(ValueError):
    pass


class AlertWorkflowError(ValueError):
    pass


class SqlAlchemyAlertRepository:
    def __init__(self, session: Session, organization_id: str | None = None) -> None:
        self.session = session
        self.organization_id = organization_id

    def _alert_response(self, alert: AlertModel) -> AlertResponse:
        return AlertResponse(
            id=UUID(alert.id),
            organization_id=UUID(alert.organization_id),
            created_by_user_id=UUID(alert.created_by_user_id),
            approved_by_user_id=UUID(alert.approved_by_user_id) if alert.approved_by_user_id else None,
            supporting_incident_id=UUID(alert.supporting_incident_id) if alert.supporting_incident_id else None,
            title=alert.title,
            message=alert.message,
            severity=alert.severity,
            status=alert.status,
            target_area_type=alert.target_area_type,
            center_latitude=alert.center_latitude,
            center_longitude=alert.center_longitude,
            radius_km=alert.radius_km,
            target_zone=alert.target_zone,
            channels=alert.channels or [],
            is_simulation=alert.is_simulation,
            created_at=alert.created_at,
            updated_at=alert.updated_at,
            approved_at=alert.approved_at,
            dispatched_at=alert.dispatched_at,
            expires_at=alert.expires_at,
        )

    def get_alert_model(self, alert_id: UUID) -> AlertModel:
        alert = self.session.get(AlertModel, str(alert_id))
        if alert is None:
            raise AlertNotFoundError(f"Alert {alert_id} not found.")
        if self.organization_id is not None and alert.organization_id != self.organization_id:
            raise AlertNotFoundError(f"Alert {alert_id} not found in this organization.")
        return alert

    def create_draft(
        self,
        payload: AlertCreate,
        actor: UserModel,
    ) -> AlertResponse:
        """Create a new emergency alert draft.

        Enforces that if a supporting incident is referenced, it must belong to
        the same organization and have reached at least 'corroborated' or 'verified' status.
        Unverified reports CANNOT support an alert.
        """
        is_simulation = payload.is_simulation

        if payload.supporting_incident_id is not None:
            incident = self.session.get(IncidentModel, payload.supporting_incident_id)
            if incident is None or incident.organization_id != actor.organization_id:
                raise IncidentNotFoundError(f"Supporting incident {payload.supporting_incident_id} not found.")

            # Hard Rule: Incident must be corroborated or verified
            if incident.verification_status not in {
                VerificationStatus.corroborated.value,
                VerificationStatus.verified.value,
            }:
                raise AlertEligibilityError(
                    "Only corroborated or verified incidents can trigger disaster alerts. "
                    "Unverified citizen reports cannot be used as alert evidence."
                )

            # Inherit simulation status from supporting incident
            if incident.is_demo:
                is_simulation = True

        center_lat = payload.center_latitude
        center_lon = payload.center_longitude
        radius_km = payload.radius_km

        # If coordinates not explicitly provided on alert, adopt from supporting incident if available
        if center_lat is None and center_lon is None and payload.supporting_incident_id is not None:
            if incident.latitude is not None and incident.longitude is not None:
                center_lat = incident.latitude
                center_lon = incident.longitude
                radius_km = radius_km or 5.0

        alert = AlertModel(
            organization_id=actor.organization_id,
            created_by_user_id=actor.id,
            supporting_incident_id=payload.supporting_incident_id,
            title=payload.title,
            message=payload.message,
            severity=payload.severity.value,
            status=AlertStatus.draft.value,
            target_area_type=payload.target_area_type.value,
            center_latitude=center_lat,
            center_longitude=center_lon,
            radius_km=radius_km,
            target_zone=payload.target_zone,
            channels=[c.value for c in payload.channels],
            is_simulation=is_simulation,
        )
        self.session.add(alert)
        self.session.flush()

        self._audit(
            actor=actor,
            action="alert.created",
            alert=alert,
            reason=payload.reason,
            details={
                "status": "draft",
                "severity": alert.severity,
                "is_simulation": str(is_simulation),
            },
        )
        return self._alert_response(alert)

    def approve(
        self,
        alert_id: UUID,
        reason: str,
        approver: UserModel,
    ) -> AlertResponse:
        """Approve an alert draft for operational queueing/dispatch.

        Requires coordinator or administrator role.
        """
        alert = self.get_alert_model(alert_id)
        if alert.status not in {AlertStatus.draft.value, AlertStatus.pending_approval.value}:
            raise AlertWorkflowError(
                f"Cannot approve alert in '{alert.status}' status. Alert must be in draft."
            )

        alert.status = AlertStatus.approved.value
        alert.approved_by_user_id = approver.id
        alert.approved_at = utc_now()
        self.session.flush()

        self._audit(
            actor=approver,
            action="alert.approved",
            alert=alert,
            reason=reason,
            details={"status": "approved", "is_simulation": str(alert.is_simulation)},
        )
        return self._alert_response(alert)

    def dispatch(
        self,
        alert_id: UUID,
        reason: str,
        actor: UserModel,
        provider: NotificationProvider,
    ) -> tuple[AlertResponse, DeliveryStatsResponse]:
        """Dispatch an approved alert to eligible, consented citizens in the target area.

        Executes geographic targeting and records individual delivery attempts.
        Idempotent: will not re-deliver to a recipient who was already delivered for this alert.
        """
        alert = self.get_alert_model(alert_id)
        if alert.status not in {
            AlertStatus.approved.value,
            AlertStatus.queued.value,
            AlertStatus.processing.value,
            AlertStatus.partially_delivered.value,
            AlertStatus.failed.value,
            AlertStatus.sent.value,
        }:
            raise AlertWorkflowError(
                f"Cannot dispatch alert in '{alert.status}' status. Alert must be approved."
            )

        alert.status = AlertStatus.processing.value
        self.session.flush()

        # Resolve targeted recipients based on consent and geographic radius
        recipients = resolve_targeted_recipients(self.session, alert)

        # Existing delivery records for this alert to enforce deduplication and manage retries
        existing_stmt = select(AlertDeliveryAttemptModel).where(
            AlertDeliveryAttemptModel.alert_id == alert.id
        )
        existing_attempts = {
            (att.recipient_user_id, att.channel): att
            for att in self.session.scalars(existing_stmt).all()
        }

        for recipient in recipients:
            key = (recipient.user_id, recipient.channel)
            prev_attempt = existing_attempts.get(key)
            if prev_attempt is not None:
                # Terminal successes or opted-out are never re-attempted
                if prev_attempt.status in ("delivered", "skipped_simulation", "opted_out", "simulated", "confirmed"):
                    continue
                # Permanent or over-budget failures are not retried
                if (
                    prev_attempt.status == "failed"
                    and (
                        prev_attempt.retry_count >= MAX_DELIVERY_RETRIES
                        or prev_attempt.error_code in PERMANENT_ERROR_CODES
                    )
                ):
                    continue

            # Invoke provider
            if recipient.channel == "sms":
                result: DeliveryResult = provider.send_sms(
                    to_phone=recipient.contact,
                    message=f"[{alert.severity.upper()} ALERT] {alert.title}: {alert.message}",
                    is_simulation=alert.is_simulation,
                )
            else:
                result = provider.send_push(
                    to_token=recipient.contact,
                    title=f"[{alert.severity.upper()}] {alert.title}",
                    message=alert.message,
                    is_simulation=alert.is_simulation,
                    data={"alert_id": alert.id, "severity": alert.severity},
                )

            masked = mask_contact(recipient.contact, recipient.channel)
            now = utc_now()

            if prev_attempt is not None:
                # Update existing record as a bounded retry
                prev_attempt.retry_count += 1
                prev_attempt.status = result.status
                prev_attempt.provider = result.provider
                prev_attempt.provider_message_id = result.provider_message_id
                prev_attempt.error_code = result.error_code
                prev_attempt.error_detail = result.error_detail
                prev_attempt.dispatched_at = now
                if result.success:
                    prev_attempt.delivered_at = now
            else:
                # Create initial delivery attempt
                attempt = AlertDeliveryAttemptModel(
                    alert_id=alert.id,
                    recipient_user_id=recipient.user_id,
                    recipient_contact=masked,
                    channel=recipient.channel,
                    status=result.status,
                    provider=result.provider,
                    provider_message_id=result.provider_message_id,
                    error_code=result.error_code,
                    error_detail=result.error_detail,
                    retry_count=0,
                    dispatched_at=now,
                    delivered_at=now if result.success else None,
                )
                self.session.add(attempt)
                existing_attempts[key] = attempt

        self.session.flush()

        # Recalculate summary over all attempts for this alert
        all_attempts = self.session.scalars(
            select(AlertDeliveryAttemptModel).where(
                AlertDeliveryAttemptModel.alert_id == alert.id
            )
        ).all()

        delivered_count = sum(1 for a in all_attempts if a.status == "delivered")
        skipped_sim_count = sum(1 for a in all_attempts if a.status == "skipped_simulation")
        failed_count = sum(1 for a in all_attempts if a.status == "failed")
        opted_out_count = sum(1 for a in all_attempts if a.status == "opted_out")
        simulated_count = sum(1 for a in all_attempts if a.status == "simulated")
        messaging_app_opened_count = sum(1 for a in all_attempts if a.status == "messaging_app_opened")
        by_channel = {
            "sms": sum(1 for a in all_attempts if a.channel == "sms"),
            "push": sum(1 for a in all_attempts if a.channel == "push"),
        }

        # Determine terminal status
        effective_dispatched = delivered_count + skipped_sim_count + simulated_count + messaging_app_opened_count
        if failed_count == 0 and effective_dispatched > 0:
            alert.status = AlertStatus.sent.value
        elif effective_dispatched > 0:
            alert.status = AlertStatus.partially_delivered.value
        elif len(recipients) == 0:
            # No eligible recipients consented in the area
            alert.status = AlertStatus.sent.value
        else:
            alert.status = AlertStatus.failed.value

        alert.dispatched_at = utc_now()
        self.session.flush()

        stats = DeliveryStatsResponse(
            total_recipients=len(all_attempts),
            delivered_count=delivered_count,
            failed_count=failed_count,
            skipped_simulation_count=skipped_sim_count,
            opted_out_count=opted_out_count,
            simulated_count=simulated_count,
            messaging_app_opened_count=messaging_app_opened_count,
            by_channel=by_channel,
        )

        self._audit(
            actor=actor,
            action="alert.dispatched",
            alert=alert,
            reason=reason,
            details={
                "status": alert.status,
                "recipients": str(len(all_attempts)),
                "delivered": str(delivered_count),
                "skipped_simulation": str(skipped_sim_count),
                "failed": str(failed_count),
            },
        )
        return self._alert_response(alert), stats

    def retry_failed(
        self,
        alert_id: UUID,
        reason: str,
        actor: UserModel,
        provider: NotificationProvider,
    ) -> tuple[AlertResponse, DeliveryStatsResponse]:
        """Retry retryable failed delivery attempts for an alert."""
        alert = self.get_alert_model(alert_id)
        if alert.status not in {
            AlertStatus.partially_delivered.value,
            AlertStatus.failed.value,
            AlertStatus.sent.value,
        }:
            raise AlertWorkflowError(
                f"Cannot retry alert in '{alert.status}' status."
            )
        return self.dispatch(alert_id, f"Retry: {reason}", actor, provider)

    def list_public(self) -> list[AlertResponse]:
        """List active, approved or sent disaster alerts visible to the public."""
        stmt = (
            select(AlertModel)
            .where(
                AlertModel.status.in_([AlertStatus.approved.value, AlertStatus.sent.value]),
            )
            .order_by(AlertModel.created_at.desc())
        )
        alerts = self.session.scalars(stmt).all()
        return [self._alert_response(a) for a in alerts]

    def list_for_organization(
        self,
        organization_id: str,
        status: str | None = None,
        severity: str | None = None,
    ) -> list[AlertResponse]:
        """Operational list of alerts scoped to an organization."""
        stmt = select(AlertModel).where(AlertModel.organization_id == organization_id)
        if status:
            stmt = stmt.where(AlertModel.status == status)
        if severity:
            stmt = stmt.where(AlertModel.severity == severity)
        alerts = self.session.scalars(stmt.order_by(AlertModel.created_at.desc())).all()
        return [self._alert_response(a) for a in alerts]

    def get_public(self, alert_id: UUID) -> AlertResponse:
        alert = self.session.get(AlertModel, str(alert_id))
        if alert is None or alert.status not in (AlertStatus.approved.value, AlertStatus.sent.value):
            raise AlertNotFoundError(f"Public alert {alert_id} not found.")
        return self._alert_response(alert)

    def get_deliveries(
        self,
        alert_id: UUID,
        organization_id: str,
    ) -> tuple[list[DeliveryAttemptResponse], DeliveryStatsResponse]:
        """Authorized operational retrieval of recipient delivery logs and stats."""
        alert = self.get_alert_model(alert_id)
        if alert.organization_id != organization_id:
            raise AlertNotFoundError(f"Alert {alert_id} not found.")

        attempts = self.session.scalars(
            select(AlertDeliveryAttemptModel)
            .where(AlertDeliveryAttemptModel.alert_id == alert.id)
            .order_by(AlertDeliveryAttemptModel.dispatched_at.desc())
        ).all()

        delivered_count = sum(1 for a in attempts if a.status == "delivered")
        failed_count = sum(1 for a in attempts if a.status == "failed")
        skipped_sim_count = sum(1 for a in attempts if a.status == "skipped_simulation")
        opted_out_count = sum(1 for a in attempts if a.status == "opted_out")
        simulated_count = sum(1 for a in attempts if a.status == "simulated")
        messaging_app_opened_count = sum(1 for a in attempts if a.status == "messaging_app_opened")

        by_channel = {"sms": 0, "push": 0}
        for a in attempts:
            by_channel[a.channel] = by_channel.get(a.channel, 0) + 1

        stats = DeliveryStatsResponse(
            total_recipients=len(attempts),
            delivered_count=delivered_count,
            failed_count=failed_count,
            skipped_simulation_count=skipped_sim_count,
            opted_out_count=opted_out_count,
            simulated_count=simulated_count,
            messaging_app_opened_count=messaging_app_opened_count,
            by_channel=by_channel,
        )

        responses = [
            DeliveryAttemptResponse(
                id=UUID(a.id),
                alert_id=UUID(a.alert_id),
                recipient_user_id=UUID(a.recipient_user_id) if a.recipient_user_id else None,
                recipient_contact=a.recipient_contact,
                channel=a.channel,
                status=a.status,
                provider=a.provider,
                provider_message_id=a.provider_message_id,
                error_code=a.error_code,
                error_detail=a.error_detail,
                retry_count=a.retry_count,
                dispatched_at=a.dispatched_at,
                delivered_at=a.delivered_at,
            )
            for a in attempts
        ]
        return responses, stats

    def record_intent_status(
        self,
        alert_id: UUID,
        payload: IntentStatusUpdate,
        actor: UserModel,
    ) -> DeliveryAttemptResponse:
        """Record a user-initiated intent lifecycle event (e.g. messaging_app_opened, cancelled, failed).

        Honest ₹0 delivery model: an intent launch is tracked as messaging_app_opened, NEVER delivered.
        """
        alert = self.get_alert_model(alert_id)
        recipient_user_id = str(payload.recipient_user_id) if payload.recipient_user_id else actor.id
        channel = payload.channel or "sms"

        # Check for existing delivery attempt
        stmt = select(AlertDeliveryAttemptModel).where(
            AlertDeliveryAttemptModel.alert_id == alert.id,
            AlertDeliveryAttemptModel.recipient_user_id == recipient_user_id,
            AlertDeliveryAttemptModel.channel == channel,
        )
        attempt = self.session.scalar(stmt)
        now = utc_now()

        raw_contact = payload.recipient_contact or getattr(actor, "email", "citizen_contact")
        masked_contact = mask_contact(raw_contact, channel)

        if attempt is None:
            attempt = AlertDeliveryAttemptModel(
                alert_id=alert.id,
                recipient_user_id=recipient_user_id,
                recipient_contact=masked_contact,
                channel=channel,
                status=payload.status.value,
                provider="sms_intent",
                provider_message_id=f"intent-{uuid.uuid4().hex[:12]}",
                error_code=payload.failure_code.value if payload.failure_code else None,
                error_detail=payload.failure_detail,
                retry_count=0,
                dispatched_at=now,
                delivered_at=None,
            )
            self.session.add(attempt)
        else:
            attempt.status = payload.status.value
            attempt.provider = "sms_intent"
            if payload.failure_code:
                attempt.error_code = payload.failure_code.value
            if payload.failure_detail:
                attempt.error_detail = payload.failure_detail

        self.session.flush()

        self._audit(
            actor=actor,
            action="alert.intent_status_updated",
            alert=alert,
            reason=payload.audit_reason,
            details={
                "channel": channel,
                "status": payload.status.value,
                "provider": "sms_intent",
                "failure_code": payload.failure_code.value if payload.failure_code else "none",
            },
        )
        return DeliveryAttemptResponse(
            id=UUID(attempt.id),
            alert_id=UUID(attempt.alert_id),
            recipient_user_id=UUID(attempt.recipient_user_id) if attempt.recipient_user_id else None,
            recipient_contact=attempt.recipient_contact,
            channel=attempt.channel,
            status=attempt.status,
            provider=attempt.provider,
            provider_message_id=attempt.provider_message_id,
            error_code=attempt.error_code,
            error_detail=attempt.error_detail,
            retry_count=attempt.retry_count,
            dispatched_at=attempt.dispatched_at,
            delivered_at=attempt.delivered_at,
        )

    def get_citizen_preferences(self, user: UserModel) -> CitizenPreferenceResponse:
        """Get or initialize notification preferences for the authenticated citizen."""
        pref = self.session.scalar(
            select(CitizenNotificationPreferenceModel).where(
                CitizenNotificationPreferenceModel.user_id == user.id
            )
        )
        if pref is None:
            pref = CitizenNotificationPreferenceModel(
                user_id=user.id,
                organization_id=user.organization_id,
                sms_consent=False,
                push_consent=True,
                preferred_language="en",
                monitoring_radius_km=10.0,
            )
            self.session.add(pref)
            self.session.flush()

        masked = mask_contact(pref.phone_number, "sms") if pref.phone_number else None
        return CitizenPreferenceResponse(
            id=UUID(pref.id),
            user_id=UUID(pref.user_id),
            organization_id=UUID(pref.organization_id),
            sms_consent=pref.sms_consent,
            push_consent=pref.push_consent,
            masked_phone_number=masked,
            home_latitude=pref.home_latitude,
            home_longitude=pref.home_longitude,
            monitoring_radius_km=pref.monitoring_radius_km,
            preferred_language=pref.preferred_language,
            updated_at=pref.updated_at,
        )

    def update_citizen_preferences(
        self,
        user: UserModel,
        payload: CitizenPreferenceUpdate,
    ) -> CitizenPreferenceResponse:
        """Update notification preferences and consent for the authenticated citizen."""
        pref = self.session.scalar(
            select(CitizenNotificationPreferenceModel).where(
                CitizenNotificationPreferenceModel.user_id == user.id
            )
        )
        if pref is None:
            pref = CitizenNotificationPreferenceModel(
                user_id=user.id,
                organization_id=user.organization_id,
            )
            self.session.add(pref)

        pref.sms_consent = payload.sms_consent
        pref.push_consent = payload.push_consent
        if payload.phone_number is not None:
            pref.phone_number = payload.phone_number.strip()
        if payload.fcm_token is not None:
            pref.fcm_token = payload.fcm_token.strip()
        pref.home_latitude = payload.home_latitude
        pref.home_longitude = payload.home_longitude
        pref.monitoring_radius_km = payload.monitoring_radius_km
        pref.preferred_language = payload.preferred_language
        self.session.flush()

        masked = mask_contact(pref.phone_number, "sms") if pref.phone_number else None
        return CitizenPreferenceResponse(
            id=UUID(pref.id),
            user_id=UUID(pref.user_id),
            organization_id=UUID(pref.organization_id),
            sms_consent=pref.sms_consent,
            push_consent=pref.push_consent,
            masked_phone_number=masked,
            home_latitude=pref.home_latitude,
            home_longitude=pref.home_longitude,
            monitoring_radius_km=pref.monitoring_radius_km,
            preferred_language=pref.preferred_language,
            updated_at=pref.updated_at,
        )

    def _audit(
        self,
        actor: UserModel,
        action: str,
        alert: AlertModel,
        reason: str,
        details: dict[str, str],
    ) -> None:
        self.session.add(
            AuditEventModel(
                organization_id=actor.organization_id,
                actor_user_id=actor.id,
                action=action,
                entity_type="alert",
                entity_id=alert.id,
                reason=reason,
                details=details,
            )
        )
