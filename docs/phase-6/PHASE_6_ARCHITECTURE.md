# RESQNET-AI — Phase 6 Architecture: Shelters & Designated Safe Zones

## 1. Architectural Integration

Phase 6 extends the existing FastAPI + SQLAlchemy modular monolith (`backend/app/`) and multi-client frontend (`@resqnet/web-geospatial`, `apps/main-web`, `apps/rescue-dashboard`, `apps/citizen-mobile`) without duplicating core platform services or creating an isolated shelter subsystem.

```
Main Web (#/shelters)          Rescue Dashboard (Command + Ops)       Citizen Mobile (Read-Only)
  - Shelter & Safe Zone UI       - KPI Card + Intelligence Cards        - Verified SheltersScreen
  - @resqnet/web-geospatial      - ShelterOperationsPanel               - Unknown capacity honesty
  - #/routes?shelterId=...       - Route assess + Task linking          - Demo mode blocks network
          \                                     |                                   /
           \                                    v                                  /
            +--------------------------> FastAPI /api/v1 <-------------------------+
                                          |
           +------------------------------+------------------------------+
           |                              |                              |
   /api/v1/shelters*              /api/v1/routing/calculate     /api/v1/rescue-tasks/{id}/shelter
   /api/v1/safe-zones*            (destination_shelter_id)      (advisory destination link)
           |                              |                              |
           v                              v                              v
  app.shelters (Domain)         app.routing.service          app.rescue_coordination
  - ShelterRepository           - Resolves verified/scoped   - Links/clears destination_shelter_id
  - FloodIntelligenceService    - Never alters task/status   - Emits audit timeline event
  - AuditEventModel
```

## 2. Backend Module Boundaries

- **Domain Owner (`backend/app/shelters/`)**:
  - `schemas.py`: Strict Pydantic v2 contracts (`extra="forbid"`), separating `location_kind` (`"shelter"` vs `"safe_zone"`), `facility_type`, quad-state `essential_capabilities` (`available`, `unavailable`, `unknown`, `not_applicable`), capacity counts (`total_capacity`, `current_occupancy`, `available_capacity`), and embedded `FloodRiskSummary`.
  - `repository.py`: Enforces organization scoping, public verified-only read visibility and private note redaction, two-person verification separation, automatic `needs_reverification` & clearance of `physical_safety_assessed` on coordinate edits, capacity arithmetic invariants & staleness evaluation (`>6h` or past `expires_at`), Flood Intelligence live/persisted contextual lookup, and chronological `AuditEventModel` logging.
  - `seed.py`: Seeds 3 clearly marked `is_demo=True` Phase 6 fixtures (`60000000-0000-4000-8000-000000000001..3`) idempotently within `seed_demo_data()`.
  - `exceptions.py`: Explicit domain HTTP error mappings registered in `backend/app/main.py` (`404`, `409`, `422`).
- **API Transport (`backend/app/api/routes/shelters.py`)**: Exposes unified `/api/v1/shelters*` and dedicated `/api/v1/safe-zones*` routes registered in `backend/app/api/router.py`.
- **Safe Routing (`backend/app/routing/`)**: Accepts optional `destination_shelter_id` and `destination_type="shelter" | "safe_zone"`, resolves verified/scoped destination coordinates server-side without modifying capacity or operational status, and rejects `rejected` destinations (`422`) and cross-org resources (`404`).
- **Rescue Coordination (`backend/app/rescue_coordination/`)**: Stores advisory `RescueTaskModel.destination_shelter_id` (`PATCH /api/v1/rescue-tasks/{id}/shelter` and `POST /api/v1/rescue-tasks`) without mutating task workflow status, team assignments, or triggering external notifications.

## 3. Shared Geospatial & Multi-Client Integration

- **Shared Package (`packages/web-geospatial/`)**: `buildShelterFeatures`, `SHELTERS_SOURCE`, `SHELTERS_HALO_LAYER`, and `SHELTERS_LAYER` render shelters (`#0ea5e9` / sky blue) and designated safe zones (`#14b8a6` / teal) distinctly from hospitals, official events, and incident pins.
- **Main Web (`apps/main-web/`)**: Enables `/shelters` in `src/lib/nav.ts` and `src/RootApp.tsx`, connecting map visualization, capability/accessibility filters, Flood Intelligence inspection, capacity reporting, verifier workflows, and `#/routes?shelterId=...&shelterKind=...` Safe Routing handoffs.
- **Rescue Dashboard (`apps/rescue-dashboard/`)**: Replaces unavailable shelter/safe-zone placeholders in `buildKpis` (`shelters` KPI) and `Intelligence.tsx` (`#intel-shelters`, `#intel-safe-zones`), and adds `ShelterOperationsPanel.tsx` for straight-line proximity ranking, flood-risk inspection, safe-route checks, and advisory task linking.
- **Citizen Mobile (`apps/citizen-mobile/`)**: Adds strictly read-only `SheltersScreen` backed by `HttpShelterRepository` (`GET /shelters?limit=50`, verified-only filter) and `UnavailableShelterRepository` in Demo mode, with zero citizen location tracking.
