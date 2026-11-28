# Phase 3A.6.1 — Scheduler Design Concurrency & Recovery Corrections

- **Repository:** `E:\project\RESQNET-AI`
- **Date:** 2026-11-06
- **Inputs:** `docs/PHASE_3A_6_SCHEDULER_DESIGN_ASSESSMENT.md` (revision 1),
  plus read-only inspection of the backend source, models, migrations, tests,
  and deployment manifest.
- **Outputs:**
  - `docs/PHASE_3A_6_SCHEDULER_DESIGN_ASSESSMENT.md` revised to revision 2.
  - This correction report.
- **Status:** Documentation only. No application source change, no test change,
  no migration, no database write, no provider call, and no deployment was
  performed.

## 1. Scope and method

Four design-review findings were raised against revision 1 of the scheduler
assessment:

1. A stored fencing version does not enforce fencing; the lease protocol must be
   defined as an enforceable transaction pattern.
2. Instance liveness must be independent of scheduler enablement so manual jobs
   always have a verifiable owner.
3. Recovery must be exact, transactional, idempotent, and safe for legacy rows.
4. The USGS staggering example was wrong, and restart behavior could produce a
   burst of overdue jobs.

An additional review covered migration and retention safety, including actual
foreign-key dependencies and existing manual-job retention semantics.

Method: read-only inspection of:

- `backend/app/ingestion/refresh.py`
- `backend/app/ingestion/service.py`
- `backend/app/ingestion/http.py`
- `backend/app/core/models.py`
- `backend/app/core/database.py`
- `backend/app/core/config.py`
- `backend/app/core/freshness.py`
- `backend/app/main.py`
- `backend/app/api/routes/refresh.py`
- `backend/app/ingestion/refresh_schemas.py`
- `backend/migrations/versions/*.py`
- `backend/tests/conftest.py`
- `backend/tests/test_refresh_phase1c2.py`
- `apps/main-web/src/pages/SourcesPage.tsx`
- `render.yaml`

No database connection was opened. No provider was contacted. No test was run
that performs network or database mutation.

## 2. Finding 1 — Stale leader and fencing

### 2.1 Review finding

Revision 1 described a lease row with a `version` and a conditional update, but
it did not define:

- when the version changes,
- how every scheduler write proves current ownership,
- what a stale leader is forbidden to do,
- what happens when the lease expires during an in-flight provider job,
- how job creation and due-time advancement stay atomic.

It also risked implying that storing a fencing version is sufficient. It is not.
A version stored in a row enforces nothing unless the writer checks it in the
same transaction as the write.

### 2.2 Corrected protocol

Two concepts are separated:

- **Ownership change:** first acquisition or a steal. This increments `version`.
- **Renewal:** the current owner extends `expires_at`. This does **not** change
  `version`, so a job created under version `V` keeps a stable ownership epoch
  for its lifetime.

The authoritative operations are:

```sql
-- Acquire/steal: only succeeds if the previous lease has expired.
UPDATE scheduler_leases
   SET owner_id     = :me,
       acquired_at  = :db_now,
       heartbeat_at = :db_now,
       expires_at   = :db_now_plus_ttl,
       version      = version + 1
 WHERE name = 'scheduler'
   AND expires_at <= :db_now;

-- Renew: only succeeds for the current owner and epoch.
UPDATE scheduler_leases
   SET heartbeat_at = :db_now,
       expires_at   = :db_now_plus_ttl
 WHERE name       = 'scheduler'
   AND owner_id   = :me
   AND version    = :my_version
   AND expires_at > :db_now;
```

Lease time is decided by the **database clock**, not per-instance clocks.
`db_now` and `db_now_plus_ttl` are read from the database at the start of the
transaction. On SQLite, `CURRENT_TIMESTAMP` has second precision; comparisons
err toward "not expired", which delays a steal by less than one second and is
safe.

### 2.3 Exact lease and transaction invariants

These are the invariants the implementation must test:

