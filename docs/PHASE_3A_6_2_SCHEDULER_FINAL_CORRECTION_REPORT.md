# Phase 3A.6.2 — Final Scheduler Design Corrections

- **Repository:** `E:\project\RESQNET-AI`
- **Date:** 2026-11-06
- **Inputs:**
  - `docs/PHASE_3A_6_SCHEDULER_DESIGN_ASSESSMENT.md` revision 2
  - `docs/PHASE_3A_6_1_SCHEDULER_DESIGN_CORRECTION_REPORT.md`
  - read-only inspection of `backend/app/ingestion/refresh.py`,
    `backend/app/core/config.py`, `backend/app/main.py`,
    `backend/app/ingestion/refresh_schemas.py`, `backend/app/core/models.py`,
    `backend/app/core/database.py`, and `render.yaml`
- **Outputs:**
  - `docs/PHASE_3A_6_SCHEDULER_DESIGN_ASSESSMENT.md` revised to revision 3
  - this report
- **Status:** Documentation only. No application source change, no test change,
  no dependency change, no migration, no database connection or write, no
  provider or network call, no frontend change, and no deployment. The scheduler
  is not implemented.

## 1. Scope and method

Three design defects were reported against revision 2 and the 3A.6.1 correction
report:

1. Scheduled and manual jobs were governed by one fencing rule, so a manual job
   could require the scheduler leader lease and therefore fail on a non-leader or
   when scheduling is disabled.
2. The cadence and jitter section claimed a 3-minute minimum separation and
   safe 10% jitter. Both claims are arithmetically false.
3. Shutdown released the leader lease before the active job drained, so a
   healthy job lost fencing authority mid-run during an ordinary deploy.

Method: full read of both prior documents and read-only source inspection. The
inspection established:

- `RefreshJobStore.create` hardcodes `trigger="manual"` and performs its own
  transaction (`refresh.py:274-345`).
- `RefreshJobStore._update` reads with `session.get` and mutates without a
  predicate (`refresh.py:663-684`), so it cannot enforce ownership.
- `RefreshService.close` calls `shutdown(wait=False, cancel_futures=False)`
  (`refresh.py:809-811`).
- Provider timeout is 20 s with at most one retry (`config.py:159-161`), which
  bounds a three-provider job at roughly 120 s.
- `create_app(settings)` has no injection point for background components
  (`main.py:114`).
- `refresh_jobs` has no owner columns and no foreign keys (`models.py:196-231`).

No database was opened and no provider was contacted. All statements below are
design conclusions grounded in that inspection and in arithmetic shown in
Section 4.

## 2. Finding 1 — separate manual and scheduled fencing

### 2.1 Before (revision 2 / 3A.6.1)

Revision 2 and 3A.6.1 introduced a single "ownership gate": every job-state
transaction was required to begin with a renewal CAS on the `scheduler` leader
lease (3A.6.1 §2.3, invariant T-1), and `refresh_jobs` carried `owner_id` plus
`lease_version`. Manual jobs were described as recording
`owner_id=<instance_id>` and `lease_version=NULL` (3A.6.1 §3.6).

That is internally inconsistent and operationally wrong:

| Consequence | Why it follows |
| --- | --- |
| Manual refresh fails on a non-leader | If the guard is the leader CAS, only the leader can write a job. The leader is an unstable, single role. |
| Manual refresh fails when scheduling is disabled | 3A.6.1 started liveness unconditionally but still described the scheduler lease as the write gate. A disabled scheduler never acquires it. |
| `lease_version=NULL` cannot fence anything | The predicate `lease_version = my_version` cannot match a NULL. Either the write skips the check (no fencing) or it always fails (manual refresh broken). |
| One epoch column cannot describe two authorities | A manual job's epoch is its creator's liveness version; a scheduled job's epoch is the leader version. These are different counters on different rows. |

### 2.2 After (revision 3)

Two protocols, selected by an explicit job attribute:

| Job attribute | Meaning |
| --- | --- |
| `owner_kind` | `'manual'` or `'scheduled'`, `NULL` only for pre-migration rows |
| `owner_id` | Creating instance id (both kinds) |
| `owner_epoch` | Manual: the creator's liveness lease `version`. Scheduled: the leader lease `version` recorded at creation |

