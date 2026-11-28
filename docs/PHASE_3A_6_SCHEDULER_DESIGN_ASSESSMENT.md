# Phase 3A.6 — Automatic Ingestion Scheduler Design Assessment

- **Repository:** `E:\project\RESQNET-AI`
- **Date:** 2026-11-06
- **Revision:** 4 — corrected by Phase 3A.6.3. This revision replaces the
  single-guard scheduled protocol with a dual-authority protocol (scheduler
  leader **and** instance liveness, with two recorded epochs), makes the
  retention deletion recheck its own audit predicate, and specifies what
  happens to an executor worker after its job is abandoned. See
  `docs/PHASE_3A_6_3_FINAL_FENCING_REVIEW_REPORT.md` for the contradictions
  found, the before/after rules and SQL, the lease-disagreement matrix, and the
  exact deltas. Revision 3 was produced by Phase 3A.6.2 and revision 2 by Phase
  3A.6.1; the statements revision 4 supersedes are listed in the 3A.6.3 report.
- **Inputs:** `docs/PHASE_3A_0_DISASTER_INTELLIGENCE_ASSESSMENT.md`,
  `docs/PHASE_3A_1_PROVIDER_RELIABILITY_REPORT.md`,
  `docs/PHASE_3A_2_REFRESH_API_SECURITY_REPORT.md`,
  `docs/PHASE_3A_5A_OPERATOR_E2E_VERIFICATION_REPORT.md`,
  `docs/PHASE_3A_5B_GDACS_FAILURE_DIAGNOSIS.md`,
  `docs/PHASE_3A_5C_GDACS_OBSERVABILITY_REPORT.md`,
  `docs/PHASE_3A_5D_LIVE_GDACS_VERIFICATION_REPORT.md`
- **Status:** Design only. No source change, no scheduler, no dependency, no
  migration, no database write, no provider request, and no deployment was
  performed for this phase. The only files created or changed for Phase 3A.6.3
  are this assessment and
  `docs/PHASE_3A_6_3_FINAL_FENCING_REVIEW_REPORT.md`. Both are documentation;
  the application source was inspected read-only.

## 1. Scope and outcome

This assessment answers one question: **what is the smallest reliable automatic
ingestion scheduler that fits the existing RESQNET ingestion boundary, and what
must be true before it can be switched on?**

The short answer:

1. An in-process scheduler is appropriate, but **scheduled** jobs must be
   guarded by a database leader lease whose ownership is revalidated inside
   every state-changing transaction. A stored version number is not fencing;
   the ownership predicate in the write is.
2. Scheduled ingestion calls `RefreshService` **in-process**. It never calls the
   HTTP refresh endpoint, never holds an operator bearer token, and never
   creates a public trigger.
3. **Manual and scheduled jobs use two different ownership protocols over
   three authority rows.** A manual write is fenced by the creating instance's
   liveness lease plus the job's recorded liveness epoch (`owner_epoch`). A
   scheduled write is fenced by **both** the scheduler leader lease **and** the
   instance liveness lease, plus both recorded epochs (`scheduler_epoch` and
   `owner_epoch`). A scheduled worker therefore cannot write after losing
   either authority. A manual write never consults the scheduler row, so a
   disabled scheduler or a non-leader instance can never block a valid manual
   refresh.
4. The existing global single-flight (`refresh_jobs.active_key = 'global'`) is
   retained as the final job-level guard. The scheduler **skips a tick** when
   any job is active instead of queuing.
5. Providers are scheduled **individually**, so one provider's deterministic
   failure cannot mark another provider's success as `partial`.
6. **Process liveness is independent of the scheduler.** Every backend process
   maintains an instance lease even when automatic scheduling is disabled, so
   manual jobs always have a verifiable owner and fence.
7. Deterministic failures, including the current GDACS malformed-XML failure at
   line 14, column 87, are **not retried within a run** and are **backed off
   across runs**. Transport failures keep the existing retry behavior.
8. Restart **skips missed occurrences** instead of firing a catch-up burst.
9. **Jitter defaults to zero.** With the requested phases (USGS 0, GDACS 3,
   EONET 11) the complete schedule has a one-minute minimum separation. Ten
   percent jitter is mathematically unsafe in every jitter model considered;
   startup validation rejects it. Section 5.3 gives the proof and the bounded
   alternatives.
10. **Graceful shutdown preserves fencing.** New ticks stop first, the leader
    and liveness leases stay valid while the active job drains, the wait is
    bounded by a grace interval shorter than both lease TTLs, grace expiry
    triggers a controlled abandon under the same guards the job used, and
    liveness is released last. An abandoned job's executor worker is fenced,
    not stopped (Section 7.4.4).
11. The feature is **disabled by default**. Disabled means no scheduler thread
    and zero scheduled jobs, while manual-job ownership tracking continues.
12. **A job is recoverable only when its owner provably cannot write it.** For
    a manual job that proof is a liveness row that is absent, expired, or at a
    different version. For a scheduled job it is *either* unusable authority:
    liveness unusable **or** the job's leadership term ended. Whichever
    authority the write requires, losing it is proof. Both cases still require
    a stale job heartbeat.
13. **A leader whose term ended abandons its own job under a cleanup guard.**
    The transition is permitted only when the job's leadership term is provably
    over and the process still holds its liveness epoch. It can only mark the
    job `interrupted`; it can never report success, advance a due time, or
    write backoff.
14. **Every process runs an evidence-based recovery sweep.** A fixed,
    always-on sweeper recovers orphaned jobs without waiting for a restart, so
    a fenced-out scheduled job cannot hold `active_key` forever. Concurrent
    sweeps are idempotent because the evidence predicate and `updated_at` CAS
    are inside the update.
15. **Retention repeats every selection predicate in its deletion.** The
    `DELETE` rechecks trigger, ownership kind, terminal status, `active_key`,
    the cutoff, and the absence of an audit reference. Manual jobs and audit
    rows are never deleted.
16. **Abandonment fences the job; it does not stop the worker.** The worker may
    still be inside a provider HTTP call. It cannot write job or scheduler
    state, and the shared HTTP client is never closed underneath it.

The scheduler does not fix GDACS. GDACS is a provider-document defect; the
scheduler can only avoid hammering a document that is known to be unparseable.

## 2. Current architecture (evidence baseline)

### 2.1 Call path today

```
Operator browser (Main Website)
        │  Bearer operator token
        ▼
POST /api/v1/ingestion/refresh        (rescue_operator only)
        │
        ▼
RefreshService.start(provider_ids, actor)          refresh.py:739
        │  validate → RefreshJobStore.create        refresh.py:274
        │  insert refresh_jobs row (active_key='global')
        │  insert "requested" audit row (actor required)
        ▼
ThreadPoolExecutor(max_workers=1)                  refresh.py:720
        │
        ▼
RefreshService._execute                            refresh.py:837
        │  mark_running → mark_provider_running
        │  IngestionService.run(provider_id) per provider, sequential
        │  record_provider_result / record_provider_failure
        ▼
RefreshJobStore.finish                             refresh.py:494
           status = _job_status(providers)        refresh.py:220
           active_key = NULL, cooldown_until = now + 30 s
           insert "completed" audit row (actor required)
```

There is no timer, cron, queue, or background scheduler. Ingestion happens only
when an operator presses refresh or runs the ingestion CLI
(`docs/PHASE_3A_0_DISASTER_INTELLIGENCE_ASSESSMENT.md`, P0-1).

### 2.2 What already works and should be reused

| Capability | Where | Why it matters for the scheduler |
| --- | --- | --- |
| Database-level single-flight | `refresh.py:46`, `models.py:211` | The unique `active_key` already prevents two jobs across processes. It remains the final guard after the scheduler lease. |
| Bounded per-provider progress | `refresh.py:432-492` | A scheduled job gets the same counters and error categories as a manual one. |
| Job → provider status reduction | `refresh.py:220-232` | `succeeded` / `partial` / `failed` already distinguish "all good" from "some provider failed". |
| Per-provider failure isolation | `refresh.py:870-901` | One provider exception does not stop the loop. |
| Sanitized error detail (200 chars) | `refresh.py:687` | Scheduled failures stay inside the same safe storage boundary. |
| Transport retry policy | `http.py:66`, `http.py:127` | Timeout/connection retry is already bounded; the scheduler must not add another retry layer. |
| Recovery of orphaned jobs | `refresh.py:591` | A starting point, but it is not multi-instance safe (finding F-3A6-04). |
| Freshness thresholds | `freshness.py:12-44` | Gives an objective basis for cadence: source is stale after `max(60, 2 × interval)` minutes. |

### 2.3 Findings that constrain the design

| ID | Finding | Evidence |
| --- | --- | --- |
| F-3A6-01 | `trigger` is hardcoded to `"manual"` on every job row. A scheduled run would be mislabeled. | `refresh.py:284` |
| F-3A6-02 | The status contract exposes `mode: Literal["manual"]` and has no scheduler state. | `refresh_schemas.py:117` |
| F-3A6-03 | `heartbeat_at` is written at every lifecycle transition but never read. It cannot currently distinguish a live job from a dead one. | `refresh.py:414, 428, 463, 490, 511` |
| F-3A6-04 | `recover_interrupted()` marks **every** queued/running row as interrupted at startup, regardless of which process owns it. Correct for one process, unsafe for two. | `refresh.py:591-661` |
| F-3A6-05 | Every finished job applies a global cooldown, and every new job honors the latest cooldown. A scheduled run would delay the next manual refresh by 30 s. | `refresh.py:303-318`, `refresh.py:514` |
| F-3A6-06 | `close()` uses `shutdown(wait=False)`; an in-flight job keeps running after the ASGI lifespan exits and is recovered as `interrupted` on the next boot. | `refresh.py:811` |
| F-3A6-07 | The executor and its worker thread are process-local. A job started on one instance cannot be joined or cancelled by another; the database row is the only shared truth. | `refresh.py:720` |
| F-3A6-08 | The storage instance lock is only taken when `storage_enabled` is true, and production sets storage off. It therefore does **not** prevent multiple backend processes. | `main.py:127`, `render.yaml` `RESQNET_STORAGE_ENABLED=false` |
| F-3A6-09 | Refresh validation checks provider **registration**, not `data_sources.enabled`. A scheduler must filter enabled providers itself. | `refresh.py:813-835`, `service.py:107` |
| F-3A6-10 | `refresh_jobs` has no retention. Daily scheduled cadence turns it into an unbounded growth source. | `models.py:196-231` |
| F-3A6-11 | The website copy states ingestion is manual-only and "there is no scheduler". It must change when the scheduler ships. | `apps/main-web/src/pages/SourcesPage.tsx:240-249` |
| F-3A6-12 | There is no scheduler configuration in `Settings` or in either `.env.example`. | `config.py:159-161`, `.env.example:38-41` |
| F-3A6-13 | `RefreshStatusData` has no scheduler fields, so an operator cannot see when the next automatic run is due. | `refresh_schemas.py:110-129` |
| F-3A6-14 | GDACS returns `invalid_response` on every fetch. The transport layer correctly does not retry parse failures, but a fixed-cadence scheduler would repeat the same deterministic failure forever. | `PHASE_3A_5B`, `PHASE_3A_5D` |
| F-3A6-15 | No process identity exists. `RefreshService` and `refresh_jobs` have no notion of which backend process owns a job, so recovery cannot distinguish live from dead. | `refresh.py:699-722`, `models.py:196-231` |
| F-3A6-16 | Job creation and any future schedule-state update cannot commit atomically: `RefreshJobStore.create` owns its transaction internally. | `refresh.py:294-330` |
| F-3A6-17 | The lifespan starts no background component unconditionally. Anything added today would exist only when the scheduler is enabled, which is unacceptable for manual-job liveness. | `main.py:117-202` |
| F-3A6-18 | The lifespan closes the shared ingestion HTTP client immediately after `RefreshService.close()`, but `close()` does not wait. A worker can still be inside a provider request using that client. | `main.py:189-193`, `refresh.py:809-811` |
| F-3A6-19 | Retention selection excludes audit-referenced rows with `NOT EXISTS`, but its `DELETE` does not repeat that check. A row that gains an audit reference between selection and deletion can be deleted. | assessment revision 3 §11.4; `models.py:149` |
| F-3A6-20 | The worker is a plain `ThreadPoolExecutor` thread with no completion event and no cancellation. `shutdown(wait=False)` detaches it, and interpreter exit joins it rather than cancelling it. | `refresh.py:720-722`, `:809-811` |

### 2.4 Current deployment topology

`render.yaml` starts a single Uvicorn process with no `--workers` argument, on
the free plan, against PostgreSQL, with storage disabled. Two facts follow:

- The event loop and the refresh executor are single-process today, so an
  in-process scheduler would work **while the instance is awake**.
- Render's free web plan suspends idle services. A sleeping service runs no
  scheduler. Automatic ingestion in production therefore requires an always-on
  instance or an external trigger (Section 13).

The design must not depend on one process even though one process is the
current topology. Render can raise the instance count without a code change,
and a developer can start a second Uvicorn process locally.

## 3. Design invariants

These are non-negotiable and should be encoded in tests:

1. **One active job globally.** The existing `active_key` unique constraint
   remains the final authority, across processes.
2. **No public automatic-trigger surface.** Scheduled work calls the service
   object directly. No new endpoint accepts an unauthenticated "run now".
3. **No fabricated operator identity.** Scheduled jobs carry `actor=None`; no
   synthetic user or organization is written to the audit trail.
4. **Provider data stays out of job rows and logs.** No feed URLs, payloads,
   headers, or client addresses.
5. **Deterministic parse failure is never retried inside a run.** Transport
   retry remains the only retry loop.
6. **A failed provider cannot stop another provider.** Already true; scheduled
   per-provider jobs strengthen it.
7. **The scheduler can be fully disabled.** Disabled means zero scheduled jobs
   and no scheduler thread. It does **not** disable instance liveness or
   manual-job ownership tracking.
8. **Three authority rows, two protocols, never mixed.** A scheduled job write
   requires the scheduler leader lease (`scheduler` row) **and** the creating
   instance's liveness lease (`instance:<id>` row), plus the job's recorded
   `scheduler_epoch` and `owner_epoch`. A manual job write requires the
   liveness lease and `owner_epoch` only. No manual write reads the `scheduler`
   row, and no scheduler state is required for a manual job to complete.
   Losing either scheduled authority stops every scheduled write.
9. **Ownership is proven in the write.** Every job-state write repeats its full
   guard set and binds `owner_kind`, `owner_id`, `owner_epoch`, and (for
   scheduled jobs) `scheduler_epoch` on the job row. A stored epoch alone has
   no effect.
10. **No cross-instance or cross-term job writes.** A normal write can target
    only a job whose kind, owner, and recorded epochs match the writer's live
    fences. A current leader cannot write an old-term job, and a re-acquired
    instance cannot write an old-epoch job. Recovery is the only cross-owner
    writer, and it uses evidence rules plus a compare-and-swap instead of a
    fence guard.
11. **Atomic schedule decisions.** Leader validation, scheduled job creation,
    and `next_due_at` advancement commit in one transaction or not at all.
12. **Recovery requires proof that the owner cannot write.** For a manual job
    the liveness authority must be absent, expired, or at a different version.
    For a scheduled job either the liveness authority or the job's leadership
    term must be unusable, because both are required for a scheduled write.
    The job heartbeat must also be stale. A second process starting is not
    evidence of death, and a live, matching guard authority always blocks
    recovery.
13. **Restart never catches up.** Missed occurrences are skipped; the next
    aligned occurrence is scheduled.
14. **No unproven collision avoidance.** Startup computes the full schedule and
    rejects any phase/jitter combination that is not proven to preserve a
    positive separation of at least one tick. The default jitter is zero.
15. **Shutdown preserves fencing.** No new ticks are started, both leases stay
    valid through the drain, the abandon uses both scheduled guards (or the
    liveness guard for a manual job), the wait is bounded by a grace shorter
    than both lease TTLs, and instance liveness is released last.
16. **Every scheduled decision is observable** through job rows and the operator
    status response without reading application logs.
17. **Abandonment is cleanup, never progress.** A self-abandon after leadership
    loss is permitted only when the job's leadership term is provably over and
    the process still holds its liveness epoch. It may only mark the job
    `interrupted`; it may not write success, provider results, backoff, or due
    times.
18. **Recovery is authorized by evidence, not ownership.** A recovering process
    never presents a fence and never adopts the job.
19. **Retention deletes only what its deletion predicate proves.** The `DELETE`
    rechecks every selection rule, including the audit-reference guard. Manual
    jobs and audit rows are never deleted.
20. **A marked job is fenced, not stopped.** After abandonment or recovery the
    executor worker may still be running. It cannot write job or scheduler
    state, and no shared client is closed underneath it.
21. **Every process sweeps recovery on a fixed interval.** The sweep is bounded,
    evidence-based, and idempotent; it does not depend on a restart, on
    leadership, or on scheduler enablement.

## 4. Recommended scheduler architecture

### 4.1 Decision

Adopt a **lease-guarded, in-process, tick-based scheduler** that submits
per-provider jobs through a transactional `RefreshService.start_scheduled(...)`.
Process liveness is a **separate, unconditional** component.

```
┌──────────────────────────── backend process ────────────────────────────┐
│                                                                          │
│  FastAPI lifespan (main.py:117)                                          │
│    ├─ LivenessHeartbeat.start()      ── ALWAYS, scheduler or not ──┐    │
│    ├─ RecoverySweeper.start()        ── ALWAYS (startup + periodic) │    │
│    ├─ IngestionScheduler.start()     ── only when enabled ──────┐   │    │
│    └─ ...                                                        │   │    │
│                                                                  │   │    │
│  LivenessHeartbeat thread (daemon, always)                       │   │    │
│    every 30 s: renew instance:<id> lease                         │   │    │
│    writes only scheduler_leases; never refresh_jobs / provider state    │
│                                                                  ▼   │    │
│  RecoverySweeper thread (daemon, always)                             │    │
│    every max(60 s, 2 × heartbeat):                                   │    │
│      evidence predicate + updated_at CAS per orphaned active job     │    │
│      never adopts a job, never writes scheduler state                │    │
│                                                                      │    │
│  IngestionScheduler thread (daemon, only when enabled)               │    │
│    RUNNING: every tick (30 s):                                       │    │
│      1. leader CAS AND liveness CAS (both rowcount 1)                │    │
│      2. reload enabled providers and due times                       │    │
│      3. for each due provider, ONE transaction:                      │    │
│           leader CAS → liveness CAS → insert scheduled job →         │    │
│           advance next_due_at                                        │    │
│         then submit the committed job to the executor                │    │
│      4. skip if busy; no cooldown for scheduled work                 │    │
│      5. apply backoff on deterministic failures (both guards)        │    │
│      6. hourly batched retention of old scheduled jobs               │    │
│    DRAINING (shutdown): no new jobs, keep renewing both leases       │    │
│    LEADERSHIP_LOST: no progress writes; self-abandon under the       │    │
│      liveness guard plus the "term over" predicate                   │    │
│                                                                      │    │
│  RefreshService                                                      │    │
│    └─ ThreadPoolExecutor(max_workers=1) → IngestionService.run(...)  │    │
│       manual job writes: liveness CAS + kind/owner/owner_epoch       │    │
│       scheduled job writes: leader CAS + liveness CAS + both epochs  │    │
│                                                                          │
└──────────────────────────────────────────────────────────────────────────┘
             │ conditional UPDATE / INSERT
             ▼
      PostgreSQL or SQLite
      scheduler_leases · scheduler_provider_state · refresh_jobs
```

### 4.2 Why an in-process scheduler

- The work is "start a job every N minutes", not a distributed workflow.
- It reuses `RefreshService` exactly as the operator path does, including
  single-flight, provider progress, error sanitization, and counters.
- It introduces **no new runtime dependency**. APScheduler would add a library
  with its own job store, misfire policy, and executor abstraction — three new
  concepts to reconcile with the existing one-worker executor and DB
  single-flight. That is not justified by minute-level cadence.
