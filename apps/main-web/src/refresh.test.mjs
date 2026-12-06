import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";
import { NOW, makeDataSource } from "./test/fixtures.mjs";

const ui = await loadTestModule();
const { refresh, api, createElement } = ui;
const render = ui.renderToStaticMarkup;

const ZERO_TOTALS = {
  providers_total: 3,
  providers_completed: 0,
  providers_succeeded: 0,
  providers_failed: 0,
  received: 0,
  accepted: 0,
  rejected: 0,
  inserted: 0,
  updated: 0,
  duplicates: 0,
};

function makeProvider(overrides = {}) {
  return {
    provider_id: "gdacs",
    status: "pending",
    received: 0,
    accepted: 0,
    rejected: 0,
    inserted: 0,
    updated: 0,
    duplicates: 0,
    error_category: null,
    error_detail: null,
    started_at: null,
    finished_at: null,
    ...overrides,
  };
}

function makeJob(overrides = {}) {
  return {
    id: "job-1",
    status: "queued",
    trigger: "manual",
    requested_providers: ["gdacs", "eonet", "usgs"],
    providers: [
      makeProvider({ provider_id: "gdacs" }),
      makeProvider({ provider_id: "eonet" }),
      makeProvider({ provider_id: "usgs" }),
    ],
    totals: { ...ZERO_TOTALS },
    requested_at: "2026-10-30T07:00:00Z",
    started_at: null,
    finished_at: null,
    cooldown_until: null,
    error_category: null,
    error_detail: null,
    ...overrides,
  };
}

function statusData(overrides = {}) {
  return {
    mode: "manual",
    allowed_providers: ["gdacs", "eonet", "usgs"],
    active_job: null,
    latest_job: null,
    cooldown_active: false,
    cooldown_retry_after_seconds: 0,
    cooldown_until: null,
    ...overrides,
  };
}

function fakeApi() {
  const calls = { post: [], get: [] };
  const postQueue = [];
  const getQueue = [];
  return {
    calls,
    postQueue,
    getQueue,
    api: {
      async post(path, options) {
        calls.post.push({ path, options });
        const next = postQueue.shift();
        if (next instanceof Error) {
          throw next;
        }
        return { data: next, meta: { request_id: "req" } };
      },
      async get(path, options) {
        calls.get.push({ path, options });
        const next = getQueue.shift();
        if (next instanceof Error) {
          throw next;
        }
        return { data: next, meta: { request_id: "req" } };
      },
    },
  };
}

function controllerFor(client, overrides = {}) {
  const events = { jobs: [], active: [], errors: [], cooldowns: [], complete: 0 };
  const deps = {
    client,
    mode: "live",
    getToken: () => null,
    onJob: (job) => events.jobs.push(job),
    onActiveChange: (active) => events.active.push(active),
    onError: (message) => events.errors.push(message),
    onCooldown: (seconds) => events.cooldowns.push(seconds),
    onComplete: () => {
      events.complete += 1;
    },
    pollIntervalMs: 1,
    sleep: async () => {},
    now: () => NOW,
    ...overrides,
  };
  return { events, controller: new refresh.RefreshController(deps) };
}

/* ------------------------------------------------------------------ */
/* Availability and labels                                             */
/* ------------------------------------------------------------------ */

test("refresh availability distinguishes showcase, running, cooldown, and loading", () => {
  assert.equal(
    refresh.canTriggerRefresh({ mode: "live", job: null, cooldownSeconds: 0 }),
    true,
  );

  const showcase = refresh.refreshDisabledReason({
    mode: "showcase",
    job: null,
    cooldownSeconds: 0,
  });
  assert.match(showcase, /unavailable in offline showcase mode/);

  const running = refresh.refreshDisabledReason({
    mode: "live",
    job: makeJob({ status: "running" }),
    cooldownSeconds: 0,
  });
  assert.match(running, /already running/);

  const cooling = refresh.refreshDisabledReason({
    mode: "live",
    job: null,
    cooldownSeconds: 12,
  });
  assert.match(cooling, /available in 12s/);

  const loading = refresh.refreshDisabledReason({
    mode: "live",
    job: null,
    cooldownSeconds: 0,
    dataLoading: true,
  });
  assert.match(loading, /still loading/);
});

