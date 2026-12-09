import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { loadTestModule } from "./test/harness.mjs";
import { NOW, makeDataSource, makeEvent, makeProviderSource } from "./test/fixtures.mjs";

const ui = await loadTestModule();
const { createElement, renderToStaticMarkup, nav, badges } = ui;

function render(element) {
  return renderToStaticMarkup(element);
}

function count(html, pattern) {
  return [...html.matchAll(pattern)].length;
}

/** React server rendering escapes text, so compare against escaped labels. */
function esc(value) {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#x27;");
}

const noop = () => {};

function shellProps(overrides = {}) {
  return {
    route: "/map",
    connection: "online",
    lastCheckedAt: "2026-10-30T07:00:00Z",
    freshnessLabel: "12 min ago",
    freshnessDetail:
      "Newest successful ingestion across 3 registered providers",
    searchValue: "",
    showcase: false,
    refreshing: false,
    refreshJob: null,
    refreshActive: false,
    refreshCooldownSeconds: 0,
    operatorSignedIn: true,
    operatorEmail: "operator@example.test",
    operatorHref: "/operator?returnTo=%2Fmap",
    operatorActive: false,
    navOpen: false,
    notice: null,
    onNavigate: noop,
    onSearch: noop,
    onRefresh: noop,
    onOpenNav: noop,
    onCloseNav: noop,
    onModuleUnavailable: noop,
    onDismissNotice: noop,
    ...overrides,
  };
}

function renderShell(overrides = {}) {
  return render(
    createElement(
      ui.AppShell,
      shellProps(overrides),
      createElement("h1", null, "Test page content"),
    ),
  );
}

test("the shell renders every module while only implemented pages are navigable", () => {
  const html = renderShell();

  for (const group of [
    "Overview",
    "Monitoring & Intelligence",
    "Response & Coordination",
    "Analytics & System",
  ]) {
    assert.ok(html.includes(esc(group)), `missing group ${group}`);
  }

  for (const item of nav.allNavItems()) {
    assert.ok(html.includes(esc(item.label)), `missing module ${item.label}`);
  }

  assert.equal(count(html, /data-disabled="true"/g), 1);
  assert.equal(count(html, /class="rq-nav-state rq-nav-state--partial">Partial</g), 1);
  assert.equal(count(html, /class="rq-nav-state rq-nav-state--external">Rescue App</g), 1);
  assert.equal(count(html, />Planned</g), 0);
  assert.equal(count(html, /aria-disabled="true"/g), 1);
  assert.equal(count(html, /aria-current="page"/g), 1);
  assert.match(
    html,
    /<a[^>]*class="rq-nav-item rq-nav-item--external"[^>]*target="_blank"[^>]*>[\s\S]*Rescue Teams/,
  );
  assert.match(
    html,
    /<a[^>]*href="#\/map"[^>]*aria-current="page"[^>]*>/,
  );
  assert.match(
    html,
    /<a[^>]*href="#\/flood"[^>]*title="[^"]*"[^>]*>/,
  );
});

test("disabled partial modules are buttons without routes while external console links open safely", () => {
  const html = renderShell();
  const disabledButtons = [
    ...html.matchAll(/<button[^>]*data-disabled="true"[^>]*>/g),
  ];
  assert.equal(disabledButtons.length, 1);
  for (const [button] of disabledButtons) {
    assert.doesNotMatch(button, /href=/);
    assert.match(button, /type="button"/);
    assert.match(button, /aria-disabled="true"/);
    assert.match(
      button,
      /title="[^"]*Backend audit APIs available; unified audit dashboard pending\./,
    );
  }
  assert.equal(count(html, /<a[^>]*data-disabled="true"/g), 0);
});

test("incident management is an enabled navigation link", () => {
  const html = renderShell();
  assert.match(
    html,
    /<a[^>]*href="#\/incidents"[^>]*title="[^"]*"[^>]*>/,
  );
  assert.doesNotMatch(
    html,
    /<button[^>]*data-disabled="true"[^>]*>(?:(?!<\/button>).)*Incident Management/s,
  );
});

