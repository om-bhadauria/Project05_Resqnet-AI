/**
 * Stage 0 tests for the renderer-only globe module: typed bridge validation,
 * coordinate/limit rejection, credential rejection, mapping separation, and
 * WebGL detection. These are pure Node tests; MapLibre itself is verified in a
 * browser, not here.
 */

import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";

const app = await loadTestModule();
const contract = app.globeContract;
const mapping = app.globeMapping;
const webgl = app.globeWebgl;
const bridgeModule = app.globeBridge;
const windowTransport = app.globeWindowTransport;

const EVENT = {
  eventId: "evt-1",
  hazard: "flood",
  hazardLabel: "Flood",
  title: "Flood near the river",
  latitude: 21.1,
  longitude: 78.2,
  freshness: "current",
  severity: "Orange",
  providerId: "gdacs",
};

const INCIDENT = {
  incidentId: "inc-1",
  category: "flood",
  summary: "Water entering homes",
  latitude: 19.1,
  longitude: 72.9,
  verificationStatus: "unverified",
  estimatedRisk: "elevated",
  isDemo: false,
};

function snapshot(payload = {}) {
  return {
    type: "public_events_snapshot",
    protocolVersion: contract.GLOBE_PROTOCOL_VERSION,
    payload: {
      revision: 1,
      events: [EVENT],
      incidents: [INCIDENT],
      ...payload,
    },
  };
}

function moduleMessage(type, payload) {
  return {
    type,
    protocolVersion: contract.GLOBE_PROTOCOL_VERSION,
    payload,
  };
}

test("accepts each initial module message with a valid payload", () => {
  const ready = contract.parseModuleMessage(
    moduleMessage("globe_ready", {
      mapLibreVersion: "6.16.0",
      webgl: true,
    }),
  );
  assert.equal(ready.ok, true);
  assert.equal(ready.value.type, "globe_ready");

  const requested = contract.parseModuleMessage(
    moduleMessage("request_public_events", { reason: "ready" }),
  );
  assert.equal(requested.ok, true);

  const event = contract.parseModuleMessage(
    moduleMessage("select_event", { eventId: "evt-1" }),
  );
  assert.equal(event.ok, true);

  const incident = contract.parseModuleMessage(
    moduleMessage("select_incident", { incidentId: "inc-1" }),
  );
  assert.equal(incident.ok, true);

  const location = contract.parseModuleMessage(
    moduleMessage("select_location", { latitude: -12.5, longitude: 179.9 }),
  );
  assert.equal(location.ok, true);

  const failure = contract.parseModuleMessage(
    moduleMessage("globe_error", {
      code: "webgl_unavailable",
      message: "No WebGL context.",
    }),
  );
  assert.equal(failure.ok, true);
});

test("rejects an unknown message type in both directions", () => {
  const fromModule = contract.parseModuleMessage(
    moduleMessage("call_any_method", {}),
  );
  assert.equal(fromModule.ok, false);
  assert.equal(fromModule.issue.code, "unknown_type");

  const fromHost = contract.parseHostMessage({
    type: "init",
    protocolVersion: 1,
    payload: {},
  });
  assert.equal(fromHost.ok, false);
  assert.equal(fromHost.issue.code, "unknown_type");
});

test("rejects unsupported protocol versions and extra fields", () => {
  const version = contract.parseModuleMessage({
    ...moduleMessage("select_event", { eventId: "evt-1" }),
    protocolVersion: 2,
  });
  assert.equal(version.ok, false);
  assert.equal(version.issue.code, "unsupported_protocol");

  const extra = contract.parseModuleMessage(
    moduleMessage("select_event", { eventId: "evt-1", chain: "other" }),
  );
  assert.equal(extra.ok, false);
  assert.equal(extra.issue.code, "unexpected_field");
});

test("rejects out-of-range, non-finite, and non-numeric coordinates", () => {
  const cases = [
    { latitude: 91, longitude: 0 },
    { latitude: -91, longitude: 0 },
    { latitude: 0, longitude: 180.5 },
    { latitude: Number.NaN, longitude: 0 },
    { latitude: 0, longitude: Number.POSITIVE_INFINITY },
    { latitude: "12", longitude: 0 },
  ];
  for (const payload of cases) {
    const parsed = contract.parseModuleMessage(
      moduleMessage("select_location", payload),
    );
    assert.equal(parsed.ok, false, JSON.stringify(payload));
    assert.equal(parsed.issue.code, "invalid_coordinates");
  }
});