test("job labels and totals are derived from the API response only", () => {
  const running = makeJob({
    status: "running",
    totals: { ...ZERO_TOTALS, providers_completed: 1 },
  });
  assert.equal(refresh.refreshStatusLabel(running), "Refreshing 1/3 providers");
  assert.equal(refresh.refreshHint(running), "1/3 providers");
  assert.equal(refresh.isRefreshJobActive(running), true);

  const finished = makeJob({
    status: "partial",
    totals: {
      ...ZERO_TOTALS,
      providers_completed: 3,
      providers_succeeded: 2,
      providers_failed: 1,
      received: 30,
      accepted: 21,
      rejected: 1,
      inserted: 7,
      updated: 1,
      duplicates: 13,
    },
  });
  assert.equal(refresh.refreshStatusLabel(finished), "Refresh finished with provider errors");
  assert.deepEqual(refresh.refreshCounts(finished.totals), {
    newCount: 7,
    updatedCount: 1,
    duplicateCount: 13,
    rejectedCount: 1,
    failedProviders: 1,
  });
  assert.equal(refresh.isTerminalRefreshStatus(finished.status), true);
  assert.match(refresh.refreshHint(finished), /7 new/);
  assert.match(refresh.refreshHint(finished), /1 failed/);

  assert.equal(refresh.refreshProviderLabel(makeProvider({ status: "pending" })), "Queued");
  assert.equal(refresh.refreshProviderLabel(makeProvider({ status: "partial" })), "Partially succeeded");
  assert.equal(refresh.providerDisplayName("eonet"), "NASA EONET");
  assert.equal(refresh.providerDisplayName("unknown"), "UNKNOWN");
});

test("duration and cooldown use the job timestamps and a supplied clock", () => {
  const job = makeJob({
    status: "succeeded",
    started_at: "2026-10-30T07:00:00Z",
    finished_at: "2026-10-30T07:02:05Z",
  });
  assert.equal(refresh.formatRefreshDuration(job, NOW), "2m 05s");
  assert.equal(refresh.formatRefreshDuration(makeJob(), NOW), "Not started");

  const cooling = makeJob({ cooldown_until: "2026-10-30T07:05:30Z" });
  assert.equal(refresh.refreshCooldownRemaining(cooling, NOW), 330);
  assert.equal(refresh.refreshCooldownRemaining(cooling, NOW + 400_000), 0);
});

test("refresh errors explain conflicts, throttling, and unavailability safely", () => {
  const conflict = new api.ApiError("http", "raw", { status: 409 });
  assert.match(refresh.describeRefreshError(conflict), /already running/);

  const throttled = new api.ApiError("http", "raw", {
    status: 429,
    retryAfterSeconds: 9,
  });
  assert.match(refresh.describeRefreshError(throttled), /9 seconds/);
  assert.match(
    refresh.describeRefreshError(new api.ApiError("http", "raw", { status: 503 })),
    /unavailable/,
  );
  assert.match(
    refresh.describeRefreshError(new api.ApiError("http", "raw", { status: 422 })),
    /provider selection/,
  );
  assert.match(
    refresh.describeRefreshError(new api.ApiError("timeout", "raw")),
    /timed out/,
  );
});

/* ------------------------------------------------------------------ */
/* Job runner                                                          */
/* ------------------------------------------------------------------ */

test("refreshing all providers posts one empty body and polls to completion", async () => {
  const fake = fakeApi();
  fake.postQueue.push(
    makeJob({ status: "running", totals: { ...ZERO_TOTALS, providers_completed: 0 } }),
  );
  fake.getQueue.push(
    makeJob({ status: "running", totals: { ...ZERO_TOTALS, providers_completed: 2 } }),
  );
  fake.getQueue.push(
    makeJob({
      status: "succeeded",
      started_at: "2026-10-30T07:00:00Z",
      finished_at: "2026-10-30T07:00:20Z",
      totals: { ...ZERO_TOTALS, providers_completed: 3, providers_succeeded: 3 },
    }),
  );

  const seen = [];
  const result = await refresh.runRefreshJob(fake.api, {
    getToken: () => "test-token",
    onJob: (job) => seen.push(job.status),
    pollIntervalMs: 1,
    maxWaitMs: 60_000,
    now: () => NOW,
    sleep: async () => {},
  });

  assert.equal(result.status, "succeeded");
  assert.deepEqual(seen, ["running", "running", "succeeded"]);
  assert.equal(fake.calls.post.length, 1);
  assert.equal(fake.calls.post[0].path, "ingestion/refresh");
  assert.deepEqual(fake.calls.post[0].options.body, {});
  assert.equal(fake.calls.post[0].options.token, "test-token");
  assert.deepEqual(
    fake.calls.get.map((call) => call.path),
    ["ingestion/refresh/job-1", "ingestion/refresh/job-1"],
  );
  for (const call of fake.calls.get) {
    assert.equal(call.options.token, "test-token");
  }
});

