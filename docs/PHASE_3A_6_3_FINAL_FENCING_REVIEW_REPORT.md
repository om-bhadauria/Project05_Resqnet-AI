# Phase 3A.6.3 — Final Fencing and Retention Consistency Review Report

- **Repository:** `E:\project\RESQNET-AI`
- **Date:** 2026-11-06
- **Phase:** 3A.6.3 (design review; prerequisite for Phase 3A.7 implementation)
- **Verdict:** **Implementation-ready, with four decisions still open** (Section 10).
  No blocking design contradiction remains in the revision-4 assessment.
- **Status:** Documentation and read-only source inspection only. No application
  source, test, dependency, migration, database, environment file, provider,
  frontend, or deployment configuration was modified. No migration was run, no
  provider was contacted, no server was started, and no test was executed. No
  claim in this report is a test result.

## 1. Scope and method

This review checked three consistency defects left open by revision 3 of
`docs/PHASE_3A_6_SCHEDULER_DESIGN_ASSESSMENT.md`:

| Finding | Priority | Subject |
| --- | --- | --- |
| 1 | P0 | Scheduled fencing contradicts instance liveness in four places |
| 2 | P1 | Retention `DELETE` does not repeat the audit-safety predicate |
| 3 | — | Worker lifecycle after `abandon_active` commits is unspecified |

Method:

1. Read revision 3 of the assessment and
   `docs/PHASE_3A_6_2_SCHEDULER_FINAL_CORRECTION_REPORT.md` in full.
2. Inspected, read-only, the code the design must change:
   `backend/app/ingestion/refresh.py` (954 lines),
   `backend/app/core/models.py`, `backend/app/core/database.py`,
   `backend/app/main.py`.
3. Derived each contradiction as a concrete interleaving, not a wording
   preference.
4. Chose one enforceable protocol, wrote the exact predicates, and propagated
   it through every affected section of the assessment (invariants, SQL,
   operation matrix, lease matrix, races, recovery, shutdown, status, schema,
   tests, deployment, risks, acceptance criteria, non-goals, evidence).
5. Re-audited the assessment for statements that still assumed the
   single-guard protocol.

The result is assessment **revision 4**. The rest of this report records what
changed and why, so the implementation phase can review the deltas without
re-reading both documents side by side.

## 2. Finding 1 (P0) — scheduled fencing versus instance liveness

### 2.1 The four statements that could not all be true

Revision 3 asserted all of the following:

| # | Statement | Source |
| --- | --- | --- |
| S1 | "A process whose liveness lease is stale cannot write **any** job, even if it still holds the scheduler lease." | Rev 3 §6.4 common rules (retained in rev 4 §6.4) |
| S2 | Scheduled job mutations require only the leader CAS plus the job predicate. "**Scheduled protocol.** Authority is the `scheduler` row." | Rev 3 §2.2 of the 3A.6.2 report; rev 3 §6.4.1 |
| S3 | "Process holds the live leader lease but its liveness lease is stale → Scheduled writes still succeed under the leader guard, and their fresh job heartbeats prevent recovery." | Rev 3 §6.9, race R20 |
| S4 | Recovery requires "the owner's instance lease is absent or expired **and** the job heartbeat is older than the grace." | Rev 3 §2.2 of the 3A.6.2 report; rev 3 §8.1 |

S1 and S3 are direct negations of each other: S1 says the write fails, S3 says
it succeeds. S2 explains *why* S3 was written — the scheduled protocol had only
one guard, so a stale liveness row was invisible to it. S4 then made S3
unrecoverable.

### 2.2 The resulting liveness failure

With S2 + S3 + S4 together:

1. A process holds the live leader lease but its liveness row expired (for
   example after a database partition that outlasted the liveness TTL).
2. Scheduled writes succeed under the leader guard, so the job keeps
   heartbeating. It can run to completion and report success.
3. Manual creation on that process fails, because manual uses the liveness
   guard (S1 applied to manual). That is correct on its own, but it means the
   process is simultaneously trusted and distrusted depending on the job kind.
4. If the process later dies, the job heartbeat is fresh, so recovery waits for
   the heartbeat grace. Fine. But if the process *lives*, the job is
   permanently writable by a process that cannot prove it is alive — while a
   peer that tries to recover the same job is blocked by S4's "absent or
   expired" requirement only until the lease expires. Once the lease expires,
   a peer *can* recover the job, even though the owner is still writing it under
   the leader guard.

That is a genuine dual-writer window: the owner writes job state under the
leader guard while a peer recovers the same row under the liveness evidence.
The `updated_at` CAS usually prevents a lost update, but the outcome is
nondeterministic: the job may be marked `interrupted` while the owner reports
success, with one of the two writes silently discarded.

A second failure follows from S4 alone. If the design instead hardened S1
(deny scheduled writes on stale liveness) without touching S4, a live leader
with an expired liveness row could never write and could never be recovered,
because recovery required the *heartbeat* to go stale, and the heartbeat can
only go stale after the write that is denied. `active_key` would stay set until
the process exited. Revision 3 avoided that deadlock only because S3 said the
writes succeeded.