`trigger` stays a descriptive label. It is deliberately **not** the fence
selector, so a future trigger value cannot inherit the wrong guard by accident.

**Scheduled protocol.** Authority is the `scheduler` row. Every scheduled
transaction begins with:

```sql
UPDATE scheduler_leases
   SET heartbeat_at = :db_now,
       expires_at   = :db_now_plus_ttl
 WHERE name     = 'scheduler'
   AND owner_id = :me
   AND version  = :my_sched_epoch
   AND expires_at > :db_now;
-- rowcount must be 1; 0 means ownership lost → roll back and write nothing
```

**Manual protocol.** Authority is the creating instance's `instance:<id>` row.
Every manual transaction begins with:

```sql
UPDATE scheduler_leases
   SET heartbeat_at = :db_now,
       expires_at   = :db_now_plus_liveness_ttl
 WHERE name     = 'instance:' || :me
   AND owner_id = :me
   AND version  = :my_liveness_epoch
   AND expires_at > :db_now;
-- rowcount must be 1; the scheduler row is never read
```

**Job predicate, identical in both protocols except for `owner_kind`:**

```sql
UPDATE refresh_jobs
   SET <state change>, updated_at = :db_now, heartbeat_at = :db_now
 WHERE id          = :job_id
   AND owner_kind  = :kind
   AND owner_id    = :me
   AND owner_epoch = :job_owner_epoch
   AND active_key  = 'global'
   AND status      IN (:expected_statuses)
   AND updated_at  = :observed_updated_at;
```

The guard and the job mutation are in the same transaction. `active_key`
remains the final single-flight authority even if the lease logic is wrong. The
`updated_at` predicate is required for read-modify-write operations (provider
JSON updates, `finish`, recovery) and makes them mutually exclusive.

**Creation.** Scheduled creation combines leader guard, insert
(`trigger='scheduled'`, `owner_kind='scheduled'`, `owner_epoch=my_sched_epoch`,
`active_key='global'`), and `next_due_at` advancement. Manual creation combines
liveness guard, single-flight check, cooldown check, insert
(`owner_kind='manual'`, `owner_epoch=my_liveness_epoch`), and the requested
audit row. Neither creation path touches the other's state.

**Ownership loss.** A stale leader stops before the next provider, writes no
further state, and does not call `finish`. A manual owner that loses its
liveness lease behaves the same way; it may re-acquire its own row for **future**
jobs (incrementing the epoch), which permanently fences the old job out.

**Recovery** is the third, distinct writer. It does not hold any fence; it is
authorized by evidence: the owner's instance lease is absent or expired **and**
the job heartbeat is older than the grace. It writes only
`status='interrupted'`, `active_key=NULL`, provider terminal-ization, and — when
the original job had an actor — the outcome audit. It never adopts the job or
resumes providers.

### 2.3 Race scenarios added (assessment §6.9)

| ID | Scenario | What it proves |
| --- | --- | --- |
| R15 | Instance B is the scheduler leader; instance A receives a manual refresh | A's manual create and writes succeed on A's liveness lease; B's leader lease is never read by A. |
| R16 | B attempts `mark_running` or `finish` on A's manual job | The job predicate requires A's owner id and epoch; rowcount 0 and no audit change. |
| R17 | A's liveness lease expires and A re-acquires with `version+1` | A's old-epoch job write matches 0 rows; the job is left to recovery. |
| R18 | A stale scheduled leader tries to write B's scheduled job | Even if the leader guard passes, the job predicate requires the recorded owner and epoch; rowcount 0. |
| R19 | Scheduler disabled, manual job in flight during shutdown | No leader lease exists; the manual drain uses the liveness protocol. |
| R20 | Process holds the live leader lease but its liveness lease is stale | Scheduled writes still succeed under the leader guard; manual creation fails until liveness is re-acquired. |

The separate inviolable rules are assessment §3 invariants 8–10 and 15.

### 2.4 Proof obligations for tests

1. Non-leader manual job completes end to end.
2. Manual job completes with `RESQNET_SCHEDULER_ENABLED=false` and no scheduler
   row present.
3. Instance B gets `rowcount=0` on every write against A's manual job.
4. Manual epoch re-acquire fences the old job.
5. Scheduled job presented to the manual predicate and vice versa →
   `rowcount=0`.
