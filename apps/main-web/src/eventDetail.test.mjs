import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";
import { makeEvent, makeProviderSource } from "./test/fixtures.mjs";

const ui = await loadTestModule();
const { eventDetail } = ui;

function searchParam(url, key) {
  return new URL(url).searchParams.get(key);
}

test("event selection query values are validated and preserved", () => {
  const query = new URLSearchParams("q=flood&view=current");
  assert.equal(eventDetail.eventIdFromQuery(query), null);
  assert.equal(
    eventDetail.eventIdFromQuery(new URLSearchParams("event=evt-flood-1")),
    "evt-flood-1",
  );
  assert.equal(
    eventDetail.eventIdFromQuery(new URLSearchParams("event=../../etc/passwd")),
    null,
  );
  assert.equal(
    eventDetail.eventIdFromQuery(
      new URLSearchParams("event=123e4567-e89b-12d3-a456-426614174000"),
    ),
    "123e4567-e89b-12d3-a456-426614174000",
  );

  const withEvent = eventDetail.withEventQuery(query, "evt-flood-1");
  assert.equal(withEvent.get("q"), "flood");
  assert.equal(withEvent.get("view"), "current");
  assert.equal(withEvent.get("event"), "evt-flood-1");

  const withoutEvent = eventDetail.withEventQuery(withEvent, null);
  assert.equal(withoutEvent.get("event"), null);
  assert.equal(withoutEvent.get("q"), "flood");
  assert.equal(withEvent.get("event"), "evt-flood-1", "input must not mutate");
});

test("report URLs use the stable event route and the current origin", () => {
  assert.equal(
    eventDetail.eventRoutePath("evt-flood-1"),
    "/events?event=evt-flood-1",
  );
  assert.equal(
    eventDetail.eventReportUrl("evt-flood-1"),
    "#/events?event=evt-flood-1",
  );
  assert.equal(
    eventDetail.eventReportUrl("evt-flood-1", {
      origin: "http://127.0.0.1:5174",
      pathname: "/",
    }),
    "http://127.0.0.1:5174/#/events?event=evt-flood-1",
  );
  assert.equal(
    eventDetail.eventReportUrl("evt-flood-1", {
      origin: "null",
      pathname: "/index.html",
    }),
    "#/events?event=evt-flood-1",
  );
});

test("Google search and news queries use only actual event fields", () => {
  const event = makeEvent();
  const search = eventDetail.buildGoogleSearchUrl(event);
  assert.equal(
    searchParam(search, "q"),
    "Flood in Test Basin 2026-10-29",
  );
  assert.equal(new URL(search).protocol, "https:");
  assert.equal(new URL(search).host, "www.google.com");

  const news = eventDetail.buildGoogleNewsUrl(event);
  assert.equal(new URL(news).host, "news.google.com");
  assert.equal(
    searchParam(news, "q"),
    "Flood in Test Basin 2026-10-29",
  );
  assert.equal(searchParam(news, "hl"), "en-US");
  assert.equal(searchParam(news, "gl"), "US");
  assert.equal(searchParam(news, "ceid"), "US:en");
});

test("incomplete events still produce a usable, encoded query", () => {
  const event = makeEvent({
    title: "Earthquake near Ürümqi & Test",
    hazard_label: "Earthquake",
    occurrence_at: null,
    location: { label: null, latitude: null, longitude: null },
  });
  const search = eventDetail.buildGoogleSearchUrl(event);
  assert.equal(
    searchParam(search, "q"),
    "Earthquake near Ürümqi & Test",
  );
  assert.match(search, /%26/);
  assert.doesNotMatch(search, /null|undefined|Not supplied/);
});