So the three statements formed a closed loop: any two were consistent, and the
third broke the system.

### 2.3 Resolution and trade-off

**Chosen direction (the preferred safety direction in the task):** a scheduled
write requires **both** the scheduler leader CAS and the instance liveness CAS
in the same transaction. The job records **two** epochs:

- `owner_epoch` — the instance liveness `version` at creation, for both kinds;
- `scheduler_epoch` — the leader `version` at creation, scheduled only.

Trade-off accepted: a process that still holds leadership but has lost liveness
can no longer make progress on scheduled jobs. The alternative — trusting
leadership alone — is exactly the dual-writer window above. Losing liveness is
already treated as "this process's work cannot be assumed valid" everywhere else
in the design (manual fencing, recovery), so extending the same rule to
scheduled work is consistent rather than stricter.

To avoid the S4 deadlock, recovery is now **kind-aware**: a scheduled job is
recoverable when **either** authority is provably unusable, not only the
liveness authority. The leader term of the job is checked by its own recorded
`(owner_id, scheduler_epoch)` pair, never by the current leader's identity.
This is stronger than revision 3 in both directions:

- It closes the dual-writer window, because a scheduled job first needs both
  guards to write at all.
- It closes the deadlock, because losing either guard is now sufficient
  evidence for recovery.

Nothing in the recovery change weakens the protection of a healthy job: a
scheduled job is protected only while **both** its instance lease and its
matching leader term are live, and the heartbeat must still be stale.

### 2.4 The unified protocol

**Rule P1 — kind selects the guard set.** `refresh_jobs.owner_kind` is the only
selector. `trigger` remains descriptive and is never the fence authority.

**Rule P2 — two authorities for scheduled work.** A scheduled read-modify-write
transaction performs, in this order and in one transaction:

1. leader CAS: `scheduler_leases` row `name='scheduler'`, `owner_id=:me`,
   `version=:my_sched_epoch`, `expires_at > :db_now`;
2. liveness CAS: `scheduler_leases` row `name='instance:'||:me`,
   `owner_id=:me`, `version=:my_liveness_epoch`, `expires_at > :db_now`;
3. the job mutation, whose predicate binds both recorded epochs.

If any of the three returns `rowcount = 0`, the transaction rolls back and
nothing is written. The two guard failures are reported separately
(`not_leader`, `not_alive`) for logging and state-machine decisions, but both
deny the write.

**Rule P3 — one authority for manual work.** A manual transaction performs the
liveness CAS and the job mutation with `owner_kind='manual'`,
`owner_epoch=:job_owner_epoch`, and `scheduler_epoch IS NULL`. It never reads
or locks the `scheduler` row.

**Rule P4 — epochs are immutable per job.** Neither epoch is ever rewritten,
including by recovery. Renewal by the same owner does not change `version`; a
steal or a self re-acquire increments it. Therefore an epoch mismatch always
means "this writer is not the one that created the job".

**Rule P5 — creation stamps both epochs.** Scheduled creation writes
`owner_epoch=:my_liveness_epoch` and `scheduler_epoch=:my_sched_epoch` and
commits both guards, the insert, and the due-time advance together. Manual
creation writes `owner_epoch=:my_liveness_epoch` and `scheduler_epoch=NULL`.

**Rule P6 — every scheduled mutation is covered.** Creation, `mark_running`,
provider start, provider result, provider failure, `finish`, `fail_unstarted`,
backoff and due-time advancement, and the shutdown abandon all use Rule P2.
There is no scheduled write path that uses only one guard.

**Rule P7 — the leadership-loss cleanup is narrower than a normal write.** When
the leader guard is gone but liveness is still held, the process may execute one
cleanup update that:

- performs the liveness CAS;
- requires the job's recorded kind, owner, and both epochs;
- requires `active_key='global'` and an active status;
- requires `NOT EXISTS` a live `scheduler` row matching the job's
  `(owner_id, scheduler_epoch)` — the term-over proof;
- may only set `interrupted`, `active_key=NULL`, normalize pending providers,
  and write the fixed detail.

It can never report success, write provider results, set backoff, or advance a
due time. This is the only scheduled-job write that does not require the leader
CAS, and it is permitted precisely because the leader CAS is provably
unobtainable for that term.

**Rule P8 — recovery is evidence, not ownership.** Recovery is authorized when
the owner cannot pass its full guard set for its kind **and** the job heartbeat
is stale. It presents no fence, adopts nothing, and uses an `updated_at` CAS.
The full evidence rule is re-evaluated inside the `UPDATE`, not carried over as
a boolean from the selection query.

**Rule P9 — a terminal job is inert.** After `finish`, abandon, or recovery the
status is terminal and `active_key` is `NULL`. Every later job write fails the
status/`active_key` predicate, irrespective of lease state. This is what fences
a detached worker after abandonment.