6. Live leader lease plus dead instance lease still permits recovery, proving
   leadership is not recovery authority.

## 3. Finding 2 — cadence and jitter mathematics

### 3.1 Before (revision 2 / 3A.6.1)

3A.6.1 §5.3 stated: "With the recommended phases, the minimum inter-provider gap
is 3 minutes" and defined `J = min(interval × jitter_percent / 100,
interval / 4)` with symmetric displacement `uniform(-J, +J)`, concluding that
startup validation only needed to keep the gap non-negative.

Both parts are wrong. The 3-minute figure compared phase offsets, not actual
occurrences. The symmetric 10% displacement consumes the gap from both sides and
was never checked against the real 1-minute separation.

### 3.2 Complete schedule

`lcm(10, 15, 30) = 30`, so the schedule repeats every 30 minutes.

| Provider | Interval | Phase | Occurrences in `[0, 30)` |
| --- | ---: | ---: | --- |
| USGS | 10 | 0 | 0, 10, 20 |
| GDACS | 15 | 3 | 3, 18 |
| EONET | 30 | 11 | 11 |

| Minute | Provider | Circular gap since previous |
| ---: | --- | ---: |
| 0 | USGS | 10 (from USGS at `:20` of the prior cycle) |
| 3 | GDACS | 3 |
| 10 | USGS | 7 |
| 11 | EONET | **1** |
| 18 | GDACS | 7 |
| 20 | USGS | 2 |
| 30 (= next `:00`) | USGS | 10 |

Gaps: `3, 7, 1, 7, 2, 10`; sum 30. Minimum = **1 minute** (USGS `:10` → EONET
`:11`).

Pairwise minimum circular separation:

| | USGS | GDACS | EONET |
| --- | ---: | ---: | ---: |
| **USGS** | 10 | 2 | 1 |
| **GDACS** | 2 | 15 | 7 |
| **EONET** | 1 | 7 | 30 |

Diagonals are same-provider spacing.

### 3.3 Upper bound for this interval set

Every USGS occurrence is `0 (mod 5)`; every GDACS occurrence is `3 (mod 5)`.
The circular distance between distinct residues modulo 5 is at most 2.
Therefore **no phase choice can produce a global minimum above 2 minutes** for
intervals 10/15/30. Phases 0/3 already attain 2 (GDACS `:18` → USGS `:20`);
EONET at `:11` lowers the global minimum to 1. EONET at `:25` restores 2 with
gaps `3, 7, 8, 2, 5, 5`.

### 3.4 Jitter models at 10%

Delay-only `J_i = interval_i × pct / 100` minutes, `delta ~ U[0, J_i]`:

`J_USGS = 1.0`, `J_GDACS = 1.5`, `J_EONET = 3.0`.

| Model | Separation rule | Binding pair | Arithmetic | Verdict |
| --- | --- | --- | --- | --- |
| Symmetric `[-J,+J]` | `J_a + J_b < g` | USGS–EONET (g=1) | `1.0 + 3.0 = 4.0 > 1` | **Unsafe** |
| Symmetric | `J_a + J_b < g` | USGS–GDACS (g=2) | `1.0 + 1.5 = 2.5 > 2` | **Unsafe** |
| Delay-only `[0,+J]` | `J_a < g` for `a → b` | USGS `:10` → EONET `:11` | `1.0 < 1` is false | **Unsafe** (boundary) |
| Advance-only `[-J,0]` | `J_b < g` for `a → b` | EONET `:11` → USGS `:10` | `3.0 > 1` | **Unsafe** |

Ten percent jitter is therefore unsafe in every model. Delay-only is the least
bad, but it lands exactly on the 1-minute gap and additionally allows two due
times inside the same 30-second tick.

### 3.5 Maximum safe percentage

| Model | Binding constraint | Maximum passing value |
| --- | --- | ---: |
| Symmetric | `40p < 100` (USGS+EONET, gap 1) | `< 2.5%` |
| Delay-only, no tick margin | `10p < 100` | `< 10%` |
| Delay-only, 30 s tick margin | `10p + 50 < 100` | `< 5%` |
| Advance-only | `30p < 100` | `< 3.33%` |

At phases 0/3/25 the delay-only bound with a tick margin becomes `< 10%`
(9% passes); symmetric remains `< 8%`; symmetric 10% is still unsafe.

### 3.6 Decision

- `RESQNET_SCHEDULER_JITTER_PERCENT` defaults to **0**.
- Jitter is **delay-only** if ever enabled; symmetric and advance-only are not
  implemented.
- Startup validation computes the real occurrence set over `lcm(intervals)`,
  sorts it, derives circular gaps, computes `J_i`, and requires
  `J_a + tick_margin < gap(a, b)` for every adjacent pair. Failure aborts
  startup with the pair, gap, computed jitter, and maximum passing percentage.
- The pairwise-gcd check from 3A.6.1 is retained only as a cheap pre-check; it
  is explicitly documented as **not sufficient**.
- Operator alternatives: keep phases 0/3/11 with delay-only below 5%, or move
  EONET to `:25` and use delay-only below 10%.

Zero jitter costs nothing operationally here: one process issues 12 requests per
hour, so there is no herd to spread, and exact cadence makes the acceptance
tests deterministic.

## 4. Finding 3 — graceful shutdown ordering

### 4.1 Before (revision 2 / 3A.6.1)

3A.6.1 §3.4 released the `scheduler` leader lease as step 1, before waiting for
the in-flight job. Consequence: any deploy that began while a scheduled job was
running revoked the job's fence, so its next guarded write failed, it never
called `finish`, and a peer recovered it as `interrupted`. A normal operational
event produced an avoidable failure.

The order also contained no state for "no new ticks" and no controlled abandon
path, so a job that outlived the grace had no defined outcome.

### 4.2 After (revision 3)

Invariant: **a job still allowed to finish during shutdown keeps the same fence
for the whole window.**

| Step | Action | Fence state |
| ---: | --- | --- |
| 1 | Scheduler state `RUNNING → DRAINING`; no due evaluation, no job creation, no `next_due_at` change; the thread keeps renewing the leader lease each tick | Leader lease live; job epoch valid |
| 2 | `RefreshService.begin_shutdown()` rejects new manual jobs with a safe error and no job row | Liveness lease live |
| 3 | Wait up to `RESQNET_SHUTDOWN_GRACE_SECONDS` on the completion event | Both leases renewed by their threads |
| 4 | Job finishes inside grace → normal fenced `finish`, `active_key` cleared | Both leases live until step 6 |
| 5 | Grace expires → `abandon_active(reason)`: same guard, terminal-ize `pending`/`running` providers, `status='interrupted'`, `active_key=NULL`, `finished_at`, fixed detail; predicate includes kind/owner/epoch/status/`updated_at` | Guard held for the abandon transaction only |
| 6 | Stop the scheduler thread; delete the `scheduler` row fenced by `owner_id` and `version` | Leader lease released only now |
| 7 | Close the ingestion HTTP client | — |
| 8 | Close satellite provider, release storage lock (existing) | — |
| 9 | Delete `instance:<id>` fenced by `owner_id` and `version` | Liveness released last |

Why this order:

- Releasing the leader lease first would let a peer steal it while this
  process's job still runs. The peer could not duplicate the job (`active_key`),
  but this process's own writes would then fail the leader CAS and the job would
  be lost mid-run.
- The leader lease is held through the drain, so step 4 is a normal completion.
- Liveness is released last because it is the recovery evidence for manual
  **and** scheduled jobs. Once it is deleted, this instance's remaining jobs
  satisfy the "owner not live" half of recovery; the heartbeat grace still
  applies, so recovery is bounded, not instant.
- If the worker is still inside a provider HTTP call after the grace, it is
  bounded by timeout × retries and its later writes fail the predicates. It
  cannot corrupt the abandoned row.

### 4.3 Required ordering constraint

```
shutdown_grace < min(scheduler_lease_ttl, liveness_lease_ttl)
```

With defaults `60 < 90`. Startup rejects a violation. If the scheduler thread
stalls and stops renewing, this constraint bounds how long a fence can survive
without renewal, which is the safety net behind the primary mechanism (active
renewal during `DRAINING`).

### 4.4 Crash, timeout, and database-unavailable behavior

| Situation | Outcome |
| --- | --- |
| Hard crash mid-job | No shutdown runs. Leases expire; recovery after TTL + heartbeat grace; terminal providers preserved. |
| Platform SIGTERM window shorter than the grace | Degenerates to a hard crash; same recovery path. |
| Grace expires normally | Controlled abandon clears `active_key`; a peer's startup recovery finds nothing; no teammate job is interrupted. |
| Database unavailable during drain | Renewal and abandon fail and are logged; the process still exits; leases expire at TTL; no partial write (each write is one transaction). |
| Database recovers during drain after lease expiry | The worker's next guarded write matches 0 rows; it does not call `finish`; a peer recovers the job. |
| `abandon_active` guard matches 0 rows | The job already finished or ownership was already lost; abandon writes nothing and does not retry. |
| Crash after abandon, before release | Job is `interrupted`; leases expire harmlessly. |
| Clean drain inside grace | Normal terminal status; no recovery; no duplicate writes. |

The 60 s default is honest about the arithmetic: a worst-case three-provider job
is about 120 s, so some deploys will abandon a job. That is the designed
trade — a bounded, recorded abandon is preferable to an unbounded shutdown or a
silently detached worker.

## 5. Superseded statements

These statements in earlier documents are no longer true. The earlier documents
are left intact as historical records; the assessment (revision 3) and this
report supersede them.

| Document | Section | Superseded statement | Replacement |
| --- | --- | --- | --- |
| 3A.6.1 | §2.3 T-1 | "Every scheduler state-changing transaction begins with a renewal CAS" | Every **scheduled** transaction begins with a leader CAS; every **manual** transaction begins with a liveness CAS on `instance:<id>`. |
| 3A.6.1 | §2.3 T-4 | Job mutations require `owner_id = me AND lease_version = my_version` | Job mutations require `owner_kind`, `owner_id`, and `owner_epoch` matching the writer's live fence, plus `active_key='global'`, expected status, and `updated_at`. |
| 3A.6.1 | §3.4 | Release the leader lease as shutdown step 1 | Release the leader lease only after the drain window closes (step 6). |
| 3A.6.1 | §3.6 | Manual jobs record `lease_version=NULL` | Manual jobs record `owner_kind='manual'` and `owner_epoch=<liveness version>`. |
| 3A.6.1 | §5.3 | "the minimum inter-provider gap is 3 minutes" | The minimum is 1 minute (USGS `:10` → EONET `:11`); 2 is the proven upper bound for these intervals. |
| 3A.6.1 | §5.3 | `J = min(interval × pct/100, interval/4)` with symmetric displacement | Delay-only `J_i = interval_i × pct/100`; default 0; validated against real gaps. |
| 3A.6.1 | §5.2 | Pairwise gcd check as the collision rule | Necessary but not sufficient; the full occurrence-gap calculation is required. |
| 3A.6.1 | §6 (Deltas) | `refresh_jobs` gains "nullable `owner_id` and `lease_version`" | `refresh_jobs` gains `owner_kind`, `owner_id`, and `owner_epoch`. |
| 3A.6.1 | §9 condition 4 | Defaults approved with phases 0/3/11 and no jitter decision | Defaults approved with phases 0/3/11 **and `jitter_percent=0`** and `shutdown_grace=60`. |
| 3A.6 (rev 2) | §4.4 item 5 | One lease-CAS-guarded update path applied to every job write | A `JobFence{kind, owner_id, epoch}` selects the leader guard or the liveness guard. |

## 6. Cross-document contradiction audit

Checked after editing both documents:

| Check | Result |
| --- | --- |
| Assessment §1 summary vs §6.4 protocols | Consistent: two authorities, manual never reads the scheduler row. |
| Assessment §3 invariants 8–10 vs §6.4 predicates | Consistent: `owner_kind` selects the guard, both bind the ownership triple. |
| Assessment §4.4 change list vs §6.4/§6.5 | Consistent: `JobFence{kind, owner_id, epoch}`, `create_manual`, `create_scheduled`, `abandon_active`, `DRAINING`. |
| Assessment §5.2/§5.3 vs §10.1 validator | Consistent: same gaps, same binding pairs, same 5% / 2.5% / 3.33% bounds, same tick-margin inequality. |
| Assessment §5.3 "delay-only adopted" vs jitter default 0 | Consistent: model is delay-only, default value is 0. |
| Assessment §6.4 recovery row vs §8.1 evidence rules | Consistent: recovery uses no fence and is not blocked by leadership. |
| Assessment §7.4 sequence vs §3 invariant 15 and §4.4 item 7/8/9 | Consistent: DRAINING renews, release after drain, liveness last. |
| Assessment §7.4.2 constraint vs §10 validation | Consistent: same inequality, same defaults. |
| Assessment §7.4.3 vs §8 crash matrix | Consistent: hard crash → recovery; graceful abandon → not a candidate. |
| Assessment §9.4 status vs §11 columns | Consistent: `owner_kind`, `owner_id`, `owner_epoch`, `liveness.lease_version`, `scheduler.state`. |
| Assessment §11.1 vs §6.4/§6.5 | Consistent: three nullable columns, no backfill, no lease FK. |
| Assessment §12 tests vs §15 criteria | Consistent: each acceptance criterion maps to at least one test group; report §9 uses the same numbering. |
| Assessment §13 vs §10 defaults | Consistent: 60 s grace, zero jitter, platform window requirement. |
| Assessment §14 risks vs §7.4/§10 | Consistent: shutdown fence loss and jitter are both mitigated by validation. |
| Report §5 superseded table vs assessment revision 3 | Consistent: every superseded statement has a matching replacement in the assessment. |

No remaining contradiction was found. One deliberate asymmetry is documented
rather than resolved: replay of idempotent event writes from a stale in-flight
fetch is accepted (Section 8, unresolved decision 1). It is not a contradiction
because those writes are outside `refresh_jobs` state and are keyed by
`(source_id, external_event_id)`.

## 7. Updated risks

| Risk | Severity | Change since 3A.6.1 | Mitigation |
| --- | --- | --- | --- |
| Manual job uses the scheduler guard | High | **New** | `owner_kind` selects the guard in one place; tests 8–13 |
| Cross-instance job write | High | **New** | Ownership triple in the predicate; test 10 |
| Stale epoch after liveness re-acquire | Medium | **New** | Job keeps creation epoch; re-acquire increments row version; test 11 |
| Shutdown releases the fence before drain | High | **Newly identified** | `DRAINING` keeps renewing; release after drain/abandon |
| `shutdown_grace` outlives the lease TTL | High | **New** | Startup validation rejects it |
| Jitter removes the separation margin | Medium | **Downgraded from High** | Default 0; computed validator with tick margin |
| Lease CAS omitted from a write path | High | Unchanged | Fenced-write helpers; rowcount-0 tests |
| Two active schedulers | High | Unchanged | Lease CAS plus unique `active_key` |
| Recovery interrupts a live job | High | Unchanged | Instance lease + heartbeat grace |
| Retention deletes audited jobs | High | Unchanged | `trigger='scheduled'` + `NOT EXISTS` guard |
| GDACS failure repeats at cadence | Medium | Unchanged | Deterministic backoff with cap |
| Manual refresh blocked by scheduled work | Medium | Unchanged | Tick skip; no scheduled cooldown |
| Job table growth | Medium | Unchanged | 14-day batched retention |
| Liveness heartbeat fails silently | Medium | Unchanged | Log, status exposure, self re-acquire with new epoch |
| Render idle suspension | High for freshness | Unchanged | Always-on instance or external trigger |
| Frontend copy stale | Medium | Unchanged | Update in implementation phase |

## 8. Remaining unresolved decisions

1. **Event-write gating after lease loss.** Accept idempotent upserts from a
   stale in-flight fetch (recommended), or pass an ownership guard into
   `IngestionService` persistence. The latter couples ingestion to scheduler
   ownership.
2. **EONET phase 11 or 25.** `11` matches the request and yields a 1-minute
   minimum; `25` yields the proven maximum of 2. Decide before implementation;
   changing it later shifts every `next_due_at` once.
3. **Shutdown grace value.** 60 s is proposed. Confirm the platform
   SIGTERM-to-SIGKILL window; it must exceed the grace.
4. **Jitter policy long term.** Zero is recommended. If a future deployment
   requires jitter, the only bounded options are delay-only `<5%` at phases
   0/3/11 or delay-only `<10%` at phases 0/3/25.
5. **Retention values.** 14 days and batch 200 remain proposals. Manual-job
   retention stays undefined by design.
6. **Backoff cap.** 6 hours remains a proposal.
7. **External trigger.** If the platform cannot stay awake, decide on a machine
   credential and rotation.
8. **GDACS disposition.** Keep scheduled with backoff (recommended) or disable
   operationally.
9. **`mode` contract.** `"manual"` / `"scheduled"` is proposed; confirm no
   three-state client is expected.
10. **Legacy grace.** 300 s remains a proposal for rolling upgrades.
11. **Per-provider concurrency.** Keep global single-flight (recommended).
12. **Scheduled-failure auditing.** Log-only (recommended).

## 9. Updated measurable acceptance criteria

These replace criteria 3, 5, and the fencing criteria of the revision-2
assessment (§15), and extend the revision-3 assessment's Section 15. Numbering
matches assessment Section 15.

| # | Criterion | Evidence required |
| ---: | --- | --- |
| 1 | Disabled means disabled: 24 simulated hours, zero scheduled jobs, no scheduler thread, liveness lease present | Fake-clock test |
| 2 | Cadence counts: 144 USGS / 96 GDACS / 48 EONET ±1 | Fake-clock test |
| 3 | Occurrence set `{0 U, 3 G, 10 U, 11 E, 18 G, 20 U}`, minimum circular gap 1 computed by the test | Pure test |
| 4 | Default jitter 0; `10` rejected at phases 0/3/11; `4` accepted, `5` rejected with 30 s tick; error names pair, gap, maximum | Pure validator tests |
| 5 | Never two `active_key='global'` rows | Concurrency test |
| 6 | Stolen leader cannot write job, due time, backoff, provider result, or finish | Fencing tests |
| 7 | Non-leader and disabled-scheduler manual jobs complete; no manual path touches the `scheduler` row | Manual protocol tests |
| 8 | Second instance gets rowcount 0 on every write to another instance's job | Cross-instance test |
| 9 | Old-epoch job cannot be written after liveness re-acquire | Epoch test |
| 10 | Two schedulers for 24 simulated hours = single-instance counts, no duplicate per interval | Multi-instance test |
| 11 | Manual/scheduled precedence: 409 while busy, tick skip, no scheduled cooldown | Service tests |
| 12 | Forced GDACS `invalid_response` isolated, category preserved, detail bounded | Provider failure test |
| 13 | Parse failure = one fetch; transport errors consume retry budget | Adapter test |
| 14 | Backoff sequence and reset | Pure test |
| 15 | Six-hour outage produces no startup burst | Restart test |
| 16 | Crash mid-job → `interrupted` within TTL + grace, `active_key` cleared, terminal providers preserved | Restart test |
| 17 | Live instance lease prevents recovery; live leader lease neither blocks nor authorizes it | Recovery tests |
| 18 | Legacy `owner_id=NULL` row survives the legacy grace and gains no invented owner | Legacy test |
| 19 | Two recoverers → one transition, one audit row | Concurrency test |
| 20 | Drain inside grace: normal terminal status, leader lease renewed during drain, release order leader → liveness | Shutdown test |
| 21 | Grace expiry: `interrupted`, cleared `active_key`, preserved terminal results, fixed detail, release order preserved | Shutdown test |
| 22 | No ticks during drain; manual requests rejected without a job row | Shutdown test |
| 23 | Database-down shutdown: clean exit, no partial write, leases stealable after TTL | Shutdown test with failing store |
| 24 | Startup rejects `shutdown_grace >= min(TTLs)`, `phase >= interval`, short recovery grace, unsafe jitter | Config tests |
| 25 | Scheduled jobs create zero refresh audit rows; leadership transitions create one each | Audit tests |
| 26 | Retention deletes only old scheduled, unaudited, inactive rows | Retention test |
| 27 | Status exposes liveness epoch, scheduler state, job owner triple, per-provider cadence; no secrets | Contract test |
| 28 | `backend/requirements.txt` unchanged | Diff check |
| 29 | Backend, GDACS, and manual refresh suites pass; website build unaffected apart from planned copy | Suite run |

Acceptance requires all 29. Criteria 6–9 and 20–23 are the ones that specifically
prove the three corrections in this report.

## 10. Implementation readiness verdict

**Verdict: ready for a bounded Phase 3A.7 implementation, conditional on the
defaults and prerequisites below.**

The three reported defects are resolved in the design:

1. **Fencing is split and enforceable.** Two protocols, selected by
   `owner_kind`, each with a same-transaction guard and a job predicate binding
   owner identity and epoch. Manual work is provably independent of scheduler
   leadership and of `RESQNET_SCHEDULER_ENABLED`.
2. **Cadence and jitter are computed, not asserted.** The full 30-minute
   occurrence set, the 1-minute minimum, the 2-minute upper bound, and the
   5% / 2.5% / 3.33% jitter ceilings are shown arithmetically. The default is
   zero and validation is mandatory.
3. **Shutdown preserves fencing.** Ticks stop first, both leases stay live
   through the drain, the wait is bounded by a grace shorter than both TTLs,
   grace expiry produces a recorded controlled abandon, and liveness is released
   last. Crash, timeout, and database-unavailable behavior are each mapped to a
   defined outcome.

Conditions to accept before implementation:

1. Add `owner_kind`, `owner_id`, and `owner_epoch` to `refresh_jobs` (one
   additive migration); no backfill.
2. Refactor `RefreshJobStore` into `create_manual` / `create_scheduled` and
   guarded update variants; no remaining unguarded `_update` path.
3. Add `LivenessHeartbeat` unconditionally and `IngestionScheduler`
   conditionally, with `create_app(..., liveness=None, scheduler=None)` injection.
4. Implement `RUNNING → DRAINING → STOPPED` with continued renewal during drain,
   `close(grace_seconds)`, and `abandon_active(reason)`.
5. Approve defaults: 90 s lease TTL, 30 s tick, 30 s liveness heartbeat, 60 s
   shutdown grace, 180 s owned-job grace, 300 s legacy grace, phases 0/3/11,
   jitter 0, 14-day scheduled retention.
6. Validate the configuration constraints in Section 4.3 and assessment §10 at
   startup, failing closed.
7. Run the Section 9 criteria 6–9 and 20–23 against PostgreSQL before enabling
   scheduling in any multi-instance or shared environment.

Not required for this verdict, and still out of scope: implementing the
scheduler, changing providers, enabling GDACS workarounds, frontend work, or any
deployment.

## 11. Files changed

| Path | Change |
| --- | --- |
| `docs/PHASE_3A_6_SCHEDULER_DESIGN_ASSESSMENT.md` | Revised to revision 3: two fencing protocols throughout, recomputed schedule and jitter, corrected shutdown sequence and constraint, updated recovery, status, schema, config, tests, deployment, risks, acceptance criteria, non-goals, and evidence index. |
| `docs/PHASE_3A_6_2_SCHEDULER_FINAL_CORRECTION_REPORT.md` | Created (this file). |

No other file was created or modified. No source, test, dependency, migration,
database, provider, frontend, or deployment change was made.

## 12. Evidence index

| Topic | Evidence |
| --- | --- |
| Hardcoded trigger and creation transaction | `backend/app/ingestion/refresh.py:274-345` |
| Unguarded read-modify-write | `backend/app/ingestion/refresh.py:663-684` |
| Non-waiting `close()` | `backend/app/ingestion/refresh.py:809-811` |
| Provider loop and failure isolation | `backend/app/ingestion/refresh.py:837-902` |
| Existing startup recovery | `backend/app/ingestion/refresh.py:591-661` |
| Global single-flight | `backend/app/ingestion/refresh.py:46`, `backend/app/core/models.py:211-222` |
| Provider timeout and retries | `backend/app/core/config.py:159-161` |
| HTTP retry rules | `backend/app/ingestion/http.py:52-70`, `:127-160` |
| Lifespan ordering | `backend/app/main.py:117-202` |
| App factory signature | `backend/app/main.py:114` |
| Status contract | `backend/app/ingestion/refresh_schemas.py:110-129` |
| Refresh job model (no FKs) | `backend/app/core/models.py:196-231` |
| Audit model | `backend/app/core/models.py:141-153` |
| SQLite busy timeout and transaction scope | `backend/app/core/database.py:12`, `:33-52`, `:66-80` |
| Deployment topology | `render.yaml` |
| Prior correction report (historical) | `docs/PHASE_3A_6_1_SCHEDULER_DESIGN_CORRECTION_REPORT.md` |