test("satellite intelligence is an enabled navigation link", () => {
  const html = renderShell();
  assert.match(
    html,
    /<a[^>]*href="#\/satellite"[^>]*title="[^"]*"[^>]*>/,
  );
  assert.doesNotMatch(
    html,
    /<button[^>]*data-disabled="true"[^>]*>(?:(?!<\/button>).)*Satellite Intelligence/s,
  );
});

test("the active route is reflected in the header and document shell", () => {
  const html = renderShell({ route: "/sources", searchValue: "" });
  assert.equal(count(html, /aria-current="page"/g), 1);
  assert.match(
    html,
    /<a[^>]*href="#\/sources"[^>]*aria-current="page"[^>]*>/,
  );
  assert.ok(html.includes("Data sources &amp; licences"));
  assert.ok(html.includes("https://www.openstreetmap.org/copyright"));
});

test("search, freshness, and connection status render real values", () => {
  const html = renderShell({ searchValue: "flood" });
  assert.match(
    html,
    /placeholder="Search loaded events, providers, locations"/,
  );
  assert.match(html, /value="flood"/);
  assert.ok(html.includes("12 min ago"));
  assert.ok(html.includes("Newest successful ingestion across 3 registered providers"));
  assert.ok(html.includes("Connected"));
  assert.ok(html.includes("role=\"status\""));
});

test("showcase mode is labelled without implying live data", () => {
  const html = renderShell({ showcase: true, connection: "offline" });
  assert.ok(html.includes("Offline showcase"));
  assert.ok(html.includes("Offline"));
});

test("navigation drawer state drives the shell and scrim", () => {
  const closed = renderShell({ navOpen: false });
  assert.match(closed, /data-nav-open="false"/);
  assert.match(closed, /data-open="false"/);
  assert.match(closed, /tabindex="-1"/);

  const open = renderShell({ navOpen: true });
  assert.match(open, /data-nav-open="true"/);
  assert.match(open, /data-open="true"/);
  assert.match(open, /tabindex="0"/);
});

test("module-unavailable notices appear in a live region and can be dismissed", () => {
  const html = renderShell({
    notice: "Weather Intelligence — This module is planned but not yet available.",
  });
  assert.ok(html.includes("Weather Intelligence"));
  assert.ok(html.includes("This module is planned but not yet available."));
  assert.ok(html.includes("aria-live=\"polite\""));
  assert.ok(html.includes("Dismiss notice"));
});

test("the skip link targets the main landmark", () => {
  const html = renderShell();
  assert.match(html, /class="rq-skip-link" href="#rq-main"/);
  assert.match(html, /<main id="rq-main"/);
  assert.ok(html.includes("Test page content"));
});

test("every navigation icon resolves to a consistent stroke glyph", () => {
  const names = new Set(nav.allNavItems().map((item) => item.icon));
  for (const name of names) {
    const html = render(createElement(ui.Icon, { name, size: 16 }));
    assert.match(html, /^<svg[^>]*viewBox="0 0 24 24"/, `icon ${name}`);
    assert.match(html, /stroke="currentColor"/);
  }
  for (const name of ["search", "menu", "close", "refresh", "external", "info", "alert", "check"]) {
    assert.match(render(createElement(ui.Icon, { name })), /<svg/);
  }
});

test("freshness badges expose their explanation as a title", () => {
  const stale = render(createElement(badges.FreshnessBadge, { value: "stale" }));
  assert.ok(stale.includes("Stale"));
  assert.match(stale, /title="[^"]*older than the freshness window/i);
  assert.match(stale, /rq-freshness--stale/);

  const unavailable = render(
    createElement(badges.FreshnessBadge, { value: "unavailable" }),
  );
  assert.ok(unavailable.includes("Unavailable"));
  assert.match(unavailable, /rq-freshness--unavailable/);
});