- It is testable with the existing fake clock and recording executor patterns
  (`backend/tests/test_refresh_phase1c2.py:56,67`).

### 4.3 Why not the alternatives

| Alternative | Verdict |
| --- | --- |
| Call `POST /api/v1/ingestion/refresh` from a timer inside the process | **Rejected.** It self-authenticates over loopback, requires storing or minting an operator token, adds HTTP latency and rate-limit coupling, and turns an internal action into a network action. |
| Add an unauthenticated `/internal/refresh` route | **Rejected.** Violates the Phase 3A.2 security boundary and creates a public trigger. |
| External cron / platform cron calling the public endpoint | **Fallback only.** It can work with a dedicated machine credential, but that is a second authentication mechanism and a second deployment unit. Use it only if the platform cannot keep a process alive (Section 13). |
| Spawn the Phase 1B CLI from the server | **Rejected.** It bypasses the job store and audit model and creates a second ingestion path with different semantics. |
| A durable queue / Celery / RQ | **Out of scope.** No observed need for sub-minute scheduling, fan-out, or multi-step workflows. The modular-monolith rule applies. |

### 4.4 Required service and lifecycle changes

These are design targets for the implementation phase, not applied here:

1. `RefreshJobStore.create(..., trigger: str, owner_kind:
   Literal["manual", "scheduled"], owner_id: str, owner_epoch: int,
   scheduler_epoch: int | None)` — remove the hardcoded `trigger` at
   `refresh.py:284` and stamp both epochs. Manual creation passes
   `scheduler_epoch=None`.
2. Split job creation into `_create_in_session(session, ...)` plus two public
   wrappers: `create_manual(...)` (liveness guard only) and `create_scheduled
   (...)` (leader guard **and** liveness guard), so the scheduler can commit
   both guards, job insertion, and due-time advancement in one outer
   transaction (`refresh.py:294-330`).
3. `RefreshService.start_scheduled(provider_id, *, next_due_at)` — performs the
   dual-guarded transaction, then submits to the executor. Returns `started`,
   `busy`, `not_leader`, `not_alive`, or `disabled` instead of raising for
   expected conditions.
4. `RefreshService` accepts `instance_id`, a `LivenessLease` handle, a
   `LeaseStore`, and a `max_lease_ttl`; `start()` uses only the liveness guard
   and records `owner_kind='manual'`, `owner_id`, the current liveness epoch,
   and `scheduler_epoch=None`.
5. Replace `RefreshJobStore._update` (`refresh.py:663-684`) with guarded
   variants. A `JobFence` value object carries `{kind, owner_id, owner_epoch,
   scheduler_epoch}` and selects the guard set:
   - manual → renew CAS on `instance:<owner_id>` only;
   - scheduled → renew CAS on `scheduler` **and** on `instance:<owner_id>`.
   Both variants additionally require `refresh_jobs.owner_kind = :kind`,
   `owner_id = :owner_id`, `owner_epoch = :epoch`,
   `scheduler_epoch = :scheduler_epoch` (scheduled) or
   `scheduler_epoch IS NULL` (manual), `active_key = 'global'`, the expected
   status, and `updated_at = :observed_updated_at` (for read-modify-write
   operations). The manual variant never reads the `scheduler` row. The result
   distinguishes `applied`, `fence_lost`, `not_found`, and `storage_error`; the
   worker stops the provider loop on `fence_lost`.
6. A new `LivenessHeartbeat` component started unconditionally in the lifespan.
   It owns the `instance:<id>` row and exposes the current epoch to the
   service. It also provides a self-re-acquire path for an expired own row.
7. A new `RecoverySweeper` component started unconditionally. It runs the same
   evidence-based recovery as startup, once at boot and then every
   `max(60 s, 2 × liveness heartbeat)`. It never adopts a job and never writes
   scheduler state.
8. `IngestionScheduler` runs a `RUNNING → DRAINING → STOPPED` state machine plus
   a `LEADERSHIP_LOST` transient. DRAINING stops new job creation but keeps
   renewing both leases. LEADERSHIP_LOST performs at most one cleanup write:
   the self-abandon described in Section 6.6.
9. `RefreshService.begin_shutdown()` and `RefreshService.close(grace_seconds)` —
   `begin_shutdown()` rejects new manual work with a safe error and no job row;
   `close()` then waits up to the grace on a completion event and returns
   `idle`, `finished`, or `grace_expired`, and exposes `worker_idle` so the
   lifespan can decide whether the HTTP client may be closed. It must not call
   `ThreadPoolExecutor.shutdown(wait=True)` without a bound
   (`refresh.py:809-811`).
10. `RefreshService.abandon_active(reason)` — the conditional interrupt used
    when the grace expires. It uses both guards for a scheduled job and the
    liveness guard for a manual job, and returns `abandoned`, `already_terminal`,
    or `fence_lost`.
11. `RefreshStatusData` gains additive `scheduler`, `liveness`, and `recovery`
    objects (Section 9.4).
12. `Settings` gains the fields in Section 10.
13. `create_app(settings, *, liveness=None, sweeper=None, scheduler=None)` gains
    injectable components so tests do not start real threads. The current
    signature takes only `settings` (`main.py:114`); this is an intentional,
    bounded change.
14. The lifespan closes `app.state.ingestion_http_client` only when the refresh
    worker is idle; otherwise it logs and defers to process exit
    (`main.py:189-193`).

`RefreshRequest`, the four HTTP routes, authentication, and rate limiting are
unchanged.

## 5. Provider cadence, phase alignment, and restart behavior

### 5.1 Recommended intervals

| Provider | Declared expected interval | Recommended schedule | Requests/hour | Rationale |
| --- | --- | ---: | ---: | --- |
| USGS | 1 min (`usgs.py:80`) | **10 min** | 6 | The feed updates continuously, but the product reads a public event map, not an early-warning system. 10 minutes keeps source health `current` (stale threshold 60 min) at 1/10th of the declared rate. |
| GDACS | 6 min (`gdacs.py:179`) | **15 min** | 4 | A 15-minute cadence is still well inside the 60-minute stale threshold. It reduces the repetition of a currently deterministic parse failure without hiding it. |
| NASA EONET | not declared (`eonet.py:153`) | **30 min** | 2 | With no declared interval the source default stale threshold is 1440 min (`freshness.py:15`), so 30 minutes is conservative and responsive. |

Total: **12 provider requests per hour, 288 per day** in the steady state,
before transport retries.

### 5.2 Complete schedule and minimum separation (recalculated)

A phase offset is a minute inside the provider's own interval, not inside a
30-minute window. The rule is:

```
anchor = floor(unix_minute(now) / interval) * interval
due    = anchor + phase
if due <= now: due += interval
```

Requirements: `0 <= phase < interval`. A pairwise gcd check is **necessary but
not sufficient** for separation; Section 5.3 shows why the full occurrence
calculation is required.

The three intervals have `lcm(10, 15, 30) = 30`, so the complete schedule
repeats every 30 minutes. With the requested phases:

| Provider | Interval | Phase | Occurrences in `[0, 30)` |
| --- | ---: | ---: | --- |
| USGS | 10 min | **0** | 0, 10, 20 |
| GDACS | 15 min | **3** | 3, 18 |
| EONET | 30 min | **11** | 11 |

Sorted timeline, with the circular gap to the preceding occurrence:

| Minute | Provider | Gap since previous |
| ---: | --- | ---: |
| 0 | USGS | 10 (from USGS at 20 of the previous cycle) |
| 3 | GDACS | 3 |
| 10 | USGS | 7 |
| 11 | EONET | **1** |
| 18 | GDACS | 7 |
| 20 | USGS | 2 |
| 30 (= 0 next cycle) | USGS | 10 |

The six gaps are `3, 7, 1, 7, 2, 10`; they sum to 30. The **minimum circular
separation between any two occurrences is 1 minute**, between USGS at `:10` and
EONET at `:11`.

Pairwise minimum circular distances:

| | USGS | GDACS | EONET |
| --- | ---: | ---: | ---: |
| **USGS** | 10 | 2 | 1 |
| **GDACS** | 2 | 15 | 7 |
| **EONET** | 1 | 7 | 30 |

The diagonal is the same-provider spacing. No two occurrences are simultaneous,
but a one-minute gap is not a meaningful collision margin: a single slow provider
run can make the next occurrence wait for the following interval.

**Why the gap cannot exceed 2 minutes.** Every USGS occurrence is congruent to
`0 (mod 5)` because 10 is a multiple of 5. Every GDACS occurrence is congruent
to `3 (mod 5)` because 15 is a multiple of 5. The circular distance between two
distinct residues modulo 5 is at most 2. Therefore, for **any** phases, the
minimum USGS–GDACS separation is at most 2 minutes, and the global minimum for
this interval set is at most 2. The phases 0 and 3 already attain that bound
(`:18` GDACS to `:20` USGS). EONET at `:11` is what reduces the global minimum
to 1.

EONET could be moved to `:25` to restore the 2-minute bound: the occurrences
become `0 U, 3 G, 10 U, 18 G, 20 U, 25 E` with gaps `3, 7, 8, 2, 5, 5`. That is
the maximum separation this interval set can achieve. It is a robustness
improvement, not a correctness requirement, because jitter is disabled by
default.

The earlier draft's "USGS at minute 0 and 30" was a 30-minute-window example,
not a 10-minute phase and not a complete set of USGS occurrences. The
revision-2 sentence "the phase gaps above are at least 3 minutes" was also
wrong: it compared phase offsets instead of adjacent occurrences. This table
supersedes both.

### 5.3 Jitter mathematics and verdict

Jitter must be treated as a scheduling-safety parameter, not as cosmetic
randomization. The design adopts **delay-only jitter**:

```
J_i = interval_i * jitter_percent / 100          (minutes)
delta_i ~ Uniform[0, J_i]                        (delay only)
due_i' = due_i + delta_i
```

Properties:

- Jitter is applied **once per occurrence** and persisted in
  `scheduler_provider_state.next_due_at`. It is not recomputed every tick.
- A jittered occurrence is never earlier than `now + 5 s`.
- Jitter never applies to `backoff_until`; backoff is exact.
- Delay-only is chosen because symmetric or advance-only jitter consumes the
  gap from both sides and is strictly worse for collision avoidance.

At **10%**, the offsets are `J_USGS = 1.0`, `J_GDACS = 1.5`, `J_EONET = 3.0`
minutes. Collision constraints for the phases in Section 5.2:

| Model | Constraint for a pair with gap `g` | Binding pair at 10% | Verdict |
| --- | --- | --- | --- |
| Symmetric `[-J, +J]` | `J_a + J_b < g` | USGS–EONET: `1.0 + 3.0 = 4.0 > 1`; USGS–GDACS: `2.5 > 2` | **Unsafe** |
| Delay-only `[0, +J]` | `J_a < g` for every adjacent `a → b` | USGS `:10` → EONET `:11`: `1.0` is not `< 1` | **Unsafe** (boundary, no strict separation) |
| Advance-only `[-J, 0]` | `J_b < g` for every adjacent `a → b` | EONET `:11` → USGS `:10`: `3.0 > 1` | **Unsafe** |

Ten percent jitter is therefore **not safe** for the requested phases in any of
the three models. The delay-only model is the closest, and it still lands
exactly on the one-minute gap, which leaves zero margin and can also place two
due times inside the same 30-second tick.

Maximum safe single percentage, assuming one percentage applies to all
providers:

| Model | Binding constraint | Maximum safe `jitter_percent` |
| --- | --- | ---: |
| Symmetric | USGS + EONET `< 1 min` (`40p < 1`) | `< 2.5%` |
| Delay-only, no tick margin | USGS `< 1 min` (`10p < 1`) | `< 10%` |
| Delay-only, one-tick margin (30 s) | USGS `+ 0.5 < 1 min` (`10p < 0.5`) | `< 5%` |
| Advance-only | EONET `< 1 min` (`30p < 1`) | `< 3.33%` |

**Decision: `RESQNET_SCHEDULER_JITTER_PERCENT` defaults to `0`.** Zero jitter is
the only setting that is unconditionally safe for the requested phases. Jitter
provides no operational benefit here: one process issues the requests, so there
is no thundering herd to spread.

If jitter is later required, the only mathematically bounded alternatives are:

1. **Keep phases 0/3/11 and use delay-only jitter below 5%** (for example 4%),
   which preserves at least one tick of separation.
2. **Move EONET to phase 25 and use delay-only jitter below 10%** (for example
   9%), which reaches the 2-minute maximum separation for these intervals. A
   symmetric 10% setting is still unsafe even with phase 25; the symmetric bound
   there is `< 8%`.

Per-provider caps are possible (GDACS could tolerate more than USGS), but a
single global percentage plus the validator is simpler and less error-prone.
Neighbor-clamped jitter (clamping each occurrence inside its nominal gap) was
considered and rejected: for USGS at `:10` it permits only about ±15 seconds,
which is not worth the added scheduling complexity.

**Startup validation algorithm** (pure function, tested offline):

1. Build the occurrence set over `L = lcm(intervals)`.
2. Sort the occurrences and compute the circular gap between each adjacent pair.
3. Compute `J_i = interval_i * pct / 100`.
4. For delay-only jitter, require `J_a + tick_margin < gap(a, b)` for every
   adjacent pair `a → b`, where `tick_margin = tick_seconds / 60`.
5. If any constraint fails, reject startup with an error naming the pair, the
   gap, the computed jitter, and the maximum allowed percentage.

With phases 0/3/11 and a 30-second tick, step 4 rejects any `pct >= 5%`, so the
old default of 10% would fail startup. That is the intended outcome. The
validator is the authority; documentation must not claim safety that the
calculation does not prove.

### 5.4 Restart behavior: skip, do not catch up

On startup, each provider is re-phased **after** the leader lease is held. A
non-leader computes nothing and writes nothing.

| Persisted state | Action |
| --- | --- |
| `backoff_until > now` | `next_due_at = max(backoff_until, next_occurrence(now + startup_delay, interval, phase))` |
| `next_due_at > now` and within one interval | Keep the persisted value (and its persisted jitter, if any) |
| `next_due_at <= now` | **Skip every missed occurrence.** `next_due_at = next_occurrence(now + startup_delay, interval, phase) + jitter` |
| No previous run (`last_started_at IS NULL`) | `next_due_at = max(next_occurrence(now, interval, phase), now + startup_delay + provider_index × 10 s)` |

`jitter` is zero under the default configuration; the term remains in the
formula so a future approved non-zero setting is handled consistently.

Consequences:

- A process that was down for six hours does not run 36 USGS jobs on boot.
- The worst-case wait after restart is one interval (10–30 minutes), which is
  acceptable for these feeds.
- Backoff survives restart because it is read from
  `scheduler_provider_state.backoff_until`.
- The first tick after a successful leader acquisition may schedule a provider
  whose due time is already valid. With the phases above, that is at most one
  provider at a time because of global single-flight.

### 5.5 Backoff interaction

- Transport failures (`timeout`, `unavailable`, `rate_limited`) do not add a
  second retry layer. The next attempt follows the normal aligned cadence.
- Deterministic failures (`invalid_response`, `unauthorized`, `configuration`)
  increase `consecutive_failures`. After `RESQNET_SCHEDULER_BACKOFF_THRESHOLD`
  consecutive failures, `backoff_until = now + min(interval × 2^(n-threshold),
  backoff_max)`. A success resets the counter and clears `backoff_until`.
- Backoff delays the next due time but never changes the phase grid; when
  backoff expires, the next occurrence is the next aligned slot at or after
  `backoff_until`.
- GDACS currently produces `invalid_response`. With a 15-minute interval, three
  failures, and a 6-hour cap, it settles at roughly one request per six hours
  instead of four per hour, while remaining visible as failed.

### 5.6 Freshness relationship

| Provider | Scheduled cadence | Source stale after | Event stale after |
| --- | ---: | ---: | ---: |
| USGS | 10 min | 60 min | 360 min |
| GDACS | 15 min | 60 min | 360 min |
| EONET | 30 min | 1440 min (no declared interval) | 360 min |

The event-level threshold (360 min) is independent of source cadence and remains
a display rule, not a schedule.

## 6. Concurrency, locking, and enforceable fencing

### 6.1 Layers

| Layer | Protects against | Mechanism |
| --- | --- | --- |
| Scheduler leader lease | Two instances both scheduling | `scheduler_leases` row named `scheduler`, CAS update |
| Scheduled ownership gate | A stale leader, or a leader that lost liveness, writing scheduled provider or job state | Leader CAS **and** liveness CAS plus `owner_kind='scheduled'`, `owner_id`, `owner_epoch`, and `scheduler_epoch` in every scheduled write |
| Instance liveness lease | A live process's jobs being recovered; manual-job ownership; the second half of scheduled authority | `scheduler_leases` row named `instance:<id>`, heartbeat TTL |
| Manual ownership gate | A stale or restarted process writing manual job state | Liveness CAS plus `owner_kind='manual'`, `owner_id`, and `owner_epoch` in every manual write |
| Recovery authority | Two recoverers, or a recovery overwriting a newer job state | Evidence predicates plus `updated_at` compare-and-swap |
| Periodic recovery | An orphaned job holding `active_key` until a restart | `RecoverySweeper` in every process; evidence-based and idempotent |
| Job single-flight | Two jobs (manual or scheduled) running at once | Existing unique `refresh_jobs.active_key='global'` |
| Executor | Intra-process parallelism | Existing `ThreadPoolExecutor(max_workers=1)` |
| Provider state | Re-running a deterministic failure every tick | `scheduler_provider_state.backoff_until`, written under both scheduled guards |

The scheduled and manual gates are deliberately independent in one direction
only: a process that is not the scheduler leader, or that has the scheduler
disabled, can still create and complete manual jobs. The reverse is forbidden: a
process with a stale liveness lease cannot write **any** job, including a
scheduled one, even if it still holds the scheduler lease.

### 6.2 Lease table and version semantics

```sql
CREATE TABLE scheduler_leases (
    name          VARCHAR(64)  PRIMARY KEY,
    owner_id      VARCHAR(64)  NOT NULL,
    acquired_at   TIMESTAMPTZ  NOT NULL,
    heartbeat_at  TIMESTAMPTZ  NOT NULL,
    expires_at    TIMESTAMPTZ  NOT NULL,
    version       INTEGER      NOT NULL DEFAULT 1
);
```

- `owner_id` is the **same** `instance_id` for both rows: the `instance:<id>`
  row uses it directly, and the `scheduler` row records the leader's
  `instance_id`. There is no second process identifier to reconcile.
- `version` increments **only when ownership changes** — on first acquisition,
  on a leader steal, or on an instance self-re-acquisition after expiry.
  Renewals by the same owner do **not** change it. This lets a job keep a stable
  epoch for its lifetime while the owner renews every tick.
- `expires_at = heartbeat_at + ttl`. Default TTL 90 s; heartbeat every 30 s.
- Lease time decisions use the **database clock** (`CURRENT_TIMESTAMP` /
  `now()`), not each process's clock, so instances cannot disagree because of
  host clock skew. SQLite has one host clock; PostgreSQL has the server clock.
  On SQLite, `CURRENT_TIMESTAMP` has one-second precision; comparisons err
  toward "not expired", which delays a steal by less than a second and is safe.
- `TIMESTAMPTZ` values are written only in UTC.

### 6.3 Acquire, renew, and steal protocol

Insert-if-absent (portable on PostgreSQL 9.5+ and SQLite 3.24+):

```sql
INSERT INTO scheduler_leases
       (name, owner_id, acquired_at, heartbeat_at, expires_at, version)
VALUES ('scheduler', :me, :db_now, :db_now, :db_now_plus_ttl, 1)
ON CONFLICT (name) DO NOTHING;
```

Acquire or steal:

```sql
UPDATE scheduler_leases
   SET owner_id     = :me,
       acquired_at  = :db_now,
       heartbeat_at = :db_now,
       expires_at   = :db_now_plus_ttl,
       version      = version + 1
 WHERE name = 'scheduler'
   AND expires_at <= :db_now;

-- rowcount == 1 → this instance now owns the row; read the new version
-- rowcount == 0 → a live owner exists; do not schedule this tick
```

