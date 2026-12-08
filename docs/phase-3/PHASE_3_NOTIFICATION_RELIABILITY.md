# Phase 3: Notification Reliability & Simulation Boundary

**Source Modules:** [notifications.py](file:///E:/project/RESQNET-AI/backend/app/rescue_coordination/notifications.py) | [rescue_tasks.py](file:///E:/project/RESQNET-AI/backend/app/api/routes/rescue_tasks.py#L220-L281)

---

## 1. Commit-Before-Notify Guarantee

In [rescue_tasks.py](file:///E:/project/RESQNET-AI/backend/app/api/routes/rescue_tasks.py), all task mutations (`create_task`, `assign_task`, `change_task_status`) persist domain models and `audit_events` rows via `commit_or_raise(session)` **prior** to calling `_notify_after_commit()`.

- If the database commit raises `TransactionCommitError` (HTTP `500`, `code: "commit_failed"`), the transaction rolls back atomically and `RescueNotificationDispatcher.dispatch_task_event()` is **never invoked**.
- Confirmed by automated failure injection in `test_notification_dispatcher_lru_eviction_and_rollback_suppression`.

---

## 2. Simulation Safety & Non-Blocking Error Handling

- **Provider Boundary:** Delegates to `app.notifications.providers.get_notification_provider(settings)` without direct external SMS/push calls or stored provider secrets.
- **Simulation Gate:** `is_simulation = bool(task.is_demo or team.is_demo)` is passed unconditionally to `send_push(...)`. Demo tasks and demo teams can never trigger live external dispatch.
- **Non-Blocking Transport Isolation:** Any exception raised by the notification provider is caught, logged with `event_kind`, `task.id`, and exception type only (zero credentials, phone numbers, or tokens), and returns `"failed_non_blocking"` without rolling back or failing the persisted task operation.

---

## 3. Bounded LRU Deduplication (`MAX_DEDUPE_CACHE_SIZE = 2000`)

- Dedupe key format: `"{task.id}:{event_kind}:v{task.version}"`.
- **Hardening Upgrade:** Previously used an unbounded-eviction `set.clear()` at size `> 2000`, which cleared all active keys simultaneously on key #2001. Updated to `collections.OrderedDict[str, None]` using `move_to_end()` on access and `popitem(last=False)` when exceeding `2000`, preserving the most recent 2,000 dispatch keys cleanly in-process.
- Repeat invocations for the same `(task.id, event_kind, version)` return `"deduplicated"` without calling the provider again.