### 2.5 Before and after — scheduled write SQL

**Before (revision 3)** — one guard; no second epoch:

```sql
BEGIN
  UPDATE scheduler_leases
     SET heartbeat_at = :db_now, expires_at = :db_now_plus_ttl
   WHERE name = 'scheduler' AND owner_id = :me
     AND version = :my_sched_epoch AND expires_at > :db_now;

  UPDATE refresh_jobs
     SET <state change>, updated_at = :db_now, heartbeat_at = :db_now
   WHERE id = :job_id
     AND owner_kind = 'scheduled'
     AND owner_id = :me
     AND owner_epoch = :job_owner_epoch
     AND active_key = 'global'
     AND status IN (:expected_statuses)
     AND updated_at = :observed_updated_at;
COMMIT
```

**After (revision 4)** — two guards; two epochs:

```sql
BEGIN
  -- 1a. Leader guard. rowcount must be 1.
  UPDATE scheduler_leases
     SET heartbeat_at = :db_now,
         expires_at   = :db_now_plus_sched_ttl
   WHERE name     = 'scheduler'
     AND owner_id = :me
     AND version  = :my_sched_epoch
     AND expires_at > :db_now;

  -- 1b. Liveness guard. rowcount must be 1.
  UPDATE scheduler_leases
     SET heartbeat_at = :db_now,
         expires_at   = :db_now_plus_liveness_ttl
   WHERE name     = 'instance:' || :me
     AND owner_id = :me
     AND version  = :my_liveness_epoch
     AND expires_at > :db_now;

  -- 2. Job mutation. rowcount must be 1.
  UPDATE refresh_jobs
     SET <state change>, updated_at = :db_now, heartbeat_at = :db_now
   WHERE id              = :job_id
     AND owner_kind      = 'scheduled'
     AND owner_id        = :me
     AND owner_epoch     = :job_owner_epoch      -- recorded liveness epoch
     AND scheduler_epoch = :job_scheduler_epoch  -- recorded leadership term
     AND active_key      = 'global'
     AND status          IN (:expected_statuses)
     AND updated_at      = :observed_updated_at;
COMMIT
```

Manual predicate changes only in that it keeps `owner_kind='manual'`,
`owner_epoch`, and adds `scheduler_epoch IS NULL`; it does not gain the leader
CAS.

### 2.6 Before and after — scheduled creation

Revision 3 inserted
`owner_epoch=my_sched_epoch` (the leader version) and had no second epoch. The
leader version was therefore used both as the leadership fence and as the
ownership epoch, which is why losing liveness had no representation on the job
row.

Revision 4 inserts:

```sql
INSERT INTO refresh_jobs (
    id, trigger, owner_kind, owner_id, owner_epoch, scheduler_epoch,
    active_key, status, requested_providers, providers, totals,
    requested_at, created_at, updated_at
) VALUES (
    :id, 'scheduled', 'scheduled', :me, :my_liveness_epoch, :my_sched_epoch,
    'global', 'queued', :providers, :providers_json, :totals_json,
    :db_now, :db_now, :db_now
);
```

in the same transaction as both CAS updates and the `next_due_at` advance.

### 2.7 Before and after — leadership-loss cleanup

**Before (revision 3):** no cleanup existed. A stale leader stopped writing and
the job remained active until recovery, which needed the liveness lease to
expire **and** the heartbeat to go stale. With S3 in force this was rarely
reached, but the revision-3 recovery rule made it the only path.

**After (revision 4):** the single cleanup update in assessment §6.6. Its
enforceable core is:

```sql
AND NOT EXISTS (
      SELECT 1 FROM scheduler_leases s
       WHERE s.name     = 'scheduler'
         AND s.owner_id = :me
         AND s.version  = :job_scheduler_epoch
         AND s.expires_at > :db_now
    )
```

plus the liveness CAS and the owner/epoch predicate. The two clauses together
prove that the job is unwritable by its creator: the leader CAS cannot be
satisfied for this term, and the write is narrowed to `interrupted`.

**Important distinction that revision 3's shutdown section lacked:** the
*shutdown* abandon is **not** this cleanup. During a graceful drain the process
still holds the leader term, so the `NOT EXISTS` predicate would match zero
rows. The shutdown abandon therefore uses the ordinary dual guard, which is
still satisfiable. Both paths produce the same terminal outcome; only the
authority differs. Revision 4 states this explicitly in assessment §7.4 step 5.

### 2.8 Before and after — recovery evidence

**Before (revision 3):**

```
owner_id IS NOT NULL AND instance:<owner_id> absent or expired
OR owner_id IS NULL (legacy)
AND heartbeat stale
```

**After (revision 4):**