| ID | Invariant |
| --- | --- |
| L-1 | Only the row named `scheduler` grants scheduling leadership. |
| L-2 | `version` increments only on acquisition or steal; renewal leaves it unchanged. |
| L-3 | A lease is live only when `expires_at > db_now`; comparisons use database time. |
| L-4 | Acquiring a live lease is impossible: the steal `UPDATE` matches only expired rows. |
| L-5 | Renewal requires `owner_id = me AND version = my_version AND expires_at > db_now`; a zero rowcount means ownership is lost. |
| T-1 | Every scheduler state-changing transaction begins with a renewal CAS and aborts if it matches zero rows. |
| T-2 | Scheduled job creation, `next_due_at` advancement, and provider-state mutation commit in one transaction. |
| T-3 | The job is submitted to the executor only after that transaction commits. |
| T-4 | Job-row mutations require `owner_id = me AND lease_version = my_version AND active_key = 'global'` in the row predicate. |
| T-5 | `active_key` remains the final single-flight guard even if all lease logic is wrong. |
| T-6 | No transaction spans a provider HTTP call. |
| T-7 | A stale leader never calls `finish`; it abandons the job for recovery. |
| T-8 | Provider-state rows record `last_lease_version` for diagnosis, but the predicate in T-1 is the enforcement. |

### 2.4 What happens when the lease expires during an in-flight provider job

1. The scheduler thread renews the lease independently of the worker thread, so
   a normal provider run does not block renewal.
2. If the process is frozen, partitioned from the database, or the scheduler
   thread dies, the lease expires.
3. Another instance steals it and increments `version`.
4. The old job still holds `active_key='global'`. The new leader's job insert
   fails the unique constraint and rolls back, so it cannot start a replacement
   immediately.
5. The old process resumes. Before recording the provider result, it performs
   the renewal CAS. The row is now owned by another instance or has a different
   version, so the CAS matches zero rows. The old process writes nothing,
   abandons the remaining providers, and does not call `finish`.
6. Recovery on the new leader waits until the old owner's **instance** lease is
   absent/expired and the job heartbeat is older than the recovery grace. Then
   it marks the job `interrupted`, preserving providers that already reached a
   terminal state.
7. Residual: the old process may have finished persisting the batch it fetched
   before losing ownership, because `IngestionService` writes events in its own
   transactions. Those writes are idempotent savepoint-retried upserts keyed by
   `(source_id, external_event_id)` (`service.py:280-310`), so they cannot
   create duplicate rows. They may update a record with a valid snapshot. This
   is accepted and recorded as an unresolved decision.

### 2.5 Race scenarios

| # | Scenario | Expected database state and outcome |
| --- | --- | --- |
| F1-1 | A and B both see a due provider; only A holds a live lease | A commits one job and advances `next_due_at`. B's CAS matches zero rows; no job, no due change. |
| F1-2 | A's lease expires while A fetches; B steals | B has `version=V+1`. A's result write matches zero rows. `refresh_jobs` keeps `active_key` and A's incomplete providers until recovery. |
| F1-3 | A resumes after B stole, before recovery | A attempts `finish`; CAS fails; job remains `running` with owner A. B cannot start a replacement because `active_key` is set. |
| F1-4 | A tries to apply backoff after B stole | CAS fails; `scheduler_provider_state` unchanged. B computes backoff independently. |
| F1-5 | A and B both attempt to create a job with no active job | Exactly one insert succeeds on `active_key`; the loser rolls back. No due-time change for the loser. |
| F1-6 | Manual job acquires `active_key` between A's due check and insert | A's insert fails the unique constraint; the whole transaction rolls back; A retries next tick. |
| F1-7 | A commits the job then crashes before submit | Job is `queued`. After A's instance lease and job heartbeat go stale, recovery marks it `interrupted`; no provider was called. |
| F1-8 | A's scheduler thread is blocked longer than the TTL but the process is alive | B steals. A's next write fails the CAS. A does not write. Its job is recovered only after its heartbeat is stale. |
| F1-9 | Two instances have skewed clocks | Lease decisions use the database clock, so neither steals early or late because of its own clock. |
| F1-10 | Database raises a serialization failure on the CAS | The transaction rolls back and the tick is treated as "not leader"; no write is attempted on the assumption of ownership. |

### 2.6 What is explicitly not claimed

- Storing `version` in `refresh_jobs` is **not** fencing by itself. Fencing
  holds because the write transaction checks the current lease owner and version
  and because a steal changes both atomically.