test("only safe HTTPS source destinations are rendered", () => {
  assert.equal(
    eventDetail.safeHttpsUrl("https://www.gdacs.org/report.aspx?eventid=1"),
    "https://www.gdacs.org/report.aspx?eventid=1",
  );
  assert.equal(
    eventDetail.safeHttpsUrl("https://example.org/"),
    "https://example.org/",
  );
  for (const unsafe of [
    "http://www.gdacs.org/report",
    "javascript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "https://user:secret@example.org/report",
    "not a url",
    "",
    null,
    undefined,
  ]) {
    assert.equal(eventDetail.safeHttpsUrl(unsafe), null, String(unsafe));
  }
  assert.equal(eventDetail.safeHttpsUrl(`https://example.org/${"a".repeat(1000)}`), null);
});

test("official source links keep source records separate and reject unsafe values", () => {
  const result = eventDetail.officialSourceLinks(
    makeProviderSource({
      source_url: "https://www.gdacs.org/report.aspx?eventid=1001",
      raw_reference: "https://www.gdacs.org/report.aspx?eventid=1001",
      attributes: {
        detail_url: "https://www.gdacs.org/detail/1001",
      },
    }),
  );
  assert.equal(result.rejected, false);
  assert.deepEqual(
    result.links.map((link) => link.label),
    ["Open official source record", "Open provider detail page"],
  );

  const rejected = eventDetail.officialSourceLinks(
    makeProviderSource({
      source_url: "http://insecure.example/report",
      raw_reference: null,
      attributes: { detail_url: "https://secure.example/detail" },
    }),
  );
  assert.equal(rejected.rejected, true);
  assert.equal(rejected.links.length, 1);
  assert.equal(rejected.links[0].url, "https://secure.example/detail");

  const none = eventDetail.officialSourceLinks(
    makeProviderSource({ source_url: null, raw_reference: null, attributes: {} }),
  );
  assert.deepEqual(none, { links: [], rejected: false });

  const allRejected = eventDetail.officialSourceLinks(
    makeProviderSource({
      source_url: "http://insecure.example/report",
      raw_reference: "javascript:alert(1)",
      attributes: {},
    }),
  );
  assert.deepEqual(allRejected, { links: [], rejected: true });
});

test("impact rows are hazard-aware and never turn missing values into zero", () => {
  const earthquake = makeEvent({
    hazard: "earthquake",
    hazard_label: "Earthquake",
    sources: [
      makeProviderSource({
        attributes: {
          magnitude: 5.4,
          magnitude_type: "mww",
          depth_km: 10.2,
          tsunami: false,
          pager_alert: "green",
          felt: 12,
        },
      }),
    ],
  });
  const quakeRows = eventDetail.impactRows(earthquake);
  const quakeByKey = new Map(quakeRows.map((row) => [row.key, row.value]));
  assert.equal(quakeByKey.get("magnitude"), "5.4");
  assert.equal(quakeByKey.get("depth_km"), "10.2 km");
  assert.equal(quakeByKey.get("tsunami"), "No");
  assert.equal(quakeByKey.get("felt"), "12");
  assert.equal(quakeByKey.has("population_value"), false);

  const flood = makeEvent({
    sources: [
      makeProviderSource({
        attributes: {
          population_value: 12000,
          population_unit: "people",
          alert_level: "Orange",
          country: "Testland",
        },
      }),
    ],
  });
  const floodRows = eventDetail.impactRows(flood);
  const floodByKey = new Map(floodRows.map((row) => [row.key, row.value]));
  assert.equal(floodByKey.get("population_value"), "12,000 people");
  assert.equal(floodByKey.get("alert_level"), "Orange");
  assert.equal(floodByKey.get("country"), "Testland");

  const empty = makeEvent({
    sources: [makeProviderSource({ attributes: {} })],
  });
  assert.deepEqual(eventDetail.impactRows(empty), []);
});