test("rejects invalid identifiers and payloads that smuggle credentials", () => {
  const longId = contract.parseModuleMessage(
    moduleMessage("select_event", { eventId: "e".repeat(65) }),
  );
  assert.equal(longId.ok, false);
  assert.equal(longId.issue.code, "invalid_id");

  const token = contract.parseModuleMessage(
    moduleMessage("select_event", {
      eventId: "evt-1",
      access_token: "secret",
    }),
  );
  assert.equal(token.ok, false);
  assert.equal(token.issue.code, "credential_field");

  const nested = contract.parseHostMessage(
    snapshot({
      events: [{ ...EVENT, authorization: "Bearer secret" }],
    }),
  );
  assert.equal(nested.ok, false);
  assert.equal(nested.issue.code, "credential_field");

  const bridgeToken = contract.parseHostMessage({
    ...snapshot(),
    sessionToken: "abc",
  });
  assert.equal(bridgeToken.ok, false);
  assert.equal(bridgeToken.issue.code, "credential_field");
});

test("accepts a valid public snapshot and rejects duplicates and oversize lists", () => {
  const parsed = contract.parseHostMessage(snapshot());
  assert.equal(parsed.ok, true);
  assert.equal(parsed.value.payload.revision, 1);
  assert.equal(parsed.value.payload.events.length, 1);
  assert.equal(parsed.value.payload.incidents.length, 1);

  const duplicate = contract.parseHostMessage(
    snapshot({ events: [EVENT, EVENT] }),
  );
  assert.equal(duplicate.ok, false);
  assert.equal(duplicate.issue.code, "duplicate_id");

  const tooMany = contract.parseHostMessage(
    snapshot({
      events: Array.from(
        { length: contract.MAX_GLOBE_EVENTS + 1 },
        (_, index) => ({ ...EVENT, eventId: `evt-${index}` }),
      ),
    }),
  );
  assert.equal(tooMany.ok, false);
  assert.equal(tooMany.issue.code, "limit_exceeded");

  const badCoordinate = contract.parseHostMessage(
    snapshot({ incidents: [{ ...INCIDENT, latitude: 90.1 }] }),
  );
  assert.equal(badCoordinate.ok, false);
  assert.equal(badCoordinate.issue.code, "invalid_coordinates");
});

test("maps public records and keeps rejected reports off the layer", () => {
  const marker = mapping.markerFromGlobeEvent(EVENT);
  assert.equal(marker.eventId, EVENT.eventId);
  assert.equal(marker.providerId, "gdacs");
  assert.equal(marker.freshness, "current");

  const plotted = mapping.incidentMarkerFromGlobeIncident(INCIDENT);
  assert.equal(plotted.incidentId, "inc-1");
  assert.equal(plotted.estimatedRisk, "elevated");

  const rejected = mapping.incidentMarkerFromGlobeIncident({
    ...INCIDENT,
    incidentId: "inc-2",
    verificationStatus: "rejected",
  });
  assert.equal(rejected, null);

  const markers = mapping.plottableIncidentMarkers([
    INCIDENT,
    { ...INCIDENT, incidentId: "inc-2", verificationStatus: "rejected" },
    { ...INCIDENT, incidentId: "inc-3", isDemo: true },
  ]);
  assert.deepEqual(
    markers.map((entry) => entry.incidentId),
    ["inc-1", "inc-3"],
  );

  const counts = mapping.summarizeGlobeLayers([EVENT], [
    INCIDENT,
    { ...INCIDENT, incidentId: "inc-2", verificationStatus: "rejected" },
    { ...INCIDENT, incidentId: "inc-3", isDemo: true },
  ]);
  assert.deepEqual(counts, {
    officialEvents: 1,
    publicReports: 2,
    unverifiedReports: 2,
    demoReports: 1,
  });
});

