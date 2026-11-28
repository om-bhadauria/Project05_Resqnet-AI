# RESQNET-AI — Shared Design System

**Date:** 2026-11-05  
**Status:** Proposal only. No CSS, component, or application source was modified.  
**Applies to:** Main Website and Rescue Dashboard.  
**Does not apply as a layout constraint to:** Citizen Flutter App, which remains mobile-first.

---

## 1. Purpose

The main website and rescue dashboard should feel like two surfaces of one command system, not two unrelated products. They currently use different palettes, spacing scales, and component conventions:

- Main web: `--rq-*` tokens in `apps/main-web/src/styles/tokens.css`, with `shell.css` and page CSS built on them.
- Main web orphaned CSS: `apps/main-web/src/styles.css`, a separate bright-cyan stylesheet with no importer. It is not the Leaflet stylesheet; `App.tsx` imports `leaflet/dist/leaflet.css`.
- Rescue dashboard: its own `--bg`, `--panel`, `--accent: #4fd8ff`, `--critical`, `--warning`, `--ok` variables in `apps/rescue-dashboard/src/styles.css`.

This document defines one canonical desktop system, maps the existing values, and specifies components, responsive behavior, and accessibility. Adoption is a later implementation task.

---

## 2. Design principles

1. **Operational clarity over spectacle.** The map and incident state are the product; chrome recedes.
2. **One semantic color system.** The same status means the same thing on every screen, while verification status, hazard severity, and operational state remain separate axes.
3. **Borders before shadows.** Dense command surfaces use hairlines and tonal surfaces, not floating glass cards everywhere.
4. **Calm dark theme.** Deep charcoal-navy surfaces with a restrained cold-cyan accent.
5. **Truth is visible.** Demo, simulated, stale, modeled, and unverified states are labeled, not hidden by styling.
6. **Accessible by default.** Focus, contrast, target size, keyboard operation, and reduced motion are part of the system.
7. **Mobile is a different product surface.** The Flutter app shares semantics, not the desktop sidebar.

---

## 3. Canonical token source

### 3.1 Source of truth

`apps/main-web/src/styles/tokens.css` is the canonical desktop token set. It already defines:

- surfaces, lines, text, accent, status, hazard tones,
- typography and line heights,
- spacing, radii, shadows,
- layout widths, navigation states, focus, motion, and breakpoints.

The rescue dashboard should eventually consume the same tokens. Until a shared package exists, it should map its current variables to the canonical values rather than inventing new ones.

### 3.2 Token mapping for the rescue dashboard

| Rescue variable | Current value | Canonical token | Canonical value |
|---|---|---|---|
| `--bg` | `#070d17` | `--rq-bg` | `#080c12` |
| `--bg-deep` | `#040912` | `--rq-bg` / body gradient base | `#080c12` |
| `--panel` | `rgba(15, 27, 44, 0.82)` | `--rq-surface` | `#0f1620` |
| `--panel-strong` | `rgba(18, 33, 53, 0.94)` | `--rq-surface-2` | `#121b27` |
| `--line` | `rgba(128, 176, 209, 0.16)` | `--rq-line` | `#1d2836` |
| `--line-strong` | `rgba(128, 176, 209, 0.3)` | `--rq-line-strong` | `#2a394b` |
| `--text` | `#e9f4fb` | `--rq-text` | `#e4ebf3` |
| `--muted` | `#93a9ba` | `--rq-text-secondary` | `#a9b8c8` |
| `--accent` | `#4fd8ff` | `--rq-accent` | `#68c4e2` |
| `--accent-soft` | `rgba(79, 216, 255, 0.12)` | `--rq-accent-soft` | `rgba(104, 196, 226, 0.1)` |
| `--critical` | `#ff5b68` | `--rq-bad` | `#cf7373` |
| `--warning` | `#ffb454` | `--rq-warn` | `#d3a04a` |
| `--ok` | `#41e0a3` | `--rq-good` | `#5fb99c` |
| `--radius` | `14px` | `--rq-radius-lg` (9px) or `--rq-radius-md` (7px) | 9px / 7px |

**Note:** the rescue palette is brighter and more saturated. Adopting the canonical values will make status colors more desaturated and the accent colder. That is intentional: status must remain readable without glowing.

**These are palette mappings for migration, not semantic permission.** A component must select the correct axis from §4.4. Mapping `--critical` to `--rq-bad` does not mean a rejected verification and a high hazard share a semantic token.

### 3.3 Legacy theme