test("provider severity is labelled as not a RESQNET risk score", () => {
  const html = render(
    createElement(badges.SeverityBadge, { severity: "Orange" }),
  );
  assert.ok(html.includes("Orange"));
  assert.match(html, /title="Provider-reported severity or alert level\. This is not a RESQNET risk score\."/);
  assert.match(html, /rq-badge--severity/);
});

test("verification and duplicate badges state review meaning", () => {
  const verification = render(
    createElement(badges.VerificationBadge, { status: "unverified" }),
  );
  assert.ok(verification.includes("Unverified"));
  assert.match(verification, /not a citizen incident/);

  assert.equal(
    render(
      createElement(badges.DuplicateBadge, { status: "none", reason: null }),
    ),
    "",
  );
  const suspected = render(
    createElement(badges.DuplicateBadge, {
      status: "suspected",
      reason: "Same coordinates.",
    }),
  );
  assert.ok(suspected.includes("Suspected duplicate"));
  assert.match(suspected, /title="Same coordinates\."/);
});

test("event rows render real fields and label missing time and location", () => {
  const event = makeEvent({
    id: "evt-row",
    occurrence_at: null,
    location: { label: null, latitude: null, longitude: null },
    source_severity: null,
    sources: [makeProviderSource({ source_severity: null })],
  });

  const html = render(
    createElement(ui.EventRow, {
      event,
      selected: false,
      onSelect: noop,
    }),
  );

  assert.ok(html.includes("Flood in Test Basin"));
  assert.ok(html.includes("Location not supplied"));
  assert.ok(html.includes("Event time not supplied"));
  assert.ok(html.includes("GDACS"));
  assert.match(html, /aria-pressed="false"/);
  assert.ok(html.includes("Flood"));
  assert.doesNotMatch(html, /safe|risk score of/i);

  const selected = render(
    createElement(ui.EventRow, { event, selected: true, onSelect: noop }),
  );
  assert.match(selected, /aria-pressed="true"/);
  assert.match(selected, /is-selected/);
});

test("event detail shows honest values for every absent provider field", () => {
  const event = makeEvent({
    description: null,
    location: { label: null, latitude: null, longitude: null },
    source_severity: null,
    source_status: null,
    sources: [
      makeProviderSource({
        source_url: null,
        source_severity: null,
        source_status: null,
        attribution: null,
        license_url: null,
        attributes: null,
      }),
    ],
  });

  const html = render(
    createElement(ui.EventDetail, { event, onClose: noop }),
  );

  assert.ok(html.includes("The provider did not supply a description for this event."));
  assert.ok(html.includes("Not supplied by provider"));
  assert.ok(html.includes("Coordinates unavailable"));
  assert.ok(html.includes("Not reported by provider"));
  assert.ok(html.includes("No source URL supplied."));
  assert.ok(html.includes("No licence URL is recorded for this provider"));
  assert.ok(html.includes("Provider label only — not a RESQNET risk score."));
  assert.ok(html.includes("Provider coordinates mark an event point"));
  assert.ok(html.includes("GDACS"));
  assert.ok(html.includes("GDACS-1001"));
});

test("event detail lists provenance, attribution, and provider attributes", () => {
  const html = render(
    createElement(ui.EventDetail, { event: makeEvent(), onClose: noop }),
  );
  assert.ok(html.includes("Provenance"));
  assert.ok(html.includes("Data supplied by GDACS."));
  assert.ok(html.includes("Open official source record"));
  assert.ok(html.includes("Provider attributes"));
  assert.ok(html.includes("alertlevel"));
  assert.ok(html.includes("Orange"));
});

