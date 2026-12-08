# Phase 4: Shared Map & Dashboard Integration

## 1. `@resqnet/web-geospatial` Extensions
Extended canonical MapLibre map ([SharedMap.tsx](file:///E:/project/RESQNET-AI/packages/web-geospatial/src/components/SharedMap.tsx)) and geospatial helpers ([routing.ts](file:///E:/project/RESQNET-AI/packages/web-geospatial/src/lib/routing.ts), [types.ts](file:///E:/project/RESQNET-AI/packages/web-geospatial/src/lib/types.ts)):
- **New Layers & Sources**:
  - `rq-geospatial-route-alternatives` (dashed slate alternative paths)
  - `rq-geospatial-route-segments` + invisible 16px click hit layer (segment color encoded strictly by hazard category: crimson `#dc2626` for verified impacts, `#f97316` reported obstruction, `#eab308` predicted flood risk, `#facc15` nearby unconfirmed, `#64748b` insufficient data, `#0ea5e9` no observed hazard in coverage)
  - `rq-geospatial-road-closures` (verified red vs unverified amber circular closure markers)
  - `rq-geospatial-route-points-layer` (origin blue, waypoints indigo, destination emerald)
- **Interactive Selection**: `onSelectRouteSegment(segmentId)`, `onSelectRouteAlternative(routeIndex)`, `onSelectRoadClosure(closureId)`, plus click-to-pick coordinates via `onMapClick`.

## 2. Main Dashboard (`/routes` — Safe Route Planning)
- Enabled `"Safe Route Planning"` (`#/routes`) in [nav.ts](file:///E:/project/RESQNET-AI/apps/main-web/src/lib/nav.ts) and [RootApp.tsx](file:///E:/project/RESQNET-AI/apps/main-web/src/RootApp.tsx).
- [SafeRoutePlanningPage.tsx](file:///E:/project/RESQNET-AI/apps/main-web/src/pages/SafeRoutePlanningPage.tsx) integrates origin/destination inputs, pick-from-map mode, travel mode & risk comparison priority selectors, verified closure avoidance toggle, provider readiness banner, `<SharedMap>`, alternative route cards, clickable Segment Inspector, and source freshness disclosure.

## 3. Rescue Dashboard Integration
- Embedded [SafeRoutingPanel.tsx](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/components/SafeRoutingPanel.tsx) inside [OperationsView.tsx](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/components/OperationsView.tsx).
- Pre-populates assigned rescue team base coordinates (when set) and linked incident coordinates for active rescue tasks.
- Displays advisory-only notice (never mutates task status or dispatches teams), alternative comparison, segment evidence drilldown, persisted task route assessments, and verifier-gated road closure reporting/confirmation.
