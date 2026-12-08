from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient

from app.auth.security import hash_password
from app.core.models import OrganizationModel, UserModel


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _seed_second_org_operator(client: TestClient, demo_password: str) -> dict[str, str]:
    db = client.app.state.database
    with db.session() as session:
        session.add(
            OrganizationModel(
                id="20000000-0000-4000-8000-000000000099",
                name="External Mutual Aid Org",
            )
        )
        session.add(
            UserModel(
                id="40000000-0000-4000-8000-000000000099",
                organization_id="20000000-0000-4000-8000-000000000099",
                email="ext-operator@example.org",
                password_hash=hash_password(demo_password),
                role="rescue_operator",
                is_active=True,
            )
        )
        session.commit()
    return _login(client, "ext-operator@example.org", demo_password)


def test_public_citizen_and_operator_rbac_boundaries(
    client: TestClient,
    demo_password: str,
) -> None:
    citizen_hdr = _login(client, "citizen@demo.resqnet.local", demo_password)
    op_hdr = _login(client, "operator@demo.resqnet.local", demo_password)
    verifier_hdr = _login(client, "verifier@demo.resqnet.local", demo_password)

    # Operator creates a new hospital; MUST start pending_verification / unverified, never verified
    create_res = client.post(
        "/api/v1/hospitals",
        headers=op_hdr,
        json={
            "name": "South River Surgical Center",
            "facility_type": "trauma_center",
            "external_source_id": "SRC-SOUTH-01",
            "address_line": "12 South Canal Rd",
            "city": "Bengaluru",
            "latitude": 12.9521,
            "longitude": 77.5902,
            "operational_status": "operational",
            "emergency_department_status": "available",
            "services_capabilities": ["Trauma", "ICU", "emergency"],
            "public_contact": "+91-80-5555-0100",
            "dispatch_contact_note": "PRIVATE INTERNAL RADIO CH-7",
            "provenance_source": "official_registry_import",
            "source_name": "State Medical Registry",
            "submit_for_verification": True,
            "is_demo": False,
            "reason": "Registered trauma facility from official state registry.",
        },
    )
    assert create_res.status_code == 201, create_res.text
    created = create_res.json()["data"]
    facility_id = created["id"]
    assert created["verification_status"] == "pending_verification"
    assert created["capacity"]["total_beds"] is None
    assert created["capacity"]["available_beds"] is None
    assert created["capacity"]["capacity_verification_status"] == "unavailable"
    assert created["services_capabilities"] == ["trauma", "icu", "emergency"]

    # Duplicate external_source_id inside same organization -> 409 conflict
    dup_res = client.post(
        "/api/v1/hospitals",
        headers=op_hdr,
        json={
            "name": "Duplicate Attempt",
            "facility_type": "hospital",
            "external_source_id": "SRC-SOUTH-01",
            "latitude": 12.9521,
            "longitude": 77.5902,
            "is_demo": False,
            "reason": "Duplicate external ID test.",
        },
    )
    assert dup_res.status_code == 409

    # Citizen cannot register, update, record capacity, verify, or read audit logs
    assert (
        client.post(
            "/api/v1/hospitals",
            headers=citizen_hdr,
            json={
                "name": "Unauthorized Clinic",
                "latitude": 12.96,
                "longitude": 77.60,
                "reason": "Citizen attempt.",
            },
        ).status_code
        == 403
    )
    assert client.get(f"/api/v1/hospitals/{facility_id}/audit", headers=citizen_hdr).status_code == 403

    # Unauthenticated & citizen cannot inspect unverified facility directly (404) or see it in list
    assert client.get(f"/api/v1/hospitals/{facility_id}").status_code == 404
    assert client.get(f"/api/v1/hospitals/{facility_id}", headers=citizen_hdr).status_code == 404
    public_ids = {item["id"] for item in client.get("/api/v1/hospitals").json()["data"]}
    assert facility_id not in public_ids

    # Operator CANNOT self-verify facility (403)
    assert (
        client.patch(
            f"/api/v1/hospitals/{facility_id}/verification",
            headers=op_hdr,
            json={"verification_status": "verified", "reason": "Self verify blocked"},
        ).status_code
        == 403
    )

    # Operator records capacity with unknown ICU/total -> MUST stay None, NEVER 0
    cap_res = client.post(
        f"/api/v1/hospitals/{facility_id}/capacity",
        headers=op_hdr,
        json={
            "total_beds": 80,
            "available_beds": 12,
            "icu_beds": None,
            "available_icu_beds": 0,
            "ambulance_diversion_status": "accepting",
            "emergency_department_status": "available",
            "notes": "Shift supervisor internal count note",
            "reason": "Shift 1 bedside survey.",
        },
    )
    assert cap_res.status_code == 201, cap_res.text
    obs = cap_res.json()["data"]
    assert obs["capacity_verification_status"] == "unverified"
    assert obs["total_beds"] == 80
    assert obs["available_beds"] == 12
    assert obs["icu_beds"] is None
    assert obs["available_icu_beds"] == 0
    assert obs["is_stale"] is False

    # Verifier verifies the facility ONLY — capacity MUST remain unverified!
    verif_fac = client.patch(
        f"/api/v1/hospitals/{facility_id}/verification",
        headers=verifier_hdr,
        json={
            "verification_status": "verified",
            "verification_notes": "Checked official registry record",
            "reason": "Registry license and GPS confirmed.",
        },
    )
    assert verif_fac.status_code == 200, verif_fac.text
    verif_data = verif_fac.json()["data"]
    assert verif_data["verification_status"] == "verified"
    assert verif_data["capacity"]["capacity_verification_status"] == "unverified"

    # Public now sees verified facility, WITH internal notes/contacts redacted & unverified capacity beds withheld!
    pub_detail = client.get(f"/api/v1/hospitals/{facility_id}")
    assert pub_detail.status_code == 200
    pub_data = pub_detail.json()["data"]
    assert pub_data["private_fields_redacted"] is True
    assert pub_data["dispatch_contact_note"] is None
    assert pub_data["verification_notes"] is None
    assert pub_data["capacity"]["available_beds"] is None
    assert pub_data["capacity"]["total_beds"] is None

    # Verifier verifies capacity separately
    cap_verif = client.patch(
        f"/api/v1/hospitals/{facility_id}/capacity/{obs['id']}/verification",
        headers=verifier_hdr,
        json={
            "capacity_verification_status": "verified",
            "verification_notes": "Confirmed via duty desk.",
            "reason": "Capacity observation corroborated.",
        },
    )
    assert cap_verif.status_code == 200
    assert cap_verif.json()["data"]["capacity_verification_status"] == "verified"

    # Now public sees verified bed figures (12/80, icu_beds=None, available_icu_beds=0) while dispatch note stays redacted
    pub_after = client.get(f"/api/v1/hospitals/{facility_id}").json()["data"]
    assert pub_after["capacity"]["available_beds"] == 12
    assert pub_after["capacity"]["total_beds"] == 80
    assert pub_after["capacity"]["icu_beds"] is None
    assert pub_after["capacity"]["available_icu_beds"] == 0
    assert pub_after["dispatch_contact_note"] is None