- `active_key` is not replaced by the lease. It remains the final job-level
  single-flight guard, so a lease bug alone cannot produce two concurrent jobs.
- A stale leader is not required to abort an in-flight HTTP request. It is
  required to stop before the next provider and to write no job, provider, due,
  or backoff state.

## 3. Finding 2 — Instance liveness independent of scheduler enablement

### 3.1 Review finding

Revision 1 put the lease heartbeat inside the scheduler thread. That means
`RESQNET_SCHEDULER_ENABLED=false` would also disable ownership tracking, leaving
manual jobs with no live-owner evidence and making recovery dependent on startup
order alone.

### 3.2 Corrected design

Introduce a separate `LivenessHeartbeat` component:

- Started **unconditionally** in the lifespan whenever a database is configured.
- Owns one row in `scheduler_leases` named `instance:<instance_id>`.
- Renews it every `RESQNET_LIVENESS_HEARTBEAT_SECONDS` (default 30 s) with a
  TTL of `RESQNET_LIVENESS_LEASE_TTL_SECONDS` (default 90 s).
- Writes nothing else. It never touches `refresh_jobs`,
  `scheduler_provider_state`, `data_sources`, or provider feeds.
- Uses one daemon thread and one wake event, so shutdown is bounded.

`IngestionScheduler` remains a separate conditional component. It reads instance
leases for leadership and recovery decisions but never renews another process's
row.

### 3.3 Startup ordering

1. Database engine exists; migrations are applied by the start command.
2. Generate or validate `instance_id`.
3. Start `LivenessHeartbeat`; acquire `instance:<id>`.
4. Run lease-aware recovery.
5. Run the existing satellite recovery and storage inspection.
6. Start `IngestionScheduler` only if enabled, after the configured startup
   delay.
7. Serve.

Liveness starts before recovery so this process is visibly alive before it may
touch job state, and its own future manual jobs have an owner lease.

### 3.4 Shutdown ordering

1. Stop the scheduler thread and release the `scheduler` leader lease
   (`DELETE ... WHERE owner_id=:me AND version=:v`).
2. Signal `RefreshService` to stop accepting work; wait up to
   `RESQNET_SHUTDOWN_GRACE_SECONDS`.
3. Close the ingestion HTTP client.
4. Close the satellite provider and release the storage lock (existing).
5. Release the instance liveness lease **last**.

Release order matters. If the instance lease were released first, a peer could
recover a job that is still winding down locally. Releasing it last makes
recovery possible only after this process has stopped or exhausted its grace.

The current `close()` does not wait (`refresh.py:811`). The implementation must
add a busy event or equivalent so the lifespan can wait a bounded time without
calling `ThreadPoolExecutor.shutdown(wait=True)` indefinitely.

### 3.5 Multiple processes and identity

- Each process has a unique `instance_id` (UUID4, or a validated override).
- Its row name is `instance:<instance_id>`; `owner_id` equals the same value.
- Renewal is scoped to `name`, `owner_id`, and `version`, so a process cannot
  renew another process's liveness.
- If `RESQNET_INSTANCE_ID` is set and a live row with that name belongs to a
  different owner, startup fails with a clear configuration error.
- An expired row with the same name is replaceable by a new acquisition.
- Expired instance rows are harmless and may be cleaned up daily; their count is
  proportional to process starts, not to cadence.

### 3.6 Manual jobs and disabled scheduling

- `RefreshService` receives `instance_id` at construction.
- Every manual job records `owner_id=<instance_id>` and `lease_version=NULL`
  (manual jobs do not require a scheduler epoch).
- With the scheduler disabled:
  - no scheduler thread exists,
  - no scheduled job row is created,
  - no `scheduler_provider_state` row is written,
  - the liveness row is still created and renewed,
  - manual jobs are still protected by live-owner recovery rules.

This is directly testable: run the app with scheduling disabled for a simulated
24 hours and assert zero scheduled jobs, one live liveness row, and correct
manual-job recovery behavior.

### 3.7 Required architectural change

The current lifecycle cannot provide this without changes:

| Current limitation | Required change |
| --- | --- |
| `create_app(settings)` has no injectable background components (`main.py:114`). | Add `create_app(settings, *, liveness=None, scheduler=None)` so tests can inject no-op or fake-clock components. |
| `RefreshService` has no instance identity (`refresh.py:699-722`). | Accept `instance_id` and stamp `owner_id` on every job. |
| `refresh_jobs` has no owner columns (`models.py:196-231`). | Add nullable `owner_id` and `lease_version`. |
| The lifespan starts no unconditional background component (`main.py:117-202`). | Start `LivenessHeartbeat` before recovery, regardless of scheduler enablement. |
| `close()` does not wait (`refresh.py:811`). | Add bounded shutdown with a busy event and a grace period. |

These are bounded changes, not a redesign of the refresh domain.

## 4. Finding 3 — Recovery correctness

### 4.1 Review finding

Revision 1 said recovery should be lease-aware but did not define:

- how every new job gets an owner,
- the exact condition for recovery,
- how two processes avoid recovering the same row,
- how completed provider results are preserved,
- what to do with legacy rows where `owner_id IS NULL`,
- the full crash-window state matrix.

### 4.2 Exact recovery rules

Candidate set:

```
active_key IS NOT NULL OR status IN ('queued','running')
```

A candidate is recoverable only if **all** of the following are true:

| Condition | Check |
| --- | --- |
| Owner is not live | `owner_id IS NOT NULL` and `instance:<owner_id>` is absent or `expires_at <= db_now` |
| Owner is unknown (legacy) | `owner_id IS NULL` and heartbeat is stale past the legacy grace |
| Job heartbeat is stale | `heartbeat_at IS NULL OR heartbeat_at < db_now - recovery_grace` |
| Job is still active | `active_key IS NOT NULL` or active status at update time |

A live owner lease **always** prevents recovery, even when the job heartbeat
looks old. This protects a process that is paused but still owns its liveness
lease.

Default graces:

- `RESQNET_REFRESH_RECOVERY_GRACE_SECONDS=180`.
- `RESQNET_REFRESH_LEGACY_RECOVERY_GRACE_SECONDS=300`.

The 180 s value is grounded in the worst-case provider bound: `20 s timeout ×
(1 retry + 1) × 3 providers + backoff ≈ 122 s`, plus margin. A shorter grace
could interrupt a healthy job between heartbeat writes.

### 4.3 Transaction and idempotency

```
BEGIN
  read providers, totals, updated_at
  convert only pending/running providers to failed
  keep every terminal provider unchanged
  recompute totals
  UPDATE refresh_jobs
     SET status='interrupted', active_key=NULL, providers=:p, totals=:t,
         finished_at=:db_now, heartbeat_at=:db_now, updated_at=:db_now,
         error_category='unknown',
         error_detail='refresh job was interrupted by a server restart'
   WHERE id=:job_id
     AND active_key IS NOT NULL
     AND status IN ('queued','running')
     AND updated_at=:observed_updated_at
  if rowcount == 1:
      insert outcome audit using the original requested audit actor, if any
  COMMIT
```

Invariants:

| ID | Invariant |
| --- | --- |
| R-1 | Recovery never changes a terminal provider result. |
| R-2 | Recovery clears `active_key` only in the same update that sets `interrupted`. |
| R-3 | The `updated_at` predicate makes recovery a compare-and-swap against the snapshot it read. |
| R-4 | A zero rowcount means another process won or the job finished; it is not an error and is not retried. |
| R-5 | The job update and its outcome audit commit together. |
| R-6 | Scheduled jobs have no audit rows; recovery therefore writes none for them. |
| R-7 | Recovery is idempotent: a second pass finds no active row. |

### 4.4 Concurrent recovery

Two processes may read the same candidate. They do not need a global lock:

1. Both read the same `updated_at`.
2. The first conditional update commits and changes `updated_at`.
3. The second re-evaluates the predicate under the row lock and matches zero
   rows.
4. Only one outcome audit row is written.

This is the same compare-and-swap pattern used for lease ownership.

### 4.5 Legacy rows (`owner_id IS NULL`)

- They cannot prove an owner, so they rely on heartbeat staleness.
- They are **not** recovered immediately at startup, because an old-code
  instance may still be running during a rolling upgrade.
