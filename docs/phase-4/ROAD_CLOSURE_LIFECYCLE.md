# Phase 4: Road Closure Lifecycle

## 1. Data Model (`RoadClosureModel`)

```sql
road_closures
├── id                      UUID (PK)
├── organization_id         UUID (FK → organizations)     -- org scope
├── title                   VARCHAR(200)                  -- human label
├── description             TEXT NULL
├── closure_type            VARCHAR(48)  DEFAULT 'flood_inundation'
│                            (flood_inundation, structural_obstruction, bridge_out,
│                             restricted_access, debris, other)
├── verification_status     VARCHAR(32)  DEFAULT 'unverified'
│                            (unverified, corroborated, verified, resolved)
├── severity                VARCHAR(24)  DEFAULT 'high'
│                            (high, moderate, low)
├── latitude                FLOAT       -- WGS84
├── longitude               FLOAT
├── radius_meters           FLOAT       DEFAULT 120
├── geometry                JSON NULL   -- GeoJSON Point/LineString/Polygon
├── source                  VARCHAR(120) DEFAULT 'operator_report'
├── observed_at             TIMESTAMPTZ NOT NULL
├── expires_at              TIMESTAMPTZ NULL
├── created_by_user_id      UUID (FK → users)
├── verified_by_user_id     UUID NULL   -- set on verification
├── is_demo                 BOOLEAN DEFAULT false
├── created_at              TIMESTAMPTZ NOT NULL
├── updated_at              TIMESTAMPTZ NOT NULL
```

Indexes: `organization_id`, `verification_status`, `created_at`, `(organization_id, verification_status)`, `(latitude, longitude)`.

## 2. Creation (`POST /routing/closures`)

**Authorization:** `verifier`, `rescue_operator`, `coordinator`, `administrator`

**Request** (`RoadClosureCreateRequest`):
```json
{
  "title": "string (4–200)",
  "description": "string|null (≤2000)",
  "closure_type": "enum",
  "severity": "enum",
  "latitude": -90..90,
  "longitude": -180..180,
  "radius_meters": 20..10000 (default 120),
  "geometry": "GeoJSON Point|LineString|Polygon|null",
  "source": "string (2–120, default 'operator_report')",
  "expires_hours": 1..720 (default 24),
  "reason": "string (3–500, default 'Reported road obstruction.')",
  "is_demo": boolean (default false)
}
```

**Server logic** (`SafeRoutingService.create_closure`):
1. `initial_status = "verified" if actor.role == "verifier" else "unverified"`
2. `expires_at = now + expires_hours` (if provided)
3. Insert row with `observed_at = now`, `created_by_user_id = actor.id`
4. If `initial_status == "verified"`, set `verified_by_user_id = actor.id`
5. `AuditEventModel`: `road_closure.created` with `verification_status`, `closure_type`
6. Return `RoadClosureResponse` (includes computed `freshness`)

**Outcome:**
- Verifier-created → immediately `verified`, usable for routing avoidance
- Operator/coordinator/admin-created → `unverified`, visible only within org, NOT used for routing avoidance

## 3. Listing (`GET /routing/closures`)

**Authorization:** Optional (public allowed)

**Query params:**
- `verification_status` (optional filter)
- `limit` (1–200, default 100)
- `offset` (≥0)

**Server logic** (`SafeRoutingService.list_closures`):
```python
if public_only:
    # Unauthenticated or citizen
    WHERE verification_status IN ('verified', 'corroborated')
else:
    # Authenticated operational role
    WHERE organization_id = actor.organization_id
```
- Excludes `resolved` and expired (`expires_at <= now`)
- Orders by `observed_at DESC`, `created_at DESC`
- Returns paginated `RoadClosureResponse[]` with `freshness` computed per record

**Visibility rules:**
| Caller | Sees |
|--------|------|
| Unauthenticated / citizen | Only `verified` + `corroborated` (all orgs) |
| `rescue_operator` / `coordinator` / `administrator` | All statuses within own org |
| `verifier` | All statuses within own org |

## 4. Verification (`PATCH /routing/closures/{id}/verification`)

**Authorization:** `verifier` role **only** (`403` for others)