```
heartbeat stale
AND (
      owner_id IS NULL                              -- legacy
   OR NOT EXISTS (live instance:<owner_id>)          -- liveness unusable
   OR ( owner_kind = 'scheduled'
        AND scheduler_epoch IS NOT NULL
        AND NOT EXISTS (
              live scheduler row with
              owner_id = refresh_jobs.owner_id AND
              version  = refresh_jobs.scheduler_epoch ) )
)
```

Why the leader clause is safe. It is bound to the job's **recorded** owner and
term, not to the current leader. Three cases:

| Current leader state | Job's recorded term | Leader clause | Correct? |
| --- | --- | --- | --- |
| Another instance, newer term | Old term no longer exists | Unusable (true) | Yes: the creator cannot pass its leader CAS |
| Same instance re-acquired, newer term | Old term no longer exists | Unusable (true) | Yes: same reasoning |
| Unrelated instance, but somehow same term value | Matching row with different `owner_id` | No matching row → unusable | Yes: the creator still cannot pass `owner_id=:me` |

A current leader therefore cannot use its own leadership to declare a peer's
healthy job dead; the check only ever asks about the **creator's** term.

### 2.9 Lease-disagreement matrix (summary)

Reproduced from assessment §6.4.5. "Live, mine" means the row exists, belongs
to this instance, has not expired, and its `version` equals the epoch the
process currently holds.

| `scheduler` | `instance:<id>` | Scheduled write | Manual write | Existing scheduled job |
| --- | --- | --- | --- | --- |
| Live, mine | Live, mine | Allowed | Allowed | Writable |
| Live, mine | Live, newer version (self re-acquired) | Denied by job `owner_epoch` | Denied | Fenced; swept |
| Live, mine | Absent/expired | **Denied by liveness guard** | Denied | Fenced; swept via liveness half |
| Live, newer version (re-acquired) | Live, mine | Denied by job `scheduler_epoch` | Allowed | Self-abandon (term over) |
| Live, other owner/term | Live, mine | Denied by leader guard | Allowed | Self-abandon (term over) |
| Absent/expired | Live, mine | Denied (acquire first) | Allowed | Fenced after a steal |
| Live, other | Absent/expired | Denied by both | Denied | Swept via either half |
| Absent/expired | Absent/expired | Denied | Denied | Swept |

Two properties the tests must prove:

1. No row lets a scheduled write pass without both authorities live and
   matching. There is no leader-only success case.
2. The manual column is *Allowed* whenever liveness is live and matching,
   regardless of the scheduler row or scheduler enablement.

### 2.10 Operation coverage

Every operation now has a defined authority and a defined behaviour when it is
lost:

| Operation | Scheduled authority | On loss |
| --- | --- | --- |
| Create job + advance due time | Leader + liveness CAS, one transaction | `not_leader` / `not_alive`, no row, no due change |
| Mark running / provider start | Leader + liveness CAS | `fence_lost`; worker stops the provider loop |
| Provider result/failure | Leader + liveness CAS + `updated_at` | `fence_lost`; result dropped |
| `finish` | Leader + liveness CAS | `fence_lost`; no terminal status |
| `fail_unstarted` | Leader + liveness CAS | `fence_lost`; recovery resolves |
| Backoff / due time / `last_*` | Leader + liveness CAS | No state write |
| Shutdown abandon (grace expiry) | Leader + liveness CAS (both still held) | Zero rows → sweeper resolves |
| Leadership-loss cleanup | Liveness CAS + term-over `NOT EXISTS` | Zero rows → sweeper resolves |
| Recovery | Evidence + `updated_at` CAS | Another writer already resolved it |

## 3. Finding 2 (P1) — retention deletion must recheck audit safety

### 3.1 The defect

Revision 3 selected candidate rows with a `NOT EXISTS` audit guard, then deleted
by id with a weaker predicate:

```sql
DELETE FROM refresh_jobs
 WHERE id IN (:ids)
   AND trigger = 'scheduled'
   AND active_key IS NULL
   AND status IN ('succeeded','partial','failed','interrupted');
```

Two selection clauses were absent from the deletion: `requested_at < :cutoff`
and `NOT EXISTS audit_events`. A row that gained an audit reference between
selection and deletion would be deleted, leaving an orphaned audit row whose
`entity_id` no longer resolves. `audit_events.entity_id` is a plain
`String(36)` with an index, not a foreign key
(`backend/app/core/models.py:149`,
`backend/migrations/versions/20261027_0001_initial_schema.py:106,114`), so the
database would not prevent or report it.

### 3.2 Corrected statements

Selection and deletion now use the same predicate plus the explicit ownership
kind:

```sql
SELECT id
  FROM refresh_jobs
 WHERE trigger = 'scheduled'
   AND owner_kind = 'scheduled'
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

DELETE FROM refresh_jobs
 WHERE id IN (:ids)
   AND trigger = 'scheduled'
   AND owner_kind = 'scheduled'
   AND status IN ('succeeded','partial','failed','interrupted')
   AND active_key IS NULL
   AND requested_at < :cutoff
   AND NOT EXISTS (
         SELECT 1 FROM audit_events a
          WHERE a.entity_type = 'refresh_job'
            AND a.entity_id = refresh_jobs.id
       );
```

