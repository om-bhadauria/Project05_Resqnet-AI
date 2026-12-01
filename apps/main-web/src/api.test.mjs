import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";

const ui = await loadTestModule();
const { api } = ui;

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function envelope(data = { status: "ok" }) {
  return { data, meta: { request_id: "req-1" } };
}

function listEnvelope(items = [], total = items.length) {
  return {
    data: items,
    meta: {
      request_id: "req-2",
      limit: 200,
      offset: 0,
      count: items.length,
      total,
    },
  };
}

function client(fetchImpl, options = {}) {
  return new api.ApiClient({
    baseUrl: "http://api.test/api/v1",
    fetchImpl,
    retries: 0,
    backoffMs: 0,
    sleep: async () => {},
    ...options,
  });
}

test("the API base URL comes from configuration with a documented fallback", () => {
  assert.equal(
    api.resolveApiBaseUrl({}),
    "http://localhost:8000/api/v1",
  );
  assert.equal(api.resolveApiBaseUrl(undefined), "http://localhost:8000/api/v1");
  assert.equal(
    api.resolveApiBaseUrl({ VITE_API_BASE_URL: "  " }),
    "http://localhost:8000/api/v1",
  );
  assert.equal(
    api.resolveApiBaseUrl({ VITE_API_BASE_URL: " https://api.example.org/v1/ " }),
    "https://api.example.org/v1",
  );
  // Production builds never fall back to localhost when VITE_API_BASE_URL is absent.
  assert.equal(api.resolveApiBaseUrl({}, { isProd: true }), "");
  assert.equal(api.resolveApiBaseUrl({ VITE_API_BASE_URL: "  " }, { isProd: true }), "");
  assert.equal(
    api.resolveApiBaseUrl(
      { VITE_API_BASE_URL: "https://api.resqnet.example/api/v1/" },
      { isProd: true },
    ),
    "https://api.resqnet.example/api/v1",
  );
  assert.throws(
    () => new api.ApiClient({ baseUrl: api.resolveApiBaseUrl({}, { isProd: true }) }),
    (error) => error instanceof api.ApiError && error.code === "configuration",
  );
});

test("query strings skip empty values and keep bounded numbers", () => {
  assert.equal(api.buildQueryString(undefined), "");
  assert.equal(
    api.buildQueryString({ empty: "", missing: null, absent: undefined }),
    "",
  );
  const query = api.buildQueryString({
    limit: 200,
    offset: 0,
    hazard: "urban flood",
  });
  assert.match(query, /^\?/);
  const params = new URLSearchParams(query.slice(1));
  assert.equal(params.get("limit"), "200");
  assert.equal(params.get("offset"), "0");
  assert.equal(params.get("hazard"), "urban flood");
});

test("a successful GET returns the parsed envelope and hits the expected URL", async () => {
  const calls = [];
  const http = client(async (url, init) => {
    calls.push({ url, init });
    return jsonResponse(envelope());
  });

  const result = await http.get("health");
  assert.deepEqual(result.data, { status: "ok" });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "http://api.test/api/v1/health");
  assert.equal(calls[0].init.method, "GET");
  assert.equal(calls[0].init.headers.Accept, "application/json");
});

test("a list GET validates pagination metadata at the boundary", async () => {
  const http = client(async () => jsonResponse(listEnvelope([{ id: "a" }], 41)));
  const result = await http.getList("events", {
    query: { limit: 200, offset: 0, bbox: "1,2,3,4" },
  });
  assert.deepEqual(result.data, [{ id: "a" }]);
  assert.equal(result.meta.total, 41);
  assert.equal(result.meta.limit, 200);

  const missingMeta = client(async () =>
    jsonResponse({ data: [], meta: { request_id: "only" } }),
  );
  await assert.rejects(
    () => missingMeta.getList("events"),
    (error) => error instanceof api.ApiError && error.code === "malformed_response",
  );
});

