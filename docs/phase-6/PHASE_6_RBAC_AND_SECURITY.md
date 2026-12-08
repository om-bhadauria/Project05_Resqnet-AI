# RESQNET-AI — Phase 6 RBAC, Authorization & Security Controls

## 1. Role-Based Access Control (Separation of Duties)

All privileged writes and audit reads enforce server-side JWT bearer verification and explicit role gates in `backend/app/api/routes/shelters.py`:

| Operation | `unauthenticated` / `citizen` | `rescue_operator` / `coordinator` / `administrator` | `verifier` |
| :--- | :---: | :---: | :---: |
| Read `verified` public shelters/safe zones (`private_fields_redacted=True`) | Allow | Allow | Allow |
| Read `unverified` / `pending` / `needs_reverification` / `rejected` in own org | Deny (`404`) | Allow | Allow |
| Create / Update metadata, capabilities, operational status, capacity observation | Deny (`401`/`403`) | Allow | Deny (`403`) |
| Verify location (`PATCH .../verification`) & verify capacity observation | Deny (`401`/`403`) | Deny (`403`) | Allow |
| Associate advisory shelter with rescue task (`PATCH /rescue-tasks/{id}/shelter`) | Deny (`401`/`403`) | Allow | Deny (`403`) |
| Read organization shelter audit trail (`GET .../audit`) | Deny (`401`/`403`) | Allow | Allow |

- Operators and coordinators **cannot self-verify** shelters, safe zones, physical structural safety, or capacity observations (`403`).
- Creators cannot bypass initial review: `POST /api/v1/shelters` and `POST /api/v1/safe-zones` ignore any verification claims and start in `pending_verification` or `unverified` with `physical_safety_assessed=False`.

## 2. Multi-Tenant IDOR Fencing & Redaction

- **Fail-Closed Cross-Org Lookup (`404`)**: Every authenticated read, nested capacity post, flood-risk query, audit lookup, safe-route calculation, and rescue-task association checks `shelter.organization_id == user.organization_id`. Out-of-scope records return `404 Not Found` rather than leaking existence via `403`.
- **Public & Citizen Data Minimization**: Unauthenticated and `citizen` requests receive only `verification_status == "verified"` records with `private_fields_redacted=True`, stripping `organization_id`, `internal_operational_note`, and internal verifier/reporter user IDs.

## 3. Input Validation, State Integrity & Anti-Fabrication

- **Strict Pydantic Validation (`extra="forbid"`)**: Coordinates must be finite WGS84 decimals (`-90..90`, `-180..180`); unknown capability keys raise `422`; `location_kind="shelter"` with safe-zone facility types fails with `422`.
- **Capacity Arithmetic Guards**: Enforces non-negative bounds (`0..500000`), `current_occupancy <= total_capacity`, consistent subtraction when all three numbers are present, and `expires_at > observed_at` in UTC.
- **Coordinate Integrity Reset**: Updating `(latitude, longitude)` on an already `verified` location automatically resets `verification_status="needs_reverification"`, `verified_at=None`, and `physical_safety_assessed=False` until re-reviewed.
- **Rejected Location Quarantine**: Transitioning a shelter or safe zone to `rejected` clears `verified_at` and blocks subsequent capability, status, capacity (`409`), safe routing (`422`), and task linking (`409`) writes.
- **Zero External Side Effects**: No real SMS, push alerts, ambulance dispatch, or external shelter contact hooks exist; simulated `is_demo=True` fixtures remain explicitly tagged.