- The legacy grace (300 s) exceeds the worst-case gap between old-code heartbeat
  writes (provider transitions).
- After the migration, every new row has `owner_id`; the legacy path ages out.

### 4.6 Crash-window matrix

| Crash point | Database state | Recovery result |
| --- | --- | --- |
| Before job insert commits | No row | Nothing to do |
| After job + due commit, before submit | `queued`, `active_key`, owner, heartbeat at creation | `interrupted` after owner lease + heartbeat stale; no provider called |
| After `mark_running` | `running`, providers `pending` | Unfinished providers `failed`; job `interrupted` |
| Between providers | earlier providers terminal | Terminal results preserved; remaining provider `failed` |
| During a provider fetch | provider `running` | That provider `failed`; no partial counters |
| After fetch, before result write | provider `running`; events already upserted | Provider `failed`; job `interrupted`; events remain (idempotent) |
| After all results, before `finish` | all providers terminal, job `running` | Job `interrupted`; provider results preserved; conservatively not `succeeded` |
| After `finish` | terminal, `active_key NULL` | Not a candidate |
| Leader dead, worker alive | job live, leader lease expiring, heartbeat fresh | No recovery until heartbeat stale; `active_key` blocks replacement |
| Two recovery attempts | same row, same `updated_at` | One update wins; one audit row |

### 4.7 Never interrupt merely because another process starts

Recovery is not triggered by peer startup. A second process may start at any
time and will leave a live-owned job untouched. Recovery depends only on
ownership evidence and heartbeat age.

## 5. Finding 4 — Provider cadence and restart alignment

### 5.1 The error in revision 1

Revision 1 wrote "USGS at minute 0 and 30" while recommending a 10-minute
interval. That is a 30-minute-window example and omits the `:10, :20, :40, :50`
occurrences. It also did not define how phases are computed, how jitter
interacts with them, or how restart avoids a catch-up burst.

### 5.2 Corrected phase model

```
anchor = floor(unix_minute(now) / interval) * interval
due    = anchor + phase
if due <= now: due += interval
```

Constraints:

- `0 <= phase < interval`.
- For every pair, `(phase_a - phase_b) mod gcd(interval_a, interval_b) != 0`.

| Provider | Interval | Phase | Due minutes (UTC) |
| --- | ---: | ---: | --- |
| USGS | 10 | 0 | `:00, :10, :20, :30, :40, :50` |
| GDACS | 15 | 3 | `:03, :18, :33, :48` |
| EONET | 30 | 11 | `:11, :41` |

Pairwise non-collision:

- USGS/GDACS: `gcd=5`, `(0-3) mod 5 = 2`.
- USGS/EONET: `gcd=10`, `(0-11) mod 10 = 9`.
- GDACS/EONET: `gcd=15`, `(3-11) mod 15 = 7`.

### 5.3 Jitter interaction

- `J = min(interval × jitter_percent / 100, interval / 4)`.
- Each occurrence is displaced once: `due + uniform(-J, +J)`.
- The displaced value is persisted; it is not recomputed every tick.
- Jitter never moves an occurrence before `now + 5 s`.
- Jitter never applies to `backoff_until`.
- With the recommended phases, the minimum inter-provider gap is 3 minutes and
  `J` is at most 2.5 minutes for USGS, 3.75 minutes for GDACS, and 7.5 minutes
  for EONET. Startup validation must verify that jitter cannot make the minimum
  pairwise gap negative; if it can, the configuration is rejected.

### 5.4 Restart without a burst

| Persisted state | Restart action |
| --- | --- |
| `backoff_until > now` | Next due is `max(backoff_until, next aligned occurrence)` |
| `next_due_at > now`, within one interval | Keep it, including its persisted jitter |
| `next_due_at <= now` | **Skip all missed occurrences**; use the next aligned occurrence after `now + startup_delay` |
| No previous run | Use the next aligned occurrence, with a small provider-index stagger |

Consequences:

- A six-hour outage does not produce 36 USGS runs at boot.
- Worst-case first run after restart is one interval.
- Backoff survives restart because it is read from `scheduler_provider_state`.
- Only the leader writes the re-phased value; a non-leader computes nothing and
  writes nothing.