test("refreshing one provider sends only that provider identifier", async () => {
  const fake = fakeApi();
  fake.postQueue.push(makeJob({ status: "succeeded", requested_providers: ["usgs"] }));

  const onJob = [];
  await refresh.runRefreshJob(fake.api, {
    providers: ["usgs"],
    getToken: () => "test-token",
    onJob: (job) => onJob.push(job),
    sleep: async () => {},
    now: () => NOW,
  });

  assert.deepEqual(fake.calls.post[0].options.body, { providers: ["usgs"] });
  assert.equal(fake.calls.get.length, 0);
  assert.equal(onJob.length, 2);
});

test("polling stops at a terminal status and never invents success", async () => {
  const fake = fakeApi();
  fake.postQueue.push(
    makeJob({
      status: "partial",
      totals: { ...ZERO_TOTALS, providers_completed: 3, providers_succeeded: 2, providers_failed: 1 },
    }),
  );

  let completed = 0;
  const result = await refresh.runRefreshJob(fake.api, {
    getToken: () => "test-token",
    onComplete: () => {
      completed += 1;
    },
    sleep: async () => {},
    now: () => NOW,
  });
  assert.equal(result.status, "partial");
  assert.equal(completed, 1);
  assert.equal(fake.calls.get.length, 0);
});

test("a stalled job raises a bounded polling timeout instead of hanging", async () => {
  const fake = fakeApi();
  fake.postQueue.push(makeJob({ status: "running" }));

  await assert.rejects(
    () =>
      refresh.runRefreshJob(fake.api, {
        getToken: () => "test-token",
        maxWaitMs: 0,
        pollIntervalMs: 1,
        now: () => NOW,
        sleep: async () => {},
      }),
    (error) => error instanceof refresh.RefreshPollTimeoutError,
  );
});

test("an aborted poll makes no further status requests", async () => {
  const fake = fakeApi();
  const aborted = new AbortController();
  aborted.abort();

  await assert.rejects(
    () =>
      refresh.pollRefreshJob(fake.api, makeJob({ status: "running" }), {
        getToken: () => "test-token",
        signal: aborted.signal,
        pollIntervalMs: 1,
        now: () => NOW,
        sleep: async () => {},
      }),
    (error) => error instanceof api.ApiError && error.code === "aborted",
  );
  assert.equal(fake.calls.get.length, 0);
});

/* ------------------------------------------------------------------ */
/* Controller guard and reload behaviour                               */
/* ------------------------------------------------------------------ */

test("showcase mode never posts, never polls, and explains why", async () => {
  const fake = fakeApi();
  const { events, controller } = controllerFor(fake.api, { mode: "showcase" });

  const result = await controller.start();
  assert.equal(result, null);
  assert.equal(fake.calls.post.length, 0);
  assert.equal(fake.calls.get.length, 0);
  assert.deepEqual(events.active, []);
  assert.equal(events.complete, 0);
  assert.match(events.errors[0], /unavailable in offline showcase mode/);
});

test("a repeated click while a job runs creates no second request", async () => {
  let release;
  const gate = new Promise((resolve) => {
    release = resolve;
  });
  const calls = [];
  let statusCalls = 0;
  const client = {
    async post(path, options) {
      calls.push({ path, options });
      await gate;
      return { data: makeJob({ status: "running" }), meta: { request_id: "req" } };
    },
    async get() {
      statusCalls += 1;
      return { data: makeJob({ status: "succeeded" }), meta: { request_id: "req" } };
    },
  };
  const { events, controller } = controllerFor(client);

  const first = controller.start();
  assert.equal(controller.isActive(), true);
  const second = await controller.start();
  assert.equal(second, null);
  assert.equal(calls.length, 1);

  release();
  const finished = await first;
  assert.equal(finished.status, "succeeded");
  assert.equal(statusCalls, 1);
  assert.equal(events.complete, 1);
  assert.deepEqual(events.active, [true, false]);
});