**Request** (`RoadClosureVerificationRequest`):
```json
{
  "verification_status": "unverified|corroborated|verified|resolved",
  "reason": "string (3–500)"
}
```

**Server logic** (`SafeRoutingService.verify_closure`):
1. Load closure by `id` — must exist AND `organization_id == actor.organization_id` (else `404`)
2. Record `previous = row.verification_status`
3. Update `verification_status`, `verified_by_user_id = actor.id`, `updated_at = now`
4. `AuditEventModel`: `road_closure.verification_changed` with `{"from": previous, "to": new}`
5. Return updated `RoadClosureResponse`

**State transitions:**
- `unverified` → `corroborated` / `verified` / `resolved`
- `corroborated` → `verified` / `resolved`
- `verified` → `resolved`
- `resolved` → (terminal; excluded from active lists)

**Routing impact:**
- Only `verified` + `corroborated` closures feed `build_avoidance_geojson_polygon`
- `unverified` → `reported_obstruction` hazard (lower severity, not used for avoidance)
- `resolved` → excluded from corridor loading

## 5. Expiry & Staleness

| Aspect | Rule |
|--------|------|
| `expires_at` | Set at creation (`expires_hours` default 24h, max 720h). After expiry, closure excluded from active lists. |
| Freshness | Computed on read: `classify_freshness(observed_at, now, stale_after_hours=24)` → `current` / `stale` / `unavailable` |
| Stale handling | Stale closures remain in lists but flagged `freshness="stale"`. Corridor assessment degrades confidence to `"low"` and adds `"stale"` disclosure. |
| `resolved` status | Terminal — never appears in active lists regardless of expiry. |

## 6. Organization Isolation

- `organization_id` set to `actor.organization_id` on creation
- All queries (list, verify, detail) filter by `organization_id` for authenticated operational roles
- Public endpoint has no org filter but strict status filter (`verified`/`corroborated` only)
- Cross-org access returns `404` (IDOR protection verified in tests)

## 7. Audit Trail

Every state change creates `AuditEventModel`:

| Action | Trigger | Details |
|--------|---------|---------|
| `road_closure.created` | `POST /closures` | `{"verification_status": initial, "closure_type": type}` |
| `road_closure.verification_changed` | `PATCH /closures/{id}/verification` | `{"from": previous, "to": new}` |

No separate update endpoint exists — only verification status changes after creation.

## 8. Frontend Integration

### Main Dashboard (Public)
- `SafeRoutePlanningPage` → loads closures via `useSafeRouting.loadMetadata()` → `GET /routing/closures?limit=100`
- Displays count badge: "Closures loaded: N"
- Shows on map as orange (unverified) / red (verified) pins
- No create/verify UI (public cannot report)

### Rescue Dashboard (`SafeRoutingPanel`)
- Loads closures on mount/refresh (`loadRoadClosures`)
- **Report Closure Form** (all operational roles):
  - Title, lat/lon, reason → `POST /closures`
  - On success: refreshes list
- **Verifier-only buttons** on `unverified` closures:
  - "Verify Closure" → `PATCH /closures/{id}/verification` with `verified` + reason
  - On success: refreshes list
- Displays: title, verification status, closure type, severity, freshness, observed_at

## 9. Testing Coverage (from `test_safe_routing_phase4.py`)

| Scenario | Test |
|----------|------|
| Operator creates unverified closure | `test_alternative_comparison_...` line 399–411 |
| Verifier verifies closure | Same test line 415–430 |
| Operator cannot self-verify (`403`) | Same test line 416–422 |
| Unverified closure excluded from public list | `test_security_idor...` line 643–655 |
| Cross-org IDOR returns `404` | Same test line 670–683 |
| Verified closure feeds avoidance polygon | Same test: `avoid_verified_closures=True` uses verified closure |

## 10. Known Limitations

- **No bulk import / external feed ingestion** — closures entered manually or via operator report
- **No automatic resolution** — `resolved` set only by verifier action
- **Geometry limited to Point/LineString/Polygon** — no MultiPolygon, no complex geometries
- **Radius fallback** — point hazards use square buffer for avoidance; not a true circular buffer
- **Expires only by time** — no conditional expiry (e.g., "until water recedes")
- **No revision history beyond audit** — `updated_at` overwritten; previous geometries not retained