test("bridge sends only validated messages and dispatches only valid ones", () => {
  const sent = [];
  let inbox = null;
  const received = [];
  const rejections = [];
  const transport = {
    send(raw) {
      sent.push(raw);
    },
    subscribe(handler) {
      inbox = handler;
      return () => undefined;
    },
  };
  const bridge = bridgeModule.createGlobeBridge({
    transport,
    onHostMessage: (message) => received.push(message),
    onRejected: (issue) => rejections.push(issue),
  });

  assert.equal(
    bridge.emit(
      moduleMessage("select_event", { eventId: "evt-1", access_token: "x" }),
    ),
    false,
  );
  assert.equal(sent.length, 0);
  assert.equal(rejections.at(-1).code, "credential_field");

  assert.equal(bridge.emit(moduleMessage("select_event", { eventId: "evt-1" })), true);
  assert.equal(sent.length, 1);
  assert.equal(JSON.parse(sent[0]).payload.eventId, "evt-1");
  assert.equal(JSON.parse(sent[0]).protocolVersion, 1);

  inbox({ type: "public_events_snapshot", protocolVersion: 1, payload: {} });
  assert.equal(received.length, 0);
  assert.equal(rejections.at(-1).code, "invalid_payload");

  inbox(snapshot());
  assert.equal(received.length, 1);
  assert.equal(received[0].type, "public_events_snapshot");

  assert.equal(bridge.receive({ type: "select_event", protocolVersion: 1, payload: { eventId: "evt-1" } }), null);
  assert.equal(received.length, 1);
  bridge.dispose();
});

test("window transport refuses wildcard and opaque origins", () => {
  assert.equal(windowTransport.parseHostOrigin("*"), null);
  assert.equal(windowTransport.parseHostOrigin("null"), null);
  assert.equal(windowTransport.parseHostOrigin(""), null);
  assert.equal(windowTransport.parseHostOrigin("http://127.0.0.1:5173"), null);
  assert.equal(
    windowTransport.parseHostOrigin("https://appassets.androidplatform.net/"),
    "https://appassets.androidplatform.net",
  );
});

test("window transport uses the injected native channel and trusted parent frame", () => {
  const sent = [];
  const nativeWindow = {
    ResqnetGlobeHost: {
      postMessage(raw) {
        sent.push(raw);
      },
    },
  };
  const native = windowTransport.createWindowTransport(nativeWindow, null);
  assert.ok(native);
  native.send("{\"type\":\"globe_ready\"}");
  assert.equal(sent.length, 1);

  const frameSent = [];
  const parent = {
    postMessage(raw, origin) {
      frameSent.push({ raw, origin });
    },
  };
  const frameWindow = {
    parent,
    addEventListener() {},
    removeEventListener() {},
  };
  const frame = windowTransport.createWindowTransport(
    frameWindow,
    "https://appassets.androidplatform.net",
  );
  assert.ok(frame);
  frame.send("payload");
  assert.deepEqual(frameSent, [
    { raw: "payload", origin: "https://appassets.androidplatform.net" },
  ]);

  const untrusted = windowTransport.createWindowTransport(
    { parent, addEventListener() {}, removeEventListener() {} },
    "http://insecure.example",
  );
  assert.equal(untrusted, null);
});

test("WebGL detection reports supported contexts and honest failures", () => {
  const webgl2 = webgl.detectWebglSupport(() => ({
    getContext: (type) => (type === "webgl2" ? {} : null),
  }));
  assert.equal(webgl2.supported, true);
  assert.equal(webgl2.context, "webgl2");

  const webgl1 = webgl.detectWebglSupport(() => ({
    getContext: (type) => (type === "webgl" ? {} : null),
  }));
  assert.equal(webgl1.supported, true);
  assert.equal(webgl1.context, "webgl");

  const none = webgl.detectWebglSupport(() => ({
    getContext: () => null,
  }));
  assert.equal(none.supported, false);
  assert.match(none.reason, /WebGL/);

  const blocked = webgl.detectWebglSupport(() => {
    throw new Error("blocked");
  });
  assert.equal(blocked.supported, false);
  assert.match(blocked.reason, /canvas/);
});
