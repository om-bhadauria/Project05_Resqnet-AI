import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "../test/harness.mjs";
import { makeEvent, makeProviderSource } from "../test/fixtures.mjs";

const { hazards } = await loadTestModule();

test("every known hazard has a colour tone and a non-severity shape", () => {
  for (const hazard of hazards.HAZARD_ORDER) {
    assert.equal(
      hazards.hazardTone(hazard),
      hazard,
      `${hazard} should keep its own tone`,
    );
    const shape = hazards.hazardShape(hazard);
    assert.ok(
      ["diamond", "drop", "hex", "triangle", "square"].includes(shape),
      `${hazard} has an unknown shape ${shape}`,
    );
    if (hazard !== "other") {
      assert.notEqual(shape, "square", `${hazard} needs a distinct shape`);
    }
  }
  assert.equal(hazards.hazardTone("meteor"), "other");
  assert.equal(hazards.hazardShape("meteor"), "square");
});

test("provider severity uses event then primary source only", () => {
  const fromSource = makeEvent({
    id: "evt-source-severity",
    source_severity: null,
    sources: [
      makeProviderSource({ source_severity: "Orange", is_primary: true }),
    ],
  });
  assert.equal(hazards.providerSeverity(fromSource), "Orange");

  const fromEvent = makeEvent({
    id: "evt-event-severity",
    source_severity: "Red",
    sources: [
      makeProviderSource({ source_severity: "Orange", is_primary: true }),
    ],
  });
  assert.equal(hazards.providerSeverity(fromEvent), "Red");

  const blank = makeEvent({
    id: "evt-blank",
    source_severity: "   ",
    sources: [makeProviderSource({ source_severity: null })],
  });
  assert.equal(hazards.providerSeverity(blank), null);

  const none = makeEvent({
    id: "evt-none",
    source_severity: null,
    sources: [],
  });
  assert.equal(hazards.providerSeverity(none), null);

  const secondaryOnly = makeEvent({
    id: "evt-secondary",
    source_severity: null,
    sources: [
      makeProviderSource({ source_severity: null, is_primary: true }),
      makeProviderSource({
        provider_id: "eonet",
        source_severity: "High",
        is_primary: false,
      }),
    ],
  });
  assert.equal(
    hazards.providerSeverity(secondaryOnly),
    null,
    "a non-primary provider's level must not be relabelled as the event level",
  );
});