test("transient 5xx responses are retried a bounded number of times", async () => {
  let calls = 0;
  const http = client(
    async () => {
      calls += 1;
      if (calls < 3) {
        return jsonResponse(
          { error: { code: "unavailable", message: "Try later." } },
          503,
        );
      }
      return jsonResponse(envelope());
    },
    { retries: 2 },
  );

  const result = await http.get("health");
  assert.equal(result.data.status, "ok");
  assert.equal(calls, 3);
});

test("a 4xx error is not retried and keeps the server message", async () => {
  let calls = 0;
  const http = client(
    async () => {
      calls += 1;
      return jsonResponse(
        { error: { code: "not_found", message: "The event was not found." } },
        404,
      );
    },
    { retries: 2 },
  );

  await assert.rejects(
    () => http.get("events/missing"),
    (error) => {
      assert.ok(error instanceof api.ApiError);
      assert.equal(error.code, "http");
      assert.equal(error.status, 404);
      assert.equal(error.message, "The event was not found.");
      return true;
    },
  );
  assert.equal(calls, 1);
});

test("malformed bodies and envelopes fail loudly instead of rendering undefined", async () => {
  const badJson = client(async () => new Response("<html>gateway</html>", { status: 200 }));
  await assert.rejects(
    () => badJson.get("health"),
    (error) => error instanceof api.ApiError && error.code === "malformed_response",
  );

  const noMeta = client(async () => jsonResponse({ data: { status: "ok" } }));
  await assert.rejects(
    () => noMeta.get("health"),
    (error) => error instanceof api.ApiError && error.code === "malformed_response",
  );

  const dataNotArray = client(async () =>
    jsonResponse({ data: { not: "a list" }, meta: listEnvelope().meta }),
  );
  await assert.rejects(
    () => dataNotArray.getList("events"),
    (error) => error instanceof api.ApiError && error.code === "malformed_response",
  );
});

test("an aborted caller request fails before contacting the network", async () => {
  let calls = 0;
  const controller = new AbortController();
  controller.abort();
  const http = client(async () => {
    calls += 1;
    return jsonResponse(envelope());
  });

  await assert.rejects(
    () => http.get("events", { signal: controller.signal }),
    (error) => error instanceof api.ApiError && error.code === "aborted",
  );
  assert.equal(calls, 0);
});

test("aborting mid-flight cancels the request without retrying", async () => {
  let calls = 0;
  const controller = new AbortController();
  const http = client(
    (url, init) => {
      calls += 1;
      return new Promise((resolve, reject) => {
        init.signal.addEventListener("abort", () => {
          reject(new DOMException("Aborted", "AbortError"));
        });
        setTimeout(() => resolve(jsonResponse(envelope())), 50);
      });
    },
    { retries: 2 },
  );

  const pending = http.get("events", { signal: controller.signal });
  setTimeout(() => controller.abort(), 5);

  await assert.rejects(
    () => pending,
    (error) => error instanceof api.ApiError && error.code === "aborted",
  );
  assert.equal(calls, 1);
});

test("a timeout is classified separately and respects the retry bound", async () => {
  let calls = 0;
  const http = client(
    (url, init) => {
      calls += 1;
      return new Promise((resolve, reject) => {
        init.signal.addEventListener("abort", () => {
          reject(new DOMException("Aborted", "AbortError"));
        });
      });
    },
    { retries: 1, timeoutMs: 10 },
  );

  await assert.rejects(
    () => http.get("health"),
    (error) => {
      assert.ok(error instanceof api.ApiError);
      assert.equal(error.code, "timeout");
      assert.equal(error.retriable, true);
      return true;
    },
  );
  assert.equal(calls, 2);
});

test("network failures are wrapped and retried", async () => {
  let calls = 0;
  const http = client(
    async () => {
      calls += 1;
      throw new TypeError("fetch failed");
    },
    { retries: 1 },
  );

  await assert.rejects(
    () => http.get("health"),
    (error) => error instanceof api.ApiError && error.code === "network",
  );
  assert.equal(calls, 2);
});