### 5.5 Backoff preserved

The existing design is unchanged:

- Transport failures follow the normal cadence; the HTTP client already retries
  timeouts and retryable statuses.
- Deterministic failures (`invalid_response`, `unauthorized`, `configuration`)
  increment `consecutive_failures`; after the threshold, exponential backoff
  applies, capped at `RESQNET_SCHEDULER_BACKOFF_MAX_MINUTES`.
- Success resets the counter and clears backoff.
- Backoff delays the next run but does not move the phase grid.

## 6. Additional review — migration and retention

### 6.1 Foreign-key dependencies (actual inspection)

| Question | Answer | Evidence |
| --- | --- | --- |
| Does `refresh_jobs` have foreign keys to other tables? | No. | `models.py:196-231`, `20261030_0004_refresh_jobs.py:30-50` |
| Does any table have a foreign key to `refresh_jobs`? | No. Search across models and migrations found only `RefreshJobModel` and the refresh repository. | `grep` across `backend/app` and `backend/migrations` |
| Does `audit_events` reference `refresh_jobs` with a foreign key? | No. `entity_id` is a plain indexed `String(36)`. | `models.py:149`, `20261027_0001_initial_schema.py:106,114` |

Conclusion: deleting `refresh_jobs` rows is FK-safe. However, audit rows carry a
logical `entity_id`, so deleting a job that has audit rows breaks traceability
without a database error. Retention must guard against that.

### 6.2 Safe batched deletion

Retention runs at most hourly, in its own short transaction, outside the
scheduling transaction.

Selection:

```sql
SELECT id
  FROM refresh_jobs
 WHERE trigger = 'scheduled'
   AND status IN ('succeeded','partial','failed','interrupted')
   AND active_key IS NULL
   AND requested_at < :cutoff
   AND NOT EXISTS (
         SELECT 1 FROM audit_events a
          WHERE a.entity_type = 'refresh_job'
            AND a.entity_id = refresh_jobs.id
       )
 ORDER BY requested_at
 LIMIT :batch_size;
```

Deletion re-checks the same safety predicates:

```sql
DELETE FROM refresh_jobs
 WHERE id IN (:ids)
   AND trigger = 'scheduled'
   AND active_key IS NULL
   AND status IN ('succeeded','partial','failed','interrupted');
```

Safety properties:

- Never deletes manual jobs.
- Never deletes `queued`/`running` or any row with `active_key`.
- Never deletes a job referenced by an audit row.
- Re-checks state at delete time, so a row that becomes active between select
  and delete is not removed.
- Batch size 200; repeat until fewer than the batch size or a per-hour cap.

### 6.3 SQLite transaction behavior

- One writer at a time; `busy_timeout=5000` (`database.py:12`, `:45-52`).
- A 200-row delete is short and unlikely to exceed the timeout. If the database
  is busy, skip retention for that hour.
- Deleted pages are reused but the file does not shrink. Do not run `VACUUM`
  automatically; it takes an exclusive lock and rewrites the file.
- No WAL change is proposed.

### 6.4 PostgreSQL transaction behavior

- `DELETE` uses MVCC; autovacuum reclaims dead tuples.
- Short batches avoid long lock chains and bloat.
- No `TRUNCATE`, no table rewrite, no `VACUUM FULL`.
- Deleting by primary-key list keeps the plan simple and bounded.

### 6.5 Existing manual-job retention semantics

There is no manual-job retention today. `RefreshJobStore.list` is paginated
(`refresh.py:389-406`) and nothing deletes old rows. Manual jobs are the only
jobs with audit rows, and those audit rows are the accountability record for
operator actions.

Therefore:

- Scheduler retention must not delete manual jobs.
- A manual-job retention policy, if ever needed, requires a separate decision
  about audit history. Silent deletion is not acceptable.
- If manual rows become a size problem, the first options are archival or a
  documented audit-retention policy.

### 6.6 Migration safety

The proposed migration is additive:

- create `scheduler_leases`,
- create `scheduler_provider_state`,
- add nullable `owner_id` and `lease_version` to `refresh_jobs`,
- add an optional composite index on `(trigger, requested_at)`.