Renew (owner only, version unchanged):

```sql
UPDATE scheduler_leases
   SET heartbeat_at = :db_now,
       expires_at   = :db_now_plus_ttl
 WHERE name       = 'scheduler'
   AND owner_id   = :me
   AND version    = :my_version
   AND expires_at > :db_now;

-- rowcount == 1 → still the owner
-- rowcount == 0 → ownership lost or lease expired; abort the tick
```

On PostgreSQL, `UPDATE ... RETURNING version` can combine the steal and the
version read. On SQLite, the `UPDATE` holds the write lock, so a `SELECT version`
inside the same transaction sees the new value. Either form is acceptable; the
conditional `UPDATE` is the authority.

**Instance lease operations are self-only.** No process ever steals or deletes
another instance's row. A process acquires `instance:<id>` at startup, renews it
from the liveness thread, and may re-acquire its own expired row after a
partition. Re-acquisition increments `version`, which invalidates every job the
process created under the previous epoch:

```sql
-- Self re-acquire after the process's own lease expired.
UPDATE scheduler_leases
   SET heartbeat_at = :db_now,
       expires_at   = :db_now_plus_ttl,
       version      = version + 1
 WHERE name     = 'instance:' || :me
   AND owner_id = :me
   AND expires_at <= :db_now;

-- rowcount == 1 → new epoch; in-flight jobs from the old epoch can no longer
--                 be written by this process and are left to recovery
-- rowcount == 0 → the row is live (already renewed) or does not exist
```

An expired own row is not deleted on re-acquisition; updating it keeps one row
per instance id and preserves the version history that fences old jobs.

### 6.4 Two enforceable fencing protocols over three authority rows

**A stored epoch does not enforce anything by itself.** Fencing is enforced by
requiring the *current* fence owner and epoch as predicates in the same
transaction that performs the write, so a stale writer matches zero rows.

There are two protocols. The job row's `owner_kind` selects which one applies.
`trigger` remains a descriptive label and is not the fence authority, because a
future trigger value must not accidentally inherit the wrong guard.

Scheduled work has **two authorities** because it has two independent failure
modes: the process can stop being the leader while still alive, and it can stop
proving liveness while still believing it is the leader. Requiring both
authorities means a scheduled worker cannot write job state after losing either
one. Revision 3 required only the leader guard, which is the contradiction this
section removes.

#### 6.4.1 Scheduled protocol (dual authority)

Authorities: the `scheduler` row **and** the `instance:<id>` row. Both guards
must succeed in the same transaction. The job predicate binds
`owner_kind='scheduled'`, `owner_id`, `owner_epoch` (recorded liveness epoch),
and `scheduler_epoch` (recorded leadership term).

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
     AND updated_at      = :observed_updated_at; -- read-modify-write only
COMMIT
```

If either guard returns `rowcount = 0`, the transaction rolls back and nothing
is written. The failures are classified separately (`not_leader`, `not_alive`)
for logging and for the scheduler state machine, but both have the same effect:
no scheduled write. This is what enforces "a process with a stale liveness lease
cannot write a scheduled job even if it still holds leadership".

Every write to `scheduler_provider_state` (due time, backoff, `last_started_at`,
`last_finished_at`, `last_outcome`) uses the same two guards in the same
transaction. A stale leader cannot advance a due time, and a leader that has
lost liveness cannot either.

#### 6.4.2 Manual protocol

Authority: the `instance:<id>` row. Guard: renewal CAS that extends the
instance's liveness lease. The job predicate binds `owner_kind='manual'`,
`owner_id`, and the recorded liveness epoch. **The `scheduler` row is not read,
and `RESQNET_SCHEDULER_ENABLED` is not consulted.**

```sql
BEGIN
  -- 1. Manual ownership guard. rowcount must be 1.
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
     AND owner_kind      = 'manual'
     AND owner_id        = :me
     AND owner_epoch     = :job_owner_epoch      -- recorded liveness epoch
     AND scheduler_epoch IS NULL                 -- never set for manual rows
     AND active_key      = 'global'
     AND status          IN (:expected_statuses)
     AND updated_at      = :observed_updated_at; -- read-modify-write only
COMMIT
```

#### 6.4.3 Epoch pairs

There are two epochs on a scheduled job, and they mean different things:

- `owner_epoch` — the instance liveness `version` at creation. Set for **both**
  job kinds. It answers "which incarnation of this process created the job".
- `scheduler_epoch` — the scheduler leader `version` at creation. Set only for
  scheduled jobs; `NULL` for manual and legacy rows. It answers "which
  leadership term created this scheduled job".

The guards present the process's *current* epochs (`:my_sched_epoch` and
`:my_liveness_epoch`). The job predicate presents the *recorded* epochs. In
normal operation they are equal, because renewal does not change `version`.
After a leader steal or a liveness self re-acquire, the current epoch is higher:
that guard still passes, the job predicate matches zero rows, and the old job is
fenced out and left to recovery. A **scheduled** write fails if either recorded
epoch is stale. A **manual** write fails only if `owner_epoch` is stale, because
it has no leadership dependency.

This is why a re-used `RESQNET_INSTANCE_ID` cannot resurrect an orphaned job:
self-re-acquisition increments the liveness `version`, and every job from the
previous incarnation carries the old `owner_epoch`.

#### 6.4.4 Operation matrix

| Operation | Scheduled predicate | Manual predicate |
| --- | --- | --- |
| **Create** | Leader CAS **and** liveness CAS, both rowcount 1; INSERT `trigger='scheduled'`, `owner_kind='scheduled'`, `owner_id=:me`, `owner_epoch=:my_liveness_epoch`, `scheduler_epoch=:my_sched_epoch`, `active_key='global'`, `status='queued'`; UPDATE `next_due_at` in the same transaction | Liveness CAS rowcount 1; INSERT `trigger='manual'`, `owner_kind='manual'`, `owner_id=:me`, `owner_epoch=:my_liveness_epoch`, `scheduler_epoch=NULL`, `active_key='global'`, `status='queued'`; cooldown check in the same transaction |
| **Mark running** | Both CAS; job `id`, kind, owner, `owner_epoch`, `scheduler_epoch`, `active_key='global'`, `status='queued'`, `updated_at` | Liveness CAS; same job predicate with `kind='manual'` and `scheduler_epoch IS NULL` |
| **Provider start** | Both CAS; job predicate, `status='running'` | Liveness CAS; same, `status='running'` |
| **Provider result/failure** | Both CAS; job predicate, `status='running'`, `updated_at=:observed` | Liveness CAS; same, `status='running'`, `updated_at=:observed` |
| **Finish** | Both CAS; job predicate, `status IN ('queued','running')`, `active_key='global'` | Liveness CAS; same |
| **Failure before start** | Both CAS; job predicate, `status='queued'` | Liveness CAS; same |
| **Backoff, due time, `last_*`** | Both CAS; UPDATE `scheduler_provider_state WHERE provider_id=:provider` | Not applicable; a manual write never touches scheduler state |
| **Self-abandon after term loss** | Liveness CAS; job predicate plus `NOT EXISTS` a live `scheduler` row matching the job's `owner_id` and `scheduler_epoch`; terminal-only narrowing (Section 6.6) | Not applicable; manual has no leadership dependency |
| **Shutdown abandon** | Both CAS while DRAINING; if either fails, no write and recovery resolves | Liveness CAS |
| **Recovery** | Evidence predicates + `updated_at` CAS. No fence guard, because the owner provably cannot pass its own guard set | Same, but only the liveness evidence applies |
| **Ownership loss** | Stop before the next provider and before the next write; do not call `finish`; self-abandon if liveness is still held, otherwise leave the job to the sweeper | Stop; re-acquire liveness for future jobs; the old-epoch job is left to the sweeper |

Rules common to both protocols:

- Every guard and the mutation are in the **same transaction**. If any required
  rowcount is 0, the transaction rolls back and nothing is written.
- Every job mutation includes `owner_kind`, `owner_id`, `owner_epoch`,
  `scheduler_epoch` (or `IS NULL` for manual), and `active_key='global'`.
  `active_key` remains the final single-flight guard even if all lease logic is
  wrong.
- Read-modify-write operations (`providers` JSON updates, `finish`, recovery)
  include `updated_at=:observed_updated_at`. This prevents a stale read from
  overwriting a newer state and makes recovery and finish mutually exclusive.
- If the configured isolation level raises a serialization failure, the
  transaction rolls back and is treated as ownership loss, not retried while
  assuming ownership. The application uses PostgreSQL `READ COMMITTED`; the
  conditional `UPDATE` re-evaluates the predicate under the row lock after a
  concurrent commit, so a stale owner sees `rowcount = 0`.
- `scheduler_provider_state.last_lease_version` records the leadership term that
  wrote the row for diagnosis. It is not the enforcement mechanism.
- A process that is not the leader can still write **manual** jobs. A process
  whose liveness lease is stale cannot write **any** job, even if it still holds
  the scheduler lease.

#### 6.4.5 Lease-disagreement matrix

This is the matrix revision 3 lacked. "Live, mine" means the row exists, its
`owner_id` is this instance, it has not expired, and its `version` equals the
epoch this process currently holds. The last two columns describe an existing
job created by this process before the disagreement appeared.

| `scheduler` row | `instance:<id>` row | Scheduled write | Manual write | Existing scheduled job | Required action |
| --- | --- | --- | --- | --- | --- |
| Live, mine | Live, mine | Allowed (normal) | Allowed | Written normally; both recorded epochs match | None |
| Live, mine | Live, mine at a **newer** version (self re-acquired) | Guards pass; job predicate fails `owner_epoch` | Same | Fenced by `owner_epoch`; no write or `finish` | New jobs are fine; the old job is recovered by the sweeper |
| Live, mine | Absent or expired | **Denied** by the liveness guard | **Denied** | No further writes; recoverable after heartbeat grace via the liveness half | Stop scheduling; attempt liveness re-acquire; old job recovered |
| Live, mine at a **newer** version (leadership re-acquired after a loss) | Live, mine | Guards pass; job predicate fails `scheduler_epoch` | Allowed | Fenced by `scheduler_epoch`; no write or `finish` | Self-abandon the old job (term over); new jobs are fine |
| Live, **other** owner or other term | Live, mine | **Denied** by the leader guard | Allowed | Fenced; recoverable after heartbeat grace via the leader half | Self-abandon under the cleanup guard, then continue manual work normally |
| Absent or expired | Live, mine | **Denied** (leader CAS 0; acquire/steal first) | Allowed | After a steal, the job's `scheduler_epoch` is stale; fenced | Acquire leadership, self-abandon the old job, schedule new work |
| Live, other | Absent or expired | **Denied** by both guards | **Denied** | Recoverable after heartbeat grace via either half | Attempt liveness re-acquire only; no job writes |
| Absent or expired | Absent or expired | **Denied** | **Denied** | Recoverable after heartbeat grace | No writes; recovery cleans up |

Two properties follow, and they are the ones the acceptance tests must prove:

1. **No row in the matrix lets a scheduled write pass without both authorities
   live and matching.** There is no "leader-only" success case.
2. **The manual column is `Allowed` whenever liveness is live and matching,
   regardless of the scheduler row.** Manual work never depends on leadership or
   on scheduler enablement.

### 6.5 Atomicity of job creation

**Scheduled creation** combines both guards, the job insert, and the due advance
in one transaction:

```
BEGIN
  leader CAS   (owner=:me, version=:my_sched_epoch, live)   -- rowcount 1
  liveness CAS (owner=:me, version=:my_liveness_epoch, live) -- rowcount 1
  INSERT refresh_jobs
         (trigger='scheduled', owner_kind='scheduled',
          owner_id=:me, owner_epoch=:my_liveness_epoch,
          scheduler_epoch=:my_sched_epoch,
          active_key='global', status='queued', ...)
  UPDATE scheduler_provider_state
     SET next_due_at = :next_due,
         last_started_at = :db_now,
         last_lease_version = :my_sched_epoch,
         updated_at = :db_now
   WHERE provider_id = :provider
COMMIT
```

**Manual creation** combines the liveness guard, the single-flight check, the
cooldown check, and the job insert. It does not touch scheduler state:

```
BEGIN
  liveness renew-or-reacquire CAS                         -- rowcount 1
  SELECT active job WHERE active_key='global'             -- if present: conflict
  SELECT latest cooldown                                  -- if active: cooldown error
  INSERT refresh_jobs
         (trigger='manual', owner_kind='manual',
          owner_id=:me, owner_epoch=:current_liveness_epoch,
          scheduler_epoch=NULL,
          active_key='global', status='queued', ...)
  INSERT requested audit row (actor required)
COMMIT
```

Then, and only after a successful commit, submit the job to the executor.

Failure outcomes:

| Failure | Result |
| --- | --- |
| Guard CAS 0 rows | Roll back everything; no job and no due change. Scheduled: `not_leader` if the leader guard failed, `not_alive` if the liveness guard failed. Manual: ownership unavailable; return a safe 503 rather than a half-created job |
| `active_key` unique violation (manual or scheduled job active) | Roll back everything; treat as `busy`; retry next tick (scheduled) or return 409 (manual); due time unchanged |
| Cooldown active (manual only) | Roll back; return 429 with retry-after; no job row |
| Any other database error | Roll back; log; retry next tick or return the existing safe storage error |
| Commit succeeds but executor submit fails | Job exists and is `queued`; call `fail_unstarted` with the same fence (existing behavior). Scheduled `next_due_at` stays advanced so the scheduler does not hot-loop. The failed job is visible. |
| Process crashes between commit and submit | Job remains `queued` with kind, owner, `owner_epoch`, and `scheduler_epoch`; recovery marks it `interrupted` after the owner's applicable evidence and heartbeat are stale |

This atomicity is why `RefreshJobStore.create` must be refactored to accept an
outer session (F-3A6-16). A scheduler that committed the job first and advanced
the due time second could create a job without advancing (hot loop) or advance
without creating (silent skip). A manual path that performed the liveness guard
outside the insert transaction could create a job it cannot subsequently write.

### 6.6 Stale leader and stale owner behavior

A **scheduler leader** is stale as soon as **either** authority is unusable:
its leader CAS fails, or its liveness CAS fails. It must not:

- start another scheduled job,
- advance `next_due_at`,
- apply or clear backoff,
- update `last_started_at`, `last_finished_at`, or `last_outcome`,
- write scheduled provider progress or finish a scheduled job.

It detects loss at the next guarded transaction: either guard returns
`rowcount = 0`. The two failures are handled differently because the process
still has different capabilities:

**Case A — leadership lost, liveness still held.** The process can no longer
write scheduled progress, but it still holds its liveness authority. It logs
`scheduler.ownership_lost`, stops scheduling, and performs at most one
**self-abandon** so the job does not hold `active_key` until a sweep:

```sql
BEGIN
  -- Liveness guard. rowcount must be 1.
  UPDATE scheduler_leases
     SET heartbeat_at = :db_now,
         expires_at   = :db_now_plus_liveness_ttl
   WHERE name     = 'instance:' || :me
     AND owner_id = :me
     AND version  = :my_liveness_epoch
     AND expires_at > :db_now;

  -- Cleanup transition. rowcount may be 0; that is not an error.
  UPDATE refresh_jobs
     SET status          = 'interrupted',
         active_key      = NULL,
         providers       = :providers,      -- pending/running -> failed only
         totals          = :totals,
         finished_at     = :db_now,
         heartbeat_at    = :db_now,
         updated_at      = :db_now,
         error_category  = 'unknown',
         error_detail    = 'refresh job abandoned after scheduler leadership loss'
   WHERE id              = :job_id
     AND owner_kind      = 'scheduled'
     AND owner_id        = :me
     AND owner_epoch     = :job_owner_epoch
     AND scheduler_epoch = :job_scheduler_epoch
     AND active_key      = 'global'
     AND status          IN ('queued','running')
     AND updated_at      = :observed_updated_at
     AND NOT EXISTS (                       -- the job's term is provably over
           SELECT 1 FROM scheduler_leases s
            WHERE s.name     = 'scheduler'
              AND s.owner_id = :me
              AND s.version  = :job_scheduler_epoch
              AND s.expires_at > :db_now
         );