test("event detail renders hazard-specific impact and a UTC timeline", () => {
  const event = makeEvent({
    id: "evt-quake-1",
    hazard: "earthquake",
    hazard_label: "Earthquake",
    title: "M 6.4 earthquake near Test Ridge",
    occurrence_at: "2026-10-29T08:00:00Z",
    created_at: "2026-10-29T09:00:00Z",
    sources: [
      makeProviderSource({
        provider_id: "usgs",
        provider_name: "USGS",
        external_event_id: "us7000test",
        source_updated_at: "2026-10-30T06:00:00Z",
        ingested_at: "2026-10-30T06:11:00Z",
        attributes: {
          magnitude: 6.4,
          magnitude_type: "mww",
          depth_km: 10,
          tsunami: false,
          country: "Testland",
          iso3: "TST",
          population_value: 120000,
          population_unit: "people",
        },
      }),
    ],
  });

  const html = render(createElement(ui.EventDetail, { event }));

  assert.ok(html.includes("Event identity"));
  assert.ok(html.includes("evt-quake-1"));
  assert.ok(html.includes("Hazard category"));
  assert.ok(html.includes("Earthquake"));
  assert.ok(html.includes("Country / region"));
  assert.ok(html.includes("ISO3 TST"));
  assert.ok(html.includes("Provider-reported impact"));
  assert.ok(html.includes("Magnitude (provider)"));
  assert.ok(html.includes("6.4"));
  assert.ok(html.includes("mww"));
  assert.ok(html.includes("10 km"));
  assert.ok(html.includes("120,000 people"));
  assert.ok(html.includes("not independently verified by RESQNET"));
  assert.match(html, /29 Oct 2026/);
  assert.match(html, /UTC/);

  const labels = [
    ...html.matchAll(/class="rq-detail-timeline-label">([^<]+)</g),
  ].map((match) => match[1]);
  assert.deepEqual(labels, [
    "Occurred (provider-reported)",
    "RESQNET first ingested",
    "Provider last updated",
    "RESQNET last ingested",
    "First reported by provider",
  ]);
});

test("event detail marks missing timestamps and impact instead of inferring them", () => {
  const event = makeEvent({
    occurrence_at: null,
    created_at: "2026-10-29T09:00:00Z",
    sources: [
      makeProviderSource({
        source_updated_at: null,
        ingested_at: "not-a-date",
        attributes: null,
      }),
    ],
  });

  const html = render(createElement(ui.EventDetail, { event }));

  assert.ok(
    html.includes(
      "No hazard-specific impact values were reported by this provider. Missing values are not shown as zero.",
    ),
  );
  assert.ok(html.includes("RESQNET does not estimate"));
  assert.ok(html.includes(esc("RESQNET stores the latest provider update, not the provider's first publication time.")));
  assert.ok(html.includes("The provider supplied no usable update timestamp."));
  assert.ok(html.includes("No provenance ingestion timestamp is available."));
  assert.equal(count(html, /class="rq-detail-timeline-label"/g), 5);
  assert.ok(html.includes("Not available"));
});

test("event detail builds event-specific searches and only safe official links", () => {
  const html = render(
    createElement(ui.EventDetail, { event: makeEvent(), onClose: noop }),
  );

  assert.ok(html.includes("Search on Google"));
  assert.ok(html.includes("Related news"));
  assert.ok(html.includes("View official source"));
  assert.ok(html.includes("Copy report link"));
  assert.ok(html.includes("Copy event details"));
  assert.ok(html.includes("Share"));
  assert.match(
    html,
    /href="https:\/\/www\.google\.com\/search\?q=Flood\+in\+Test\+Basin\+2026-10-29"/,
  );
  assert.match(
    html,
    /href="https:\/\/news\.google\.com\/search\?q=Flood\+in\+Test\+Basin\+2026-10-29&amp;hl=en-US/,
  );
  assert.match(
    html,
    /href="https:\/\/www\.gdacs\.org\/report\.aspx\?eventid=1001"/,
  );
  assert.ok(
    html.includes(
      "They are not verified official information or a RESQNET assessment.",
    ),
  );
});

