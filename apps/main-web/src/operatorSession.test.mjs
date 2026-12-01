import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";

const ui = await loadTestModule();
const { createElement, renderToStaticMarkup, api, nav, router, operatorSession } = ui;

const NOW = Date.parse("2026-10-31T09:00:00Z");

function loginPayload(overrides = {}) {
  return {
    access_token: "header.payload.signature",
    token_type: "bearer",
    expires_in: 3600,
    user: {
      id: "user-1",
      organization_id: "org-1",
      email: "operator@example.test",
      role: "rescue_operator",
    },
    ...overrides,
  };
}

function fakeAuthApi(payload) {
  const calls = [];
  return {
    calls,
    async post(path, options) {
      calls.push({ path, options });
      return { data: payload, meta: { request_id: "req-1" } };
    },
  };
}

/* ------------------------------------------------------------------ */
/* Public-first routing                                                */
/* ------------------------------------------------------------------ */

test("every public route stays known and reachable without a session", () => {
  for (const path of nav.ENABLED_PATHS) {
    const route = router.parseHash(`#${path}`);
    assert.equal(route.isKnown, true, `${path} should be a known route`);
    assert.equal(route.path, path);
  }

  assert.equal(router.parseHash("").path, "/overview");
  assert.equal(router.parseHash("#/events?q=flood").isKnown, true);
  assert.equal(router.parseHash("#/events?q=flood").query.get("q"), "flood");
});

test("operator access is a known route but not a public navigation module", () => {
  const route = router.parseHash("#/operator?returnTo=%2Fsources");
  assert.equal(route.isKnown, true);
  assert.equal(route.path, "/operator");
  assert.equal(route.query.get("returnTo"), "/sources");

  assert.equal(nav.ENABLED_PATHS.has("/operator"), false);
  assert.equal(
    nav.allNavItems().some((item) => item.path === "/operator"),
    false,
  );
});

test("return destinations only accept known public pages", () => {
  assert.equal(operatorSession.sanitizeReturnTo("/events?q=flood"), "/events?q=flood");
  assert.equal(operatorSession.sanitizeReturnTo("#/map"), "/map");
  assert.equal(operatorSession.sanitizeReturnTo("/operator"), "/sources");
  assert.equal(operatorSession.sanitizeReturnTo("/operator?returnTo=%2Fmap"), "/sources");
  assert.equal(operatorSession.sanitizeReturnTo("https://evil.example/steal"), "/sources");
  assert.equal(operatorSession.sanitizeReturnTo("//evil.example"), "/sources");
  assert.equal(operatorSession.sanitizeReturnTo("/not-a-page"), "/sources");
  assert.equal(operatorSession.sanitizeReturnTo("x".repeat(600)), "/sources");
  assert.equal(operatorSession.sanitizeReturnTo(null), "/sources");

  assert.equal(
    operatorSession.operatorEntryPath("/sources"),
    "/operator?returnTo=%2Fsources",
  );
});

/* ------------------------------------------------------------------ */
/* Login contract                                                      */
/* ------------------------------------------------------------------ */

test("a rescue operator signs in through the existing login contract", async () => {
  const client = fakeAuthApi(loginPayload());
  const session = await operatorSession.loginOperator(
    client,
    { email: "  operator@example.test ", password: "correct horse battery" },
    NOW,
  );

  assert.equal(client.calls.length, 1);
  assert.equal(client.calls[0].path, "auth/login");
  assert.deepEqual(client.calls[0].options.body, {
    email: "operator@example.test",
    password: "correct horse battery",
  });
  assert.equal(client.calls[0].options.retries, 0);
  assert.equal(client.calls[0].options.token, undefined);

  assert.equal(session.token, "header.payload.signature");
  assert.equal(session.expiresAt, NOW + 3_600_000);
  assert.equal(session.user.role, "rescue_operator");
  assert.equal(session.user.organization_id, "org-1");
});

test("a non-operator account is rejected and its token is not kept", async () => {
  const client = fakeAuthApi(
    loginPayload({
      user: {
        id: "user-2",
        organization_id: "org-1",
        email: "citizen@example.test",
        role: "citizen",
      },
    }),
  );

  await assert.rejects(
    () =>
      operatorSession.loginOperator(
        client,
        { email: "citizen@example.test", password: "correct horse battery" },
        NOW,
      ),
    (error) =>
      error instanceof operatorSession.OperatorAccessError &&
      error.reason === "role" &&
      /rescue_operator/.test(error.message),
  );
});

test("unexpected login responses fail closed instead of inventing a session", async () => {
  for (const payload of [
    null,
    {},
    loginPayload({ token_type: "mac" }),
    loginPayload({ access_token: "" }),
    loginPayload({ expires_in: 0 }),
    loginPayload({ expires_in: "3600" }),
    loginPayload({ user: { id: "user-1" } }),
  ]) {
    await assert.rejects(
      () =>
        operatorSession.loginOperator(
          fakeAuthApi(payload),
          { email: "operator@example.test", password: "correct horse battery" },
          NOW,
        ),
      (error) =>
        error instanceof operatorSession.OperatorAccessError &&
        error.reason === "invalid_response",
    );
  }
});

test("login failures produce useful operator-facing messages", async () => {
  const rejected = new api.ApiError("http", "raw unauthorized", { status: 401 });
  assert.equal(operatorSession.describeOperatorError(rejected), "Invalid email or password.");

  const forbidden = new api.ApiError("http", "raw forbidden", { status: 403 });
  assert.match(operatorSession.describeOperatorError(forbidden), /not authorized/);

  const throttled = new api.ApiError("http", "raw throttle", { status: 429 });
  assert.match(operatorSession.describeOperatorError(throttled), /Too many sign-in attempts/);

  const offline = new api.ApiError("network", "raw network");
  assert.match(operatorSession.describeOperatorError(offline), /could not be reached/);

  const role = new operatorSession.OperatorAccessError(
    "role",
    operatorSession.OPERATOR_ROLE_MESSAGE,
  );
  assert.equal(
    operatorSession.describeOperatorError(role),
    operatorSession.OPERATOR_ROLE_MESSAGE,
  );
});