test("a completed job reloads datasets and applies the server cooldown", async () => {
  const fake = fakeApi();
  fake.postQueue.push(
    makeJob({
      status: "succeeded",
      started_at: "2026-10-30T07:00:00Z",
      finished_at: "2026-10-30T07:00:10Z",
      cooldown_until: "2026-10-30T07:05:20Z",
    }),
  );
  const { events, controller } = controllerFor(fake.api);

  const job = await controller.start();
  assert.equal(job.status, "succeeded");
  assert.equal(events.complete, 1);
  assert.equal(events.cooldowns.at(-1), 320);
});

test("conflict, cooldown, and storage errors surface as messages and reload state", async () => {
  const conflict = fakeApi();
  conflict.postQueue.push(
    new api.ApiError("http", "raw conflict", { status: 409 }),
  );
  const conflictRun = controllerFor(conflict.api);
  assert.equal(await conflictRun.controller.start(), null);
  assert.match(conflictRun.events.errors.at(-1), /already running/);
  assert.equal(conflictRun.events.complete, 1);

  const cooling = fakeApi();
  cooling.postQueue.push(
    new api.ApiError("http", "raw throttle", {
      status: 429,
      retryAfterSeconds: 12,
    }),
  );
  const coolingRun = controllerFor(cooling.api);
  assert.equal(await coolingRun.controller.start(), null);
  assert.match(coolingRun.events.errors.at(-1), /12 seconds/);
  assert.equal(coolingRun.events.cooldowns.at(-1), 12);

  const storage = fakeApi();
  storage.postQueue.push(
    new api.ApiError("http", "raw unavailable", { status: 503 }),
  );
  const storageRun = controllerFor(storage.api);
  assert.equal(await storageRun.controller.start(), null);
  assert.match(storageRun.events.errors.at(-1), /unavailable/);
  assert.equal(storageRun.events.complete, 1);
});

test("an active server job is adopted without a second POST", async () => {
  const fake = fakeApi();
  fake.getQueue.push(
    makeJob({ status: "succeeded", totals: { ...ZERO_TOTALS, providers_completed: 3 } }),
  );
  const { events, controller } = controllerFor(fake.api);

  const result = await controller.track(makeJob({ status: "running" }));
  assert.equal(result.status, "succeeded");
  assert.equal(fake.calls.post.length, 0);
  assert.equal(fake.calls.get.length, 1);
  assert.equal(events.complete, 1);
});

test("a terminal server job is displayed without polling or reloading", async () => {
  const fake = fakeApi();
  const { events, controller } = controllerFor(fake.api);
  const terminal = makeJob({ status: "failed" });

  const result = await controller.track(terminal);
  assert.equal(result, terminal);
  assert.equal(fake.calls.post.length, 0);
  assert.equal(fake.calls.get.length, 0);
  assert.equal(events.jobs.at(-1), terminal);
  assert.equal(events.complete, 0);
});

/* ------------------------------------------------------------------ */
/* Public refresh access & optional token handling                     */
/* ------------------------------------------------------------------ */

test("an anonymous visitor controller can start and poll a refresh without login", async () => {
  const fake = fakeApi();
  fake.postQueue.push(makeJob({ status: "queued" }));
  fake.getQueue.push(makeJob({ status: "succeeded", cooldown_until: "2026-10-30T07:00:30Z" }));
  const { events, controller } = controllerFor(fake.api, {
    getToken: () => null,
  });

  const job = await controller.start();
  assert.equal(job?.status, "succeeded");
  assert.equal(fake.calls.post.length, 1);
  assert.equal(fake.calls.post[0].options.token, undefined);
  assert.equal(fake.calls.get.length, 1);
  assert.equal(fake.calls.get[0].options.token, undefined);
  assert.deepEqual(events.active, [true, false]);
  assert.equal(events.cooldowns.at(-1), 30);
  assert.equal(events.complete, 1);
});

test("tracking a server job anonymously polls status cleanly without a token", async () => {
  const fake = fakeApi();
  fake.getQueue.push(makeJob({ status: "succeeded" }));
  const { events, controller } = controllerFor(fake.api, {
    getToken: () => null,
  });

  const result = await controller.track(makeJob({ status: "running" }));
  assert.equal(result?.status, "succeeded");
  assert.equal(fake.calls.post.length, 0);
  assert.equal(fake.calls.get.length, 1);
  assert.equal(fake.calls.get[0].options.token, undefined);
  assert.equal(events.complete, 1);
});

