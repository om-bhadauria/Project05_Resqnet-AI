# Phase 3: Notification Integration Boundary

Implemented in `backend/app/rescue_coordination/notifications.py` (`RescueNotificationDispatcher`).

## Design Principles
1. **Transaction-Safe Triggering**: `rescue_tasks.py` commits DB transactions via `commit_or_raise(session)` before invoking `_notify_after_commit()`. Rolled-back transactions never trigger phantom alerts.
2. **Strict Simulation & Zero-Cost Guard**:
   - Uses `app.notifications.providers.get_notification_provider(settings)`.
   - Demo teams or tasks (`is_demo == True`) always pass `is_simulation=True`, ensuring `SimulatedNotificationProvider` / provider simulation guards block live external SMS/push calls.
   - Real SMS/push remains disabled in local/test configurations.
3. **Deduplication & Non-Blocking Resilience**:
   - In-process deduplication key `{task.id}:{event_kind}:v{task.version}` prevents double notifications on repeated status checks or retries (`returns "deduplicated"`).
   - Provider exceptions are caught and logged cleanly without PII/credentials (`returns "failed_non_blocking"`), ensuring coordination task transitions never fail due to notification transport downtime.
   - Notification targets are always masked to `internal-team-channel:<team_id[:8]>` — raw phone numbers (`contact_reference`) are never sent in push metadata or logs.
