# PHASE 5 — RBAC & SECURITY CONTROLS

---

## 1. Role Matrix

| Capability | Unauthenticated | `citizen` | `rescue_operator` / `coordinator` / `administrator` | `verifier` |
|---|---|---|---|---|
| Discover `verified` public facilities | Yes (redacted) | Yes (redacted) | Yes (org-scoped full) | Yes (org-scoped full) |
| Discover unverified / pending / needs-reverification | No (`404`) | No (`404`) | Yes (same org only) | Yes (same org only) |
| View internal `dispatch_contact_note` & `verification_notes` | Redacted (`null`) | Redacted (`null`) | Yes (same org) | Yes (same org) |
| View unverified capacity numbers | Redacted (`null`) | Redacted (`null`) | Yes (labeled unverified) | Yes (labeled unverified) |
| Register / edit facility metadata / update status | No (`401`) | No (`403`) | Yes (`201`/`200`) | No (`403`) |
| Submit capacity observation | No (`401`) | No (`403`) | Yes (`201`, starts `unverified`) | No (`403`) |
| Verify/reject facility record | No (`401`) | No (`403`) | No (`403`) | Yes (`200`) |
| Verify capacity observation | No (`401`) | No (`403`) | No (`403`) | Yes (`200`) |
| Read `/hospitals/{id}/audit` | No (`401`) | No (`403`) | Yes (`200`, org-scoped) | Yes (`200`, org-scoped) |
| Link facility to rescue task (`PATCH /rescue-tasks/{id}/facility`) | No (`401`) | No (`403`) | Yes (same org, advisory) | No (`403`) |

---

## 2. Security Protections Implemented

1. **Tenant Isolation & IDOR Defense (`404` uniformly):**
   - `HospitalRepository._load_facility_or_404` verifies `row.organization_id == actor.organization_id` for privileged roles and rejects cross-org lookups with `404` rather than `403`, preventing existence enumeration across organizations.
   - `SafeRoutingService._resolve_endpoints` and `RescueRepository.associate_facility` enforce matching org scope and reject `rejected` facilities (`422` / `409`).
2. **Separation of Duties:**
   - Operators who create facilities or submit bed counts cannot self-verify either (`403`), and verifying a facility record never automatically verifies bed/ICU numbers.
3. **Strict Boundary Validation (`ConfigDict(extra="forbid")`):**
   - Finite WGS84 checks (`math.isfinite`, `[-90, 90]`, `[-180, 180]`), non-negative whole integers, and relational consistency checks (`available_beds <= total_beds`, `available_icu_beds <= icu_beds`, `icu_beds <= total_beds`).
   - Proximity query guard rejects partial `lat`/`lon`, non-finite floats, or out-of-bounds `radius_km` with `422`.
4. **Coordinate Edit Invalidation:**
   - Modifying `name`, `facility_type`, `address_line`, `latitude`, or `longitude` on a `verified` facility automatically moves it back to `needs_reverification` so stale coordinates cannot masquerade as verified.
5. **Audit Trail Integrity:**
   - Every registration, edit, status change, facility verification, capacity observation, capacity verification, and rescue-task association records an `AuditEventModel` with `organization_id`, `actor_user_id`, `reason`, and string-coerced `details`.