test("a rejected optional token clears session state cleanly", async () => {
  const fake = fakeApi();
  fake.postQueue.push(new api.ApiError("http", "raw unauthorized", { status: 401 }));
  let unauthorized = 0;
  const { events, controller } = controllerFor(fake.api, {
    getToken: () => "expired-token",
    onUnauthorized: () => {
      unauthorized += 1;
    },
  });

  assert.equal(await controller.start(), null);
  assert.equal(unauthorized, 1);
  assert.equal(events.complete, 0);
  assert.deepEqual(events.active, [true, false]);
});

test("a token cleared mid-poll finishes polling without resending dropped token", async () => {
  const fake = fakeApi();
  fake.postQueue.push(makeJob({ status: "running" }));
  fake.getQueue.push(makeJob({ status: "succeeded" }));
  let token = "test-token";
  const getToken = () => token;
  const { events, controller } = controllerFor(fake.api, { getToken });

  const pending = controller.start();
  token = null;
  const finished = await pending;
  assert.equal(finished?.status, "succeeded");
  assert.equal(fake.calls.post.length, 1);
  assert.equal(fake.calls.post[0].options.token, "test-token");
  assert.equal(fake.calls.get.length, 1);
  assert.equal(fake.calls.get[0].options.token, undefined);
  assert.deepEqual(events.active, [true, false]);
});

test("refresh errors describe 401, 403, 409, 429, and 5xx clearly and reset loading state", async () => {
  assert.match(
    refresh.describeRefreshError(new api.ApiError("http", "raw", { status: 403 })),
    /authorized|permission|role/i,
  );
  assert.match(
    refresh.describeRefreshError(new api.ApiError("http", "raw", { status: 502 })),
    /HTTP 502/,
  );

  const serverError = fakeApi();
  serverError.postQueue.push(new api.ApiError("http", "upstream failure", { status: 500 }));
  const run = controllerFor(serverError.api);
  assert.equal(await run.controller.start(), null);
  assert.deepEqual(run.events.active, [true, false]);
  assert.match(run.events.errors.at(-1), /HTTP 500/);
  assert.equal(run.events.complete, 1);
});

/* ------------------------------------------------------------------ */
/* Rendering                                                           */
/* ------------------------------------------------------------------ */

function panelProps(overrides = {}) {
  return {
    mode: "live",
    operatorSignedIn: true,
    operatorEntryPath: "/operator?returnTo=%2Fsources",
    job: null,
    status: statusData(),
    active: false,
    error: null,
    cooldownSeconds: 0,
    now: NOW,
    onRefreshAll: () => {},
    onRefreshProvider: () => {},
    onDismissError: () => {},
    ...overrides,
  };
}

function renderPanel(overrides = {}) {
  return render(createElement(ui.RefreshPanel, panelProps(overrides)));
}

test("the showcase panel explains that live refresh is unavailable", () => {
  const html = renderPanel({ mode: "showcase" });
  assert.ok(
    html.includes(
      "Live refresh is unavailable in offline showcase mode. This build never contacts providers or the ingestion API.",
    ),
  );
  assert.ok(html.includes("never calls the ingestion API"));
  assert.ok(html.includes("Unavailable offline"));
  assert.equal(html.includes("Refresh all providers"), false);
});

test("an anonymous visitor sees public refresh controls without operator sign-in", () => {
  const html = renderPanel({ operatorSignedIn: false });
  assert.equal(html.includes("Sign-in required"), false);
  assert.equal(html.includes("Provider ingestion is operator-only."), false);
  assert.ok(html.includes("Refresh all providers"));
  assert.ok(html.includes("rq-refresh-trigger"));
});

test("cooldown state renders countdown badge and disables refresh triggers", () => {
  const html = renderPanel({
    operatorSignedIn: false,
    cooldownSeconds: 24,
  });
  assert.ok(html.includes("Available in 24s"));
  assert.match(html, /disabled=""/);
  assert.match(html, /title="Refresh available in 24s\."/);
});