test("concurrent identical GETs share a single network request", async () => {
  let calls = 0;
  const http = client(async () => {
    calls += 1;
    await new Promise((resolve) => setTimeout(resolve, 5));
    return jsonResponse(envelope());
  });

  const [first, second] = await Promise.all([
    http.get("health"),
    http.get("health"),
  ]);
  assert.deepEqual(first.data, second.data);
  assert.equal(calls, 1);
});

test("a client without a base URL refuses to construct by default", () => {
  assert.throws(
    () => new api.ApiClient({ baseUrl: "  " }),
    (error) => error instanceof api.ApiError && error.code === "configuration",
  );
});

test("createConfiguredApiClient allows safe render in unconfigured production and fails requests cleanly", async () => {
  const unconfigured = api.createConfiguredApiClient({}, { isProd: true });
  assert.equal(unconfigured.isConfigured, false);
  assert.equal(unconfigured.baseUrl, "");

  for (const op of [
    () => unconfigured.get("health"),
    () => unconfigured.getList("events"),
    () => unconfigured.post("auth/login", { body: {} }),
    () => unconfigured.patch("incidents/1", { body: {} }),
  ]) {
    await assert.rejects(
      op,
      (error) =>
        error instanceof api.ApiError &&
        error.code === "configuration" &&
        /VITE_API_BASE_URL/.test(error.message),
    );
  }

  const configured = api.createConfiguredApiClient(
    { VITE_API_BASE_URL: "https://api.resqnet.example/api/v1/" },
    { isProd: true },
  );
  assert.equal(configured.isConfigured, true);
  assert.equal(configured.baseUrl, "https://api.resqnet.example/api/v1");
});

test("helpers expose abort state and a readable message", () => {
  const aborted = new api.ApiError("aborted", "Cancelled.");
  assert.equal(api.isAbortError(aborted), true);
  assert.equal(api.isAbortError(new Error("boom")), false);
  assert.equal(api.errorMessage(aborted), "Cancelled.");
  assert.equal(api.errorMessage(new Error("boom")), "boom");
  assert.equal(api.errorMessage(null), "An unexpected error occurred.");
});

test("POST sends a JSON body and never retries by default", async () => {
  const calls = [];
  const http = client(async (url, init) => {
    calls.push({ url, init });
    return jsonResponse(
      { error: { code: "unavailable", message: "Try later." } },
      503,
    );
  });

  await assert.rejects(
    () => http.post("ingestion/refresh", { body: {} }),
    (error) => {
      assert.ok(error instanceof api.ApiError);
      assert.equal(error.status, 503);
      return true;
    },
  );

  assert.equal(calls.length, 1);
  assert.equal(calls[0].init.method, "POST");
  assert.equal(calls[0].init.body, "{}");
  assert.equal(calls[0].init.headers["Content-Type"], "application/json");
  assert.equal(calls[0].url, "http://api.test/api/v1/ingestion/refresh");
});

test("POST returns the parsed envelope and can opt into bounded retries", async () => {
  let calls = 0;
  const http = client(
    async () => {
      calls += 1;
      if (calls === 1) {
        return jsonResponse({ error: { message: "Busy." } }, 503);
      }
      return jsonResponse(envelope({ id: "job-1", status: "queued" }));
    },
    { retries: 0 },
  );

  const first = http.post("ingestion/refresh", {
    body: { providers: ["usgs"] },
    retries: 1,
  });
  const result = await first;
  assert.equal(result.data.id, "job-1");
  assert.equal(calls, 2);
});

test("Retry-After is parsed on throttled responses", async () => {
  const http = client(async () =>
    new Response(
      JSON.stringify({
        error: { code: "refresh_cooldown", message: "Refresh is cooling down." },
      }),
      {
        status: 429,
        headers: {
          "Content-Type": "application/json",
          "Retry-After": "17",
        },
      },
    ),
  );

  await assert.rejects(
    () => http.post("ingestion/refresh", { body: {} }),
    (error) => {
      assert.ok(error instanceof api.ApiError);
      assert.equal(error.status, 429);
      assert.equal(error.retryAfterSeconds, 17);
      return true;
    },
  );
});