`apps/main-web/src/styles.css` uses a separate palette (`#101827`, `#60d6ff`, `#ff5b65`, `#ffb84d`) and has no importer. It is not the Leaflet stylesheet; `App.tsx` imports `leaflet/dist/leaflet.css`. It must not be used as a reference for new work. It can be retired only after an import/build audit confirms it is unused; that cleanup is separate from Leaflet parity removal.

---

## 4. Color system

### 4.1 Surfaces and lines

| Token | Value | Role |
|---|---|---|
| `--rq-bg` | `#080c12` | Page background |
| `--rq-bg-raised` | `#0c121b` | Raised page regions |
| `--rq-surface` | `#0f1620` | Panels, cards |
| `--rq-surface-2` | `#121b27` | Nested panels |
| `--rq-surface-3` | `#16212e` | Hover/selected surface |
| `--rq-surface-hover` | `#182433` | Hover state |
| `--rq-line` | `#1d2836` | Standard divider |
| `--rq-line-strong` | `#2a394b` | Emphasized divider |
| `--rq-line-accent` | `rgba(104,196,226,0.42)` | Active/focus border |

### 4.2 Text

| Token | Value | Use |
|---|---|---|
| `--rq-text` | `#e4ebf3` | Primary text |
| `--rq-text-secondary` | `#a9b8c8` | Secondary text |
| `--rq-text-muted` | `#7c8b9d` | Metadata, labels |
| `--rq-text-faint` | `#5f6e80` | Disabled/de-emphasized |
| `--rq-text-inverse` | `#08121b` | Text on accent fills |

### 4.3 Accent

| Token | Value | Use |
|---|---|---|
| `--rq-accent` | `#68c4e2` | Links, focus, active nav, primary controls |
| `--rq-accent-strong` | `#8ad6ee` | Hover/high-emphasis accent |
| `--rq-accent-soft` | `rgba(104,196,226,0.1)` | Tinted backgrounds |
| `--rq-accent-line` | `rgba(104,196,226,0.32)` | Accent borders |

### 4.4 Status semantics

Status is **not** a single color. It is a color + label + optional icon/shape, and it belongs to one of three separate axes:

1. **Verification status** — whether a record has been reviewed or accepted.
2. **Hazard severity** — the assessed severity of the hazard itself.
3. **Operational state** — the workflow state of a rescue or response record.

These axes may reuse base palette colors, but they must never reuse each other's semantic token, label, or icon. The semantic aliases below are proposed; they are not yet in `tokens.css` and must be added only in an approved implementation change. Map each alias only to states the backend actually exposes; do not invent a state in UI.

**Verification status**

| State | Proposed token | Base color | Required label/icon |
|---|---|---|---|
| Verified | `--rq-verify-verified` | `--rq-good` `#5fb99c` | “Verified” + check icon |
| Under review | `--rq-verify-review` | `--rq-warn` `#d3a04a` | “Under review” + clock icon |
| Rejected | `--rq-verify-rejected` | `--rq-bad` `#cf7373` | “Rejected” + alert icon |
| Unverified | `--rq-verify-unverified` | `--rq-neutral` `#8f9eb0` | “Unverified” + neutral dot |
| Unknown | `--rq-verify-unknown` | `--rq-text-muted` `#7c8b9d` | “Unknown” + dash |

**Hazard severity**

| State | Proposed token | Base color | Required label/icon |
|---|---|---|---|
| Extreme | `--rq-hazard-extreme` | `--rq-bad` `#cf7373` | “Extreme” + alert icon |
| High | `--rq-hazard-high` | `--rq-bad` `#cf7373` | “High” + alert icon |
| Moderate | `--rq-hazard-moderate` | `--rq-warn` `#d3a04a` | “Moderate” + caution icon |
| Low | `--rq-hazard-low` | `--rq-good` `#5fb99c` | “Low” + info icon |
| Unknown | `--rq-hazard-unknown` | `--rq-text-muted` `#7c8b9d` | “Unknown” + dash |

**Operational state**

| State | Proposed token | Base color | Required label/icon |
|---|---|---|---|
| Assigned | `--rq-op-assigned` | `--rq-accent` `#68c4e2` | “Assigned” + person icon |
| In progress | `--rq-op-active` | `--rq-accent-strong` `#8ad6ee` | “In progress” + activity icon |
| Complete | `--rq-op-complete` | `--rq-good` `#5fb99c` | “Complete” + check icon |
| Cancelled | `--rq-op-cancelled` | `--rq-neutral` `#8f9eb0` | “Cancelled” + x icon |
| Blocked | `--rq-op-blocked` | `--rq-warn` `#d3a04a` | “Blocked” + pause icon |

Rules:

- Never encode verification, hazard severity, or operational state by color alone.
- Never reuse a verification token as a hazard-severity or operational-state token, even when the base color is the same.
- Never use a hazard token for verification status.
- A rejected report is a verification state, not a hazard severity; a high-hazard event is a hazard state, not a verification state.
- Demo and simulation badges are separate from all three axes; they use a distinct label and border, not a status token.
- “Low risk” must be worded as “Lower assessed risk,” never “Safe.”

### 4.5 Hazard tones

Hazard tones are for icons/chips only and are never status indicators. Existing tokens cover earthquake, flood, urban flood, cyclone, tropical storm, wildfire, severe storm, extreme weather, tsunami, landslide, volcanic activity, drought, heatwave, and other. Keep them as defined in `tokens.css`.

---

## 5. Typography

### 5.1 Families

```css
--rq-font-sans: Inter, ui-sans-serif, system-ui, -apple-system,
  BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
--rq-font-mono: ui-monospace, "SFMono-Regular", "Cascadia Mono",
  "Roboto Mono", Menlo, Consolas, monospace;
```

- Use Inter for all interface text.
- Use the mono family for coordinates, IDs, timestamps, hashes, and numeric tables.
- Do not load a third display font; the interface should remain fast and neutral.

### 5.2 Scale

| Token | Size | Use |
|---|---|---|
| `--rq-text-2xs` | 0.66rem | Dense metadata, table headers |
| `--rq-text-xs` | 0.72rem | Labels, chips, captions |
| `--rq-text-sm` | 0.8rem | Secondary body, filters |
| `--rq-text-base` | 0.875rem | Body default |
| `--rq-text-md` | 0.95rem | Emphasized body |
| `--rq-text-lg` | 1.08rem | Card titles |
| `--rq-text-xl` | 1.32rem | Section titles |
| `--rq-text-2xl` | clamp(1.5rem, 2.4vw, 1.85rem) | Page titles |

Line heights: `1.25` tight, `1.5` normal, `1.65` relaxed. Letter spacing: `0.14em` wide for eyebrow labels, `0.08em` for labels. Do not use wide tracking on body text.

### 5.3 Hierarchy

- Page title: `--rq-text-2xl`, weight 600–700.
- Section title: `--rq-text-xl`, weight 600.
- Card title: `--rq-text-lg`, weight 600.
- Body: `--rq-text-base`, weight 400.
- Label/eyebrow: `--rq-text-xs`, uppercase, `--rq-tracking-label`, muted or accent.
- Numeric KPI: `--rq-text-2xl` with `font-variant-numeric: tabular-nums`.

---

## 6. Spacing, radii, shadows, layout

### 6.1 Spacing scale

`4, 8, 12, 16, 20, 24, 32, 40, 56` px (`--rq-space-1` … `--rq-space-9`).

Use 4/8 for internal chip spacing, 12/16 for card padding, 20/24 for section gaps, 32/40 for page-level separation.

### 6.2 Radii

- `3px` — tiny tags
- `5px` — inputs, small buttons
- `7px` — standard controls
- `9px` — cards/panels
- `999px` — pills/status chips

Do not use inflated 18–24px card radii. The current legacy theme uses larger radii; the canonical system is restrained.

### 6.3 Shadows

- `--rq-shadow-panel`: subtle inset highlight + soft ambient shadow.
- `--rq-shadow-overlay`: dialogs/drawers.
- `--rq-shadow-toast`: transient messages.

Depth should come from borders and tonal surfaces first. Avoid glassmorphism/backdrop blur on dense operational panels.

### 6.4 Layout

| Token | Value | Use |
|---|---|---|
| `--rq-sidebar-width` | 264px | Expanded desktop sidebar |
| `--rq-sidebar-width-collapsed` | 76px | Collapsed rail |
| `--rq-header-height` | 68px | Top bar |
| `--rq-content-max` | 1560px | Main content max width |
| `--rq-gutter` | 28px | Page gutter |
| `--rq-gutter-tight` | 16px | Dense layouts |

---

## 7. Components

### 7.1 Application shell

**Desktop main web and rescue dashboard:**

```text
┌──────────────┬─────────────────────────────────────────────┐
│ Sidebar      │ Top bar: page title · environment · actions │
│ 264 / 76px   ├─────────────────────────────────────────────┤
│ brand        │ Content                                      │
│ nav groups   │  page header / filters / map / detail        │
│ status foot  │                                              │
└──────────────┴─────────────────────────────────────────────┘
```