test("the live panel summarises job status, timing, totals, and provider errors", () => {  const job = makeJob({
    status: "partial",
    started_at: "2026-10-30T07:00:00Z",
    finished_at: "2026-10-30T07:02:05Z",
    providers: [
      makeProvider({
        provider_id: "gdacs",
        status: "succeeded",
        received: 20,
        accepted: 16,
        inserted: 5,
        updated: 1,
        duplicates: 10,
      }),
      makeProvider({
        provider_id: "eonet",
        status: "partial",
        received: 10,
        accepted: 5,
        inserted: 2,
        duplicates: 3,
        rejected: 1,
        error_detail: "1 record could not be validated",
      }),
      makeProvider({
        provider_id: "usgs",
        status: "failed",
        error_category: "timeout",
        error_detail: "The provider request timed out.",
      }),
    ],
    totals: {
      ...ZERO_TOTALS,
      providers_completed: 3,
      providers_succeeded: 2,
      providers_failed: 1,
      received: 30,
      accepted: 21,
      rejected: 1,
      inserted: 7,
      updated: 1,
      duplicates: 13,
    },
  });
  const html = renderPanel({ job });

  assert.ok(html.includes("Refresh finished with provider errors"));
  assert.ok(html.includes("2m 05s"));
  assert.ok(html.includes("New"));
  assert.ok(html.includes(">7</strong>"));
  assert.ok(html.includes("Unchanged / duplicate"));
  assert.ok(html.includes(">13</strong>"));
  assert.ok(html.includes("Failed providers"));
  assert.ok(html.includes("NASA EONET"));
  assert.ok(html.includes("Partially succeeded"));
  assert.ok(html.includes("1 record could not be validated"));
  assert.ok(html.includes("The provider request timed out."));
  assert.ok(html.includes("Refresh all providers"));
  assert.match(html, /aria-label="Refresh NASA EONET only"/);
  assert.equal(html.includes('disabled=""'), false);
});

test("a running job shows provider progress and disables further triggers", () => {
  const job = makeJob({
    status: "running",
    started_at: "2026-10-30T07:00:00Z",
    providers: [
      makeProvider({ provider_id: "gdacs", status: "succeeded", inserted: 3 }),
      makeProvider({ provider_id: "eonet", status: "running" }),
      makeProvider({ provider_id: "usgs" }),
    ],
    totals: { ...ZERO_TOTALS, providers_completed: 1, providers_succeeded: 1 },
  });
  const html = renderPanel({ job, active: true });

  assert.match(html, /role="progressbar"/);
  assert.match(html, /aria-valuenow="1"/);
  assert.match(html, /aria-valuemax="3"/);
  assert.ok(html.includes("Refreshing"));
  assert.ok(html.includes('disabled=""'));
  assert.ok(html.includes("A live refresh is already running."));
});

test("a refresh error is announced and dismissible", () => {
  const html = renderPanel({
    error: "A live refresh is already running. Wait for it to finish.",
  });
  assert.match(html, /role="alert"/);
  assert.ok(html.includes("A live refresh is already running. Wait for it to finish."));
  assert.ok(html.includes("Dismiss refresh error"));
});

test("with no job the panel states that nothing has been requested", () => {
  const html = renderPanel();
  assert.ok(html.includes("No refresh job has been requested from this browser."));
  assert.ok(html.includes("Refresh all providers"));
});

test("provider cards show per-provider refresh results and errors", () => {
  const html = render(
    createElement(ui.DataSourceCard, {
      source: makeDataSource(),
      now: NOW,
      refreshProgress: makeProvider({
        provider_id: "gdacs",
        status: "partial",
        inserted: 5,
        updated: 1,
        duplicates: 10,
        error_detail: "1 record could not be validated",
      }),
      onRefresh: () => {},
      refreshDisabled: false,
    }),
  );

  assert.ok(html.includes("Refresh feed"));
  assert.ok(html.includes("Partially succeeded"));
  assert.ok(html.includes("5 new · 1 updated · 10 unchanged"));
  assert.ok(html.includes("1 record could not be validated"));
  assert.match(html, /aria-label="Refresh GDACS feed only"/);
  assert.equal(html.includes('disabled=""'), false);
});

test("provider cards expose a disabled reason while a refresh is unavailable", () => {
  const html = render(
    createElement(ui.DataSourceCard, {
      source: makeDataSource(),
      now: NOW,
      refreshProgress: null,
      onRefresh: () => {},
      refreshDisabled: true,
      refreshDisabledReason: "A live refresh is already running.",
    }),
  );

  assert.ok(html.includes("No refresh job result for this provider yet."));
  assert.match(html, /disabled=""/);
  assert.match(html, /title="A live refresh is already running\."/);
});