test("timeline ordering separates occurrence, provider, and ingestion times", () => {
  const event = makeEvent();
  const timeline = eventDetail.buildEventTimeline(event);
  assert.deepEqual(
    timeline.map((entry) => entry.key),
    [
      "occurrence",
      "resqnet_first",
      "provider_updated",
      "resqnet_last",
      "provider_first",
    ],
  );
  const providerUpdated = timeline.find(
    (entry) => entry.key === "provider_updated",
  );
  assert.equal(providerUpdated.at, "2026-10-30T06:00:00Z");
  assert.notEqual(
    providerUpdated.at,
    event.sources[0].retrieved_at,
    "retrieval time must not be presented as a provider update",
  );
  assert.equal(timeline.at(-1).at, null);
  assert.match(timeline.at(-1).detail, /not the provider's first publication/);
});

test("missing timestamps are marked, not fabricated or reordered", () => {
  const event = makeEvent({
    occurrence_at: null,
    sources: [
      makeProviderSource({
        source_updated_at: null,
        retrieved_at: "2026-10-30T06:10:00Z",
      }),
    ],
  });
  const timeline = eventDetail.buildEventTimeline(event);
  const missing = timeline.filter((entry) => !entry.at);
  assert.deepEqual(
    missing.map((entry) => entry.key),
    ["occurrence", "provider_first", "provider_updated"],
  );
  assert.ok(
    timeline
      .filter((entry) => entry.at)
      .every((entry) => typeof entry.at === "string"),
  );
  assert.equal(
    timeline.find((entry) => entry.key === "provider_updated").at,
    null,
  );
});

test("copied report text contains real values and explicit gaps", () => {
  const event = makeEvent({
    hazard: "earthquake",
    hazard_label: "Earthquake",
    description: null,
    sources: [
      makeProviderSource({
        attributes: { magnitude: 4.2, depth_km: 8 },
      }),
    ],
  });
  const text = eventDetail.eventReportText(
    event,
    "http://127.0.0.1:5174/#/events?event=evt-flood-1",
  );
  assert.match(text, /^RESQNET-AI disaster record/);
  assert.ok(text.includes("Flood in Test Basin"));
  assert.ok(text.includes("Event ID: evt-flood-1"));
  assert.ok(text.includes("Provider status: ongoing"));
  assert.ok(text.includes("Location: Test Basin"));
  assert.ok(text.includes("Coordinates: 12.9000, 77.5000 (WGS84)"));
  assert.ok(text.includes("Magnitude (provider): 4.2"));
  assert.ok(text.includes("First reported by provider: Not available"));
  assert.ok(text.includes("Report link: http://127.0.0.1:5174/#/events?event=evt-flood-1"));
  assert.ok(text.includes("Not a RESQNET verification, risk score, or safety guarantee."));
  assert.doesNotMatch(text, /casualt|damage estimate|safe area/i);
});

test("share falls back to copying, and cancellation does not overwrite it", async () => {
  const payload = {
    title: "Flood in Test Basin",
    text: "RESQNET-AI disaster record",
    url: "https://example.org/#/events?event=evt-flood-1",
  };
  const shared = [];
  assert.equal(
    await eventDetail.shareEventRecord(payload, {
      share: async (value) => shared.push(value),
      copy: async () => true,
    }),
    "shared",
  );
  assert.equal(shared.length, 1);

  let copiedText = null;
  assert.equal(
    await eventDetail.shareEventRecord(payload, {
      copy: async (value) => {
        copiedText = value;
        return true;
      },
    }),
    "copied",
  );
  assert.ok(copiedText.includes(payload.url));

  assert.equal(
    await eventDetail.shareEventRecord(payload, {
      share: async () => {
        throw new Error("unsupported");
      },
      copy: async () => true,
    }),
    "copied",
  );

  let copiedAfterCancel = false;
  assert.equal(
    await eventDetail.shareEventRecord(payload, {
      share: async () => {
        const error = new Error("cancelled");
        error.name = "AbortError";
        throw error;
      },
      copy: async () => {
        copiedAfterCancel = true;
        return true;
      },
    }),
    "cancelled",
  );
  assert.equal(copiedAfterCancel, false);

  assert.equal(
    await eventDetail.shareEventRecord(payload, {
      copy: async () => false,
    }),
    "failed",
  );
});