`owner_kind='scheduled'` is redundant with `trigger='scheduled'` for rows the new
writer creates. It is kept as an independent second guard so a future change to
how `trigger` is stamped cannot widen the deletion.

### 3.3 Concurrency assumptions

The recheck is sufficient because every re-verified clause is monotone between
selection and deletion:

| Clause | Direction of change | Result |
| --- | --- | --- |
| Terminal status | Absorbing; no path returns to `queued`/`running` | Cannot become ineligible after being eligible |
| `active_key IS NULL` | A terminal row cannot regain `active_key` | Stable |
| `requested_at < cutoff` | Immutable | Stable |
| `trigger`, `owner_kind` | Immutable | Stable |
| `NOT EXISTS audit_events` | Audit rows are never deleted; only false → true | Recheck can only make deletion more conservative |

Operational assumptions:

1. A selected row is terminal, so no job worker is writing it. Recovery ignores
   terminal rows; creation inserts new ids.
2. A concurrent retention pass may delete some ids. A smaller `rowcount` is
   correct, not an error.
3. PostgreSQL `READ COMMITTED` re-evaluates the `WHERE` clause after a row-lock
   wait; SQLite takes the write lock and other writers wait on
   `busy_timeout=5000`.
4. Scheduled jobs currently receive no audit rows (`actor=None`), so the
   `NOT EXISTS` check is a guard against a future policy change, not the primary
   protection.
5. Retention never runs inside the lease/job-creation transaction and never
   spans an I/O operation.

### 3.4 Acceptance criterion

Assessment §15 criterion 26 now requires the deletion to re-verify all five
clauses, and §12.2 tests 13–14 require a row that gains an audit reference (or
loses eligibility) after selection to survive. Manual jobs, legacy rows, and
audit rows are never deleted.

## 4. Finding 3 — worker lifecycle after `abandon_active` commits

### 4.1 What was unspecified

Revision 3 said `abandon_active` marks the job `interrupted` and that the worker
"may still be inside a provider HTTP call", but did not answer:

1. Is the HTTP client closed while the worker uses it?
2. Can a late provider result write event records?
3. Can it write job or provider state?
4. Does executor shutdown wait, cancel, or detach?
5. What happens if the provider call exceeds the grace?
6. Is the process exit bounded?

### 4.2 Evidence from the current code

- `RefreshService.__init__` creates
  `ThreadPoolExecutor(max_workers=1, thread_name_prefix="resqnet-refresh")`
  (`backend/app/ingestion/refresh.py:720`).
- `close()` calls `shutdown(wait=False, cancel_futures=False)` and does not
  wait (`:809-811`).
- `_execute` runs the provider loop on that worker (`:837-902`).
- The lifespan closes `refresh_service`, then
  `app.state.ingestion_http_client`, then the satellite provider, then the
  storage lock, unconditionally and in that order
  (`backend/app/main.py:188-202`).
- `IngestionService` persists events in its own transactions, keyed by
  `(source_id, external_event_id)` (`backend/app/ingestion/service.py:280-310`).

So today a worker can be inside a provider request when the shared client is
closed. `httpx` does not guarantee a clean outcome for a request in flight when
its client is closed underneath it. That is a real defect, independent of the
scheduler.

### 4.3 Answers adopted in revision 4

| Question | Answer |
| --- | --- |
| Still executing a provider HTTP request? | **Yes.** A running `ThreadPoolExecutor` task cannot be interrupted. It runs to the provider call's timeout/retry bound. |
| Is the client closed under it? | **No.** The lifespan closes the client only when `RefreshService.worker_idle` is true. Otherwise it logs `refresh.client_close_deferred` and leaves the client to process exit. |
| Event records? | **Yes, possibly.** Upserts are idempotent and identical to what a successful run would write. A late commit is harmless and is accepted (open decision 9 in the assessment). |
| `data_sources` health counters? | **Yes.** They describe the fetch that really happened; they do not imply job success. |
| Job/provider state? | **No.** Status/`active_key`/`updated_at` predicates fail; the write returns `fence_lost`. |
| `finish`? | Attempted and rejected with `fence_lost`. The worker treats that as "stop", not "retry". |
| Due time / backoff? | **No.** Same guards plus the terminal-status predicate. |
| Executor shutdown? | `shutdown(wait=False, cancel_futures=True)` only after the abandon resolves. Queued futures are cancelled; the running task is detached. `wait=True` is never used. |
| Process exit? | Delayed by the remaining provider call, bounded by `ingestion_timeout_seconds × (ingestion_max_retries + 1)` (≈40 s per provider with current defaults). The interpreter joins non-daemon executor threads at exit. |
| Fence after abandonment? | Persists. The job is terminal and `active_key` is `NULL`; no predicate can succeed. |

### 4.4 What the design must not claim