COMMIT
```

The `NOT EXISTS` clause is the enforceable part: self-abandon is permitted only
when the leadership term that created the job is provably over. While that term
is live, the process must `finish` normally, not abandon. The liveness guard is
the second enforceable part: a process that has also lost liveness cannot run
this transition at all and writes nothing.

The transition may only mark the job `interrupted` and clear `active_key`. It
**never** writes success, provider results from the aborted run, backoff, or
`next_due_at`. If `rowcount = 0`, another writer (normal finish, recovery, or a
previous self-abandon) already resolved the job; the process commits nothing and
continues in `LEADERSHIP_LOST` without more writes.

**Case B — liveness lost, leadership still held.** The process cannot write any
job or scheduler state, including a self-abandon, because the liveness guard
fails. It logs `liveness.lost`, stops all writes, and attempts to re-acquire its
own liveness row, which increments the epoch. Its old jobs keep the old
`owner_epoch` and can never be written by this incarnation. The periodic
`RecoverySweeper` resolves them once the heartbeat is stale, using the liveness
half of the evidence rule. The process must not delete its own liveness row to
"reset" it, because that would discard the version history that fences the old
jobs.

A **manual job owner** has a single-authority failure mode. It loses ownership
when:

1. Its liveness renewal CAS returns `rowcount = 0` because the instance lease
   expired, or
2. The job row no longer matches `owner_kind='manual'`, `owner_id`, the recorded
   `owner_epoch`, `scheduler_epoch IS NULL`, `active_key='global'`, or the
   expected status.

It then stops before the next provider, writes no further job state, and does
not call `finish`. The job is left for the sweeper. The process attempts to
re-acquire its own liveness row for **future** jobs, which increments the epoch;
the orphaned job keeps its old epoch and cannot be adopted. Losing the scheduler
leader lease has no effect on a manual job.

### 6.7 Lease expiry during an in-flight provider job

This is the most important stale-leader case.

1. The scheduler thread renews the leader lease every tick, independently of
   the worker thread. A normal provider run does not block renewal. During a
   graceful shutdown the thread stays in `DRAINING` and keeps renewing.
2. If the process is frozen, partitioned from the database, or the scheduler
   thread dies, the lease expires.
3. Another instance steals the lease with a higher `version` and becomes the
   leader.
4. The old job still holds `active_key='global'`, so the new leader **cannot
   start a replacement job**; its insert fails the unique constraint and rolls
   back.
5. The `RecoverySweeper` recovers the old job only after the owner provably
   cannot pass its full scheduled guard **and** the job heartbeat is stale. For
   a scheduled job that proof is either unusable authority: the liveness row is
   absent/expired/mismatched, **or** the job's leadership term is over. A
   scheduled job that still passes both guards refreshes its heartbeat on each
   state write and is never recovered. A scheduled job that has lost either
   guard has no write path left, so its heartbeat necessarily stops advancing;
   the grace is what prevents a single missed write from being mistaken for
   death.
6. When the old process resumes and tries to record a provider result, its
   scheduled guard fails on the lost authority; it writes nothing. If it still
   holds liveness, it self-abandons under Section 6.6; otherwise the sweeper
   marks the job `interrupted`, preserving providers that had already reached a
   terminal state.
7. The manual variant uses the instance lease only: if the process's liveness
   lease expires and it re-acquires with a new epoch, its old job's writes fail
   the epoch predicate. The job is recovered after heartbeat staleness. A manual
   job is **not** affected by the scheduler lease changing hands.
8. Residual: the old process may still finish persisting the batch it fetched
   before losing ownership, because `IngestionService` writes events in its own
   transactions. Those writes are idempotent upserts keyed by
   `(source_id, external_event_id)` (`service.py:280-310`), so they cannot
   create duplicate rows. They can update a record with a still-valid snapshot.
   This is accepted for the first implementation; Section 14 records the
   stronger alternative.

### 6.8 Manual versus scheduled interaction

| Situation | Manual request | Scheduled tick |
| --- | --- | --- |
| Nothing active | Creates a job; 202 | Creates a job for each due provider, one at a time |
| Manual job active | 409 (`RefreshConflictError`) | **Skip**; leave `next_due_at` unchanged, retry next tick |
| Scheduled job active | 409 | Skip; the provider is already running or just ran |
| Cooldown active (manual) | 429 with retry-after | **Ignore**; scheduled runs do not honor the manual cooldown |
| Scheduler disabled | Unchanged; manual creation and every manual write use only the liveness guard | No thread, no scheduled jobs |
| Leader lease lost | Unchanged; manual works on any instance, leader or not | No job, no state change for the lost term; the in-flight job is self-abandoned or swept |
| Leader live, this instance's liveness stale | Manual creation returns a safe 503 until liveness is re-acquired; an in-flight manual job stops writing and is left to the sweeper | Scheduled writes are denied by the liveness guard even though leadership is still held; no progress, no finish |
| Liveness live, leader lost | Manual is unaffected and keeps writing | Scheduled writes are denied by the leader guard; the job is self-abandoned under the liveness + term-over predicate |
| Scheduler enabled but this instance is not leader | Manual works; the liveness guard is independent | No scheduled job on this instance |

Design rule: **manual work always wins**. The scheduler never queues behind the
operator and never asks the operator to wait. Manual progress never depends on
the scheduler lease, the scheduler thread, or `RESQNET_SCHEDULER_ENABLED`.

Scheduled jobs pass `cooldown_seconds=0` to `finish`. They therefore do not set
`cooldown_until`, and the manual cooldown query — which only considers rows with
a non-null `cooldown_until` (`refresh.py:303-318`) — continues to reflect the
last manual action only.

### 6.9 Race scenarios and expected outcomes

| # | Race | Expected outcome | Invariant exercised |
| --- | --- | --- | --- |
| R1 | Two instances are due to schedule the same provider in the same tick | One wins the lease CAS and commits a job; the other gets `rowcount=0` and writes nothing. Exactly one job row exists. | Lease CAS |
| R2 | Instance B steals the lease while A is fetching a provider | A's next state write fails the leader guard and writes nothing. A still holds liveness, so it self-abandons under the liveness + term-over predicate, clearing `active_key`. If A never runs the self-abandon, the sweeper recovers the job after heartbeat grace. B cannot start a replacement while `active_key` is set. | Dual authority + cleanup guard |
| R3 | Lease expires while the scheduler thread is paused, then A resumes between fetch and result recording | A's result transaction fails the leader guard; no provider result is written by A. If A still holds liveness it self-abandons; if liveness also expired it writes nothing and the sweeper recovers after heartbeat staleness. | Stale leader cannot write |
| R4 | Manual and scheduled creation race with an empty active slot | Exactly one inserts `active_key='global'`; the loser rolls back with no due-time change (scheduled) or receives 409 (manual). | Single-flight + atomicity |
| R5 | Stale leader attempts a backoff update after B becomes leader | CAS matches zero rows; no backoff write. B's state is authoritative. | Fencing in the write |
| R6 | Two instances run recovery on the same dead job | Both read it; one conditional `UPDATE ... AND updated_at=:observed` wins; the other gets `rowcount=0` and skips the audit. Exactly one outcome audit row. | Idempotent recovery |
| R7 | B starts while A is running a live scheduled job | If A's liveness **and** its leadership term are both live and matching, B's recovery skips the job, and B cannot schedule while A holds `active_key`. If either authority is unusable, A provably cannot write the job and B recovers it after the heartbeat grace. | Live, matching authorities prevent recovery |
| R8 | A crashes; B starts within the lease TTL | B waits for A's lease to expire, then steals it, then recovers after the heartbeat grace. Manual refresh is blocked by `active_key` for at most TTL + grace. | Bounded failover |
| R9 | Rolling upgrade: an old-code instance runs a job with `owner_id = NULL` | Recovery uses the legacy heartbeat grace, not immediate interruption. The job is recovered only after its heartbeat is stale. | Legacy-safe recovery |
| R10 | Host clocks disagree | Lease expiry is decided by database time; job timestamps use UTC app time only for display. No instance steals early because of its own clock. | DB-clock leases |
| R11 | The process commits the job, then dies before executor submit | Job is `queued`; after lease/heartbeat staleness it becomes `interrupted`; no provider was called. | Crash-window recovery |
| R12 | A job finishes concurrently with recovery on another instance | If `finish` commits first, `updated_at` changes and recovery's conditional update matches zero rows. If recovery commits first, the job's fence guard fails and `finish` is abandoned. Either way, terminal provider results are preserved, and the job is either terminal or `interrupted`, never both. | Optimistic recovery predicate |
| R13 | A provider run fails deterministically while the lease is still owned | The scheduler records the failure, increments `consecutive_failures`, and may set `backoff_until` in the same CAS-protected transaction. | Backoff durability |
| R14 | The scheduler is disabled while manual jobs run | The liveness thread continues; manual jobs carry kind, owner, and liveness epoch; every manual write uses the liveness guard; recovery protects them exactly as when scheduling is enabled. Zero scheduled jobs exist. | Liveness independence |
| R15 | Instance B is the scheduler leader; instance A receives a manual refresh | A's manual create and all job writes use A's `instance:A` lease and succeed. B's leader lease is never read by A. | Manual/scheduled separation |
| R16 | Instance B attempts `mark_running` or `finish` on A's manual job | B's liveness guard uses `instance:B`, but the job predicate requires `owner_id='A'` and A's epoch. Rowcount is 0; no state or audit change. | No cross-instance writes |
| R17 | A's liveness lease expires during a manual fetch; A re-acquires with epoch V+1 | A's next write presents the job's old epoch V; the liveness row now has V+1, so the guard matches 0 rows. A writes nothing; the sweeper recovers the job after heartbeat staleness. | Manual epoch fencing |
| R18 | A stale scheduled leader tries to write B's scheduled job | The leader guard may pass only if A still owns the scheduler row, and the liveness guard must also pass; the job predicate additionally requires A's recorded `owner_id`, `owner_epoch`, and `scheduler_epoch`. If B created the job under a later term, at least one predicate fails and A matches 0 rows. | Scheduled dual predicate |
| R19 | Scheduler is disabled but a manual job is in flight during shutdown | No leader lease exists; the manual drain uses the liveness lease and can finish or be abandoned under the manual protocol. | Manual shutdown independence |
| R20 | A process holds the live leader lease but its instance liveness lease is stale | **Scheduled writes are denied by the liveness guard**, so no progress or finish is written and job heartbeats stop refreshing. Manual creation and manual writes are also denied until liveness is re-acquired. After the heartbeat grace the sweeper recovers the job via the liveness half of the evidence rule. This is the revision-3 contradiction, now closed. | Dual authority — liveness is mandatory |
| R21 | A process holds live liveness but its leadership term was stolen | Scheduled writes are denied by the leader guard; the process self-abandons the job under the liveness + term-over predicate and continues serving manual refreshes normally. If no self-abandon runs, the sweeper recovers after heartbeat grace. | Dual authority — leadership is mandatory |
| R22 | A self-abandon races a sweeper recovery on the same job | Both updates require `active_key='global'`, an active status, and `updated_at=:observed`; one commits, the other matches 0 rows. Exactly one `interrupted` transition and at most one outcome audit row. | Idempotent cleanup |
| R23 | The executor worker records a provider result after `abandon_active` committed | The job predicate fails (`active_key IS NULL`, terminal status); no job or `scheduler_provider_state` write. Event upserts may still commit idempotently. The HTTP client is not closed underneath the worker. | Abandon fenced; worker not stopped |
| R24 | Retention selects a job, then an audit row is inserted for it, then the `DELETE` runs | The `DELETE` repeats the `NOT EXISTS` predicate; the row no longer qualifies and is preserved. Manual rows and audit rows are never touched. | Deletion rechecks selection |
| R25 | Two `RecoverySweeper` instances sweep the same orphaned job | Both evaluate the evidence predicates; one conditional update commits, the other matches 0 rows. One transition, one audit row. | Concurrent sweeps are idempotent |

### 6.10 Per-provider versus global concurrency

Global single-flight means a due USGS run waits at most one tick while a GDACS
job runs. With 10–15 minute cadences and roughly 10-second runs observed in
Phase 3A.5D, this delay is irrelevant.

Keep global single-flight for the first implementation. A later option is
per-provider active keys (`provider:usgs`) so independent providers can run
concurrently while a manual all-provider job takes a `global` key. That change
would alter single-flight semantics, the status response, and the conflict
matrix, and is **not recommended** until measured latency requires it.

## 7. Instance liveness (independent of the scheduler)

### 7.1 Why it must be separate

Manual jobs need an owner even when automatic scheduling is off. If liveness
were implemented inside the scheduler thread, disabling the scheduler would
disable ownership tracking and make every manual job unrecoverable or
recoverable-on-startup only, which is the current unsafe behavior.

Therefore:

- `LivenessHeartbeat` is started **unconditionally** in the lifespan whenever a
  database is configured.
- `RecoverySweeper` is started **unconditionally** as well. It is the component
  that resolves a job whose owner proved it can no longer pass its own guard
  (Section 6.6 self-abandon) but never executed the cleanup write, and it
  resolves jobs left behind by a crash. Without it, a single-process deployment
  with scheduling disabled would leave an abandoned manual job `running`
  forever, because no peer exists to recover it.
- `IngestionScheduler` is started **only** when
  `RESQNET_SCHEDULER_ENABLED=true`.
- The liveness component writes only its own `instance:<id>` lease. It never
  reads or writes `refresh_jobs`, `scheduler_provider_state`, or provider data.
- The sweeper is the **only** always-on component that may write
  `refresh_jobs`, and only with the recovery predicate in Section 8.2. It never
  writes `scheduler_leases` and never adopts ownership.
- With scheduling disabled, zero scheduled jobs are created. This is a test
  assertion, not a convention.

Keeping the sweeper separate from liveness preserves two properties at once:
liveness stays a narrow, always-correct lease component, and recovery happens
without a restart. Both components are idle-cost: one lease renewal per
heartbeat, one indexed scan per sweep interval.

### 7.2 Startup ordering

1. Database engine exists; migrations have already run in the start command
   (`render.yaml` runs `alembic upgrade head` before Uvicorn).
2. Generate `instance_id` (UUID4, or the validated
   `RESQNET_INSTANCE_ID` override).
3. Start `LivenessHeartbeat` and acquire `instance:<instance_id>`. If the
   database is unavailable, log a warning and retry on the heartbeat interval;
   the API still boots, and refresh endpoints continue to return their safe
   storage errors until the database recovers.
4. Run the first recovery sweep **before** anything can create a job. This
   process has no jobs yet, so it only observes peers' jobs. Running it here,
   and not on the sweeper thread, guarantees recovery completes before the API
   accepts a manual refresh that the global `active_key` would otherwise
   conflict with.
5. Start `RecoverySweeper`'s periodic timer (same interval as Section 4.4
   item 7). The first periodic run is one interval after startup; the boot
   sweep in step 4 has already covered the startup window.
6. Run existing satellite recovery and storage inspection.
7. If scheduling is enabled, construct and start `IngestionScheduler` with the
   startup delay. Its first tick attempts the leader lease.
8. Serve requests.

Starting liveness **before** recovery matters: if recovery takes a long time,
this process is already visibly alive, and its own future jobs will have a
valid owner lease. Starting the boot sweep **before** the scheduler matters:
a scheduled job created at the first tick could otherwise race the sweep's
own `active_key` check and be misdiagnosed as abandoned.

### 7.3 Multiple processes and identity

- Each process has a unique `instance_id`.
- Its liveness record is `name = 'instance:<instance_id>'`, `owner_id` equal to
  the same id.
- Only that process renews the row:
  `WHERE name=:name AND owner_id=:id AND version=:v`.
- Other processes read the row to decide whether an owner is alive. They never
  renew or delete it.
- If `RESQNET_INSTANCE_ID` is set and a live row with that name already exists
  for a different owner, startup fails with a clear configuration error. This
  catches a copied environment variable before it causes duplicate leadership.
- If a row exists for the same id but is expired, startup self-re-acquires it
  with `version = version + 1` (Section 6.3) and continues. This covers a restart
  with a fixed id.
- **The liveness epoch change is the fence.** Any job row created by this
  instance before the expiry carries the old `owner_epoch` and can never be
  written again by this process, even though `RESQNET_INSTANCE_ID` is the same.
  The job is recovered by the normal evidence rules. Re-using an instance id
  therefore never resurrects an orphaned job.
- The current liveness epoch is owned by `LivenessHeartbeat` and read by
  `RefreshService` at job creation time. It is never cached across a re-acquire.
- **A scheduled job carries a second fence.** It also records
  `scheduler_epoch`, the leader `version` at creation. A scheduled write
  requires both rows to still be at those versions (Section 6.4.1). The two
  rows can disagree:
  - **Liveness expired, leadership still held (R20).** The process can still
    pass the leader CAS but not the liveness CAS, so every scheduled write is
    rejected. This is deliberate: an instance that cannot prove it is alive
    must not extend a job whose recovery evidence (Section 8.1) already points
    at it. The process does not try to renew its own liveness inside the job
    write; liveness is renewed only by `LivenessHeartbeat`, and only after a
    successful re-acquire, which bumps `version` and therefore *also* fences
    the job.
  - **Leadership lost, liveness still held (R2).** The process passes the
    liveness CAS but not the leader CAS. It may perform exactly one cleanup
    write, the self-abandon in Section 6.6, because that write proves the term
    is over with `NOT EXISTS` and only narrows an already-unwritable job. It
    may never write success, backoff, or due time.
  - **Both lost.** No write of any kind. The sweeper resolves the job after the
    heartbeat grace using the "either authority unusable" evidence rule.
  - **Leadership lost-and-reacquired by the same process (a new
    `scheduler_epoch`).** The old `scheduler_epoch` remains the job's second
    fence, so the re-acquired process cannot resume the old job. This mirrors
    the liveness rule and prevents an epoch bump from silently adopting
    in-flight work.
- Expired instance rows are harmless. An optional daily cleanup may delete rows
  whose `expires_at` is more than 24 hours old; there are only a handful.

### 7.4 Graceful shutdown ordering

Shutdown is not the reverse of startup, because reverse order would release the
leader lease before the active job drains. A healthy job would then lose its
fencing authority mid-run, its next write would be rejected, and it would be
abandoned and later recovered as `interrupted` — an avoidable failure caused by
the shutdown itself. The correct invariant is:

> **A job that is still allowed to finish during shutdown must keep the same
> fence it started with, for the whole of that window.**

Sequence, in the lifespan's shutdown branch:

1. **Stop new ticks.** Set the scheduler state machine to `DRAINING`. The
   thread wakes, performs no due evaluation, creates no job, and advances no
   `next_due_at`. It **keeps renewing the leader lease** on the tick interval
   during the entire drain window (`refresh.py`-style thread loop, one wake
   event, bounded join ≤ one tick).
2. **Stop accepting manual work.** `RefreshService.begin_shutdown()` causes new
   `start()` calls to raise a safe "server is shutting down" error (503-class,
   no job row). An already-submitted manual job is treated as active work and
   drains under the same rules as a scheduled job.
3. **Wait up to `RESQNET_SHUTDOWN_GRACE_SECONDS`** (default 60) on the
   `RefreshService` completion event. The worker signals completion after the
   last provider and after the guarded `finish` transaction commits.
4. **If the job finishes inside the grace:** the worker performs the normal
   fenced `finish` (leader + liveness guards for scheduled, liveness guard for
   manual) and clears `active_key`. Nothing is abandoned.
5. **If the grace expires:** the lifespan calls `abandon_active(reason)`. That
   is a single guarded transaction:
   - scheduled: the **same dual guard as any scheduled write** — leader CAS on
     `scheduler` with `my_sched_epoch` **and** liveness CAS on
     `instance:<me>` with `my_liveness_epoch`;
   - manual: the liveness CAS only;
   - convert only `pending`/`running` providers to `failed`;
   - set `status='interrupted'`, `active_key=NULL`, `finished_at`, and a
     sanitized `error_detail` (`"refresh job abandoned during server shutdown"`);
   - predicate on `id`, `owner_kind`, `owner_id`, `owner_epoch`,
     `scheduler_epoch` (scheduled), `active_key='global'`, active status, and
     `updated_at=:observed`.
   If the guard or the predicate matches zero rows, the job was already finished
   or already lost ownership; abandon writes nothing and does not retry.

   **Why this is not the Section 6.6 self-abandon.** The Section 6.6 predicate
   includes `NOT EXISTS` a live leader term, because it runs after leadership
   was lost. During a graceful drain this process still holds the leader lease,
   so that predicate would match zero rows and the abandon would be a no-op.
   Here the leader guard is still satisfiable, so the ordinary dual guard is
   the correct authority. Both writes have the same effect on the job —
   terminal status, `active_key` cleared — and neither can produce success,
   backoff, or a due-time advance.
6. **Stop the scheduler thread** if it is still alive (bounded join) and then
   release the `scheduler` leader lease. The release happens **unconditionally,
   but only after** the drain window has closed — either the job finished in
   step 4 or `abandon_active` ran in step 5. The `DELETE` is fenced:
   `DELETE FROM scheduler_leases WHERE name='scheduler' AND owner_id=:me AND
   version=:my_sched_epoch`.
   Releasing here is safe because after step 4 or 5 the job is terminal and
   `active_key` is cleared: every later job write fails the status/`active_key`
   predicate regardless of either lease. The worker itself may still be
   running — see Section 7.4.4 — but it holds no write authority.
7. **Close the ingestion HTTP client only if the worker is idle.** Ask
   `RefreshService.worker_idle` (Section 4.4 item 9).
   - Idle (`idle` or a job that finished inside the grace): close normally.
   - Not idle (grace expired, abandon committed, worker still inside a provider
     call): do **not** close it. Closing a shared `httpx` client under an
     in-flight request can raise or truncate the response inside the worker and
     leaves the outcome indeterminate. Log `refresh.client_close_deferred` with
     the instance id and continue. Process exit reclaims the sockets.
   This is a change from `main.py:189-193`, which closes the client
   unconditionally after `refresh_service.close()`.
8. **Close the satellite provider and release the storage lock** (existing
   order, unchanged).
9. **Release the instance liveness lease last**:
   `DELETE FROM scheduler_leases WHERE name='instance:'||:me AND owner_id=:me
   AND version=:my_liveness_epoch`.
   Releasing it last means peers cannot recover this instance's jobs while it
   may still be writing. Once it is deleted, any remaining job with this
   instance's `owner_id` immediately satisfies the "owner not live" half of the
   recovery evidence rule. The heartbeat grace still applies, so recovery is
   not instant. Deleting this row also removes the last guard the abandoned
   worker could have used, so a late write after step 9 cannot succeed under
   any predicate.

The current `RefreshService.close()` does not wait (`refresh.py:811`). The
implementation must add a completion event or equivalent so the lifespan waits
a bounded time without calling `ThreadPoolExecutor.shutdown(wait=True)`
indefinitely. `ThreadPoolExecutor.shutdown(wait=False, cancel_futures=True)`
is called only after step 5 resolves: cancelling a future that has not started
is meaningful, but a task already executing a provider call cannot be
cancelled, and `wait=True` would reintroduce an unbounded shutdown.

#### 7.4.1 Why the leader lease is not released first

| If released before drain | Consequence |
| --- | --- |
| Another instance steals `scheduler` and starts a job | Its insert fails on `active_key`, so no duplicate job — but it now owns leadership while this process's job is still running under the old epoch |
| This process's worker records a provider result | Leader CAS fails (`version` changed). The result is dropped, the job is abandoned mid-run, and recovery must resolve it |
| Outcome | A shutdown that could have completed cleanly produces an `interrupted` job and a lost provider run |

Holding the lease through the drain removes all three. The only cost is up to
`RESQNET_SHUTDOWN_GRACE_SECONDS` of delayed leadership handover, which is the
intended trade.

#### 7.4.2 Required ordering constraint

```
RESQNET_SHUTDOWN_GRACE_SECONDS < min(
    RESQNET_SCHEDULER_LEASE_TTL_SECONDS,
    RESQNET_LIVENESS_LEASE_TTL_SECONDS
)
```

If the grace can outlast the lease TTL, the fence expires while the job is
still draining, which reintroduces exactly the failure this ordering prevents.
Startup validation rejects a configuration that violates this. With defaults
(60 < 90) the constraint holds; if an operator raises the grace, the TTLs must
rise with it. The scheduler thread must keep renewing during the drain, so the
constraint is a safety net for a stalled scheduler thread, not the primary
mechanism.

**This constraint bounds the fence, not the process.** It guarantees a job
that finishes inside the grace still holds its fence. It does **not** bound
how long the worker may keep running after abandonment; that is a separate
window covered in Section 7.4.4. A deployment must therefore allow
`shutdown_grace + one provider call bound` between SIGTERM and SIGKILL, or the
platform terminates the process mid-call. Termination is still safe — every
write is fenced and idempotent — but it converts an orderly abandon into a
hard crash for observability purposes.

#### 7.4.3 Crash, timeout, and database-unavailable behavior

| Situation | Fence state | Job outcome | Duplicate-write risk |
| --- | --- | --- | --- |
| **Hard crash (SIGKILL, OOM, power loss)** during a job | No shutdown code runs; leases stop renewing | Lease TTL expires; recovery applies after the heartbeat grace; providers `pending`/`running` become `failed`, terminal ones preserved | None: the process is gone; a late write is impossible |
| **Crash after `abandon_active` commits, before lease release** | Job already `interrupted`, `active_key` cleared; leases still live for up to TTL | Recovery finds nothing to recover; the instance lease merely delays nothing else | None: the job is terminal and its status predicate fails |
| **Platform SIGTERM with a shorter kill window than grace + provider bound** | Platform kills the process mid-drain or mid-call | Degenerates to hard crash; recovery after TTL + heartbeat grace | None: the process is gone |
| **Grace expires, `abandon_active` guard matches zero rows** | Either the job already finished, or a lease/epoch moved | If finished: nothing to do. Otherwise the job is unwritable; the sweeper recovers it after the heartbeat grace | The worker may still be inside a provider HTTP call. Any later job write fails the status/`active_key` predicate; any later lease-dependent write fails the CAS |
| **Grace expires, `abandon_active` fails with a database error** | Lease may still be live until TTL | Job stays `running`; the lease expires; the sweeper resolves it | Same as above: the worker's writes are fenced by the guard and the job predicate |
| **Database unavailable during shutdown** | Lease rows cannot be released or abandoned | All steps that need the database are skipped and logged; the process exits | Leases expire at their TTL; peers recover. No write is "half applied" because every write is one transaction |
| **Database unavailable during the drain, then recovers** | Lease may have expired while renewals failed | The worker's next guarded write fails the CAS and does not call `finish`; the sweeper resolves the job | None |
| **Graceful drain completes in time** | Leases held until the last step | Job `succeeded`/`partial`/`failed` normally, `active_key` cleared, no recovery | None |

The timeout case deserves emphasis: a provider fetch is bounded by
`ingestion_timeout_seconds × (ingestion_max_retries + 1)` per provider, and the
worst-case total is about 120 s for three providers. A 60 s grace therefore
**cannot** guarantee every job finishes. That is why the abandon path exists and
why it is a normal, expected outcome rather than an error. The acceptance
criteria (Section 15) require both paths to be tested.

#### 7.4.4 Worker lifecycle after abandonment

Marking the job `interrupted` changes the **database** fence. It does not stop
the **thread**. The two must not be conflated.

What actually happens to a worker whose job was abandoned at step 5:

| Question | Answer |
| --- | --- |
| Can the worker still be executing a provider HTTP request? | Yes. `ThreadPoolExecutor` cannot interrupt a running task. The worker continues until the provider call returns or its timeout × retry budget is exhausted. |
| Is the HTTP client closed under it? | No. Step 7 closes the client only when `worker_idle` is true. A worker mid-call keeps its client. |
| Can a late provider result write **event records**? | Yes, potentially. `IngestionService` upserts by `(source_id, external_event_id)` in its own transaction and does not consult `refresh_jobs`. Those upserts are idempotent and are the same data a successful run would have written, so a late commit is harmless: no duplicate event and no fabricated event. |
| Can a late provider result write **`refresh_jobs` state**? | No. Every job and provider-progress write now goes through the guarded path (Section 6.4): the leader and/or liveness CAS plus `active_key='global'`, `status IN ('queued','running')`, and `updated_at=:observed`. After abandonment `status='interrupted'` and `active_key IS NULL`, so the predicate matches zero rows and the write returns `fence_lost`. |
| Can it call `finish`? | It attempts to, and `finish` returns `fence_lost`. The worker must treat `fence_lost` as "stop the provider loop", not as an error to retry. |
| Can it advance due time or set backoff? | No. Due-time advancement and backoff are scheduled-write operations under the same guards, and after abandonment they also fail the status predicate. |
| Can it write `data_sources` health counters? | Yes, on the same terms as event records: the counters describe the provider fetch that really happened. They are not job state and do not imply the job succeeded. Recovery deliberately does not rewrite them. |
| Does executor shutdown wait, cancel, or detach? | `shutdown(wait=False, cancel_futures=True)` after step 5. A queued-but-unstarted future is cancelled; a running task is detached, not stopped. `wait=True` is never used because it is unbounded. |
| When does the process actually exit? | The interpreter joins non-daemon executor threads at exit. So the process exit is delayed by the remaining provider call, bounded by `ingestion_timeout_seconds × (ingestion_max_retries + 1)` — about 40 s for one provider with current defaults, 120 s if the worker is still mid-sweep across all three. |
| Is this bounded in all cases? | Yes, by the per-provider timeout × retries. There is no unbounded wait, no thread leaked past the interpreter, and no scenario in which the worker regains write authority. |

Consequence for the deployment contract: the platform's SIGTERM → SIGKILL
window must exceed `shutdown_grace + one provider call bound` if an orderly
abandon is required. Render's default stop timeout is shorter than the
worst case, so a graceful deploy may still end in a hard kill. That is
acceptable — the fencing rules make it safe — but the design does not claim
otherwise.

Consequence for tests: a test that abandons a job must assert that the job row
is `interrupted` **and** that a subsequent simulated worker write returns
`fence_lost`, rather than assuming the worker stopped. Section 12.4 covers
this.

### 7.5 Liveness failure behavior

- A failed heartbeat write is logged (`liveness.renew_failed`) with the instance
  id and exception type only.
- The heartbeat loop continues; a transient database error does not kill the
  thread.
- If the lease expires because heartbeats fail, the process's jobs become
  recoverable by peers. That is correct: the process cannot prove liveness, so
  its work cannot be assumed complete.
- If the database recovers before recovery runs, `LivenessHeartbeat`
  self-re-acquires with `version + 1` (Section 6.3). This is a **new epoch**:
  the process may write only new jobs. Any job it had in flight under the old
  epoch is fenced out and left to recovery, which is the same outcome as if it
  had crashed.
- The process never deletes and re-inserts its own liveness row, because that
  would reset `version` and could make an old job's epoch look current again.
- A renewal failure is not fatal to the API. Manual refresh returns the existing
  safe storage error only when the database itself is unavailable; a stale
  liveness row produces a safe 503 on new manual jobs, not a partial job.
- The liveness state is exposed in the operator-only status response (Section
  9.4). The public `/health` endpoint stays unchanged and does not reveal
  instance identity.

## 8. Recovery correctness

### 8.1 Exact rules

Recovery considers a job only if it is active:

```
(active_key IS NOT NULL OR status IN ('queued','running'))
```

A candidate is recovered only when **both** of the following hold.

**1. Evidence that the owner cannot pass its full write guard.** The test is
kind-aware because the guards are kind-aware (Section 6.4):

- **Manual job** (`owner_kind='manual'`): its only guard is the instance
  liveness lease. Evidence is either
  - `owner_id` is not null and the row `instance:<owner_id>` is absent or
    `expires_at <= db_now`; or
  - `owner_id` is null (legacy row).
- **Scheduled job** (`owner_kind='scheduled'`): its guard is the conjunction of
  the leader CAS and the liveness CAS, so **either** half failing is
  sufficient evidence:
  - the instance-liveness test above, **or**
  - the job's own leader term is no longer live:

    ```
    NOT EXISTS (
        SELECT 1 FROM scheduler_leases s
         WHERE s.name = 'scheduler'
           AND s.owner_id = refresh_jobs.owner_id
           AND s.version = refresh_jobs.scheduler_epoch
           AND s.expires_at > :db_now
    )
    ```

  This test uses the job's **recorded** `scheduler_epoch`, never the current
  leader's identity or version. A different process holding a newer term does
  not make the old term live; conversely, an old term that is still live means
  its owner can still pass the leader guard. The test therefore cannot be used
  by a new leader to declare a peer's healthy job dead, which was the reason
  revision 3 excluded the leader lease entirely. Binding the check to the job's
  own `(owner_id, scheduler_epoch)` pair makes it safe and closes the
  revision-3 deadlock where a live leader with an expired liveness lease could
  never write and never be recovered (R20).

  A scheduled job created by code that predates `scheduler_epoch`
  (`scheduler_epoch IS NULL` but `owner_kind='scheduled'`) cannot arise from the
  new writer, which always stamps non-null epochs. If one is observed, treat the
  leader half as unusable and fall back to the liveness test; the heartbeat
  grace still applies.

**2. Evidence that the job is not making progress.** Its own `heartbeat_at` is
null or older than the applicable grace:

- new rows (either kind): `RESQNET_REFRESH_RECOVERY_GRACE_SECONDS`
  (default 180);
- legacy rows (`owner_id IS NULL`, which also implies `owner_kind IS NULL`):
  `RESQNET_REFRESH_LEGACY_RECOVERY_GRACE_SECONDS` (default 300).

A live instance lease **and** a live matching leader term (for scheduled jobs)
**always** prevent recovery, even if the job heartbeat looks stale. This
handles a temporarily paused process that still holds its leases. Because the
two conditions are evaluated inside the recovery `UPDATE` (Section 8.2), a
renewal that lands between candidate selection and commit also prevents
recovery: the subquery re-evaluates and the row matches zero rows.

Recovery does **not** require the recovering process to hold the scheduler
leader lease, and it does **not** present the dead owner's fence. It is
authorized by evidence, not by ownership. This is intentional: the whole point
is to act where no live owner exists.

The default 180 s grace is computed from the worst-case provider bound:
`20 s timeout × (1 retry + 1) × 3 providers + backoff ≈ 122 s`, plus margin. A
grace shorter than that could interrupt a healthy job that is between heartbeat
writes.

Recovery is therefore **kind-aware in its evidence** and **kind-agnostic in its
authorization**: `owner_kind` selects which guard must be provably unusable and
how the interrupted job is described in the status and audit (`scheduled` has
no actor), but any process may recover either kind. An operator restarting one
instance can recover a manual job left by another dead instance and vice versa.

### 8.2 Recovery transaction and idempotency

For each candidate, after reading `providers` and `updated_at`:

1. Begin a transaction.
2. Convert only `pending`/`running` providers to `failed` with
   `error_category=unknown` and `error_detail="provider did not finish before
   the server restarted"`. Keep every terminal provider exactly as stored.