function shellProps(overrides = {}) {
  return {
    route: "/sources",
    connection: "online",
    lastCheckedAt: null,
    freshnessLabel: "just now",
    freshnessDetail: "Newest successful ingestion",
    searchValue: "",
    showcase: false,
    refreshing: false,
    refreshJob: null,
    refreshActive: false,
    refreshCooldownSeconds: 0,
    operatorSignedIn: true,
    operatorEmail: "operator@example.test",
    operatorHref: "/operator?returnTo=%2Fsources",
    operatorActive: false,
    navOpen: false,
    notice: null,
    onNavigate: () => {},
    onSearch: () => {},
    onRefresh: () => {},
    onOpenNav: () => {},
    onCloseNav: () => {},
    onModuleUnavailable: () => {},
    onDismissNotice: () => {},
    ...overrides,
  };
}

function renderShell(overrides = {}) {
  return render(
    createElement(ui.AppShell, shellProps(overrides), createElement("p", null, "Page")),
  );
}

test("the header shows public refresh alongside the operator access link", () => {
  const html = renderShell({ operatorSignedIn: false, operatorEmail: null });
  assert.ok(html.includes("rq-refresh-button"));
  assert.ok(html.includes("Start manual live refresh"));
  assert.match(
    html,
    /<a[^>]*class="rq-operator-entry"[^>]*href="#\/operator\?returnTo=%2Fsources"/,
  );
  assert.ok(html.includes("Operator"));
});

test("the header only spins while a job runs and shows provider progress", () => {
  const idle = renderShell();
  assert.match(idle, /data-active="false"/);
  assert.equal(idle.includes('data-active="true"'), false);
  assert.match(idle, /aria-busy="false"/);

  const running = renderShell({
    refreshJob: makeJob({
      status: "running",
      totals: { ...ZERO_TOTALS, providers_completed: 1 },
    }),
    refreshActive: true,
  });
  assert.match(running, /data-active="true"/);
  assert.match(running, /aria-busy="true"/);
  assert.ok(running.includes("1/3"));
  assert.match(running, /disabled=""/);

  const cooling = renderShell({ refreshCooldownSeconds: 20 });
  assert.ok(cooling.includes("20s"));
  assert.match(cooling, /disabled=""/);
  assert.match(cooling, /Refresh available in 20s\./);
});

test("refresh panel disables triggers when no providers are registered", () => {
  const html = renderPanel({
    status: statusData({ allowed_providers: [] }),
  });
  assert.match(html, /disabled=""/);
  assert.match(html, /title="No ingestion providers are registered on this server\."/);
});

test("historical interrupted job never keeps panel or header in refreshing state", () => {
  const interrupted = makeJob({
    id: "078183d4-7fe2-46de-95b4-3885a7f72144",
    status: "interrupted",
    requested_at: "2026-12-03T06:34:26Z",
    finished_at: "2026-12-03T08:21:54Z",
    error_category: "unknown",
    error_detail: "refresh job was interrupted by a server restart",
  });

  const reconciled = refresh.reconcileRefreshStatus(
    {
      job: null,
      active: false,
      isHistorical: false,
      history: [],
      sessionJobId: null,
    },
    statusData({ active_job: null, latest_job: interrupted }),
    { controllerActive: false },
  );

  assert.equal(reconciled.active, false);
  assert.equal(reconciled.isHistorical, true);
  assert.equal(reconciled.jobToTrack, null);
  assert.equal(reconciled.job?.id, interrupted.id);
  assert.equal(reconciled.history.length, 1);

  const panelHtml = renderPanel({
    job: reconciled.job,
    active: reconciled.active,
    isHistorical: reconciled.isHistorical,
    status: statusData({ active_job: null, latest_job: interrupted }),
  });
  assert.ok(panelHtml.includes("Refresh interrupted by a server restart"));
  assert.ok(panelHtml.includes("Last recorded server refresh (historical)"));
  assert.ok(panelHtml.includes("Refresh all providers"));
  assert.equal(panelHtml.includes(">Refreshing<"), false);
  assert.equal(panelHtml.includes('disabled=""'), false);

  const shellHtml = renderShell({
    refreshJob: reconciled.job,
    refreshActive: reconciled.active,
  });
  assert.match(shellHtml, /data-active="false"/);
  assert.match(shellHtml, /aria-busy="false"/);
  assert.ok(shellHtml.includes(">Refresh<"));
  assert.equal(shellHtml.includes('disabled=""'), false);
});