It rewrites no existing table and requires no backfill. Legacy rows remain valid
with `NULL` owner columns. A downgrade would drop the two new tables and the two
new columns; because they hold only operational scheduler state, no user data is
lost by a downgrade.

## 7. Deltas applied to the assessment

| Assessment section | Change |
| --- | --- |
| Header | Added revision 2 and a pointer to this report. |
| 1. Scope | Added the enforceable-fencing, liveness, atomicity, restart, and disabled-mode statements. |
| 2.3 Findings | Added F-3A6-15 (no process identity), F-3A6-16 (no atomic external transaction for job creation), F-3A6-17 (no unconditional lifespan component). Revised cooldown and recovery line references. |
| 3. Invariants | Added ownership proof, atomic schedule decisions, evidence-based recovery, no catch-up, and liveness independence. |
| 4.1 Diagram | Split `LivenessHeartbeat` (always) from `IngestionScheduler` (conditional); showed per-tick lease CAS and the combined job/due transaction. |
| 4.4 Changes | Expanded to include `start_scheduled`, session-aware creation, instance identity, lease-gated mutations, `close(grace)`, status fields, and `create_app` injection. |
| 5.2–5.4 | Replaced the incorrect USGS example with the phase model, collision check, jitter rules, and restart re-phasing table. |
| 6 | Rewrote the lease protocol, added exact invariants, the stale-leader prohibition list, lease-expiry-during-fetch behavior, atomic job creation, and 14 race scenarios. |
| 7 | New section: instance liveness, startup/shutdown ordering, identity, disabled-scheduler behavior, failure handling, and the required architectural change. |
| 8 | Rewrote recovery rules, transaction/CAS, concurrency, legacy rows, and the crash-window matrix. |
| 9 | Added the `liveness` status block and lease version. |
| 10 | Split liveness and scheduler TTLs, added phase variables, recovery graces, shutdown grace, and cross-field validation. |
| 11 | Added owner columns, the schema-reference audit, retention SQL with the audit guard, manual-job retention semantics, and transaction-isolation notes. |
| 12 | Added fencing, liveness, restart, retention, and recovery-race tests. |
| 13 | Added liveness, DB-clock authority, and multi-instance proof prerequisites. |
| 14 | Added fencing, retention, and liveness risks; expanded unresolved decisions. |
| 15 | Expanded to 20 measurable acceptance criteria. |
| 17 | Added migration, audit, test-lifecycle, and event-idempotency evidence. |

## 8. Remaining unresolved decisions

These do not block design readiness but must be decided before or during the
implementation phase:

1. **Event-write gating after lease loss.** Accept idempotent event upserts from
   a stale in-flight fetch (recommended), or pass an ownership guard into the
   ingestion persistence transaction. The latter is stricter but couples
   ingestion to scheduler ownership.
2. **Recovery grace values.** 180 s for owned jobs and 300 s for legacy rows are
   computed proposals; confirm against deployment latency and provider timeouts.
3. **Retention values.** 14 days and batch 200 are proposals. Manual-job
   retention remains undefined by design.
4. **Per-provider concurrency.** Keep global single-flight (recommended) or
   introduce per-provider keys later.
5. **Scheduled-failure auditing.** Log-only (recommended) or one audit row per
   failure transition.
6. **External trigger.** If the platform cannot keep the process alive, decide
   on a machine credential and rotation.
7. **GDACS disposition.** Keep scheduled with backoff (recommended) or disable
   the provider operationally until the feed is fixed.
8. **`mode` contract.** Two values (`manual`, `scheduled`) are proposed; decide
   now if a three-state contract is expected.
9. **Liveness test injection.** `create_app(..., liveness=...)` is recommended
   over a production disable switch.

## 9. Implementation readiness verdict

**Verdict: conditionally ready for a bounded implementation phase (3A.7).**

There are no remaining design blockers in the four reviewed areas. The design
now has:

- an enforceable lease/fencing transaction pattern,
- an ownership gate on every scheduler and job-state write,
- a liveness component independent of scheduling,
- exact, idempotent, legacy-safe recovery rules,
- correct phase alignment and no-burst restart behavior,
- a retention design verified against the actual schema (no foreign keys to
  `refresh_jobs`; logical audit references guarded).