The assessment now states explicitly that marking the database row `interrupted`
**does not stop the worker**. The implementation may not set
`worker_idle=True` merely because `abandon_active` committed. `worker_idle` must
reflect the actual worker future's completion state. Tests 28–30 in assessment
§12.4 assert this distinction.

### 4.5 Deployment consequence

The platform's SIGTERM → SIGKILL window must exceed
`shutdown_grace + one provider call bound`, or the platform kills the process
mid-call. That is still safe because every write is fenced and idempotent, but
it converts an orderly abandon into a hard crash for observability. The
assessment's deployment prerequisites now state this (item 7) instead of the
weaker "grace plus a small margin".

## 5. Statements superseded

### 5.1 From revision 3

| Rev 3 location | Superseded statement | Revision 4 position |
| --- | --- | --- |
| §1 summary 3 (as written in 3A.6.2) | Scheduled write requires leader lease + one `owner_epoch` | Two authorities and two epochs |
| §6.4.1 | Scheduled protocol: leader CAS only | Leader CAS **and** liveness CAS |
| §6.4 operation matrix | Scheduled predicate binds one epoch | Binds `owner_epoch` **and** `scheduler_epoch` |
| §6.5 creation | `owner_epoch=my_sched_epoch` | `owner_epoch=my_liveness_epoch`, `scheduler_epoch=my_sched_epoch` |
| §6.9 R18 | "Even if the leader guard passes, the job predicate requires the recorded owner and epoch" | Both guards plus both epochs |
| §6.9 R20 | "Scheduled writes still succeed under the leader guard" | **Denied** by the liveness guard; the revision-3 contradiction is closed |
| §7.4 step 5 | Abandon uses "the same guard the job used (leader CAS for scheduled)" | Scheduled abandon explicitly uses **both** guards; the leadership-loss cleanup is a different, narrower write |
| §8.1 | Recovery requires liveness expiry for both kinds; the leader lease is "deliberately not part of the recovery condition" | Kind-aware: either authority unusable for scheduled jobs |
| §11.1 | Three nullable columns | Four (`scheduler_epoch` added) |
| §11.4 | `DELETE` rechecks trigger, status, `active_key` only | Also `owner_kind`, `requested_at < cutoff`, `NOT EXISTS audit_events` |
| §12.3 tests 1–18 | No dual-authority denial tests | Tests 8–17 cover each half independently |
| §12.4 test 20 | Grace expiry abandons under "the same guard" | Dual guard for scheduled; zero rows if either is gone |
| §15 criterion 6 | "A process whose leader lease was stolen cannot commit…" | Dual denial, demonstrated per half |
| §15 criterion 17 | "a live leader lease is not treated as recovery authority" | Both authorities are evidence; a live matching term *is* protection |

### 5.2 From the 3A.6.2 report