/* ------------------------------------------------------------------ */
/* Token lifetime                                                      */
/* ------------------------------------------------------------------ */

test("an expired token is never handed to a request", () => {
  const session = {
    token: "header.payload.signature",
    expiresAt: NOW,
    user: loginPayload().user,
  };

  assert.equal(operatorSession.sessionIsExpired(session, NOW), true);
  assert.equal(operatorSession.usableToken(session, NOW), null);
  assert.equal(
    operatorSession.usableToken(
      session,
      NOW - operatorSession.OPERATOR_EXPIRY_SKEW_MS - 1,
    ),
    session.token,
  );
  assert.equal(operatorSession.sessionIsExpired(null, NOW), true);
  assert.equal(operatorSession.usableToken(null, NOW), null);
});

test("a rejected refresh token is explained as a lost session", () => {
  const rejected = new api.ApiError("http", "raw unauthorized", { status: 401 });
  assert.equal(
    ui.refresh.describeRefreshError(rejected),
    operatorSession.OPERATOR_SESSION_EXPIRED_MESSAGE,
  );

  const forbidden = new api.ApiError("http", "raw forbidden", { status: 403 });
  assert.equal(
    ui.refresh.describeRefreshError(forbidden),
    operatorSession.OPERATOR_FORBIDDEN_MESSAGE,
  );
});

/* ------------------------------------------------------------------ */
/* No persistence and no anonymous protected calls                     */
/* ------------------------------------------------------------------ */

test("operator code never writes to browser persistent storage", async () => {
  const files = [
    "./lib/operatorSession.ts",
    "./data/OperatorSessionContext.tsx",
    "./pages/OperatorPage.tsx",
  ];
  for (const file of files) {
    const source = await readFile(new URL(file, import.meta.url), "utf8");
    assert.doesNotMatch(source, /localStorage\s*[.[]/, `${file} must not use localStorage`);
    assert.doesNotMatch(source, /sessionStorage\s*[.[]/, `${file} must not use sessionStorage`);
    assert.doesNotMatch(source, /document\.cookie\s*=/, `${file} must not set cookies`);
    assert.doesNotMatch(source, /indexedDB\.open/, `${file} must not use IndexedDB`);
    assert.doesNotMatch(source, /console\./, `${file} must not log session data`);
  }
});

test("the session provider starts anonymous, so a reload has no token to restore", async () => {
  const source = await readFile(
    new URL("./data/OperatorSessionContext.tsx", import.meta.url),
    "utf8",
  );
  assert.match(
    source,
    /useState<OperatorSession \| null>\(null\)/,
    "session state must initialise to null",
  );
  assert.doesNotMatch(source, /getItem|setItem/, "no storage read or write");
});

test("public reads stay unauthenticated while tokenised reads carry the bearer", async () => {
  const requests = [];
  const client = new api.ApiClient({
    baseUrl: "http://api.test/api/v1",
    fetchImpl: async (url, init) => {
      requests.push({ url, init });
      return new Response(
        JSON.stringify({ data: [], meta: { request_id: "req-1" } }),
        { status: 200, headers: { "content-type": "application/json" } },
      );
    },
  });

  await client.get("events");
  assert.equal(new Headers(requests[0].init.headers).has("authorization"), false);
  assert.match(String(requests[0].url), /\/api\/v1\/events$/);

  await client.get("events", { token: "header.payload.signature" });
  assert.equal(
    new Headers(requests[1].init.headers).get("authorization"),
    "Bearer header.payload.signature",
  );
});

/* ------------------------------------------------------------------ */
/* Operator page                                                       */
/* ------------------------------------------------------------------ */

function renderOperatorPage(returnTo = "/sources") {
  return renderToStaticMarkup(
    createElement(
      ui.OperatorSessionProvider,
      null,
      createElement(
        ui.AppDataProvider,
        null,
        createElement(ui.OperatorPage, { returnTo, onNavigate: () => {} }),
      ),
    ),
  );
}

test("the anonymous operator page renders a sign-in form and a public way back", () => {
  const html = renderOperatorPage("/sources");

  assert.ok(html.includes("OPERATOR ACCESS"));
  assert.ok(html.includes("Operator sign-in"));
  assert.ok(html.includes('name="email"'));
  assert.ok(html.includes('name="password"'));
  assert.match(html, /autocomplete="current-password"/i);
  assert.match(html, /minlength="12"/i);
  assert.ok(html.includes("Back to Data Sources"));
  assert.ok(html.includes("Browser memory only") === false);
  assert.ok(html.includes("No account is created here."));
  assert.ok(html.includes("existing rescue_operator role"));
});

test("missing VITE_API_BASE_URL in production renders a safe configuration state without crashing or falling back to localhost", () => {
  const html = renderToStaticMarkup(
    createElement(
      ui.OperatorSessionProvider,
      { env: {}, isProd: true },
      createElement(
        ui.AppDataProvider,
        { env: {}, isProd: true },
        createElement(ui.OperatorPage, {
          returnTo: "/sources",
          onNavigate: () => {},
        }),
      ),
    ),
  );

  assert.ok(html.includes("Live disaster data is unavailable"));
  assert.ok(html.includes("VITE_API_BASE_URL"));
  assert.equal(html.includes("localhost"), false);
  assert.equal(html.includes("127.0.0.1"), false);
});