3. Recompute totals with the existing `totals_for` logic.
4. Execute a conditional update that **re-proves the whole evidence rule**.
   The evidence is not carried over from the selection query as a boolean; it
   is re-evaluated against live lease rows in the same statement, so a renewal
   that commits in between prevents the recovery:

```sql
UPDATE refresh_jobs
   SET status          = 'interrupted',
       active_key      = NULL,
       providers       = :providers,
       totals          = :totals,
       finished_at     = :db_now,
       heartbeat_at    = :db_now,
       updated_at      = :db_now,
       error_category  = 'unknown',
       error_detail    = 'refresh job was interrupted by a server restart'
 WHERE id                = :job_id
   AND active_key IS NOT NULL
   AND status IN ('queued','running')
   AND updated_at = :observed_updated_at
   AND (heartbeat_at IS NULL OR heartbeat_at <= :heartbeat_cutoff)
   AND (
         owner_id IS NULL
      OR NOT EXISTS (
             SELECT 1 FROM scheduler_leases l
              WHERE l.name     = 'instance:' || refresh_jobs.owner_id
                AND l.owner_id = refresh_jobs.owner_id
                AND l.expires_at > :db_now
         )
      OR (
             refresh_jobs.owner_kind = 'scheduled'
         AND refresh_jobs.scheduler_epoch IS NOT NULL
         AND NOT EXISTS (
                 SELECT 1 FROM scheduler_leases s
                  WHERE s.name    = 'scheduler'
                    AND s.owner_id = refresh_jobs.owner_id
                    AND s.version  = refresh_jobs.scheduler_epoch
                    AND s.expires_at > :db_now
             )
         )
       );
```

5. If `rowcount = 1`, insert the outcome audit row using the original requested
   audit's actor and organization when present (scheduled jobs have neither, so
   no audit row is written). Commit.
6. If `rowcount = 0`, another process recovered the job first, the job finished
   concurrently, or a lease was renewed after selection. Commit nothing and
   continue; this is not an error and it is not retried in the same sweep.

Idempotency follows from the predicate: a second recovery attempt sees
`active_key IS NULL` and matches zero rows. The `updated_at` predicate ensures
a recovery that read a stale snapshot cannot overwrite a newer job state. The
inline lease and heartbeat predicates close the select-then-update gap that a
revision-3 boolean check left open.

The audit lookup and insert are in the same transaction as the job update, so a
crash cannot leave a recovered job without its outcome audit (when an actor
exists).

**Sweeper versus startup recovery.** Both call the same function with the same
predicate. They may run concurrently in one process (the boot sweep in
Section 7.2 step 4 and the first periodic sweep) and across processes. The
predicate makes them mutually exclusive, so the design does not need a
scheduler-wide recovery mutex. A sweep is bounded by `batch` (default
`RESQNET_REFRESH_RETENTION_BATCH` is for retention, not recovery; recovery uses
its own limit of 50 candidates per pass) and acquires no lock that a job write
needs.

### 8.3 Concurrent recovery

Two processes, or a boot sweep and a periodic sweep, may read the same
candidate. The conditional update makes them mutually exclusive:

- The first commits, changing `updated_at`, clearing `active_key`, and setting a
  terminal status.
- The second's update re-evaluates under the row lock and matches zero rows,
  because the status/`active_key` and `updated_at` predicates no longer hold.
  On PostgreSQL under READ COMMITTED the second statement blocks on the row
  lock and then re-checks the new row version; on SQLite the write lock
  serializes the two writers.
- Only one outcome audit row is written, because the insert is gated on the
  same `rowcount = 1`.
- The second process treats the zero rowcount as "already handled" and does not
  retry inside the same pass.

No process holds a global recovery lock. The predicate is the lock.

