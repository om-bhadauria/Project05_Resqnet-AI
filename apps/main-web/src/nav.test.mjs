import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";

const ui = await loadTestModule();
const { nav } = ui;

const EXPECTED_GROUPS = [
  "Overview",
  "Monitoring & Intelligence",
  "Response & Coordination",
  "Analytics & System",
];

const EXPECTED_ITEMS = [
  "Overview",
  "Global Disaster Map",
  "Disaster Events",
  "Weather Intelligence",
  "Cyclone Monitoring",
  "Earthquake Monitoring",
  "Flood Intelligence",
  "Wildfire Monitoring",
  "Satellite Intelligence",
  "AI Risk Analysis",
  "Incident Management",
  "Rescue Teams",
  "Safe Route Planning",
  "Hospitals & Medical",
  "Shelters & Safe Zones",
  "Emergency Resources",
  "Analytics & Insights",
  "Reports & History",
  "Data Sources",
  "Audit Trail",
];

test("sidebar exposes the four required groups in order", () => {
  assert.deepEqual(
    nav.NAV_GROUPS.map((group) => group.label),
    EXPECTED_GROUPS,
  );
});

test("sidebar exposes all 20 module names in the required order", () => {
  assert.deepEqual(
    nav.NAV_GROUPS.flatMap((group) => group.items.map((item) => item.label)),
    EXPECTED_ITEMS,
  );
});

test("only the implemented pages are enabled and routable", () => {
  const enabled = nav
    .allNavItems()
    .filter((item) => item.enabled)
    .map((item) => [item.label, item.path]);

  assert.deepEqual(enabled, [
    ["Overview", "/overview"],
    ["Global Disaster Map", "/map"],
    ["Disaster Events", "/events"],
    ["Weather Intelligence", "/weather"],
    ["Cyclone Monitoring", "/cyclone"],
    ["Earthquake Monitoring", "/earthquake"],
    ["Flood Intelligence", "/flood"],
    ["Wildfire Monitoring", "/wildfire"],
    ["Satellite Intelligence", "/satellite"],
    ["AI Risk Analysis", "/risk"],
    ["Incident Management", "/incidents"],
    ["Safe Route Planning", "/routes"],
    ["Hospitals & Medical", "/hospitals"],
    ["Shelters & Safe Zones", "/shelters"],
    ["Emergency Resources", "/resources"],
    ["Analytics & Insights", "/analytics"],
    ["Reports & History", "/reports"],
    ["Data Sources", "/sources"],
  ]);
});

test("every disabled module has no path and cannot navigate", () => {
  const disabled = nav.allNavItems().filter((item) => !item.enabled);
  assert.equal(disabled.length, 2);

  for (const item of disabled) {
    assert.equal(item.path, "", `${item.label} must not carry a route`);
    const selection = nav.handleNavSelection(item);
    assert.deepEqual(selection, {
      kind: "unavailable",
      label: item.label,
      message: "This module is planned but not yet available.",
    });
  }
});

test("selecting an enabled module always returns its route", () => {
  for (const path of [
    "/overview",
    "/map",
    "/events",
    "/incidents",
    "/routes",
    "/hospitals",
    "/shelters",
    "/resources",
    "/sources",
    "/weather",
    "/earthquake",
    "/cyclone",
    "/flood",
    "/wildfire",
    "/satellite",
    "/analytics",
    "/reports",
    "/risk",
  ]) {
    const item = nav.navItemForPath(path);
    assert.ok(item, `${path} must exist in the navigation model`);
    assert.deepEqual(nav.handleNavSelection(item), { kind: "navigate", path });
  }
});

test("the legacy geospatial route is a known compatibility alias, not a nav item", () => {
  assert.equal(nav.navItemForPath("/geospatial"), null);
  assert.equal(nav.isPagePath("/geospatial"), true);
  assert.equal(
    nav.allNavItems().some((item) => item.path === "/geospatial"),
    false,
  );
});

test("unknown paths never resolve to a navigation item", () => {
  assert.equal(nav.navItemForPath("/unknown-route"), null);
  assert.equal(nav.navItemForPath(""), null);
});

test("page titles cover the implemented pages and the alias", () => {
  assert.deepEqual(Object.keys(nav.PAGE_TITLES).sort(), [
    "/analytics",
    "/cyclone",
    "/earthquake",
    "/events",
    "/flood",
    "/geospatial",
    "/hospitals",
    "/incidents",
    "/map",
    "/operator",
    "/overview",
    "/reports",
    "/resources",
    "/risk",
    "/routes",
    "/satellite",
    "/shelters",
    "/sources",
    "/weather",
    "/wildfire",
  ]);
  assert.equal(nav.isPagePath("/events"), true);
  assert.equal(nav.isPagePath("/geospatial"), true);
  assert.equal(nav.isPagePath("/hospitals"), true);
  assert.equal(nav.isPagePath("/shelters"), true);
  assert.equal(nav.isPagePath("/resources"), true);
  assert.equal(nav.isPagePath("/incidents"), true);
  assert.equal(nav.isPagePath("/sources"), true);
  assert.equal(nav.isPagePath("/overview"), true);
  assert.equal(nav.isPagePath("/map"), true);
  assert.equal(nav.isPagePath("/weather"), true);
  assert.equal(nav.isPagePath("/earthquake"), true);
  assert.equal(nav.isPagePath("/cyclone"), true);
  assert.equal(nav.isPagePath("/flood"), true);
  assert.equal(nav.isPagePath("/wildfire"), true);
  assert.equal(nav.isPagePath("/analytics"), true);
  assert.equal(nav.isPagePath("/reports"), true);
  assert.equal(nav.isPagePath("/risk"), true);
  assert.equal(nav.isPagePath("/satellite"), true);
});