Conditions that must be accepted before implementation starts:

1. **Unconditional liveness is in scope.** A new `LivenessHeartbeat` runs in
   every database-backed process, even when scheduling is disabled. Without it,
   manual-job recovery remains unsafe and the scheduler must not ship.
2. **`RefreshJobStore.create` becomes session-aware.** Lease validation, job
   insertion, and `next_due_at` advancement must commit atomically.
3. **`RefreshService` gains instance identity and lease-gated mutations.** Every
   job-state write must repeat the lease CAS and the owner predicate.
4. **The defaults are approved.** In particular: 90 s lease TTL, 30 s liveness
   heartbeat, 180 s owned-job recovery grace, 300 s legacy grace, 14-day
   scheduled retention, and the 10/15/30-minute cadence with phases 0/3/11.
5. **Deployment posture is decided.** The process must stay alive (paid
   always-on instance or an equivalent external trigger), and the database clock
   is the lease-time authority.

If any of these is rejected, the design must be re-reviewed in that area. In
particular, rejecting condition 1 makes multi-process manual-job recovery
unsafe; rejecting condition 2 reintroduces the job/due-time atomicity gap;
rejecting condition 3 makes fencing advisory rather than enforceable.

No application source, test, migration, database, provider, or deployment change
was made in this phase. The two documentation artifacts are the complete
deliverable.

## 10. Restrictions compliance

| Restriction | Status |
| --- | --- |
| Read-only source investigation | Satisfied. Files were read only. |
| Documentation changes only | Satisfied. Only Markdown was written. |
| No application source changes | Satisfied. |
| No tests added or changed | Satisfied. |
| No dependency changes | Satisfied. |
| No migration | Satisfied. |
| No database writes | Satisfied. No database connection was opened. |
| No provider calls | Satisfied. |
| No deployment | Satisfied. |
| Do not implement the scheduler | Satisfied. |

## 11. Evidence index

| Topic | Evidence |
| --- | --- |
| Hardcoded manual trigger | `backend/app/ingestion/refresh.py:284` |
| Job creation transaction boundary | `backend/app/ingestion/refresh.py:274-330` |
| Global single-flight | `backend/app/ingestion/refresh.py:46`, `backend/app/core/models.py:211-222` |
| Job state mutations and heartbeat writes | `backend/app/ingestion/refresh.py:408-540` |
| Current recovery behavior | `backend/app/ingestion/refresh.py:591-661` |
| Executor and non-waiting close | `backend/app/ingestion/refresh.py:720-722`, `:809-811` |
| Status contract and mode literal | `backend/app/ingestion/refresh_schemas.py:110-129` |
| Job model (no owner columns) | `backend/app/core/models.py:196-231` |
| Audit model (plain `entity_id`) | `backend/app/core/models.py:141-153` |
| Audit `entity_id` not a FK | `backend/migrations/versions/20261027_0001_initial_schema.py:106,114` |
| Refresh-job migration (no FKs) | `backend/migrations/versions/20261030_0004_refresh_jobs.py:30-50` |
| Event upsert idempotency | `backend/app/ingestion/service.py:280-310` |
| Transport retry classification | `backend/app/ingestion/http.py:52-70`, `:127-160` |
| SQLite busy timeout and PRAGMAs | `backend/app/core/database.py:12`, `:33-52` |
| Transaction scopes | `backend/app/core/database.py:66-80` |
| Lifespan order | `backend/app/main.py:117-202` |
| App construction and refresh wiring | `backend/app/main.py:205-266` |
| Test app lifecycle | `backend/tests/conftest.py:33-38` |
| Existing scheduler gap | `docs/PHASE_3A_0_DISASTER_INTELLIGENCE_ASSESSMENT.md:277-286` |
| GDACS live failure | `docs/PHASE_3A_5D_LIVE_GDACS_VERIFICATION_REPORT.md` |
| Provider intervals | `backend/app/ingestion/providers/usgs.py:80`, `gdacs.py:179`, `eonet.py:153` |
| Freshness thresholds | `backend/app/core/freshness.py:12-44` |
| Deployment topology | `render.yaml` |
| Website "no scheduler" copy | `apps/main-web/src/pages/SourcesPage.tsx:240-249` |