test("event detail withholds unsafe source URLs and names the rejection", () => {
  const event = makeEvent({
    sources: [
      makeProviderSource({
        source_url: "http://insecure.example/record",
        attributes: { detail_url: "javascript:alert(1)" },
        license_url: "http://insecure.example/licence",
      }),
    ],
  });

  const html = render(createElement(ui.EventDetail, { event }));

  assert.doesNotMatch(html, /insecure\.example/);
  assert.doesNotMatch(html, /href="javascript:/);
  assert.doesNotMatch(html, /href="http:\/\//);
  assert.ok(
    html.includes(
      "Stored source URL rejected: only HTTPS official destinations are linked.",
    ),
  );
  assert.ok(html.includes("Stored licence URL rejected"));
  assert.ok(html.includes("Official source link unavailable"));
});

test("event detail keeps multiple source records separate", () => {
  const event = makeEvent({
    sources: [
      makeProviderSource(),
      makeProviderSource({
        provider_id: "eonet",
        provider_name: "NASA EONET",
        external_event_id: "EONET-2002",
        source_url: null,
        is_primary: false,
        attributes: {
          eonet_link: "https://eonet.gsfc.nasa.gov/api/v3/events/EONET_2002",
        },
      }),
    ],
  });

  const html = render(createElement(ui.EventDetail, { event }));

  assert.equal(count(html, /class="rq-source-list"/g), 1);
  assert.ok(html.includes("NASA EONET"));
  assert.ok(html.includes("EONET-2002"));
  assert.ok(html.includes("Open official source record"));
  assert.ok(html.includes("Open EONET event page"));
  assert.match(
    html,
    /href="https:\/\/eonet\.gsfc\.nasa\.gov\/api\/v3\/events\/EONET_2002"/,
  );
});

test("an unavailable event offers only a clear action", () => {
  const html = render(
    createElement(ui.EventUnavailable, {
      eventId: "missing-id",
      message: "No event with ID missing-id could be loaded.",
      onClear: noop,
    }),
  );

  assert.ok(html.includes("This event record is unavailable"));
  assert.ok(html.includes("No event with ID missing-id could be loaded."));
  assert.ok(html.includes("No substitute event is shown."));
  assert.ok(html.includes("Clear selection"));
  assert.doesNotMatch(html, /safe to/i);
});

test("source cards show registry health and refuse to invent a licence", () => {
  const source = makeDataSource({
    last_successful_update_at: null,
    last_attempted_update_at: null,
    last_successful_ingestion_at: null,
    last_ingestion_attempted_at: null,
    last_received_records: null,
    last_accepted_records: null,
    last_rejected_records: null,
    last_updated_records: null,
    last_duplicate_records: null,
    expected_update_interval_minutes: null,
    freshness: "unknown",
    attribution: null,
  });

  const html = render(
    createElement(ui.DataSourceCard, { source, now: NOW }),
  );

  assert.ok(html.includes("GDACS"));
  assert.ok(html.includes("Ingestion enabled"));
  assert.ok(html.includes("About every 30 min") === false);
  assert.ok(html.includes("Not stated by the provider"));
  assert.ok(html.includes("No attempt recorded"));
  assert.ok(html.includes("No successful ingestion recorded"));
  assert.ok(html.includes("No successful fetch recorded"));
  assert.ok(html.includes("No error recorded"));
  assert.ok(html.includes("Not required"));
  assert.ok(html.includes("No confirmed licence URL recorded"));
  assert.ok(html.includes("do not assume reuse rights"));
  assert.ok(html.includes("No attribution text recorded"));
  assert.equal(count(html, />—</g), 6);
  assert.ok(html.includes("No ingestion counters have been recorded"));
  assert.ok(html.includes("Official source documentation"));
});

test("source cards expose real timestamps, counters, and licence links honestly", () => {
  const source = makeDataSource({
    freshness: "stale",
    last_error_category: "timeout",
    license_url: "https://www.gdacs.org/licence",
  });
  const html = render(
    createElement(ui.DataSourceCard, { source, now: NOW }),
  );

  assert.ok(html.includes("Stale"));
  assert.ok(html.includes("30 Oct 2026"));
  assert.ok(html.includes("49 min ago"));
  assert.ok(html.includes("timeout"));
  assert.ok(html.includes("18"));
  assert.ok(html.includes("Inserted"));
  assert.ok(html.includes(">12</strong>"));
  assert.ok(html.includes("accepted − updated − duplicates"));
  assert.ok(html.includes("Licence and reuse terms"));
  assert.match(html, /href="https:\/\/www\.gdacs\.org\/licence"/);
  assert.doesNotMatch(html, /No confirmed licence URL/);
});

test("empty and error states are explicit and carry no fabricated data", () => {
  const empty = render(
    createElement(ui.StatePanel, {
      kind: "empty",
      title: "No official events have been ingested yet",
      message: "This is not a signal that no hazards exist.",
    }),
  );
  assert.match(empty, /role="status"/);
  assert.ok(empty.includes("No official events have been ingested yet"));
  assert.ok(empty.includes("not a signal that no hazards exist"));

  const error = render(
    createElement(ui.StatePanel, {
      kind: "error",
      title: "Event data could not be loaded",
      message: "The backend could not be reached.",
      action: createElement("button", { type: "button" }, "Retry"),
    }),
  );
  assert.match(error, /role="alert"/);
  assert.ok(error.includes("Event data could not be loaded"));
  assert.ok(error.includes("Retry"));
});

test("showcase and offline panels explain the outage without sample data", () => {
  const showcase = render(
    createElement(ui.ConnectionPanel, {
      mode: "showcase",
      connection: "offline",
      detail: null,
      onRetry: noop,
    }),
  );
  assert.ok(showcase.includes("Offline showcase mode"));
  assert.ok(showcase.includes("No event data is loaded or simulated."));

  const offline = render(
    createElement(ui.ConnectionPanel, {
      mode: "live",
      connection: "offline",
      detail: "Network error.",
      onRetry: noop,
    }),
  );
  assert.ok(offline.includes("Live disaster data is unavailable"));
  assert.ok(offline.includes("does not substitute sample events"));
  assert.ok(offline.includes("Retry connection"));

  assert.equal(
    render(
      createElement(ui.ConnectionPanel, {
        mode: "live",
        connection: "online",
        detail: null,
        onRetry: noop,
      }),
    ),
    "",
  );
});

test("Phase 9.1 CSS primitives style rq-link-button, responsive grids, and overview height constraints", () => {
  const srcRoot = path.dirname(fileURLToPath(import.meta.url));
  const shellCss = fs.readFileSync(path.join(srcRoot, "styles", "shell.css"), "utf8");
  const overviewCss = fs.readFileSync(path.join(srcRoot, "styles", "overview.css"), "utf8");

  assert.match(shellCss, /\.rq-link-button\s*\{/);
  assert.match(shellCss, /\.rq-link-button:hover:not\(:disabled\)/);
  assert.match(shellCss, /\.rq-link-button:focus-visible/);
  assert.match(shellCss, /\.rq-link-button:disabled/);
  assert.match(shellCss, /\.rq-split-grid\s*\{/);
  assert.match(shellCss, /\.rq-split-grid--controls\s*\{/);
  assert.match(shellCss, /\.rq-split-grid--resources\s*\{/);
  assert.match(shellCss, /\.rq-form-grid-2\s*\{/);
  assert.match(shellCss, /\.rq-filter-grid\s*\{/);
  assert.match(overviewCss, /@media\s*\(max-height:\s*960px\)/);

  for (const page of [
    "HospitalsPage.tsx",
    "SheltersPage.tsx",
    "SafeRoutePlanningPage.tsx",
    "ResourcesPage.tsx",
  ]) {
    const src = fs.readFileSync(path.join(srcRoot, "pages", page), "utf8");
    assert.ok(
      !src.includes('minmax(320px, 1fr) minmax(340px, 440px)') &&
        !src.includes('minmax(320px, 1fr) minmax(360px, 460px)') &&
        !src.includes('minmax(300px, 380px) 1fr') &&
        !src.includes('gridTemplateColumns: "1.2fr 1fr"'),
      `${page} should use responsive CSS layout classes instead of rigid inline multi-column grids`,
    );
  }
});
