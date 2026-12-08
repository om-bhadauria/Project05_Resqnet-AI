from __future__ import annotations

from collections import OrderedDict
import logging

from app.core.config import Settings
from app.core.models import RescueTaskModel, RescueTeamModel
from app.notifications.providers import NotificationProvider, get_notification_provider


logger = logging.getLogger("resqnet.rescue_notifications")
MAX_DEDUPE_CACHE_SIZE = 2000


def _safe_channel_target(team: RescueTeamModel) -> str:
    """Build a non-PII notification destination reference for internal channels."""
    # Never echo raw phone numbers or personal email addresses into logs or audits.
    return f"internal-team-channel:{team.id[:8]}"


class RescueNotificationDispatcher:
    """Safe notification integration boundary for rescue coordination events.

    Uses the server notification provider abstraction and enforces strict
    simulation/non-live boundaries: demo tasks never trigger live external sends,
    deduplicates repeated lifecycle/version dispatches in-process, and swallows
    provider transport failures so critical task persistence never fails.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        provider: NotificationProvider | None = None,
    ) -> None:
        resolved_settings = settings or Settings.from_environment()
        self._provider = provider or get_notification_provider(resolved_settings)
        self._dispatched_keys: OrderedDict[str, None] = OrderedDict()

    def dispatch_task_event(
        self,
        *,
        event_kind: str,
        task: RescueTaskModel,
        team: RescueTeamModel | None,
    ) -> str:
        if team is None:
            return "not_applicable_unassigned"

        dedupe_key = f"{task.id}:{event_kind}:v{task.version}"
        if dedupe_key in self._dispatched_keys:
            self._dispatched_keys.move_to_end(dedupe_key)
            return "deduplicated"

        target = _safe_channel_target(team)
        title = f"RESQNET Coordination: {event_kind}"
        message = (
            f"Task '{task.title[:80]}' ({task.priority} priority) is now {task.status} "
            f"for unit {team.name}."
        )
        # Safety invariant: simulated/demo tasks always force is_simulation=True so
        # real SMS/Push providers never transmit live notifications for them.
        is_simulation = bool(task.is_demo or team.is_demo)

        try:
            result = self._provider.send_push(
                to_token=target,
                title=title,
                message=message,
                is_simulation=is_simulation,
                data={
                    "task_id": task.id,
                    "event_kind": event_kind,
                    "status": task.status,
                },
            )
        except Exception as exc:
            logger.warning(
                "Rescue coordination notification failed safely (event=%s, task=%s, err=%s)",
                event_kind,
                task.id,
                type(exc).__name__,
            )
            return "failed_non_blocking"

        if result.success or result.status in {"simulated", "skipped_simulation", "delivered"}:
            self._dispatched_keys[dedupe_key] = None
            self._dispatched_keys.move_to_end(dedupe_key)
            while len(self._dispatched_keys) > MAX_DEDUPE_CACHE_SIZE:
                self._dispatched_keys.popitem(last=False)
        return result.status