The 3A.6.2 report records revision 3 as final for its phase. Its §2.2
("Scheduled protocol. Authority is the `scheduler` row"), its §2.2 recovery
paragraph ("the owner's instance lease is absent or expired **and** the job
heartbeat is older than the grace"), and its §6 delta row for
`JobFence{kind, owner_id, epoch}` are superseded by revision 4. The 3A.6.2
document is not rewritten, because it is a historical correction report; this
report is the authoritative list of what changed. The assessment header names
both.

## 6. Cross-document consistency audit

Checked after the revision-4 edits:

| Pair | Result |
| --- | --- |
| §1 summary vs §6.4 protocols | Consistent: two authorities; manual never reads the scheduler row |
| §3 invariants 8–12, 15, 17, 19–21 vs §6.4–§8 | Consistent |
| §4.1 diagram vs §6.4 | Consistent: both CAS updates in every scheduled transaction |
| §6.4.4 operation matrix vs §7.4 shutdown steps | Consistent after the shutdown-abandon distinction |
| §6.4.5 lease matrix vs §8.1 evidence rule | Consistent: each matrix row's "recoverable" column matches the evidence halves |
| §6.6 cleanup SQL vs §8.1 leader clause | Same term-over predicate, same `(owner_id, version)` binding |
| §7.2 startup order vs §4.4 item 7 | Consistent: boot sweep before scheduler start |
| §7.4.4 vs §12.4 tests 28–30 | Consistent: DB fence and worker state are tested separately |
| §8.2 recovery SQL vs §11.7 isolation | Consistent: one short transaction, evidence re-evaluated in the statement |
| §9.4 status fields vs §11.1 columns | Consistent: `scheduler_epoch`, `recovery` block, `liveness` block |
| §11.4 selection vs deletion | Identical predicate (Section 3.2) |
| §13 prerequisites vs §7.4.2 / §7.4.4 | Consistent: grace < min TTLs, and platform window > grace + provider bound |
| §14 risks vs §12 test numbering | Re-pointed to the new numbers (18–24 manual, 8–17 scheduled, 25–30 + 33 recovery, 31–32 sweeper, 13–14 retention) |
| §15 criteria 6, 7, 9, 17, 26 + 30–36 | Consistent with §6–§11 |

No remaining statement in the assessment asserts a leader-only scheduled write,
a single `owner_epoch` for scheduled jobs, a three-column schema, a weaker
`DELETE`, or a worker that stops when the row is interrupted.

## 7. Risks introduced and retained

| Risk | Severity | Status |
| --- | --- | --- |
| Scheduled job stalls while leadership is live and liveness is expired | Medium — up to the recovery grace of ingestion delay | Accepted. The alternative is a dual-writer window. The process re-acquires liveness and the sweeper resolves the job. |
| Two epoch columns must stay consistent | Medium — a writer that stamps the wrong epoch creates an unwritable job | Mitigated by one creation helper per kind and by tests 12 and 23 |
| Self-abandon is an extra scheduled write path | Medium — a wrong predicate could interrupt a healthy job | The predicate requires the term-over `NOT EXISTS` plus the liveness CAS; test 14 proves zero rows while the term is live |
| Recovery is now broader (either authority) | Medium — potential false positive | Both halves are individually sound (the owner cannot pass that half), and the heartbeat grace still applies; tests 26 and 30 cover the false-positive direction |
| Sweeper adds a periodic writer | Low — contention and duplicate recovery | Predicate is the lock; tests 25 and 35 cover concurrent sweeps |
| Detached worker keeps running after abandon | Low — delayed exit, late idempotent event writes | Bounded by provider timeout × retries; job writes fenced; client not closed under it |
| Retention deletion still races a future audit policy | Low | Recheck plus "never delete audit rows" invariant; deployment prerequisite 14 requires a written policy confirmation |
| Documentation drift after this review | Medium — future edits reintroduce a single guard | Assessment §15 criterion 36 requires a consistency audit; this report lists the superseded text |

## 8. Required implementation changes (design targets, not applied)

These are recorded so Phase 3A.7 has one authoritative checklist. None was
applied in this phase.

1. `RefreshJobStore.create` gains `trigger`, `owner_kind`, `owner_id`,
   `owner_epoch`, `scheduler_epoch`, and an outer-session path.
2. Split creation into `create_manual` (liveness guard) and `create_scheduled`
   (dual guard), both callable inside an outer transaction.
3. Replace `_update` (`backend/app/ingestion/refresh.py:663-684`) with guarded
   variants driven by `JobFence{kind, owner_id, owner_epoch, scheduler_epoch}`,
   returning `applied | fence_lost | not_found | storage_error`.
4. Add `LivenessHeartbeat` (always on), `RecoverySweeper` (always on, boot sweep
   before scheduler start), and `IngestionScheduler` (enabled only).
5. Add `begin_shutdown()`, `close(grace_seconds)`, `worker_idle`, and
   `abandon_active(reason)` to `RefreshService`, replacing the unbounded
   `shutdown(wait=False)` (`:809-811`).
6. Change the lifespan to:
   - run the boot sweep before the scheduler;
   - close the HTTP client only when `worker_idle`;
   - release the leader lease after the drain, and liveness last
     (`backend/app/main.py:188-202`).
7. Add the four nullable columns and the composite
   `(trigger, requested_at)` index in migration
   `20261106_0008_ingestion_scheduler`.
8. Implement retention with the Section 3.2 statements.
9. Add the additive status blocks (`scheduler`, `liveness`, `recovery`) and
   `scheduler_epoch` on job objects.
10. Update the Main Website copy at
    `apps/main-web/src/pages/SourcesPage.tsx:240-249` in the same phase, or the
    product will claim no scheduler exists while one runs.

## 9. Acceptance criteria added or changed

Changed: 6 (dual denial), 7 (manual independence under a leader steal),
9 (symmetric epoch fencing), 17 (kind-aware live-owner protection),
26 (retention recheck).

Added:

| # | Criterion |
| --- | --- |
| 30 | One write path per kind: no direct read-modify-write remains for `refresh_jobs` |
| 31 | Self-abandon bounded: one update, terminal-only, zero rows while the term is live |
| 32 | Sweeper always on; boot sweep before serving; orphan recovered without a restart |
| 33 | Worker lifecycle: post-abandon writes return `fence_lost`; the design does not claim the thread stopped |
| 34 | HTTP client closed exactly once and only when `worker_idle`; otherwise deferred with a log event |
| 35 | Retention deletion transactional with its evidence; selected/deleted counts logged |
| 36 | Documentation consistency: no statement asserts a single-guard scheduled protocol |

## 10. Unresolved decisions and blockers

**Blocking for implementation sign-off (must be decided before 3A.7 code):**

1. **Self-abandon versus recovery-only.** The design keeps the one-shot cleanup
   because it releases `active_key` in seconds instead of up to the 180 s grace.
   The simpler alternative removes a write path. Both are correct under the
   revised recovery rule; the choice changes the test set but not the safety
   argument.
2. **EONET phase 11 or 25.** `11` matches the requested design with a 1-minute
   minimum separation; `25` yields the proven maximum of 2. Changing a phase
   after deployment is an operational migration of every `next_due_at`.
3. **Platform shutdown window.** Required: `shutdown_grace + one provider call`
   (≈100 s with defaults). If the host cannot provide it, the grace must be
   reduced, which increases abandoned jobs per deploy.
4. **Event/health writes from an abandoned run.** The recommended answer is to
   accept the idempotent writes. If the project decides otherwise, the ownership
   guard must be threaded into `IngestionService` and the retirement of that
   coupling must be planned.

**Non-blocking (can be decided during implementation):**

5. Sweep interval configurability (currently derived).
6. HTTP client ownership (shared with conditional close, versus a per-worker
   client).
7. Retention window and batch size confirmation.
8. Backoff cap and threshold confirmation.
9. Legacy grace value (300 s).
10. `mode` becoming `"scheduled"` when the scheduler is enabled.

**No unresolved decision affects the fencing protocol itself.** The protocol is
fully specified; the open items are operational tuning and one convenience
write path that can be removed without changing safety.

## 11. Files changed in this phase

| File | Change |
| --- | --- |
| `docs/PHASE_3A_6_SCHEDULER_DESIGN_ASSESSMENT.md` | Revised 3 → 4: header/status, §1 summary points 3, 10, 12–16, §2.3 findings F-3A6-18/19/20, §3 invariants, §4.1 architecture diagram, §4.4 service/lifecycle changes, §6.1 layers, §6.2 identity, §6.4 dual protocol, operation matrix, lease-disagreement matrix, §6.5 atomic creation, §6.6 self-abandon, §6.7 lease expiry, §6.8 interaction table, §6.9 races R2/R3/R7/R18/R20 plus R21–R25, §7.1–§7.5 including new §7.4.4, §8.1–§8.7, §9.2/§9.4, §10 note, §11.1/§11.3/§11.4/§11.7, §12.2/§12.3/§12.4, §13, §14, §15, §16, §17 |
| `docs/PHASE_3A_6_3_FINAL_FENCING_REVIEW_REPORT.md` | Created (this file) |

Not changed: every application source file, every test, every dependency
manifest, every migration, every database, every environment file, every
provider adapter, every frontend file, and every deployment configuration.
`docs/PHASE_3A_6_2_SCHEDULER_FINAL_CORRECTION_REPORT.md` is deliberately
unchanged; this report records which of its statements are superseded.

## 12. Evidence index

| Claim | Evidence |
| --- | --- |
| Today's job update is an unconditional read-modify-write | `backend/app/ingestion/refresh.py:663-684` |
| Executor is a single-worker thread pool | `backend/app/ingestion/refresh.py:720-722` |
| `close()` does not wait | `backend/app/ingestion/refresh.py:809-811` |
| Worker loop and per-provider isolation | `backend/app/ingestion/refresh.py:837-902` |
| Startup recovery marks every active row | `backend/app/ingestion/refresh.py:591-661` |
| Lifespan closes refresh service then HTTP client unconditionally | `backend/app/main.py:188-202` |
| `create_app` takes settings only (no injection point) | `backend/app/main.py:114` |
| `audit_events.entity_id` is a plain indexed string | `backend/app/core/models.py:149` |
| `refresh_jobs` indexes and unique `active_key` | `backend/app/core/models.py:211-222` |
| `audit_events.entity_id` is not a foreign key | `backend/migrations/versions/20261027_0001_initial_schema.py:106,114` |
| `refresh_jobs` has no foreign keys | `backend/migrations/versions/20261030_0004_refresh_jobs.py:30-50` |
| Event upsert is idempotent per `(source_id, external_event_id)` | `backend/app/ingestion/service.py:280-310` |
| SQLite transaction scope and busy timeout | `backend/app/core/database.py:12`, `:33-52`, `:66-80` |
| Revision-3 single-guard protocol and R20 text | `docs/PHASE_3A_6_2_SCHEDULER_FINAL_CORRECTION_REPORT.md` §2.2, §6 |
| Revision-4 unified protocol | `docs/PHASE_3A_6_SCHEDULER_DESIGN_ASSESSMENT.md` §6.4–§6.9 |

## 13. Readiness verdict

**Ready for Phase 3A.7 implementation planning, conditional on four decisions in
Section 10.** Finding 1 is resolved by a single enforceable protocol rather than
a wording change: a scheduled write is impossible unless both authorities are
live and both recorded epochs match, and a scheduled job is recoverable when
either authority is provably unusable. Finding 2 is resolved by a deletion
predicate that repeats every selection clause. Finding 3 is resolved by
specifying the detached worker's real behaviour and forbidding the design from
claiming that the thread stopped.

What is **not** proven, and must not be claimed: none of this has been
implemented or tested. The verdict is that the design no longer contradicts
itself and is specific enough to implement; it is not evidence that the
scheduler works.