- Sidebar: brand, grouped navigation, disabled items visibly labeled, footer with environment/version.
- Collapse behavior: icon rail at ≤ 1100px or user toggle; preserve `aria-current`.
- Top bar: page title, context (Live/Demo), refresh/status, account menu.
- Content: max 1560px, 28px gutter; immersive map pages may opt out of the max width.
- Rescue dashboard may use the same shell while retaining view tabs for command/operations/intelligence.

### 7.2 Navigation

- Height 38px per item; 8px gap; 7px radius.
- Active: soft accent background + accent text + 2px left indicator.
- Hover: 3.5% white overlay.
- Disabled: muted text, no hover, `aria-disabled="true"`, tooltip “Planned, not yet available.”
- Group labels: uppercase, 0.66–0.72rem, muted.
- Keyboard: Tab reaches items, Enter/Space activates, focus ring is always visible.

### 7.3 Cards and surfaces

- Background: `--rq-surface` or `--rq-surface-2`.
- Border: 1px `--rq-line`.
- Radius: 9px.
- Padding: 16–20px.
- Header: title + optional count/status; actions right-aligned.
- Avoid nesting more than two surface levels.
- No decorative gradients on operational cards; gradients are reserved for page background and map chrome.

### 7.4 Filters

- Use a consistent filter bar above the list/map.
- Chips: 32px tall, 999px radius, 1px border, active = accent tint + accent border.
- Selects/inputs: 36–40px tall, 7px radius, 5px radius inner controls.
- Always show active filter count and a clear-all action.
- Filters must not hide the current selection without a visible explanation.
- Debounce text search; show a loading indicator for remote filters.

### 7.5 Tables and dense lists

- Row height 44–52px; 12px horizontal padding.
- Header: uppercase 0.66rem, muted, sticky where useful.
- Numeric columns: tabular numerals, right-aligned.
- Status chips in a dedicated column; do not rely on row tint alone.
- Row hover and selected states use surface tokens, not accent floods.
- On narrow screens, convert to stacked cards rather than horizontal scrolling for primary actions.

### 7.6 Map controls

- Group zoom, reset north, reset view, basemap, layers, and AOI tools in a single control cluster.
- Controls: 36–40px square or pill; 7–9px radius; icon + accessible label/tooltip.
- Active layer/AOI mode: accent border and tint.
- Legend is always reachable; attribution is always visible.
- Map status (Live/Demo, freshness, tile errors) is a persistent strip, not a transient toast alone.
- Do not place critical actions only inside the map canvas.

### 7.7 Buttons

| Variant | Use | Style |
|---|---|---|
| Primary | Submit, verify, assign | Accent fill or accent border + tint; inverse text |
| Secondary | Cancel, reset | Neutral surface + line |
| Danger | Reject, cancel task | Bad tone border/text; confirmation required |
| Ghost | Toolbar actions | Transparent, hover surface |
| Icon | Map/nav controls | 36–40px, accessible label |

Buttons: 36–40px height, 7–9px radius, 600–700 weight, 120–180ms transition. Disabled state must remain legible and explain why on hover/focus.

### 7.8 Forms

- Label above input; required marker; helper text below.
- Input height 40px; 7px radius; focus ring from `--rq-focus-ring`.
- Errors: text + icon + border, not color alone.
- Never prefill sensitive values.
- Destructive actions require explicit confirmation and a reason field where audit requires it.

### 7.9 Status, chips, and badges

- Verification chip: verification label + icon + `--rq-verify-*` token.
- Hazard severity chip: “Extreme”, “High”, “Moderate”, “Low”, or “Unknown” + icon + `--rq-hazard-*` token.
- Operational state chip: “Assigned”, “In progress”, “Complete”, “Cancelled”, or “Blocked” + icon + `--rq-op-*` token.
- Assessed-risk chip, if shown: use the risk module's own label and token; never reuse a verification or hazard token.
- Demo badge: “DEMO” / “SIMULATED” text, amber/neutral border, never a status tone.
- Freshness badge: “Current”, “Stale”, “Unavailable” with timestamp.
- Chips are not buttons unless they are interactive; interactive chips need focus and pressed states.

### 7.10 Empty, loading, and error states

- Empty: explain what is missing and what the user can do; never show fake rows.
- Loading: skeleton or explicit spinner with text; do not shift layout.
- Error: safe message + retry + request ID where available; no stack traces or secrets.
- Permission denied: explain role requirement without leaking existence of protected data.

### 7.11 Dialogs and drawers

- Overlay: `--rq-shadow-overlay`, dimmed backdrop.
- Radius 9px; max width 720–820px; scroll inside.
- Focus trap, Escape to close, restore focus to trigger.
- Confirmation dialogs state the consequence and audit reason.

### 7.12 Provenance and uncertainty panels

Every map feature/detail view should expose:

- source/provider,
- observed/retrieved/ingested time,
- freshness,
- method/version,
- confidence/uncertainty,
- demo/simulation marker,
- limitations.

This is a first-class component, not small print.

---

## 8. Responsive behavior

Canonical breakpoints (repeated literally in media queries because CSS custom properties cannot be used there):

| Token | Width | Behavior |
|---|---|---|
| `--rq-bp-wide` | 1280px | Full sidebar + three-column workspaces |
| `--rq-bp-desktop` | 1100px | Sidebar may collapse to rail; detail panels stack |
| `--rq-bp-laptop` | 1024px | Two-column layouts; map remains primary |
| `--rq-bp-drawer` | 960px | Sidebar becomes drawer; overlay navigation |
| `--rq-bp-tablet` | 860px | Single-column content; filters wrap |
| `--rq-bp-mobile` | 640px | Mobile web layout; map height adapts; tables become cards |
| `--rq-bp-narrow` | 420px | Single-column controls; reduced chrome |

Rules:

- The map should not be squeezed below a usable height; allow vertical scroll for detail panels.
- Never hide critical status/actions behind hover-only affordances.
- Minimum 44×44px touch targets on touch devices.
- Test at 1280, 1024, 768, 390, and 360 widths (historical artifact widths include 1440/1280/1024/768/390/360).

---

## 9. Accessibility and readability

### 9.1 Contrast

- Primary text `#e4ebf3` on `#080c12` has strong contrast.
- Secondary `#a9b8c8` and muted `#7c8b9d` must be checked against each surface; do not use muted text below 4.5:1 for body copy.
- Accent `#68c4e2` on dark surfaces is suitable for links/large labels; do not use it for small body text without checking.
- Status colors are desaturated by design; always pair with text/icon.

### 9.2 Focus and keyboard

- `:focus-visible` uses a 2px accent outline with 2px offset.
- All interactive elements are reachable by keyboard.
- Map controls have accessible names; canvas-only interactions need keyboard alternatives for critical actions.
- Dialogs trap focus, close on Escape, and restore focus.
- Skip-to-content link in the shell.

### 9.3 Motion

- Respect `prefers-reduced-motion: reduce`.
- Disable globe fly animations, pulsing indicators, and parallax.
- Keep transitions to 120–180ms for state changes; no infinite decorative animation in operational panels.

### 9.4 Semantics

- Use landmarks (`nav`, `main`, `aside`, `header`).
- Use real buttons/links, not clickable divs.
- Announce async state changes with `aria-live` where appropriate.
- Charts need text summaries and tabular alternatives; color is never the only encoding.
- Icons have text labels or `aria-label`.

### 9.5 Readability

- Maximum body line length ~80 characters.
- Do not use all-caps for sentences; reserve it for short labels.
- Numeric data uses tabular numerals and consistent units.
- Timestamps show timezone and relative freshness.
- Avoid jargon in citizen-facing text; operator text may use domain terms with definitions.

---

## 10. Citizen Mobile App

The Flutter app retains a **mobile-first** design and does not adopt the desktop shell.

What it should share:

- semantic status colors and labels,
- typography intent (Inter-like system sans; mono for coordinates/IDs),
- risk/verification/demo semantics,
- provenance and uncertainty language,
- accessibility expectations.

What it should not share:

- 264px sidebar,
- 28px desktop gutters,
- dense three-column grids,
- hover-dependent controls,
- desktop map chrome.

Mobile rules:

- Material 3 components, 16dp screen margins, 44–48dp touch targets.
- Bottom navigation for primary destinations; no permanent sidebar.
- One primary action per screen.
- Camera/GPS permissions requested in context, with clear denial states.
- Offline/unavailable states must be explicit; never fake connectivity.
- Demo mode remains visibly labeled and network-blocked.
- Text scaling and screen-reader labels are required.

---

## 11. Adoption plan (later phases)

1. **Freeze the canonical token file.** Treat `tokens.css` as the source of truth; no new hard-coded colors in page CSS.
2. **Map rescue variables.** Replace rescue `--bg`/`--accent`/status variables with canonical values, then with `--rq-*` names.
3. **Extract shared primitives.** Buttons, chips, surfaces, filter bars, map controls, and provenance panels become shared components when the workspace/package exists.
4. **Retire orphaned CSS separately.** Remove `apps/main-web/src/styles.css` only after an import/build audit confirms no consumer. Do not assume retiring `App.tsx` removes it.
5. **Add visual regression checks.** Capture the standard breakpoints for both apps.
6. **Audit contrast and keyboard paths.** Include automated and manual checks before release.

No design-system code was changed in Phase 1.