A recovery can also race a **live** guarded write by the owner (for example the
owner's `finish`). Both are single conditional updates on the same row:

| Order | Result |
| --- | --- |
| Owner's `finish` commits first | Status terminal, `active_key` cleared; recovery matches zero rows |
| Recovery commits first | Status `interrupted`; the owner's `finish` matches zero rows and reports `fence_lost` to the worker |
| Both read, different commit order | Exactly one wins; the loser sees `rowcount = 0` |

Neither order can produce a job that is both succeeded and interrupted.

### 8.4 Legacy rows with `owner_id IS NULL`

Rows created before this migration have no `owner_kind`, `owner_id`, or
`owner_epoch`, and no instance lease identifies them.

- They are recovered only when `heartbeat_at` is null or older than the legacy
  grace (default 300 s).
- They are **not** recovered immediately at startup. During a rolling upgrade,
  an old-code instance may still be running such a job, and its heartbeat is
  refreshed only at transitions (which can be up to one provider fetch apart).
- Immediate recovery is a one-time unsafe shortcut; the grace is the safe
  replacement.
- After the upgrade, every new row has the ownership triple. The legacy path
  remains for old rows until they age out.
- Recovery of a legacy row writes `status='interrupted'`, `active_key=NULL`, and
  leaves `owner_kind`/`owner_id`/`owner_epoch` as `NULL`. It does not invent an
  owner, because an invented owner would be evidence for a future recovery
  decision.

### 8.5 Never interrupt because a peer starts

Starting a second process does not trigger recovery of live jobs. Recovery is
driven only by the evidence rules above, not by the event of a new instance
appearing. This is what makes rolling restarts and multi-instance deployment
safe.

Two related non-triggers:

- A leader change does not immediately recover jobs. Losing the recorded
  leader term makes the leader half of the evidence true for a scheduled job,
  but recovery still requires the heartbeat grace to elapse, and the old owner
  may still be finishing a provider call. The owner itself may self-abandon
  first (Section 6.6); if it does not, the sweeper resolves the job after the
  grace.
- A shutdown does not recover jobs. A process that is still draining keeps its
  leases and its job heartbeat, so a peer sees a live owner. After the drain
  window the process abandons or finishes its own job.

### 8.6 Crash-window scenarios

| Crash point | On-disk state | Recovery outcome |
| --- | --- | --- |
| Before job insert commits | No row | Nothing to recover; due time unchanged |
| After job insert + due advance commit, before executor submit | `queued`, `active_key='global'`, `owner_kind`/`owner_id`/`owner_epoch` (and `scheduler_epoch` when scheduled) set, heartbeat at creation | Recovered after owner evidence and heartbeat go stale; no provider was called |
| After `mark_running` | `running`, providers `pending` | Unfinished providers become `failed`; job `interrupted` |
| Between providers | `running`, earlier providers terminal | Terminal results preserved; remaining provider becomes `failed` |
| During a provider fetch | provider `running`, earlier results terminal | That provider becomes `failed`; no partial counters from the aborted fetch |
| After provider run, before result write | provider `running` on disk, in-memory summary lost | Provider becomes `failed`; job `interrupted`. The events written by the fetch are already idempotent and remain |
| After all provider results, before `finish` | All providers terminal, job `running` | Recovery sets `interrupted` but leaves provider results. The job is conservatively not reported as succeeded |
| After `finish` | Terminal status, `active_key=NULL` | Not a candidate |
| Leader dies while worker thread continues | Job live, leader lease expiring, heartbeat fresh | Recovery waits for heartbeat staleness; no new leader can start a replacement while `active_key` is set |
| **Scheduled job running, leadership lost, liveness live** | Job `running`, heartbeat stops refreshing because every scheduled write fails the leader CAS | Owner self-abandons (Section 6.6) under a liveness CAS and a term-over `NOT EXISTS`; if it does not run, the sweeper applies the leader half of the evidence after the grace |
| **Scheduled job running, leadership live, liveness expired** | Job `running`, heartbeat stops refreshing because every scheduled write fails the liveness CAS | No self-abandon path (the leader guard alone is not the full guard). The sweeper applies the liveness half of the evidence after the grace |
| **Self-abandon commits; worker still inside a provider call** | Job `interrupted`, `active_key=NULL` | Not a candidate. The worker's later provider-state and `finish` writes match zero rows (`fence_lost`); event upserts may still commit idempotently (Section 7.4.4) |
| **Self-abandon and a sweeper recovery race** | Both target the same active row | One wins; the loser sees `rowcount = 0`. The result is identical either way: `interrupted`, `active_key=NULL`, providers normalized |
| Graceful shutdown abandons the job | `interrupted`, `active_key=NULL`, leases still live briefly | Not a candidate on a peer; the same process's startup finds nothing to recover |
| Two processes recover the same row | Both read it | One conditional update wins; exactly one audit row |

### 8.7 Recovery does not grant write authority

A recovering process writes only the recovery transaction: provider
`pending`/`running` → `failed`, `status='interrupted'`, `active_key=NULL`, and
the outcome audit when an actor exists. It does **not**:

- adopt the job (`owner_id`/`owner_epoch`/`scheduler_epoch` are never rewritten
  to the recoverer),
- repair a `NULL` `scheduler_epoch` on a scheduled row. Leaving it `NULL` is
  deliberate: the row is terminal, and inventing a term would make the row look
  like it belonged to a specific leadership period, which could mislead a later
  audit or a future status consumer,
- resume the remaining providers,
- write `scheduler_provider_state`,
- call `finish`.

After recovery the job is terminal and inert. If the dead owner later resumes,
its attempt to write fails the fence predicate (its liveness epoch is stale for
manual, or its leader version and/or liveness epoch is stale for scheduled) and
its attempt to `finish` fails the `status IN ('queued','running')` predicate.
Recovery therefore closes the job without ever creating a second writer.

## 9. Audit and observability requirements

### 9.1 Audit policy

| Event | Audit row | Rationale |
| --- | --- | --- |
| Manual job requested / finished | Existing two rows, unchanged | Human action, accountability required |
| Scheduled job requested / finished | **None** | Machine cadence; 288 jobs/day would add ~576 audit rows/day and swamp human actions |
| Scheduler enabled / disabled / leader gained / lost / faulted | One row per transition | Control-plane change, low volume |
| Instance liveness started / stopped / renew failed persistently | Optional; recommend log-only | Operational, not an actor action |
| Provider enters or exits failure backoff | Log-only | Operational |

Scheduled jobs pass `actor=None`. The current store writes the requested audit
only when an actor is present (`refresh.py:319-323`) and the outcome audit only
when an actor is present (`refresh.py:530-531`). **No change is needed to
suppress scheduled-job audit rows**; the absence of an actor is the switch.

Scheduler lifecycle audit rows use `actor_user_id=NULL`,
`organization_id=NULL`, `entity_type='scheduler'`, `entity_id='ingestion'`, and a
string-only `details` dict (`models.py:151`), for example
`{"transition": "leader_acquired", "instance_id": "...", "cadence": "..."}`.

### 9.2 Structured logs

One log line per tick decision and one per job outcome, with these fields only:

- `event` (`scheduler.tick`, `scheduler.leader`, `scheduler.skip_busy`,
  `scheduler.ownership_lost`, `scheduler.backoff`, `scheduler.retention`,
  `scheduler.draining`, `scheduler.abandoned`, `liveness.renew_failed`,
  `recovery.sweep`, `recovery.recovered`, `recovery.skipped`,
  `refresh.fence_lost`, `refresh.client_close_deferred`)
- `instance_id`, `provider_id`, `job_id`, `trigger`, `owner_kind`,
  `owner_epoch`, `scheduler_epoch`, `lease_version` (the last for lease events
  and ownership events only)
- `outcome`, `error_category`, `duration_ms`, `grace_expired` (boolean)
- counters (`received`, `accepted`, `rejected`, `inserted`, `updated`,
  `duplicates`)
- `next_due_at`, `consecutive_failures`
- recovery fields: `candidates`, `recovered`, `skipped_live`, `evidence`
  (`liveness`, `leader`, `legacy`), `sweep_reason` (`startup`, `periodic`)

`refresh.fence_lost` is emitted once per job when the worker first observes a
guarded write returning `fence_lost`, with `owner_kind`, `owner_epoch`,
`scheduler_epoch`, and `job_id`. It is the signal that distinguishes "the job
was abandoned or recovered" from "the provider failed".

Never log feed URLs, response bodies, headers, tokens, or client addresses. The
existing sanitization boundary (`refresh.py:687`, `service.py:314`) stays in
force.

### 9.3 What operators can already see

`GET /api/v1/ingestion/sources` exposes health, freshness, counters, and
expected intervals. `GET /api/v1/ingestion/refresh/status` exposes the active
job, latest job, and cooldown. Combined with `trigger`, that is enough to answer
"did the automatic run happen?" after `trigger` is no longer hardcoded.

### 9.4 Additive status block

Extend `RefreshStatusData` without changing existing fields:

```json
{
  "mode": "manual",
  "allowed_providers": ["gdacs", "eonet", "usgs"],
  "active_job": null,
  "latest_job": {
    "trigger": "scheduled",
    "owner_kind": "scheduled",
    "owner_id": "8c1f...",
    "owner_epoch": 7,
    "scheduler_epoch": 4,
    "...": "..."
  },
  "cooldown_active": false,
  "cooldown_retry_after_seconds": 0,
  "cooldown_until": null,
  "liveness": {
    "instance_id": "8c1f...",
    "lease_version": 3,
    "lease_expires_at": "2026-11-06T12:00:30Z",
    "last_renewed_at": "2026-11-06T12:00:05Z"
  },
  "scheduler": {
    "enabled": true,
    "running": true,
    "state": "running",
    "is_leader": true,
    "lease_expires_at": "2026-11-06T12:00:30Z",
    "lease_version": 7,
    "providers": [
      {
        "provider_id": "usgs",
        "next_due_at": "2026-11-06T12:10:07Z",
        "last_outcome": "succeeded",
        "consecutive_failures": 0,
        "backoff_until": null
      }
    ]
  },
  "recovery": {
    "sweeper_running": true,
    "interval_seconds": 60,
    "last_sweep_at": "2026-11-06T12:00:20Z",
    "last_recovered_count": 1,
    "last_sweep_reason": "periodic"
  }
}
```

`state` is `Literal["stopped", "running", "draining"]`; `running` remains the
boolean "thread exists and is not stopped" for backward compatibility. With the
scheduler disabled, `scheduler.enabled=false`, `state="stopped"`,
`is_leader=false`, and `lease_version=null`, while the `liveness` and
`recovery` blocks are still populated because both always run.

`owner_kind`, `owner_epoch`, and `scheduler_epoch` on the job objects are
published because they are the only way an operator can tell a manual job from
a scheduled one and see which two fences wrote it. `scheduler_epoch` is `null`
for manual jobs. They contain no credentials or instance hostnames; `owner_id`
is the instance's UUID, which the operator already sees in the `liveness`
block.

`mode` should become `Literal["manual", "scheduled"]`: `"scheduled"` means the
automatic scheduler is active, and manual refresh is still permitted. No current
frontend reads this field (the `mode` used by `RefreshPanel.tsx:49` is the
app-level `live`/`showcase` mode), so the change is safe. The operator-only
route dependency (`refresh.py:44`) protects the new blocks.

The Main Website copy at `SourcesPage.tsx:240-249` must be updated in the same
implementation phase; otherwise it will falsely state that no scheduler exists.

## 10. Configuration proposal

All settings are additive, validated at startup, and default to the current
behavior (off).

| Variable | Default | Validation | Purpose |
| --- | --- | --- | --- |
| `RESQNET_SCHEDULER_ENABLED` | `false` | boolean | Master switch for the scheduler thread only. Liveness is unaffected. |
| `RESQNET_SCHEDULER_TICK_SECONDS` | `30` | 5–300 | Due checks, lease renewal, retention scheduling. |
| `RESQNET_SCHEDULER_STARTUP_DELAY_SECONDS` | `30` | 0–600 | Delay before the first scheduling tick; also applied when re-phasing after restart. |
| `RESQNET_SCHEDULER_LEASE_TTL_SECONDS` | `90` | 30–600 | Leader lease expiry; must be at least 2 × tick. |
| `RESQNET_LIVENESS_HEARTBEAT_SECONDS` | `30` | 5–300 | Instance lease renewal, always on. |
| `RESQNET_LIVENESS_LEASE_TTL_SECONDS` | `90` | 30–600 | Instance lease expiry; must be at least 2 × heartbeat. |
| `RESQNET_INSTANCE_ID` | generated | optional, ≤64 chars, unique | Stable identity for diagnosis; must not duplicate a live instance. |
| `RESQNET_SCHEDULER_INTERVAL_USGS_MINUTES` | `10` | 1–10080 | USGS cadence. |
| `RESQNET_SCHEDULER_INTERVAL_GDACS_MINUTES` | `15` | 1–10080 | GDACS cadence. |
| `RESQNET_SCHEDULER_INTERVAL_EONET_MINUTES` | `30` | 1–10080 | EONET cadence. |
| `RESQNET_SCHEDULER_PHASE_USGS_MINUTES` | `0` | `0 <= phase < interval` | Stable phase offset. |
| `RESQNET_SCHEDULER_PHASE_GDACS_MINUTES` | `3` | `0 <= phase < interval` | Stable phase offset. |
| `RESQNET_SCHEDULER_PHASE_EONET_MINUTES` | `11` | `0 <= phase < interval` | Stable phase offset. `25` is the separation-optimal alternative (Section 5.2). |
| `RESQNET_SCHEDULER_JITTER_PERCENT` | **`0`** | `0 <= value <= 25`, **and** validated against the computed safe maximum | Per-occurrence delay only. Zero means exact cadence. |
| `RESQNET_SCHEDULER_BACKOFF_THRESHOLD` | `3` | 1–20 | Consecutive deterministic failures before long backoff. |
| `RESQNET_SCHEDULER_BACKOFF_MAX_MINUTES` | `360` | interval–10080 | Cap for deterministic-failure backoff. |
| `RESQNET_REFRESH_RECOVERY_GRACE_SECONDS` | `180` | 60–3600 | Heartbeat staleness for owned jobs. Must exceed the computed provider bound. |
| `RESQNET_REFRESH_LEGACY_RECOVERY_GRACE_SECONDS` | `300` | ≥ recovery grace | Heartbeat staleness for `owner_id IS NULL` rows. |
| `RESQNET_SHUTDOWN_GRACE_SECONDS` | **`60`** | 0–300, **and** `< min(scheduler TTL, liveness TTL)` | Bounded drain before a controlled abandon and lease release (Section 7.4). |
| `RESQNET_SCHEDULER_JOB_RETENTION_DAYS` | `14` | 1–365 | Delete old **scheduled** job rows. |
| `RESQNET_SCHEDULER_RETENTION_BATCH_SIZE` | `200` | 1–1000 | Batched deletion size. |

Environment parsing follows the existing `_env_int` style
(`config.py:40-45`) and rejects out-of-range values at startup. Additional
cross-field validation:

- `scheduler_lease_ttl >= 2 × scheduler_tick`.
- `liveness_lease_ttl >= 2 × liveness_heartbeat`.
- `phase < interval` for every provider.
- `recovery_grace >= ingestion_timeout × (ingestion_max_retries + 1) ×
  provider_count + 30`. With defaults this is `20 × 2 × 3 + 30 = 150`, so 180 is
  valid; a lower value must fail startup with an explanatory error.
- `legacy_recovery_grace >= recovery_grace`.
- `shutdown_grace < min(scheduler_lease_ttl, liveness_lease_ttl)`. With the
  defaults, `60 < 90`. Violation is a startup error, not a warning, because it
  silently reintroduces fence loss during shutdown.
- `0 <= jitter_percent <= 25` **and** the full occurrence-gap validation below.

No new setting is required for the sweeper. Its interval is derived as
`max(60 s, 2 × RESQNET_LIVENESS_HEARTBEAT_SECONDS)`, which is at least twice
the heartbeat so a single missed renewal cannot cause a premature sweep, and at
most 60 s with the default heartbeat of 30 s. Adding another tunable would give
an operator a way to configure a sweep slower than lease expiry, which is the
only failure mode that matters. The derived value is reported in the status
block (Section 9.4).

All other validation is unchanged. The dual-authority protocol adds no setting:
the epochs are lease `version` values, and the write predicates are fixed.

#### 10.1 Jitter validation algorithm

A pairwise gcd check is not sufficient. Startup computes the actual schedule:

1. Build the occurrence list over one `lcm(intervals)` window (30 minutes for
   10/15/30) for the configured intervals and phases.
2. Sort the occurrences by minute and compute each circular gap to its
   predecessor, including the wrap from the last occurrence back to the first
   plus the window length.
3. For delay-only jitter, `J_i = interval_i × jitter_percent / 100`. For each
   adjacent pair `a → b` with gap `g`, require

   ```
   J_a + tick_margin_minutes < g
   ```

   where `tick_margin_minutes = scheduler_tick_seconds / 60` (0.5 at the
   default 30 s tick). The margin prevents two due times landing inside one
   tick, which would serialize them and break the intended separation.
4. If any pair fails, **fail startup** with a message naming the pair, the gap,
   the computed `J_a`, and the largest `jitter_percent` that would pass.

With the default phases and a 0.5-minute tick margin, the validator computes:

| Model | Binding pair | Gap | Required | Maximum passing `jitter_percent` |
| --- | --- | ---: | --- | ---: |
| Delay-only (adopted) | USGS `:10` → EONET `:11` | 1 | `10p/100 + 0.5 < 1` | `< 5%` |
| Symmetric (not implemented) | USGS/EONET | 1 | `40p/100 < 1` | `< 2.5%` |
| Advance-only (not implemented) | EONET `:11` → USGS `:10` | 1 | `30p/100 < 1` | `< 3.33%` |

The default is `0`, so no operator can enable a collision by accident. An
operator who wants jitter must choose a value the validator accepts, and the
status block reports the effective value.

#### 10.2 Why the default is zero

The task is to ingest public disaster feeds at minute-level cadence, not to
spread load across a fleet. With one process, 12 requests/hour, and a 1-minute
minimum gap, jitter adds no operational benefit and consumes the only separation
margin the interval set can produce (Section 5.2). Zero jitter also makes the
cadence acceptance criteria exact and reproducible. Jitter remains configurable
because a future deployment with many instances and a much smaller request
budget might want it, but it is off until then.

`RESQNET_REFRESH_COOLDOWN_SECONDS` keeps its current meaning: it applies to
manual jobs only after this phase.

## 11. Database implications

### 11.1 Schema additions (migration `20261106_0008_ingestion_scheduler`)

Additive only, safe on a populated database:

1. `scheduler_leases` — as in Section 6.2. Two to a handful of rows.
2. `scheduler_provider_state`:

```sql
CREATE TABLE scheduler_provider_state (
    provider_id           VARCHAR(32) PRIMARY KEY,
    next_due_at           TIMESTAMPTZ NOT NULL,
    last_started_at       TIMESTAMPTZ,
    last_finished_at      TIMESTAMPTZ,
    last_outcome          VARCHAR(20),
    consecutive_failures  INTEGER NOT NULL DEFAULT 0,
    last_error_category   VARCHAR(64),
    backoff_until         TIMESTAMPTZ,
    last_lease_version    INTEGER,
    updated_at            TIMESTAMPTZ NOT NULL
);
```

3. `refresh_jobs` gains four nullable columns:
   - `owner_kind VARCHAR(10) NULL` — `'manual'` or `'scheduled'`, and `NULL`
     only for rows created before this migration.
   - `owner_id VARCHAR(64) NULL` — the creating instance.
   - `owner_epoch INTEGER NULL` — the creating **instance liveness** `version`,
     for both kinds.
   - `scheduler_epoch INTEGER NULL` — the creating **scheduler leader**
     `version` for scheduled jobs; `NULL` for manual jobs and for any row
     created before this migration.

Existing rows keep `NULL` in all four columns and follow the legacy recovery
rule. No backfill is required. A backfill is explicitly rejected: assigning an
owner or epoch to an old row would fabricate fencing evidence.

There is no database constraint tying either epoch to a live lease row. That
is intentional: a row records the epochs that created it, which may
legitimately be older than the current lease versions. Enforcement happens in
the write predicate (Section 6.4), not in a constraint.

`owner_kind` and the two epochs are also a consistency trio:
`owner_kind='manual'` implies `scheduler_epoch IS NULL`, and
`owner_kind='scheduled'` implies `scheduler_epoch IS NOT NULL` for every row the
new code writes. A CHECK constraint is possible but is not recommended: the
legacy rows violate it (`owner_kind IS NULL`), and enforcing it would require a
partial constraint that adds migration risk for no write-path benefit — the
write predicate already requires the exact expected values.

No changes to `data_sources`, `events`, `audit_events`, or any other table.
`enabled` remains owned by `data_sources` and is not duplicated.

### 11.2 Schema-reference audit (retention safety)

Actual inspection of the models and migrations:

- `refresh_jobs` has **no foreign keys** to any table and **no table references
  it** with a foreign key (`models.py:196-231`,
  `migrations/20261030_0004_refresh_jobs.py:30-50`).
- `audit_events.entity_id` is a plain `String(36)` with an index, **not** a
  foreign key (`models.py:149`, `migrations/20261027_0001_initial_schema.py:106,114`).
  It is a logical reference only. Deleting a job row can therefore orphan an
  audit row's `entity_id`, but it cannot violate a database constraint.
- No other table stores a `refresh_job_id`.

Consequences:

- Deleting `refresh_jobs` rows is **FK-safe**.
- Deleting a job that has audit rows would silently break audit traceability, so
  retention must exclude any job with audit rows.
- Manual jobs are the ones that have audit rows. Retention targets only
  `trigger='scheduled'` jobs, which have none. A `NOT EXISTS` guard is still
  required so a future audit-policy change cannot create an orphan.

### 11.3 Indexes

- `scheduler_provider_state` is three rows; the primary key is sufficient.
- `refresh_jobs` already indexes `requested_at` and `status`
  (`models.py:212-213`).
- Retention filters by `trigger` and `requested_at`; add a composite
  `ix_refresh_jobs_trigger_requested_at (trigger, requested_at)` to keep the
  scan bounded.
- `owner_id`, `owner_kind`, and `owner_epoch` are only filtered on the small
  active-job set (at most one row today). No index until evidence shows a need.

### 11.4 Safe batched retention

Retention runs at most once per hour, in its own short transaction, after the
scheduling decisions for that tick. It never runs inside the lease/job creation
transaction.

Selection and deletion use the **same** predicate. The selection chooses
candidate ids; the deletion re-verifies every clause because the batch is not
atomic with the selection and a future code path could change a row in between.

Selection:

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
```

Deletion:

```sql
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

Rules:

- Batch size 200 (SQLite variable limits are far above this; 200 keeps the
  transaction short).
- Never delete `queued`/`running`, `active_key IS NOT NULL`, manual rows, legacy
  rows (`owner_kind IS NULL`), or any row with an `audit_events` reference.
  The `owner_kind = 'scheduled'` clause is redundant with
  `trigger = 'scheduled'` for every row the new code writes; it is retained as
  a second, independent guard so that a future change to how `trigger` is
  stamped cannot silently widen the deletion.
- Never delete audit rows. If a scheduled job somehow has audit rows, the
  `NOT EXISTS` guard preserves the job.
- If the database is busy for longer than the 5 s SQLite timeout, skip retention
  this hour; it is not correctness-critical.
- Repeat batches until fewer than `batch_size` rows are returned, with a cap per
  hour (for example 20 batches) to avoid a long maintenance loop.
- Log the selected count and the deleted rowcount separately
  (`scheduler.retention`). A persistent gap between them is a signal that
  concurrent activity is invalidating the batch and deserves investigation, not
  silent retry.

**Why the recheck is sufficient.** The deletion predicate is safe because each
clause it re-verifies has a monotone property between selection and deletion:

| Clause | Why it cannot become deletable after selection |
| --- | --- |
| `status IN (terminal)` | Terminal is absorbing. No code path moves a terminal job back to `queued`/`running`; recovery acts only on active rows and job creation inserts a new row with a new id. |
| `active_key IS NULL` | `active_key` is set only at insert and cleared only at `finish`/abandon/recovery. A terminal, `NULL` row cannot regain it. |
| `requested_at < :cutoff` | Immutable after insert. |
| `trigger = 'scheduled'`, `owner_kind = 'scheduled'` | Immutable after insert. |
| `NOT EXISTS audit_events` | Audit rows are never deleted, so once an audit row exists the clause stays false. It can only transition false → true, which makes the deletion *more* conservative. Re-checking it catches a row that gained an audit row after selection. |

So the only changes that can happen between selection and deletion either leave
the predicate true (nothing changed) or make it false (skip). There is no
transition in the unsafe direction.

Concurrency assumptions, stated explicitly:

1. No concurrent writer updates a selected row, because a terminal job has no
   writer: the owning worker's writes fail the status predicate, recovery
   ignores terminal rows, and job creation only inserts.
2. A second retention pass (another instance, or the next hour) may delete some
   of the same ids. `DELETE ... WHERE id IN (...)` with a smaller rowcount is
   correct; it is not an error.
3. Under PostgreSQL `READ COMMITTED` the `DELETE` re-evaluates its `WHERE`
   clause against the latest committed row version after any row-lock wait.
   Under SQLite, the `DELETE` takes the write lock and any concurrent writer
   waits on `busy_timeout`; a writer that committed first is seen by the
   predicate.
4. Audit insertion for a scheduled job is impossible today (scheduled jobs
   pass `actor=None`), and the `NOT EXISTS` recheck is the guard if that policy
   ever changes.
5. Retention never runs in the lease/job-creation transaction and never holds a
   lock across a provider call.

SQLite and PostgreSQL behavior:

- SQLite deletes free pages inside the file but do not shrink it. The file size
  is bounded by the historical peak, not by current row count. This is
  acceptable; do not run `VACUUM` automatically because it takes an exclusive
  lock and rewrites the database.
- PostgreSQL MVCC leaves dead tuples for autovacuum. Short batches avoid long
  bloat and lock contention.
- In both engines the `DELETE` re-checks every selection clause, so a row that
  becomes active, gains an audit reference, or falls outside the cutoff between
  selection and deletion cannot be removed.

### 11.5 Existing manual-job retention

There is no manual-job retention today. `RefreshJobStore.list` is paginated but
nothing deletes old rows (`refresh.py:774-778`). Manual jobs carry audit rows,
which are the accountability record for operator actions.

Recommendation: **the scheduler retention must not delete manual jobs.** A
separate manual-job retention policy, if ever needed, requires an explicit
decision about audit history and is out of scope. If manual rows become a size
problem, the first step is archival or a documented audit-retention policy, not
silent deletion.

### 11.6 SQLite versus PostgreSQL

| Concern | SQLite (development) | PostgreSQL (production) |
| --- | --- | --- |
| Lease atomicity | Conditional UPDATE obtains the write lock; `busy_timeout=5000` bounds contention | Conditional UPDATE is atomic under READ COMMITTED |
| Lease time | `CURRENT_TIMESTAMP`, one-second precision, UTC | `now()`, microsecond precision, timezone-aware |
| Tick cost | One upsert + one CAS + a few reads per 30 s | Negligible |
| Job retention | Batched deletes; file does not shrink | Batched deletes; autovacuum reclaims |
| Multiple processes | Works via file locking and `busy_timeout`, but not recommended for production parity | Native |

Do not enable WAL mode as part of this phase. It would change the storage
behavior of every existing table and belongs to a separate, explicitly reviewed
decision.

### 11.7 Transaction isolation

- The application uses the driver default: PostgreSQL `READ COMMITTED`, SQLite
  serialized writes.
- The conditional `UPDATE` is safe under READ COMMITTED because it re-evaluates
  the predicate after waiting for a concurrent writer's commit.
- If a deployment raises isolation to `REPEATABLE READ` or `SERIALIZABLE`, a
  lease CAS may fail with a serialization error. The scheduler must roll back
  and treat that tick as "not leader", not retry while assuming ownership.
- No transaction in the scheduler path may span an HTTP call. Lease validation,
  job insertion, and due advancement are one short transaction; the provider
  fetch happens after the commit, in the worker thread.
- A scheduled write performs **two** lease CAS updates and one job update in
  that transaction (Section 6.4.1). All three are single-row statements on
  indexed primary keys, so the transaction stays short and holds no lock
  across I/O. Under PostgreSQL, concurrent workers on different instances do
  not touch the same lease row unless they contend for leadership, which is
  the intended serialization point.
- A manual write touches only the instance lease and the job row. It never
  reads or locks the `scheduler` row, so manual work cannot be blocked by
  leadership contention.

## 12. Test plan

All tests are offline. No provider request and no real clock dependency.

### 12.1 Pure decision tests

- `next_occurrence(now, interval, phase)` returns aligned UTC times and skips
  to the next interval when the phase minute has passed.
- The complete 30-minute occurrence set for intervals 10/15/30 and phases 0/3/11
  is exactly `{0 U, 3 G, 10 U, 11 E, 18 G, 20 U}`, and its minimum circular gap
  is 1.
- The same calculation with phases 0/3/25 yields gaps `3, 7, 8, 2, 5, 5` and a
  minimum of 2, which is the proven upper bound for this interval set.
- Phase validation rejects `phase >= interval`.
- Jitter validator accepts `jitter_percent=0` for every valid phase set.
- Jitter validator **rejects** `jitter_percent=10` for phases 0/3/11 and names
  USGS `:10` → EONET `:11` with gap 1 as the binding pair.
- Jitter validator accepts `4` and rejects `5` at phases 0/3/11 with a 30 s tick
  (`10p/100 + 0.5 < 1`).
- Jitter is applied once, stays within `[0, J_i]`, and never moves a due time
  before `now`.
- Backoff sequence is `interval, 2×, 4×, 8×`, capped at the configured maximum.
- Backoff resets after a success.
- Transient categories (`timeout`, `unavailable`, `rate_limited`, `unknown`) do
  not trigger long backoff.
- Restart re-phasing skips missed occurrences and never schedules a catch-up
  burst.
- Due filtering respects `data_sources.enabled`.

### 12.2 Service tests with fakes

Use the existing patterns:

- fake clock: `backend/tests/test_refresh_phase1c2.py:56`
- recording executor: `backend/tests/test_refresh_phase1c2.py:67`
- fake HTTP client: `backend/tests/phase1b_support.py:40`
- temporary SQLite database fixtures from the backend suite

Scenarios:

1. Scheduler disabled → starting it creates no thread and no job; the liveness
   heartbeat still writes only `instance:<id>`.
2. Enabled, fake clock advanced 24 h, one instance → exactly 144 USGS, 96 GDACS,
   and 48 EONET jobs (±1 for the startup phase), one active job at a time.
3. Manual job active → a tick creates no row and `next_due_at` is unchanged.
4. Scheduled job active → manual `POST` returns 409, and the manual path is
   restored after completion.
5. Scheduled jobs set no cooldown; the next manual request is not delayed.
6. Scheduled jobs create zero `ingestion.refresh.*` audit rows.
7. GDACS `invalid_response` repeated → after the threshold, backoff grows and
   the number of jobs in the window drops as designed.
8. A successful provider keeps running on cadence while another provider is
   backed off.
9. Scheduler fault (exception inside a tick) is logged and the thread survives.
10. Executor submit failure after commit → job is `failed`/`queued` as designed,
    `next_due_at` remains advanced, and the next tick does not hot-loop.
11. Restart with overdue providers → no provider runs before its next aligned
    occurrence; no burst.
12. Retention deletes only old scheduled rows, never manual or active rows, and
    never rows with audit events.
13. **Retention recheck.** Take a selection batch, then, before running the
    deletion, (a) insert an audit row for one selected id and (b) mark another
    selected id ineligible via a simulated active state. The deletion removes
    only the remaining id and reports the rowcount. The audit row and the
    ineligible job survive.
14. **Retention never touches manual or legacy rows.** Seed one manual job with
    no audit rows and one legacy row (`owner_kind IS NULL`) older than the
    cutoff; both survive a full retention cycle.
15. **Sweeper orphan recovery.** With the scheduler disabled and no restart,
    seed an active manual job whose owner lease is absent and whose heartbeat is
    older than the grace → the periodic sweep recovers it within one interval.
16. **Concurrent sweepers.** Two sweepers run the same predicate against one
    database → one commits, the other reports `skipped_live`/zero rowcount, and
    exactly one outcome audit row exists for an actor-bearing job.

### 12.3 Fencing and multi-instance tests

Scheduled protocol:

1. Two lease stores against one database: one acquires, the other gets
   `rowcount=0`.
2. A stale leader's CAS after a steal returns `rowcount=0`; no job, provider
   state, or backoff write is committed.
3. Stale leader attempts to record a provider result → transaction fails the
   leader CAS and the job stays untouched.
4. Stale leader attempts `finish` → no terminal status is written.
5. Two schedulers start the same provider in the same tick → exactly one job
   row; the loser is `busy`, not an error.
6. Renewal by the same owner does not change `version`; a steal increments it.
7. Lease expiry while a worker is fetching → new leader cannot start a
   replacement until recovery clears `active_key`.
8. **Dual-authority denial, leader half.** Leader lease is live and owned, but
   its `version` is bumped by a steal (same `owner_id` after a re-acquire):
   every scheduled write returns `fence_lost`, no job row changes.
9. **Dual-authority denial, liveness half.** Liveness lease is live for the
   process but its `version` differs from the job's `owner_epoch`: every
   scheduled write returns `fence_lost` even though the leader CAS would pass.
10. **Dual-authority denial, liveness expired.** Liveness row deleted or
    expired while leadership stays live: scheduled writes are denied. This is
    the revision-3 R20 contradiction; the test asserts it cannot regress.
11. **Dual-authority denial, leader expired.** Leader row expired or deleted
    while liveness stays live: scheduled writes are denied.
12. **Epoch-pair mismatch.** A job whose `owner_epoch` matches but whose
    `scheduler_epoch` is stale is unwritable, and vice versa. Four
    combinations: `(match, match)` succeeds; the other three fail.
13. **Scheduled creation requires both.** `create_scheduled` with a live
    leader but an expired liveness lease returns `not_alive` and inserts no row
    and no due-time advance. With an expired leader and live liveness it returns
    `not_leader` and also inserts nothing.
14. **Self-abandon allowed only when the term is over.** With leadership lost
    and liveness live, the self-abandon marks the job `interrupted` and clears
    `active_key`. With the leader term still live, the same statement matches
    zero rows.
15. **Self-abandon never writes success or backoff.** After the cleanup write,
    the job status is `interrupted` in every variation, and
    `scheduler_provider_state` is unchanged.
16. **Self-abandon versus recovery race.** Both target one row; exactly one
    commits, the other sees `rowcount=0`, and the final state is identical.
17. **Late worker after abandon.** After a self-abandon or shutdown abandon
    commits, simulated provider-result and `finish` writes return `fence_lost`
    and leave the row byte-identical.

Manual protocol:

18. Instance A is not the scheduler leader (B is) → A's manual create, mark
    running, provider writes, and finish all succeed using A's liveness guard.
19. Instance A's scheduler is disabled → manual create and completion succeed;
    A never reads or writes the `scheduler` lease row.
20. Instance B attempts `mark_running`, provider write, or `finish` on A's manual
    job → rowcount 0 for every attempt; the job row and audit table are
    unchanged.
21. A's liveness lease expires and A self-re-acquires with `version+1` → A's
    write for a job created under the old epoch matches 0 rows; no `finish`.
22. Manual job creation with a stale liveness lease → no job row, safe 503, and
    no audit row.
23. A scheduled job's row is presented to the manual predicate (and vice versa)
    → rowcount 0. In particular, a manual write never matches a row with a
    non-null `scheduler_epoch`.
24. A manual job created while leadership is held by another instance is
    unaffected by a steal of that leadership: its writes still succeed.

Recovery:

25. A live instance lease prevents recovery of a **manual** job even with an old
    heartbeat.
26. A scheduled job is blocked from recovery only when **both** its instance
    lease and its matching leader term are live. If exactly one of the two is
    live and the other is dead, recovery proceeds after the heartbeat grace,
    and the recorded `evidence` field names the dead authority.
27. A dead instance lease plus stale heartbeat permits recovery of either kind.
28. A live scheduler leader lease with a dead instance lease does not block
    recovery (proves leadership is not recovery authority).
29. A dead leader term with a live instance lease permits recovery of a
    scheduled job after the heartbeat grace (proves the leader half is
    independent evidence).
30. A live leader term and a live instance lease block recovery, even if the
    heartbeat is older than the grace (false-positive guard).
31. Two recovery attempts → one conditional update wins; exactly one outcome
    audit row.
32. Recovery never rewrites `owner_kind`, `owner_id`, `owner_epoch`, or
    `scheduler_epoch`.
33. Recovery whose lease re-check fails because the owner renewed between
    selection and update → `rowcount = 0`, job unchanged.
34. A stale `NULL` `scheduler_epoch` on a scheduled row does not crash recovery;
    it falls back to the liveness half and remains `NULL`.
35. Recovery and startup recovery on the same process do not double-write; a
    parametrized test runs both sweep reasons against one candidate.

### 12.4 Lifecycle and regression tests

- App lifespan with scheduler disabled → liveness lease exists, no scheduled
  jobs, existing refresh tests unchanged (including
  `test_refresh_phase1c2.py:336`, which asserts `status["mode"] == "manual"`).
- App lifespan with scheduler enabled → leader lease acquired, thread started,
  both leases released on shutdown in the documented order.
- Test fixtures inject a no-op or auto-stopping liveness component so tests do
  not leak threads. This requires the `create_app(..., liveness=...)` injection
  point described in Section 4.4.
- Restart simulation on the same database → an interrupted job is recovered
  exactly once, idempotent on a second call.
- Contract tests for the additive `liveness`/`scheduler` status blocks and
  `trigger="scheduled"` job rows.
- Existing GDACS observability tests and reliability suites remain green.

Shutdown-specific tests, with a fake clock and a controllable worker whose
completion time is set by the test:

19. **Normal drain.** Scheduler `RUNNING`, job in flight, shutdown begins →
    state reaches `DRAINING`, the leader lease is renewed at least once during
    the drain, the worker finishes within grace, `finish` commits, then the
    leader lease and liveness lease are deleted in that order.
20. **Grace expiry.** Worker is held past the grace → `abandon_active` marks the
    job `interrupted`, clears `active_key`, preserves terminal provider results,
    writes the shutdown detail, then releases the leader lease.
21. **No new ticks.** During the entire drain, zero due evaluations and zero
    `next_due_at` changes occur; a provider that becomes due mid-drain waits for
    the next process.
22. **Manual requests rejected.** A manual `POST` during shutdown returns the
    safe shutdown error and creates no job row.
23. **Database down during drain.** Renewal and abandon fail; shutdown still
    completes; both lease rows remain until TTL and are then stealable.
24. **Late worker write.** After a simulated lease expiry during the drain, the
    worker's next guarded write matches 0 rows and `finish` is never called.
25. **Configuration validation.** `shutdown_grace >= scheduler_lease_ttl` or
    `>= liveness_lease_ttl` fails startup with a message naming both values.
26. **Crash simulation.** Skip the shutdown branch entirely → the existing
    recovery tests still produce one `interrupted` job after TTL + heartbeat
    grace.
27. **Abandon authority is kind-aware.** Grace expiry on a scheduled job uses
    the leader **and** liveness guards; with either lease already expired the
    abandon matches zero rows and leaves the job `running` for the sweeper. A
    manual job's abandon uses only the liveness guard and is unaffected by
    leadership state.
28. **Post-abandon fencing.** The test worker is released only after the
    abandon commits. Its next simulated provider-result write and its `finish`
    both return `fence_lost`; the job row is unchanged; no second outcome audit
    is written.
29. **Worker is not claimed stopped.** Immediately after abandon,
    `worker_idle` is `False` until the fake worker returns. The test asserts the
    distinction between "job interrupted in the database" and "thread finished".
30. **HTTP client not closed under a worker.** With `worker_idle=False` at
    shutdown, the injected HTTP client records zero `close()` calls and the
    event `refresh.client_close_deferred` is logged. With `worker_idle=True`,
    exactly one `close()` occurs.
31. **Sweeper always on.** Lifespan with the scheduler disabled still starts the
    sweeper and performs the boot sweep before the API serves requests.
32. **Startup ordering.** A seeded orphaned job is recovered by the boot sweep
    before any manual `POST` is accepted, so the first manual request does not
    see a stale `active_key`.
33. **Leadership loss in-flight.** Simulate a leader steal while a scheduled job
    is running with liveness still live: the scheduler enters
    `LEADERSHIP_LOST`, performs exactly one self-abandon, and does not attempt
    any other scheduled write.
34. **Status contract.** The status response includes `scheduler_epoch` on job
    objects (null for manual) and the `recovery` block; existing fields are
    unchanged and `mode` remains readable by current tests.

### 12.5 Explicit non-network guarantee

Scheduler unit tests inject a `start` spy and assert that no `IngestionService`
and no HTTP client were constructed. Integration tests use `FakeHttpClient` with
a call counter. Any test that would touch the network is a defect.

## 13. Deployment prerequisites

Before enabling the scheduler in any shared environment:

1. **Migration applied.** `alembic upgrade head` includes
   `20261106_0008_ingestion_scheduler`. The start command already runs it.
2. **Liveness and the recovery sweeper work even when scheduling is off.** The
   deployment must start both unconditionally. If either is omitted, manual-job
   recovery is unsafe: liveness is the ownership record and the sweeper is the
   only component that resolves an orphan without a restart. If both cannot be
   started, do not enable the scheduler.
3. **Always-on execution.** Render's free web plan suspends idle services; a
   suspended process runs no scheduler. Choose one:
   - an always-on instance (paid plan), or
   - a platform cron job that calls a protected endpoint with a dedicated
     machine credential, or
   - explicitly accept that automatic ingestion runs only while the service is
     awake.
4. **PostgreSQL** for production (already configured). SQLite is acceptable for
   local development with one process.
5. **Database clock authority.** Lease expiry uses database time. Ensure the
   database host is time-synchronized; do not substitute per-instance clocks.
6. **Configuration** present in the deployment environment: scheduler enable,
   intervals, phases, lease TTLs, liveness heartbeat, recovery graces, shutdown
   grace, and retention. `RESQNET_SCHEDULER_JITTER_PERCENT` must stay `0`
   unless the startup validator accepts a different value. Update
   `.env.example` in the implementation phase.
7. **Shutdown window.** The platform's SIGTERM-to-SIGKILL window must exceed
   `RESQNET_SHUTDOWN_GRACE_SECONDS + one provider call bound` (about 60 s + 40 s
   with defaults), otherwise the process is killed while the detached worker is
   still inside a provider request. That remains safe — every write is fenced —
   but every deploy degenerates to crash recovery and the abandon path is never
   exercised in production. If the platform window cannot be raised above
   100 s, lower the grace and accept more abandoned jobs; do not raise the grace
   above the lease TTLs, because startup validation will reject it.
8. **GDACS operational decision.** The feed is currently unparseable. Decide
   whether GDACS stays scheduled with backoff (recommended: yes, visible
   failure) or is temporarily disabled in `data_sources` (operator action, not
   a code change). Do not mark GDACS healthy or synthesize records.
9. **Operator visibility.** The Main Website copy must stop saying "no
   scheduler", and the Data Sources page should show the next due time.
10. **Log and retention review.** Confirm the log volume at 288 jobs/day and the
    14-day scheduled-job retention are acceptable to operations.
11. **Multi-instance proof.** If the instance count is ever greater than one,
    run the fencing, dual-authority, lease-disagreement, self-abandon,
    manual/scheduled separation, sweeper, and shutdown tests against
    PostgreSQL before enabling. In particular, prove that a scheduled write is
    denied by each half of the guard independently and that two concurrent
    sweeps recover a row exactly once. The design permits multi-instance
    operation, but it is only proven by those tests.
12. **Phase selection review.** The requested phases 0/3/11 produce a 1-minute
    minimum separation. If any operational issue appears from near-simultaneous
    due times, move EONET to `:25` (minimum separation 2, the proven maximum for
    these intervals) before enabling jitter, not after.
13. **Sweeper cost accepted.** The sweeper runs one indexed query per
    `max(60 s, 2 × liveness heartbeat)`. With the default it is one query per
    minute against a table with at most one active row and a 14-day retention
    window. Confirm this is acceptable to the database plan; it is far below
    the ingestion request rate it exists to protect.
14. **Retention reviewed with audit policy.** Confirm in writing that scheduled
    jobs must never gain audit rows (the policy that makes the `NOT EXISTS`
    guard a belt-and-braces check rather than the primary protection), and that
    manual jobs and audit rows are never deleted.

## 14. Risks and unresolved decisions

### 14.1 Risks

| Risk | Severity | Mitigation |
| --- | --- | --- |
| Lease CAS is omitted from a write path | High — duplicate scheduling or stale writes | One fenced-write helper per protocol used by every transaction; tests assert rowcount-0 aborts |
| Manual job accidentally requires scheduler leadership | High — manual refresh fails on every non-leader and when scheduling is disabled | `owner_kind` selects the guard in one place; tests 18–24 in Section 12.3 |
| Scheduled job accidentally skips one half of the guard | High — a process with dead liveness or dead leadership writes job state | The scheduled helper performs both CAS updates and the job predicate binds both epochs; tests 8–17 |
| Cross-instance job write | High — corrupted progress, false completion | Job predicate binds `owner_kind`, `owner_id`, both epochs; tests 20 and 23 prove rowcount 0 |
| Stale epoch after liveness re-acquire | Medium — a resumed process writes old job state | The job keeps its creation liveness epoch; re-acquire increments the row version; test 21 |
| Re-acquired leadership resumes an old job | Medium — a new term adopts in-flight work | `scheduler_epoch` is a second immutable fence on the job; test 12 |
| Two active schedulers due to a lease bug | High — duplicate provider calls | Lease CAS plus unique `active_key`; worst-case race tested |
| Recovery marks a live job interrupted | High — lost progress, misleading audit | Both authorities must be provably unusable plus heartbeat grace; inline re-check in the UPDATE; tests 25–30 and 33 |
| Recovery never happens for a live-liveness leader with dead leadership | High — permanent `active_key` deadlock (the revision-3 bug) | Leader half of the evidence rule plus the self-abandon; tests 14 and 29 |
| Orphaned job in a single process with scheduling off | High — active row blocks every future refresh | Always-on sweeper; tests 31 and 32 in Section 12.4 |
| Shutdown releases the fence before the job drains | High — every deploy turns a healthy job into `interrupted` | DRAINING keeps renewing both leases; release only after drain/abandon; tests 19–21 |
| `shutdown_grace` exceeds the lease TTL | High — fence expires mid-drain | Startup validation rejects it (Section 7.4.2) |
| HTTP client closed under a detached worker | Medium — indeterminate provider outcome, noisy errors | Conditional close by `worker_idle`; test 30 |
| Platform kill window shorter than grace + provider call | Medium — every deploy is a crash recovery | Document the required window (Section 13 item 7); fencing makes the outcome safe |
| Jitter silently removes the separation margin | Medium — two providers due in the same tick, serialized and delayed | Default 0; computed validator with tick margin; jitter tests in Section 12.1 |
| Retention deletes a job with audit history | High — broken accountability | Full predicate recheck in the `DELETE`, including `NOT EXISTS audit_events`; tests 13 and 14 in Section 12.2 |
| Retention deletes a manual or legacy job | High — lost operator history | `trigger='scheduled'` **and** `owner_kind='scheduled'` in both statements; test 14 |
| Retrying GDACS parse failure forever at cadence | Medium — provider load, noisy failures | Deterministic backoff with a cap; status shows `backoff_until` |
| Scheduled runs block the operator | Medium — manual refresh returns 409 | Skip ticks while busy; scheduled jobs set no cooldown |
| Job table growth | Medium — disk, query time | 14-day scheduled retention, batched, hourly |
| SQLite writer contention with API traffic | Low locally, medium if misused in prod | Small transactions, 5 s busy timeout, PostgreSQL for production |
| Clock skew between instances | Low | DB-clock lease decisions; UTC job timestamps |
| Liveness heartbeat fails silently | Medium — jobs become recoverable while alive | Log renewal failures; status shows lease expiry; self re-acquire with a new epoch |
| Render idle suspension silently stops ingestion | High for data freshness | Always-on instance or external trigger; show `last_finished_at` and freshness |
| Frontend still claims "no scheduler" after release | Medium — operator trust | Update copy in the same implementation phase |
| GDACS remains broken and looks like a scheduler failure | Medium — misdiagnosis | Provider-level job failure and sanitized detail already exist |
| Test suite starts real heartbeat threads | Low but disruptive | `create_app` injection for liveness, sweeper, and scheduler; no-op components in fixtures |

### 14.2 Unresolved decisions

1. **Per-provider concurrency.** Keep global single-flight (recommended) or
   introduce per-provider keys later? Decide after measuring run duration.
2. **Audit on scheduled failures.** Log-only (recommended) or one audit row per
   failure transition?
3. **Retention values.** 14 days for scheduled jobs is a proposal. Confirm
   against operational expectations. Manual-job retention remains undefined.
4. **Backoff cap.** 6 hours is a proposal.
5. **External trigger.** If the deployment cannot stay awake, is a machine
   credential acceptable, and how is it rotated?
6. **Fatal provider handling.** Never auto-disable a provider (recommended).
7. **GDACS disposition.** Keep scheduled with backoff, or disable operationally?
8. **`mode` semantics.** `"manual"` / `"scheduled"` is proposed. If a future
   client needs three states (`manual-only`, `manual+scheduled`, `paused`), the
   contract should be designed now.
9. **Event-write gating after lease loss.** Accept idempotent event and
   `data_sources` health writes from a stale in-flight fetch (recommended first
   step), or pass an ownership guard into `IngestionService._persist_event`
   transactions. Job and provider-progress state is already fenced in both
   options; the open question is only whether a fetch whose job was abandoned
   may still commit the data it legitimately downloaded. The recommended
   answer is yes: the events are real and idempotent, and rejecting them would
   discard a completed upstream request.
10. **Legacy grace during rolling upgrades.** 300 s is a proposal. Confirm the
    maximum acceptable delay before an old-code job becomes recoverable.
11. **Liveness in tests.** Injection via `create_app` (recommended) or a test-only
    environment switch. Injection avoids a production disable path.
12. **EONET phase: 11 or 25.** `11` matches the requested design and yields a
    1-minute minimum separation. `25` yields the proven maximum of 2. Choose
    before implementation, because changing a phase after deployment shifts
    every `next_due_at` once and must be treated as an operational change.
13. **Shutdown grace value.** 60 s is proposed so a typical 10–20 s job drains
    normally. Confirm the platform SIGTERM window in the target environment.
    A shorter grace produces more `interrupted` jobs on every deploy; a longer
    one delays leadership handover.
14. **Whether manual jobs should refresh the scheduler lease.** They must not.
    The only open question is whether an operator needs a status warning when
    scheduling is disabled (proposed: yes, informational only, no banner
    suggesting a fault).
15. **Self-abandon or recovery-only on leadership loss.** The design keeps the
    one-shot self-abandon because it releases `active_key` seconds after the
    loss instead of after the heartbeat grace, and because the cleanup is
    provably narrowable to an unwritable job. The alternative — never
    self-abandon and let the sweeper handle every loss — is simpler and has one
    fewer write path, at the cost of up to 180 s of blocked ingestion. Decide
    before implementation; the recovery rules are correct under both.
16. **HTTP client close policy for a detached worker.** Not closing (adopted)
    keeps the late provider call well-defined; closing always would let
    shutdown reclaim the client immediately but makes the in-flight result
    indeterminate. A third option — give the worker its own short-lived client
    — avoids the shared-resource question at the cost of connection reuse.
    Recommend the adopted policy until a measured problem appears.
17. **Sweep interval configurability.** The design derives
    `max(60 s, 2 × liveness heartbeat)` and adds no setting. If operators need
    to tune it, the only safe range is `>= 2 × heartbeat`; anything shorter can
    sweep during a single missed renewal.

## 15. Measurable acceptance criteria

Implementation is acceptable only when all of the following are demonstrated
with tests or recorded evidence:

1. **Disabled means disabled.** With `RESQNET_SCHEDULER_ENABLED=false`, a
   simulated 24-hour window creates zero scheduled jobs and starts no scheduler
   thread. The liveness lease exists and is renewed.
2. **Cadence accuracy.** With the scheduler enabled and a fake clock advanced
   24 hours on one instance, job counts are 144 USGS, 96 GDACS, and 48 EONET
   (±1 per provider for the startup phase).
3. **Phase correctness.** In a 30-minute UTC window, USGS runs at minutes
   0/10/20/30/40/50, GDACS at 3/18/33/48, EONET at 11/41, with no simultaneous
   occurrences and a computed minimum circular gap of 1 minute, reported by the
   test rather than asserted by hand.
4. **Jitter is off and validated.** The default `RESQNET_SCHEDULER_JITTER_PERCENT`
   is `0`; a nonzero value that violates any occurrence gap (including the tick
   margin) fails startup and names the binding pair, gap, and safe maximum.
   `10` is rejected for phases 0/3/11.
5. **Single-flight.** At no observed instant do two job rows hold
   `active_key='global'`.
6. **Scheduled fencing is dual.** A process cannot commit scheduled job
   creation, `next_due_at` advancement, backoff change, provider result,
   `finish`, or shutdown abandon unless **both** its leader CAS (matching
   `scheduler_epoch`) and its liveness CAS (matching `owner_epoch`) succeed.
   Denial is demonstrated independently for each half: a stolen leadership with
   live liveness, and an expired liveness with live leadership. Each denied
   attempt leaves the row unchanged.
7. **Manual fencing is independent.** A non-leader instance, and an instance
   with scheduling disabled, can create and complete a manual job. No manual
   write reads or mutates the `scheduler` lease row. A manual job succeeds while
   the leader lease is held by another instance, and a leadership steal during
   a manual job changes nothing.
8. **No cross-instance writes.** A second instance attempting any state write on
   another instance's job matches zero rows and writes no audit row.
9. **Epoch fencing.** After a liveness lease expiry and self re-acquire, the
   process cannot write a job created under the previous liveness epoch, and
   does not call `finish` for it. A leadership re-acquire is symmetric: the job
   created under the previous `scheduler_epoch` is not resumable.
10. **Multi-instance safety.** Two schedulers on one database for 24 simulated
    hours produce the same per-provider counts as one instance, with no
    duplicate job for the same provider inside one interval.
11. **Manual precedence.** A manual request during a scheduled job returns 409;
    a scheduled tick during a manual job creates no row; the manual request
    succeeds after the job finishes without waiting for a scheduled cooldown.
12. **Failure isolation.** A forced GDACS `invalid_response` leaves USGS and
    EONET `succeeded`, and the GDACS job is `failed` with category
    `invalid_response` and a bounded detail.
13. **No parse retry.** A GDACS parse failure results in exactly one provider
    fetch per job attempt; only transport errors consume the retry budget.
14. **Deterministic backoff.** After the configured consecutive failures, GDACS
    frequency drops to the capped backoff, and a success resets the counter.
15. **Restart without burst.** After a simulated six-hour outage, no provider
    runs at startup; each waits for its next aligned occurrence (plus startup
    delay; jitter is zero by default).
16. **Crash recovery.** Killing the process mid-job and restarting yields an
    `interrupted` job within TTL + grace, `active_key` cleared, preserved
    results for completed providers, and a successful manual refresh afterward.
17. **Live-owner protection is kind-aware.** A manual job whose owner instance
    lease is live is never marked interrupted by another instance. A scheduled
    job is protected only while **both** its owner instance lease and its
    matching `(owner_id, scheduler_epoch)` leader term are live; losing either
    one makes it recoverable after the heartbeat grace. A leader term held by an
    unrelated instance is never treated as evidence about a peer's job.
18. **Legacy safety.** A row with `owner_id=NULL` is not interrupted before the
    legacy grace, even when another process starts, and recovery does not
    invent an owner for it.
19. **Recovery idempotency.** Two concurrent recovery attempts produce one
    `interrupted` transition and one outcome audit row.
20. **Graceful drain.** With a job finishing inside the grace, shutdown keeps
    the leader lease renewed until the job's `finish` commits, then releases the
    leader lease and finally the liveness lease, in that order. The job's final
    status is the normal terminal status, not `interrupted`.
21. **Grace expiry abandon.** With a job held past the grace, shutdown marks it
    `interrupted` with cleared `active_key`, preserves terminal provider
    results, writes the fixed shutdown detail, releases the leader lease, and
    releases liveness last.
22. **No ticks during drain.** No due evaluation or `next_due_at` change occurs
    after shutdown starts, and a manual request during shutdown creates no job.
23. **Database-unavailable shutdown.** The process still exits, no partial write
    is left, and both leases expire and become stealable.
24. **Configuration validation.** Startup rejects
    `shutdown_grace >= min(scheduler TTL, liveness TTL)`, `phase >= interval`,
    `recovery_grace` below the computed provider bound, and any unsafe jitter
    value.
25. **Audit volume.** Scheduled jobs create zero `ingestion.refresh.*` audit
    rows; scheduler leadership transitions create exactly one row each.
26. **Retention safety.** Only old scheduled rows are deleted. The `DELETE`
    re-verifies `trigger='scheduled'`, `owner_kind='scheduled'`, terminal status,
    `active_key IS NULL`, `requested_at < cutoff`, and `NOT EXISTS` a matching
    `audit_events` row. Manual rows, legacy rows, active rows, and
    audit-referenced rows survive; audit rows are never deleted.
27. **Observability.** `GET /api/v1/ingestion/refresh/status` reports liveness
    (including epoch), scheduler state, enabled/running/leader, lease
    version/expiry, job `owner_kind`/`owner_epoch`/`scheduler_epoch`, the
    `recovery` block, and per-provider next-due/backoff values, with no URLs,
    tokens, headers, or payloads.
28. **No new runtime dependency.** `backend/requirements.txt` is unchanged.
29. **No regression.** The backend suite, GDACS observability tests, and manual
    refresh tests pass; the website build is unaffected except for the copy and
    status-display change delivered in the same phase.
30. **One write path per kind.** Every scheduled mutation—create, provider
    running, provider result, provider failure, finish, backoff, due-time
    advancement, shutdown abandon—is performed by the dual-guard helper, and
    every manual mutation by the liveness-only helper. A source audit confirms
    no direct `session.get`-and-mutate path remains for `refresh_jobs`
    (`refresh.py:663-684` is replaced).
31. **Self-abandon is bounded.** The leadership-loss cleanup performs exactly one
    conditional update, marks only `interrupted`, never writes success, backoff,
    or due time, and matches zero rows when the leader term is still live.
32. **Sweeper is always on.** With the scheduler disabled, the sweeper starts,
    runs the boot sweep before serving requests, and recovers an orphaned job
    within one interval without a restart.
33. **Worker lifecycle is documented and tested.** After abandonment the job row
    is `interrupted` and every subsequent job/provider-state write returns
    `fence_lost`; the design does not claim the worker thread stopped. Event and
    `data_sources` writes from the detached fetch remain possible and
    idempotent.
34. **HTTP client close is conditional.** The client is closed exactly once and
    only when `worker_idle` is true; otherwise
    `refresh.client_close_deferred` is logged and the client is left open until
    process exit.
35. **Retention deletion is transactional with its evidence.** A row that gains
    an audit reference or loses eligibility after selection is not deleted, and
    the selected-versus-deleted counts are logged separately.
36. **Documentation consistency.** No statement in this assessment contradicts
    the dual-authority protocol: a scheduled write always requires both guards,
    a manual write never depends on leadership, and recovery evidence is the
    inability to pass the full guard for the job's kind.

## 16. Explicit non-goals

- No scheduler implementation, no new thread, no migration, and no configuration
  change in Phase 3A.6, 3A.6.1, 3A.6.2, or 3A.6.3. Phase 3A.6.3 is documentation
  only.
- No retention deletion of manual jobs or audit rows, in this phase or any
  future phase without a separate, explicitly reviewed audit-retention policy.
- No change to GDACS parsing, no lenient parsing, and no fabricated records.
- No new provider, no change to existing provider feeds or intervals.
- No automatic notification, alert delivery, or escalation.
- No satellite scheduling. Satellite downloads have their own recovery path and
  are out of scope.
- No queue, broker, worker service, or orchestration platform.
- No frontend change in this phase.
- No change to the public `/health` contract or exposure of instance identity
  outside the operator-only status route.
- No production enablement. Enabling the scheduler is a later, explicitly
  authorized operational step.

## 17. Evidence index

| Topic | Evidence |
| --- | --- |
| Job creation and hardcoded trigger | `backend/app/ingestion/refresh.py:274-330` |
| Global single-flight | `backend/app/ingestion/refresh.py:46`, `backend/app/core/models.py:211-222` |
| Cooldown on create and finish | `backend/app/ingestion/refresh.py:303-318`, `:514` |
| Provider loop and isolation | `backend/app/ingestion/refresh.py:837-902` |
| Finish status and audit | `backend/app/ingestion/refresh.py:494-540` |
| Interrupted recovery | `backend/app/ingestion/refresh.py:591-661` |
| Executor and shutdown | `backend/app/ingestion/refresh.py:720-722`, `:809-811` |
| Status contract | `backend/app/ingestion/refresh_schemas.py:110-129` |
| Status mode literal | `backend/app/ingestion/refresh_schemas.py:117` |
| Audit model (nullable actor/org, plain entity_id) | `backend/app/core/models.py:141-153` |
| Refresh job model | `backend/app/core/models.py:196-231` |
| Audit entity_id is not a FK | `backend/migrations/versions/20261027_0001_initial_schema.py:106,114` |
| Refresh-job migration (no FKs) | `backend/migrations/versions/20261030_0004_refresh_jobs.py:30-50` |
| Enabled provider helper | `backend/app/ingestion/service.py:107-113` |
| Event upsert idempotency | `backend/app/ingestion/service.py:280-310` |
| Transport retry rules | `backend/app/ingestion/http.py:52-70`, `:127-160` |
| Timeout and retry settings | `backend/app/core/config.py:159-161`, `:263-269`, `:384-388` |
| Freshness thresholds | `backend/app/core/freshness.py:12-44` |
| SQLite busy timeout and PRAGMAs | `backend/app/core/database.py:12`, `:33-52` |
| Transaction scopes | `backend/app/core/database.py:66-80` |
| Unconditional `session.get`-then-mutate update | `backend/app/ingestion/refresh.py:663-684` |
| Non-waiting `close()` | `backend/app/ingestion/refresh.py:809-811` |
| Lifespan shutdown order (refresh service, then HTTP client, then satellite provider, then lock) | `backend/app/main.py:188-202` |
| `create_app(settings)` signature | `backend/app/main.py:114` |
| Audit `entity_id` plain `String(36)`, indexed | `backend/app/core/models.py:149` |
| `refresh_jobs` indexes and unique `active_key` | `backend/app/core/models.py:211-222` |
| Liveness/worker independent of HTTP call | `backend/app/ingestion/service.py:280-310` (event upsert), `backend/app/ingestion/refresh.py:837-902` (provider loop) |
| Lifespan recovery and shutdown order | `backend/app/main.py:117-202` |
| App construction and refresh wiring | `backend/app/main.py:205-266` |
| Test app lifecycle | `backend/tests/conftest.py:33-38` |
| Provider intervals | `backend/app/ingestion/providers/usgs.py:80`, `gdacs.py:179`, `eonet.py:153` |
| Deployment topology | `render.yaml` |
| Website "no scheduler" copy | `apps/main-web/src/pages/SourcesPage.tsx:240-249` |
| Existing scheduler gap | `docs/PHASE_3A_0_DISASTER_INTELLIGENCE_ASSESSMENT.md:277-286` |
| GDACS live failure evidence | `docs/PHASE_3A_5D_LIVE_GDACS_VERIFICATION_REPORT.md` |
| Test helpers | `backend/tests/test_refresh_phase1c2.py:56,67`, `backend/tests/phase1b_support.py:40` |
| Provider timeout and retry budget | `backend/app/core/config.py:159-161`, `backend/app/ingestion/http.py:52-70` |
| Revision-3 statements superseded by revision 4 | `docs/PHASE_3A_6_2_SCHEDULER_FINAL_CORRECTION_REPORT.md` §2.2, §6 |
| Phase 3A.6.3 contradiction and delta report | `docs/PHASE_3A_6_3_FINAL_FENCING_REVIEW_REPORT.md` |
| Earlier correction lineage | `docs/PHASE_3A_6_1_SCHEDULER_DESIGN_CORRECTION_REPORT.md` |