test("reconcileRefreshStatus protects in-flight requests, stale cache, timeouts, and history", () => {
  const olderInterrupted = makeJob({
    id: "00000000-0000-0000-0000-000000000001",
    status: "interrupted",
    requested_at: "2026-12-03T06:34:26Z",
  });
  const newerSucceeded = makeJob({
    id: "00000000-0000-0000-0000-000000000002",
    status: "partial",
    requested_at: "2026-12-03T16:29:56Z",
    totals: { ...ZERO_TOTALS, providers_completed: 3, providers_succeeded: 2, providers_failed: 1, inserted: 397 },
  });

  // 1. In-flight POST/poll must never be overwritten by an older latest_job from /status.
  const duringStart = refresh.reconcileRefreshStatus(
    {
      job: null,
      active: true,
      isHistorical: false,
      history: [olderInterrupted],
      sessionJobId: null,
    },
    statusData({ active_job: null, latest_job: olderInterrupted }),
    { controllerActive: true },
  );
  assert.equal(duringStart.active, true);
  assert.equal(duringStart.job, null);

  // 2. Stale cached status response carrying older latest_job cannot override newer job.
  const staleCache = refresh.reconcileRefreshStatus(
    {
      job: newerSucceeded,
      active: false,
      isHistorical: false,
      history: [newerSucceeded],
      sessionJobId: newerSucceeded.id,
    },
    statusData({ active_job: null, latest_job: olderInterrupted }),
    { controllerActive: false },
  );
  assert.equal(staleCache.job?.id, newerSucceeded.id);
  assert.deepEqual(
    staleCache.history.map((item) => item.id),
    [newerSucceeded.id, olderInterrupted.id],
  );

  // 3. New summary replaces current panel while preserving older interrupted job in history.
  const panelWithHistory = renderPanel({
    job: staleCache.job,
    active: false,
    isHistorical: false,
    history: staleCache.history,
    status: statusData({ active_job: null, latest_job: newerSucceeded }),
  });
  assert.ok(panelWithHistory.includes("Refresh finished with provider errors"));
  assert.ok(panelWithHistory.includes("Previous refresh history"));
  assert.ok(panelWithHistory.includes("Refresh interrupted by a server restart"));

  // 4. Failed /status check clears stale active running job so button resets to idle.
  const running = makeJob({ id: "running-1", status: "running" });
  const afterFailure = refresh.reconcileRefreshStatus(
    {
      job: running,
      active: false,
      isHistorical: false,
      history: [],
      sessionJobId: null,
    },
    null,
    { controllerActive: false, failed: true },
  );
  assert.equal(afterFailure.active, false);
  assert.equal(afterFailure.job, null);

  // 5. Timed-out active job does not re-enter automatic track loop, while active non-timed-out does.
  const noLoop = refresh.reconcileRefreshStatus(
    {
      job: running,
      active: false,
      isHistorical: false,
      history: [],
      sessionJobId: running.id,
    },
    statusData({ active_job: running, latest_job: olderInterrupted }),
    { controllerActive: false, timedOutJobId: running.id },
  );
  assert.equal(noLoop.active, false);
  assert.equal(noLoop.jobToTrack, null);

  const adopted = refresh.reconcileRefreshStatus(
    {
      job: null,
      active: false,
      isHistorical: false,
      history: [],
      sessionJobId: null,
    },
    statusData({ active_job: running, latest_job: olderInterrupted }),
    { controllerActive: false },
  );
  assert.equal(adopted.active, true);
  assert.equal(adopted.jobToTrack?.id, running.id);
});

test("terminal track releases active state and cancelled is treated as terminal", async () => {
  const fake = fakeApi();
  const { events, controller } = controllerFor(fake.api);
  const cancelled = makeJob({ status: "cancelled" });

  assert.equal(refresh.isTerminalRefreshStatus("cancelled"), true);
  assert.equal(refresh.isRefreshJobActive(cancelled), false);
  assert.equal(refresh.refreshStatusLabel(cancelled), "Refresh cancelled");

  const result = await controller.track(cancelled);
  assert.equal(result, cancelled);
  assert.equal(events.active.at(-1), false);
  assert.equal(fake.calls.get.length, 0);
});