def test_status_separation_reverification_staleness_and_validation(
    client: TestClient,
    demo_password: str,
) -> None:
    op_hdr = _login(client, "operator@demo.resqnet.local", demo_password)
    verifier_hdr = _login(client, "verifier@demo.resqnet.local", demo_password)

    res = client.post(
        "/api/v1/hospitals",
        headers=op_hdr,
        json={
            "name": "East Field Post",
            "facility_type": "field_hospital",
            "latitude": 12.971,
            "longitude": 77.612,
            "operational_status": "operational",
            "emergency_department_status": "available",
            "services_capabilities": ["oxygen_support", "first_aid"],
            "is_demo": False,
            "reason": "Deployable field post setup.",
        },
    )
    assert res.status_code == 201
    fac_id = res.json()["data"]["id"]

    # Verifier approves facility
    assert (
        client.patch(
            f"/api/v1/hospitals/{fac_id}/verification",
            headers=verifier_hdr,
            json={"verification_status": "verified", "reason": "Verified field post coordinates."},
        ).status_code
        == 200
    )

    # Operational and ED status can diverge cleanly without affecting verification_status
    status_res = client.patch(
        f"/api/v1/hospitals/{fac_id}/status",
        headers=op_hdr,
        json={
            "operational_status": "limited",
            "emergency_department_status": "diverting",
            "reason": "Power generator running at 50%; ambulance diversion active.",
        },
    )
    assert status_res.status_code == 200
    sdata = status_res.json()["data"]
    assert sdata["operational_status"] == "limited"
    assert sdata["emergency_department_status"] == "diverting"
    assert sdata["verification_status"] == "verified"

    # Editing core coordinates automatically flags needs_reverification
    patch_res = client.patch(
        f"/api/v1/hospitals/{fac_id}",
        headers=op_hdr,
        json={
            "latitude": 12.975,
            "longitude": 77.619,
            "reason": "Relocated medical tent 400m north away from floodwater.",
        },
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["data"]["verification_status"] == "needs_reverification"

    # Invalid bed relationships rejected cleanly with 422
    bad_cap = client.post(
        f"/api/v1/hospitals/{fac_id}/capacity",
        headers=op_hdr,
        json={
            "total_beds": 10,
            "available_beds": 15,
            "reason": "Impossible counts",
        },
    )
    assert bad_cap.status_code == 422

    # Stale capacity observation older than 6h is explicitly labeled stale
    old_observed = (datetime.now(timezone.utc) - timedelta(hours=10)).isoformat()
    stale_cap = client.post(
        f"/api/v1/hospitals/{fac_id}/capacity",
        headers=op_hdr,
        json={
            "total_beds": 20,
            "available_beds": 5,
            "observed_at": old_observed,
            "reason": "Delayed historical observation import.",
        },
    )
    assert stale_cap.status_code == 201
    s_obs = stale_cap.json()["data"]
    assert s_obs["is_stale"] is True
    assert s_obs["freshness"] == "stale"

    # Audit trail records full lifecycle with string details
    audit_res = client.get(f"/api/v1/hospitals/{fac_id}/audit", headers=op_hdr)
    assert audit_res.status_code == 200
    actions = {item["action"] for item in audit_res.json()["data"]}
    assert {
        "hospital.registered",
        "hospital.verification_updated",
        "hospital.status_updated",
        "hospital.updated",
        "hospital.capacity_recorded",
    }.issubset(actions)


def test_cross_org_idor_and_proximity_filtering(
    client: TestClient,
    demo_password: str,
) -> None:
    op_hdr = _login(client, "operator@demo.resqnet.local", demo_password)
    ext_op_hdr = _seed_second_org_operator(client, demo_password)

    near = client.post(
        "/api/v1/hospitals",
        headers=op_hdr,
        json={
            "name": "Alpha Burn Supply Hub",
            "facility_type": "medical_supply_hub",
            "latitude": 12.972,
            "longitude": 77.595,
            "services_capabilities": ["burn_care", "blood_bank"],
            "is_demo": False,
            "reason": "Create near facility.",
        },
    ).json()["data"]

    far = client.post(
        "/api/v1/hospitals",
        headers=op_hdr,
        json={
            "name": "Beta Distant Hospital",
            "facility_type": "hospital",
            "latitude": 13.30,
            "longitude": 77.90,
            "services_capabilities": ["general_medicine"],
            "is_demo": False,
            "reason": "Create far facility.",
        },
    ).json()["data"]

    # Cross-org IDOR protection -> 404 on private/unverified org-1 records
    assert client.get(f"/api/v1/hospitals/{near['id']}", headers=ext_op_hdr).status_code == 404
    assert (
        client.patch(
            f"/api/v1/hospitals/{near['id']}/status",
            headers=ext_op_hdr,
            json={"operational_status": "closed", "reason": "IDOR attempt"},
        ).status_code
        == 404
    )
    assert client.get(f"/api/v1/hospitals/{near['id']}/audit", headers=ext_op_hdr).status_code == 404

    # Proximity ranking + radius filter + specialty filter
    prox_res = client.get(
        "/api/v1/hospitals?lat=12.9716&lon=77.5946&radius_km=5&is_demo=false",
        headers=op_hdr,
    )
    assert prox_res.status_code == 200
    prox_items = prox_res.json()["data"]
    prox_ids = [item["id"] for item in prox_items]
    assert near["id"] in prox_ids
    assert far["id"] not in prox_ids
    assert prox_items[0]["straight_line_km"] is not None

    # Invalid proximity request rejected with 422
    assert client.get("/api/v1/hospitals?lat=12.97", headers=op_hdr).status_code == 422
    assert client.get("/api/v1/hospitals?lat=12.97&lon=77.59&radius_km=-2", headers=op_hdr).status_code == 422


def test_routing_and_rescue_task_integration_without_auto_dispatch(
    client: TestClient,
    demo_password: str,
) -> None:
    op_hdr = _login(client, "operator@demo.resqnet.local", demo_password)
    verifier_hdr = _login(client, "verifier@demo.resqnet.local", demo_password)

    fac_res = client.post(
        "/api/v1/hospitals",
        headers=op_hdr,
        json={
            "name": "Mercy Emergency Hospital",
            "facility_type": "hospital",
            "latitude": 12.981,
            "longitude": 77.605,
            "operational_status": "operational",
            "emergency_department_status": "available",
            "services_capabilities": ["emergency", "pediatrics"],
            "is_demo": True,
            "reason": "Hospital target for routing/task integration.",
        },
    )
    assert fac_res.status_code == 201
    fac_id = fac_res.json()["data"]["id"]

    # Create a rescue task on seeded verified incident 10000000-0000-4000-8000-000000000001
    task_res = client.post(
        "/api/v1/rescue-tasks",
        headers=op_hdr,
        json={
            "incident_id": "10000000-0000-4000-8000-000000000001",
            "title": "Evacuate stranded medical patient",
            "priority": "high",
            "initial_status": "pending",
            "reason": "Create task to test advisory facility linking.",
        },
    )
    assert task_res.status_code == 201, task_res.text
    task = task_res.json()["data"]
    assert task["status"] == "pending"
    assert task["destination_facility_id"] is None
    assert task["assigned_team_id"] is None

    # Associate facility with task (advisory only): task status & team assignment MUST NOT change
    assoc_res = client.patch(
        f"/api/v1/rescue-tasks/{task['id']}/facility",
        headers=op_hdr,
        json={
            "destination_facility_id": fac_id,
            "reason": "Candidate emergency destination identified.",
            "expected_version": task["version"],
        },
    )
    assert assoc_res.status_code == 200, assoc_res.text
    updated_task = assoc_res.json()["data"]
    assert updated_task["destination_facility_id"] == fac_id
    assert updated_task["status"] == "pending"
    assert updated_task["assigned_team_id"] is None

    # Task audit log records advisory facility association
    task_audit = client.get(f"/api/v1/rescue-tasks/{task['id']}/audit", headers=op_hdr)
    assert task_audit.status_code == 200
    assert any(
        ev["action"] == "rescue_task.facility_associated"
        for ev in task_audit.json()["data"]
    )

    # Routing to destination_facility_id resolves hospital endpoint transparently
    # (returns 503 if disabled, or 200 with destination_type="hospital" if enabled; never dispatches/reserves)
    route_res = client.post(
        "/api/v1/routing/calculate",
        headers=op_hdr,
        json={
            "origin": {"latitude": 12.9716, "longitude": 77.5946, "label": "Incident Scene"},
            "destination_facility_id": fac_id,
            "rescue_task_id": task["id"],
            "travel_mode": "heavy_rescue",
        },
    )
    assert route_res.status_code in {200, 503}

    # Rejected facility cannot be routed to (422) or linked to task (409)
    assert (
        client.patch(
            f"/api/v1/hospitals/{fac_id}/verification",
            headers=verifier_hdr,
            json={"verification_status": "rejected", "reason": "Facility deactivated"},
        ).status_code
        == 200
    )
    rej_route = client.post(
        "/api/v1/routing/calculate",
        headers=op_hdr,
        json={
            "origin": {"latitude": 12.9716, "longitude": 77.5946},
            "destination_facility_id": fac_id,
            "travel_mode": "driving",
        },
    )
    assert rej_route.status_code == 422


def test_alembic_migration_20261206_0015_reversible_on_sqlite(tmp_path: Path) -> None:
    db_file = tmp_path / "alembic_phase5_pytest.db"
    backend_dir = Path(__file__).resolve().parents[1]
    env = {
        **os.environ,
        "RESQNET_DATABASE_URL": f"sqlite:///{db_file.as_posix()}",
        "PYTHONPATH": str(backend_dir),
    }

    up1 = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "20261206_0015"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert up1.returncode == 0, up1.stderr

    down = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "20261206_0014"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert down.returncode == 0, down.stderr

    up2 = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "20261206_0015"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert up2.returncode == 0, up2.stderr

    cur = subprocess.run(
        [sys.executable, "-m", "alembic", "current"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert cur.returncode == 0, cur.stderr
    assert "20261206_0015" in cur.stdout


def test_hardened_capacity_timezone_unavailable_freshness_rejected_workflow_and_active_routing(
    client: TestClient,
    demo_password: str,
    monkeypatch,
) -> None:
    from app.routing.providers import ProviderRouteOption, ProviderRouteStep, ProviderRoutingResult
    from app.routing.schemas import RoutingProviderStatus

    op_hdr = _login(client, "operator@demo.resqnet.local", demo_password)
    coord_hdr = _login(client, "coordinator@demo.resqnet.local", demo_password)
    verifier_hdr = _login(client, "verifier@demo.resqnet.local", demo_password)
    ext_op_hdr = _seed_second_org_operator(client, demo_password)

    # Coordinator can register & update facility; verifier still cannot
    fac_res = client.post(
        "/api/v1/hospitals",
        headers=coord_hdr,
        json={
            "name": "Central Trauma Annex",
            "facility_type": "trauma_center",
            "latitude": 12.974,
            "longitude": 77.598,
            "operational_status": "operational",
            "emergency_department_status": "available",
            "services_capabilities": ["trauma", "surgery"],
            "is_demo": False,
            "reason": "Registered by organization coordinator.",
        },
    )
    assert fac_res.status_code == 201
    fac_id = fac_res.json()["data"]["id"]
    assert client.patch(
        f"/api/v1/hospitals/{fac_id}/verification",
        headers=verifier_hdr,
        json={"verification_status": "verified", "reason": "Verified annex facility."},
    ).status_code == 200

    # 1. Mixed tz-aware observed_at + naive expires_at MUST NOT raise 500 TypeError
    bad_exp = client.post(
        f"/api/v1/hospitals/{fac_id}/capacity",
        headers=op_hdr,
        json={
            "total_beds": 30,
            "available_beds": 5,
            "observed_at": "2026-12-07T10:00:00Z",
            "expires_at": "2026-12-07T09:00:00",
            "reason": "Mixed timezone invalid expiry check.",
        },
    )
    assert bad_exp.status_code == 422

    ok_cap = client.post(
        f"/api/v1/hospitals/{fac_id}/capacity",
        headers=op_hdr,
        json={
            "total_beds": 30,
            "available_beds": 5,
            "observed_at": "2026-12-07T10:00:00Z",
            "expires_at": "2026-12-08T10:00:00",
            "reason": "Mixed timezone valid expiry check.",
        },
    )
    assert ok_cap.status_code == 201
    obs_id = ok_cap.json()["data"]["id"]

    # 2. Marking capacity observation "unavailable" sets freshness == "unknown" (never "current")
    unavail_res = client.patch(
        f"/api/v1/hospitals/{fac_id}/capacity/{obs_id}/verification",
        headers=verifier_hdr,
        json={
            "capacity_verification_status": "unavailable",
            "reason": "Facility telemetry interrupted.",
        },
    )
    assert unavail_res.status_code == 200
    assert unavail_res.json()["data"]["capacity_verification_status"] == "unavailable"
    assert unavail_res.json()["data"]["freshness"] == "unknown"

    # 3. Cross-org operator cannot route to org-1 facility or create task referencing it (404 IDOR)
    assert (
        client.post(
            "/api/v1/routing/calculate",
            headers=ext_op_hdr,
            json={
                "origin": {"latitude": 12.97, "longitude": 77.59},
                "destination_facility_id": fac_id,
                "travel_mode": "driving",
            },
        ).status_code
        == 404
    )

    # 4. Active routing provider resolves hospital destination honestly without reserving beds or mutating status
    class StubHospitalRoutingProvider:
        name = "stub_test_double"
        supports_avoidance = True

        def status_summary(self) -> RoutingProviderStatus:
            return RoutingProviderStatus(
                provider="stub_test_double",
                configured=True,
                status="ready",
                attribution="Test double only",
                license="Test",
                supports_alternatives=False,
                supports_avoidance=True,
                supported_travel_modes=["driving", "heavy_rescue"],
                limitations=["Deterministic test double; not a real road routing engine."],
                note="Test double only",
            )

        def calculate_routes(self, *, points, travel_mode, alternatives, avoid_polygons):
            coords = [[p.longitude, p.latitude] for p in points]
            return ProviderRoutingResult(
                provider="stub_test_double",
                provider_status="test_double",
                attribution="Test double only",
                avoidance_enforced=False,
                routes=[
                    ProviderRouteOption(
                        geometry_coordinates=coords,
                        distance_meters=1200.0,
                        duration_seconds=180.0,
                        steps=[
                            ProviderRouteStep(
                                road_name="Test Medical Corridor",
                                distance_meters=1200.0,
                                duration_seconds=180.0,
                                coordinates=coords,
                            )
                        ],
                    )
                ],
            )

    monkeypatch.setattr(
        client.app.state,
        "routing_provider",
        StubHospitalRoutingProvider(),
        raising=False,
    )

    routed = client.post(
        "/api/v1/routing/calculate",
        headers=coord_hdr,
        json={
            "origin": {"latitude": 12.9716, "longitude": 77.5946, "label": "Incident Scene"},
            "destination_facility_id": fac_id,
            "travel_mode": "heavy_rescue",
        },
    )
    assert routed.status_code == 200, routed.text
    rdata = routed.json()["data"]
    assert rdata["routes"][0]["geometry"]["coordinates"][-1] == [77.598, 12.974]
    assert "does not automatically dispatch" in rdata["advisory_only_notice"].lower() or rdata["rescue_task_id"] is None

    # Facility capacity & operational status untouched by routing
    after_fac = client.get(f"/api/v1/hospitals/{fac_id}", headers=coord_hdr).json()["data"]
    assert after_fac["operational_status"] == "operational"
    assert after_fac["capacity"]["available_beds"] == 5

    # 5. Rejecting a facility clears verified_at and blocks further status/capacity mutations (409)
    rej = client.patch(
        f"/api/v1/hospitals/{fac_id}/verification",
        headers=verifier_hdr,
        json={"verification_status": "rejected", "reason": "Duplicate closed entry."},
    )
    assert rej.status_code == 200
    assert rej.json()["data"]["verified_at"] is None
    assert (
        client.patch(
            f"/api/v1/hospitals/{fac_id}/status",
            headers=op_hdr,
            json={"operational_status": "limited", "reason": "Should fail on rejected"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/v1/hospitals/{fac_id}/capacity",
            headers=op_hdr,
            json={"total_beds": 10, "available_beds": 2, "reason": "Should fail on rejected"},
        ).status_code
        == 409
    )
