import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";

const ui = await loadTestModule();
const { router } = ui;

test("an empty hash resolves to the overview page", () => {
  for (const hash of ["", "#", "#/", "   "]) {
    const route = router.parseHash(hash);
    assert.equal(route.path, "/overview");
    assert.equal(route.isKnown, true);
    assert.equal(route.query.toString(), "");
  }
});

test("hash paths and query strings are parsed without a server rewrite", () => {
  const route = router.parseHash("#/events?q=flood&freshness=stale");
  assert.equal(route.path, "/events");
  assert.equal(route.query.get("q"), "flood");
  assert.equal(route.query.get("freshness"), "stale");
  assert.equal(route.isKnown, true);
});

test("paths without a leading slash are normalised", () => {
  assert.equal(router.parseHash("#map").path, "/map");
  assert.equal(router.parseHash("#sources").path, "/sources");
});

test("unknown routes are marked as unknown rather than silently remapped", () => {
  const route = router.parseHash("#/unknown-route");
  assert.equal(route.path, "/unknown-route");
  assert.equal(route.isKnown, false);
});

test("satellite route is parsed as a known route", () => {
  const route = router.parseHash("#/satellite");
  assert.equal(route.path, "/satellite");
  assert.equal(route.isKnown, true);
});

test("hospitals route is parsed as a known route", () => {
  const route = router.parseHash("#/hospitals");
  assert.equal(route.path, "/hospitals");
  assert.equal(route.isKnown, true);
  assert.equal(router.documentTitle("/hospitals"), "Hospitals & Medical · RESQNET-AI");
});

test("shelters route is parsed as a known route", () => {
  const route = router.parseHash("#/shelters");
  assert.equal(route.path, "/shelters");
  assert.equal(route.isKnown, true);
  assert.equal(router.documentTitle("/shelters"), "Shelters & Safe Zones · RESQNET-AI");
});

test("resources route is parsed as a known route", () => {
  const route = router.parseHash("#/resources");
  assert.equal(route.path, "/resources");
  assert.equal(route.isKnown, true);
  assert.equal(router.documentTitle("/resources"), "Emergency Resources · RESQNET-AI");
});

test("toHref round-trips a path and optional query", () => {
  assert.equal(router.toHref("/overview"), "#/overview");
  const query = new URLSearchParams({ q: "heat wave" });
  assert.equal(router.toHref("/events", query), "#/events?q=heat+wave");
});

test("document titles are page-specific", () => {
  assert.equal(router.documentTitle("/overview"), "Overview · RESQNET-AI");
  assert.equal(
    router.documentTitle("/map"),
    "Global Disaster Map · RESQNET-AI",
  );
  assert.equal(
    router.documentTitle("/geospatial"),
    "Geospatial Workspace · RESQNET-AI",
  );
  assert.equal(
    router.documentTitle("/weather"),
    "Weather Intelligence · RESQNET-AI",
  );
  assert.equal(
    router.documentTitle("/earthquake"),
    "Earthquake Monitoring · RESQNET-AI",
  );
  assert.equal(
    router.documentTitle("/cyclone"),
    "Cyclone Monitoring · RESQNET-AI",
  );
  assert.equal(
    router.documentTitle("/flood"),
    "Flood Intelligence · RESQNET-AI",
  );
  assert.equal(
    router.documentTitle("/wildfire"),
    "Wildfire Monitoring · RESQNET-AI",
  );
  assert.equal(
    router.documentTitle("/analytics"),
    "Analytics & Insights · RESQNET-AI",
  );
  assert.equal(
    router.documentTitle("/reports"),
    "Reports & History · RESQNET-AI",
  );
  assert.equal(
    router.documentTitle("/risk"),
    "AI Risk Analysis · RESQNET-AI",
  );
  assert.equal(
    router.documentTitle("/satellite"),
    "Satellite Intelligence · RESQNET-AI",
  );
  assert.equal(
    router.documentTitle("/not-a-page"),
    "Page not found · RESQNET-AI",
  );
});
