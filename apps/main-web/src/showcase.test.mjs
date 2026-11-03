import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";

const ui = await loadTestModule();
const { showcase } = ui;

test("showcase mode is only enabled by an explicit build flag", () => {
  assert.equal(
    showcase.isShowcaseRequested({ VITE_SHOWCASE_MODE: "true" }),
    true,
  );
  assert.equal(
    showcase.isShowcaseRequested({ VITE_SHOWCASE_MODE: " TRUE " }),
    true,
  );
  assert.equal(
    showcase.isShowcaseRequested({ VITE_SHOWCASE_MODE: "1" }),
    false,
  );
  assert.equal(
    showcase.isShowcaseRequested({ VITE_SHOWCASE_MODE: "false" }),
    false,
  );
  assert.equal(showcase.isShowcaseRequested({}), false);
  assert.equal(showcase.isShowcaseRequested(undefined), false);
});

test("offline messaging never promises substitute data", () => {
  assert.match(showcase.OFFLINE_NOTICE, /does not substitute sample events/i);
  assert.match(showcase.SHOWCASE_BANNER, /No event data is loaded or simulated/i);
  assert.doesNotMatch(showcase.SHOWCASE_BANNER, /demo (events|data)/i);
});

test("connection states are distinct and honest", () => {
  assert.equal(showcase.describeConnection("online").label, "Connected");
  assert.equal(showcase.describeConnection("online").tone, "good");
  assert.equal(showcase.describeConnection("degraded").label, "Degraded");
  assert.equal(showcase.describeConnection("degraded").tone, "warn");
  assert.equal(showcase.describeConnection("offline").label, "Offline");
  assert.equal(showcase.describeConnection("offline").tone, "bad");
  assert.equal(showcase.describeConnection("checking").label, "Checking");
  assert.equal(showcase.describeConnection("checking").tone, "neutral");
  assert.doesNotMatch(showcase.describeConnection("offline").detail, /live data is available/i);
});

test("connection derivation treats health failure as offline, not degraded", () => {
  const base = { showcaseRequested: false, healthOk: true, datasetFailures: 0 };
  assert.equal(showcase.deriveConnectionMode(base), "online");
  assert.equal(
    showcase.deriveConnectionMode({ ...base, datasetFailures: 1 }),
    "degraded",
  );
  assert.equal(
    showcase.deriveConnectionMode({ ...base, healthOk: false }),
    "offline",
  );
  assert.equal(
    showcase.deriveConnectionMode({
      ...base,
      showcaseRequested: true,
      healthOk: false,
      datasetFailures: 3,
    }),
    "offline",
  );
});
