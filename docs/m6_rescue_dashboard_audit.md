# RESQNET-AI — Milestone 6: Rescue Operations Dashboard UI/UX Audit Report

**Project Root:** `E:\project\RESQNET-AI`  
**Application Target:** `apps/rescue-dashboard`  
**Visual Design Reference:** [GetLayers (Ascend)](https://getlayers.io/)  
**Baseline Tech Stack:** React 19 • TypeScript 5 • Vite 7 • MapLibre GL 6 • Supercluster 9  
**Audit Date:** November 24, 2026  
**Status:** **AUDIT COMPLETE (0 Code Changes Introduced · Baseline Tests: 29/29 Passing · Typecheck: 0 Errors)**

---

## 1. Executive Summary

The **Rescue Operations Dashboard** (`apps/rescue-dashboard`) serves as the mission-critical operations console for emergency verifiers and rescue coordinators. While the underlying functional architecture, deterministic state machine (`rescueState.ts`), and API integrations (`api.ts`) are well-engineered, the visual and interaction design has fallen significantly behind the **Cinematic Intelligence + Premium Enterprise SaaS** standard established across Milestones 1 through 5.

The current interface suffers from a monolithic vertical layout on the primary Command view, severe mobile/tablet responsive degradation, an older CSS token system predating the Ascend redesign, crowded filter controls, and lack of visual elevation for emergency triage.

This audit provides a comprehensive structural, functional, and aesthetic evaluation, identifying exact deficiencies and establishing a structured roadmap for the Milestone 6 redesign while strictly guaranteeing zero regression to existing API contracts, verification lifecycles, and safety rules.

---

## 2. Current Architecture & Screen Inventory

### 2.1 Technology & Runtime Stack
- **Framework:** React 19.0.0 with functional components and modern hooks (`useCallback`, `useMemo`, `useRef`, `useState`).
- **Tooling:** Vite 7.3.7, TypeScript 5.x (`tsc --noEmit` passing), Node.js native test runner (`node --test`).
- **Geospatial & Mapping Engine:** MapLibre GL 6.16.0 with Web Workers (`maplibre-gl-worker.mjs`), Supercluster 9.1.0 for client-side spatial point aggregation, and OpenStreetMap raster tile integration.
- **Styling Architecture:** Monolithic CSS (`src/styles.css`, 1,671 lines) importing `src/tokens.css` (Phase 3A-UX legacy tokens).
- **Bundle Metrics:** Production build produces 46 modules, `index.js` (802.7 kB / 227.5 kB gzip), `index.css` (112.2 kB / 18.4 kB gzip), and `maplibre-gl-worker.mjs` (550.7 kB).

### 2.2 Screen & State Inventory

| Screen / View ID | Component File | Trigger Condition / State | Core Purpose & Composition |
| :--- | :--- | :--- | :--- |
| **Demo Boot Screen** | [`src/components/DemoBootScreen.tsx`](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/components/DemoBootScreen.tsx) | `!sessionUser && !token && demoState === "checking"` | Automatic demo session gate. Displays radar atmosphere, branded lockup, auto-login spinner, and connection refusal error alert with manual retry button. |
| **Login Screen** | [`src/components/LoginScreen.tsx`](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/components/LoginScreen.tsx) | `!sessionUser && !token && DISABLE_AUTO_LOGIN` | Manual authentication fallback. Two-column layout with system facts on the left, email/password form with validation on the right. |
| **Command Center View** | Main view in [`src/App.tsx`](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/App.tsx) (`view === "command"`) | Default authenticated view | Global situational awareness interface. Contains the telemetry boundary strip, 2-column map & official event panel, global event feed with multi-facet filters, operational KPI cards, and intelligence panels. |
| **Global Disaster Map** | [`src/components/RescueMap.tsx`](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/components/RescueMap.tsx) | Embedded inside Command view | Interactive MapLibre GL map plotting organization incidents (risk halos) and official provider events (clustered pins with custom SVG glyphs). |
| **Official Event Panel** | [`src/components/OfficialEventPanel.tsx`](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/components/OfficialEventPanel.tsx) | Embedded inside Command view (right of map) | Provider summary strip (GDACS, USGS, EONET), freshness distribution, prioritized event highlights, and ingestion refresh job logs. |
| **Official Event Detail**| [`src/components/OfficialEventDetail.tsx`](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/components/OfficialEventDetail.tsx) | Opened via `selectedEventId` in Official Panel | Deep inspection drawer for official provider records with external links, license verification, provider status, and raw attribute tables. |
| **Global Event Feed** | [`src/components/GlobalEventFeed.tsx`](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/components/GlobalEventFeed.tsx) | Embedded below map on Command view | Comprehensive paginated list of all loaded provider events (up to 5,000 records) with search, provider chips, hazard filters, and severity bands. |
| **Operational Intelligence** | [`src/components/Intelligence.tsx`](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/components/Intelligence.tsx) & [`src/components/KpiGrid.tsx`](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/components/KpiGrid.tsx) | Embedded below Event Feed on Command view | 6-card KPI grid (active incidents, high-risk, available teams, assigned tasks, hospitals [unavailable], shelters [unavailable]) and triage list. |
| **Incident Operations View** | [`src/components/OperationsView.tsx`](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/components/OperationsView.tsx) (`view === "operations"`) | Selected via top navigation | Dedicated 3-column operator console: Review Queue (left), Incident Detail & Verification Actions (center), Team Assignment, Task Status & Audit Timeline (right). |

---

## 3. Existing Functionality & Workflow Preservation

The following functional workflows, contracts, and safety policies are **strictly verified and non-negotiable**. Any future redesign must preserve 100% of these behaviors:

### 3.1 Authentication & Role-Based Access Control (RBAC)
- **Token Delivery:** HMAC-signed bearer token received via `POST /api/v1/auth/demo-session` or `POST /api/v1/auth/login`.
- **Role Restrictions (`REVIEW_ROLES`):**
  - `verifier`: Authorized to view the review queue, inspect evidence, transition verification states (`under_review`, `corroborated`, `verified`, `rejected`), and write audit notes. Blocked by backend from creating rescue tasks or assigning teams.
  - `rescue_operator`: Authorized to create coordination tasks (`POST /api/v1/rescue-tasks`), assign teams (`POST /api/v1/rescue-tasks/:id/assignments`), and update execution status (`PATCH /api/v1/rescue-tasks/:id/status`). Blocked from advancing verification states on operational records.
- **Fail-Safe Session Teardown:** HTTP 401 response from any endpoint immediately clears client state, revokes the local session, and prompts re-authentication without data leakage.

### 3.2 State Machines & Deterministic Transitions
- **Verification Progression (`VERIFICATION_TRANSITIONS`):**
  - `unverified` ➔ `under_review`
  - `under_review` ➔ `corroborated` | `verified` | `rejected`
  - `corroborated` ➔ `verified` | `rejected`
  - `verified` / `rejected`: Terminal states (zero allowed actions).
- **Mandatory Audit Notes:** Minimum 3 characters, max 500 characters required before any transition button becomes active.
- **Task Eligibility Guard:** Only incidents in `corroborated` or `verified` status can be converted into coordination tasks (`isRescueEligible()`).
- **Task Execution Lifecycle:** `assigned` ➔ `in_progress` ➔ `completed` | `cancelled`.

### 3.3 Safety-Critical Architecture & Demarcation Rules
1. **Three Pillars Distinction:** `predicted_risk`, `observed_incident`, and `verification_status` are strictly distinct across storage, state, labels, and badges.
2. **Demo Data Retention:** Seeded demo fixtures maintain explicit `is_demo: true` and display amber `DEMO` badges everywhere.
3. **Unavailable Data Transparency:** Non-existent endpoints (`hospitals`, `shelters`, `safe-zones`, `routes`, `blocked-roads`) are registered as `available: false` in `MAP_LAYERS` and `buildKpis()`. They display "UNAVAILABLE", never `0` or simulated markers.
4. **No Real Dispatch:** All coordination action notes explicitly state: *"No real team was dispatched and no notification was sent."*

---

## 4. Visual UX Audit & Screen-by-Screen Problems

### 4.1 Shell, Header & Top Navigation
- **Issue 4.1.1 (Generic Header Lockup):** The top command header (`.command-header`) is flat and utilitarian. The brand mark uses a basic 24px icon inside a square box rather than the luminous orbital badge established in Milestones 1 and 2.
- **Issue 4.1.2 (Sub-optimal View Navigation):** The tab navigation (`.view-nav`) uses plain rectangle buttons with an `.active` border. It lacks the modern glassmorphic segmented dock style, pill indicator transitions, and micro-interactions.
- **Issue 4.1.3 (Status Strip Congestion):** The top right header jams 4 separate items (session badge, organization ID, refresh button, sign-out button) into a plain flex row without clear visual separation or hierarchy.
- **Issue 4.1.4 (Lack of Breadcrumbs or Context):** When switching to "Incident Operations", the user loses high-level global context; there is no quick indicator showing overall queue counts or critical active hazards in the header.

### 4.2 Command Center View (`view === "command"`)
- **Issue 4.2.1 (Excessive Vertical Page Length):** The page currently stacks 7 massive modules vertically: Data Boundary ➔ Map & Official Panel ➔ Global Event Feed ➔ Operational Summary ➔ KPI Grid ➔ Intelligence Panels ➔ Footnotes. The total page height exceeds **4,200 pixels**, forcing the operator to scroll endlessly to find critical metrics.
- **Issue 4.2.2 (Cramped Map Canvas):** In `.official-grid`, the MapLibre map is locked into a fixed-height split with `OfficialEventPanel`. In desktop viewports (1440×900), the map feels boxed in, with no button to toggle full-width map immersion or hide side panels.
- **Issue 4.2.3 (Disconnected Selection Bar):** `.map-selection-bar` sits as a separate banner beneath the map instead of behaving as a floating, glassmorphic HUD overlay anchored directly on the geospatial viewport.
- **Issue 4.2.4 (Buried KPI Indicators):** The KPI grid (`.kpi-grid`) is rendered halfway down the page under the massive Global Event Feed, meaning decision-makers cannot see active high-risk incidents without scrolling past hundreds of provider events.

### 4.3 Global Disaster Map (`RescueMap.tsx`)
- **Issue 4.3.1 (Layer Control Aesthetics):** The layer toggle bar sits outside the map in the panel heading with plain text pills. It does not look like a professional GIS layer manager.
- **Issue 4.3.2 (Map Controls Layout):** MapLibre standard navigation and scale controls are placed using default CSS without styling integration into the deep navy theme.
- **Issue 4.3.3 (Code Duplication in Map Component):** TypeScript interfaces `EventProperties`, `ClusterProperties`, and `IncidentProperties` are declared **three separate times** in `RescueMap.tsx` (lines 95–127, 133–165, and 167–188), causing code bloat.

### 4.4 Global Event Feed (`GlobalEventFeed.tsx`)
- **Issue 4.4.1 (Filter Bar Visual Clutter):** Over 20 filter chips (providers, hazards, severities, freshness) are crammed into dense wrapped rows. There is no filter search, no collapsible grouping, and active filters lack clear reset affordances.
- **Issue 4.4.2 (Native Browser Date Inputs):** The date range filters (`from` and `to`) render as raw HTML5 `<input type="date">`, which triggers inconsistent white browser popovers and breaks the dark mode aesthetic.
- **Issue 4.4.3 (Event Row Density):** The event rows are text-heavy tables. Crucial operational differentiators (GDACS Alert Level Red vs USGS magnitude) blend together because of uniform font weights and muted tags.

### 4.5 Incident Operations View (`OperationsView.tsx`)
- **Issue 4.5.1 (Brittle 3-Column Grid):** The `.ops-grid` layout (`320px 1fr 360px`) works on wide 1920px monitors, but severely breaks on tablet (768px–1024px) and mobile. On mobile, it cascades into a single vertical column, forcing the operator to scroll past 50+ queue items before reaching the verification form or assignment controls.
- **Issue 4.5.2 (Low Contrast Queue Items):** Queue items in `.queue-panel` lack clear visual elevation. Selected states use a subtle border that is difficult to distinguish from unselected items in low-light operations.
- **Issue 4.5.3 (Unstyled Textareas and Buttons):** The verification form's `<textarea>` uses default browser styling with hard borders. Verification action buttons (`.action-btn.verify`, `.action-btn.reject`) use saturated, aggressive solid colors rather than refined Ascend tones.
- **Issue 4.5.4 (Audit Timeline Readability):** The chronological audit log in `.timeline-card` uses tiny font sizes (`0.85rem`) and dense lines. Audit actors (`Actor 20000000...`) are rendered as raw truncated UUIDs that clutter the timeline without providing clear human-readable context.

### 4.6 Auth & Boot Screens (`DemoBootScreen.tsx` / `LoginScreen.tsx`)
- **Issue 4.6.1 (Severe Mobile Wrap Bug — Verified via Live Browser Inspection):**
  - **Live Browser Discovery:** Inspection on mobile viewport (375px) revealed that `.auth-shell` uses `grid-template-columns: minmax(0, 1.05fr) minmax(360px, 0.82fr)`. Because column 2 has a strict minimum width of `360px`, the left brand column `.auth-brand` is squeezed down to **0px width**, forcing brand text into single-character vertical word wraps.
- **Issue 4.6.2 (Outdated Orbital Rings):** The CSS radar animation rings (`.auth-ring.ring-one`, `.ring-two`) look dated compared to the atmospheric radial gradients and luminous backdrop blurs established in Milestone 1.

---

## 5. Defect Classification: Critical, Major & Minor

### 🔴 Critical Issues (High Operational / Responsive Impact)
1. **DEF-01: Mobile Layout Collapse in `.auth-shell`:** The strict `minmax(360px, ...)` CSS rule crushes the brand container to 0px on screens < 768px.
2. **DEF-02: Operations 3-Column Stacking on Mobile/Tablet:** The `.ops-grid` lacks a dedicated tablet/mobile tabbed or drawer layout, making emergency task coordination unusable on handheld devices.
3. **DEF-03: Excessive Command View Height (4,200px+):** Critical operational KPIs and intelligence metrics are buried at the bottom of the page, violating emergency command center UX hierarchy.

### 🟠 Major Issues (Usability & Design System Misalignment)
1. **DEF-04: Legacy CSS Tokens:** `apps/rescue-dashboard` still uses Phase 3A-UX tokens (`#080C12`, `#0F1620`, `#1D2836`) rather than the modern Ascend palette (`#070C14` obsidian, `#0E1726` surface, `#142236` raised, luminous `#68C4E2` cyan, `#5FB99C` mint).
2. **DEF-05: Unstyled Native HTML Controls:** Date pickers, `<select>` dropdowns, and `<textarea>` fields use raw browser controls that break dark mode aesthetics.
3. **DEF-06: Cramped MapLibre Viewport:** The map is constrained to a fixed 460px height in a split grid with no full-screen or expanded view option.
4. **DEF-07: Overwhelming Filter Pill Cloud:** `GlobalEventFeed` displays 20+ filter pills in a wrapped block without categorized accordion grouping or search.

### 🟡 Minor Issues (Aesthetics & Code Cleanliness)
1. **DEF-08: Redundant Interface Declarations in `RescueMap.tsx`:** Multiple identical TypeScript interface definitions.
2. **DEF-09: Raw Actor UUID Display in Timeline:** Shows raw UUIDs instead of friendly role badges.
3. **DEF-10: Lack of Keyboard Shortcuts:** Power operators cannot quickly navigate the queue with arrow keys or trigger verification with hotkeys.

---

## 6. Recommended Redesign Improvements (The Ascend Elevation)

### 6.1 Design System & Shell Architecture
1. **Ascend Color System Alignment:**
   - Background Canvas: `#070C14` (Deep obsidian)
   - Primary Surface: `#0E1726` (Subtle 1px border `#1C2E44`, 16px geometry)
   - Elevated Cards: `#142236` with 14px depth shadows (`0x2A000000`)
   - Accent Cyan: `#68C4E2` (Luminous primary actions and focus rings)
   - Warning Amber: `#E0A24E` (Triage alerts, elevated hazards)
   - Emergency Crimson: `#FF5B65` (High risk, active disasters)
   - Verified Mint: `#5FB99C` (Verified status, system health)
2. **Typography Hierarchy:**
   - Headings & KPI Numerals: Space Grotesk with `-0.03em` tracking.
   - Body & Interface Labels: Inter with tabular numerals (`tnum`) for timestamps and coordinates.
   - Identifiers & Code: JetBrains Mono / Consolas for event IDs and WGS84 positions.
3. **Glassmorphic Floating Navigation:**
   - Elevated floating top bar with luminous brand badge, real-time auth status dot, and clean pill-segmented view switcher (`Command Center` vs `Incident Operations`).

### 6.2 Command Center Redesign (Information Density Optimization)
1. **Executive HUD at the Top:** Move `KpiGrid` and situational summary directly beneath the header so operators immediately see active incidents, high-risk counts, and available teams upon loading.
2. **Immersive Geospatial Workspace:**
   - Expand `RescueMap` into a commanding full-width or flexible 70/30 workspace with collapsible side drawer for `OfficialEventPanel`.
   - Float the Selected Incident bar and Layer Controls directly inside the map viewport as glassmorphic HUD cards.
   - Add map view mode toggles (Standard 2D Mercator vs 3D Perspective tilt).
3. **Streamlined Event Feed:**
   - Replace the wrapped filter cloud with a structured filter bar: Search input + Popover dropdowns for Provider, Hazard, Severity, and Freshness.
   - Modernize event cards with distinct provider avatars (GDACS, USGS, NASA), clear severity pill badges, and tabular timestamps.

### 6.3 Incident Operations Redesign (Mission-Critical Triage)
1. **Responsive Dual/Triple-Pane Architecture:**
   - **Desktop (≥ 1200px):** 3-column layout with refined widths (Queue: 340px, Detail & Verification: 1fr, Team & Timeline: 380px).
   - **Tablet / Mobile (< 1200px):** Segmented master-detail navigation (`Queue` tab ➔ `Review` tab ➔ `Coordination` tab) with persistent bottom navigation or floating drawer.
2. **Elevated Review Queue Cards:**
   - High-contrast left risk indicators (`high`, `elevated`, `lower`), clear `#shortId` tags, prominent hazard badges, and tactile selection states.
   - Quick search input at the top of the queue to instantly filter by area or ID.
3. **Streamlined Verification & Team Assignment:**
   - Elevate the verification form with dark glassmorphic styling, character counter, and clear status transition buttons with subtle glows.
   - Team roster displayed as modern status chips with clear availability dots and tactile "Assign Team" actions.
   - Audit timeline with clean vertical connector lines, role badges (`Verifier`, `Operator`, `System`), and clear event explanations.

---

## 7. Proposed Component and File Layout Changes

```
apps/rescue-dashboard/src/
├── tokens.css                       <-- Upgrade to shared Ascend token palette
├── styles.css                       <-- Refactor layout, shell, responsive grids
├── App.tsx                          <-- Modernized shell, executive HUD, view state
├── components/
│   ├── AppHeader.tsx                <-- NEW: Elevated header with brand beacon & view dock
│   ├── ExecutiveHud.tsx             <-- NEW: Top-level situational awareness metrics
│   ├── RescueMap.tsx                <-- Clean redundant interfaces, floating HUD controls
│   ├── OfficialEventPanel.tsx       <-- Modernized provider cards, collapsible drawer
│   ├── OfficialEventDetail.tsx      <-- Clean drawer with tabbed provider attributes
│   ├── GlobalEventFeed.tsx          <-- Structured filter popovers, clean list cards
│   ├── OperationsView.tsx           <-- Responsive 3-pane layout, tactile review form
│   ├── KpiGrid.tsx                  <-- Ascend card geometry, subtle glow on critical
│   ├── Intelligence.tsx             <-- Actionable context cards with clean typography
│   ├── LoginScreen.tsx              <-- Responsive single/dual column with modern glow
│   └── DemoBootScreen.tsx           <-- Responsive fix for mobile, modern orbital blur
```

---

## 8. Backend & API Compatibility Safeguards

| Component / Action | API Endpoint & Method | Preservation Guarantee |
| :--- | :--- | :--- |
| **Demo Session** | `POST /auth/demo-session` | Preserved identically. Auto-login behavior unchanged. |
| **Operator Login** | `POST /auth/login` | Preserved identically. Role validation (`REVIEW_ROLES`) enforced. |
| **Review Queue** | `GET /incidents/review-queue` | Preserved identically. Client-side priority scoring preserved. |
| **Incident Verification** | `POST /incidents/:id/verification` | Preserved identically. Minimum 3-char reason note enforced. |
| **Rescue Tasks** | `GET /rescue-tasks`, `POST /rescue-tasks` | Preserved identically. Verification eligibility guard maintained. |
| **Team Assignments** | `POST /rescue-tasks/:id/assignments` | Preserved identically. Availability check and audit preserved. |
| **Task Status Updates** | `PATCH /rescue-tasks/:id/status` | Preserved identically. Status lifecycle (`assigned` ➔ `in_progress` ➔ `completed`) enforced. |
| **Official Event Feed** | `GET /events` | Preserved identically. Bounded pagination (200/page) maintained. |
| **Provider Sources** | `GET /sources` | Preserved identically. Provider metadata and update intervals preserved. |
| **Ingestion Status** | `GET /ingestion/refresh/status` | Preserved identically. Refresh job log inspection preserved. |

---

## 9. Recommended Milestone 6 Implementation Sequence

To ensure stable execution with continuous verification, the Milestone 6 redesign should be broken down into 4 focused phases:

1. **Phase 6A: Design System & Application Shell Elevation**
   - Align `tokens.css` with the Ascend design system (`#070C14`, `#0E1726`, `#68C4E2`, Space Grotesk / Inter).
   - Modernize the application header, view navigation dock, and status indicators.
   - Fix responsive collapse in `DemoBootScreen` and `LoginScreen`.
2. **Phase 6B: Command Center & Geospatial HUD Redesign**
   - Restructure `App.tsx` layout: introduce Executive HUD at the top.
   - Refactor `RescueMap.tsx`: clean redundant interfaces, embed floating map controls and incident selection bar.
   - Modernize `OfficialEventPanel` and `OfficialEventDetail` into an integrated collapsible drawer.
3. **Phase 6C: Global Event Feed & Filter Experience**
   - Redesign `GlobalEventFeed.tsx`: replace wrapped chip cloud with structured filter popovers and search input.
   - Clean up event row density with clear provider badges and formatted timestamps.
4. **Phase 6D: Incident Operations & Triage Workspace Redesign**
   - Modernize `OperationsView.tsx`: implement responsive layout (3-pane desktop, segmented mobile).
   - Elevate Review Queue cards, Verification form controls, Team Assignment cards, and Audit Timeline.
   - Run complete verification: `npm run typecheck`, `npm run test`, `npm run build`, and browser visual QA.

---

## 10. Multi-Viewport Visual QA Checklist (For M6 Execution)

| Viewport | Target Resolution | Key Audit Areas to Inspect during M6 |
| :--- | :---: | :--- |
| **Desktop Ultra-Wide** | 1920 × 1080 | 3-column operations grid balance, full map immersion, multi-layer visibility. |
| **Desktop Standard** | 1440 × 900 | Header dock alignment, map + event panel ratio, KPI card readability, no horizontal scroll. |
| **Tablet Landscape** | 1024 × 768 | Responsive grid collapse, map touch controls, event feed filter usability. |
| **Tablet Portrait** | 768 × 1024 | Operations pane stacking, review queue touch target height (≥44px), verification form visibility. |
| **Mobile Standard** | 390 × 844 | Single-column auth screen (no 0px brand squish), segmented operations tabs, map panning responsiveness. |
| **Mobile Compact** | 360 × 780 | Verification button tap safety, zero RenderFlex / overflow-x, readable typography. |

---

## 11. Conclusion & Authorization Request

This comprehensive UI/UX audit of `apps/rescue-dashboard` is complete. The application has a rock-solid functional core, passing all 29 automated tests and typechecks, but requires a systematic visual transformation to achieve parity with the cinematic enterprise benchmark of RESQNET-AI.

**In strict adherence to project boundaries:**
- No application source files were modified.
- No database migrations or backend files were altered.
- All existing Git working tree changes have been preserved.
- Milestone 6 implementation has NOT been started.

**Awaiting your review and explicit authorization to proceed with Milestone 6 implementation.**
