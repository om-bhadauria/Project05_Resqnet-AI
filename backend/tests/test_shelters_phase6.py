from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient

from app.auth.security import hash_password
from app.core.models import (
    FloodRiskAssessmentModel,
    OrganizationModel,
    UserModel,
)
from app.flood.methodology import area_key_for
from app.routing.providers import (
    ProviderRouteOption,
    ProviderRouteStep,
    ProviderRoutingResult,
    RoutingProviderStatus,
)
from app.shelters.schemas import ESSENTIAL_CAPABILITY_KEYS


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['data']['access_token']}"}


def _seed_external_org_operator(client: TestClient, demo_password: str) -> dict[str, str]:
    db = client.app.state.database
    with db.session() as session:
        if session.get(OrganizationModel, "20000000-0000-4000-8000-000000000099") is None:
            session.add(
                OrganizationModel(
                    id="20000000-0000-4000-8000-000000000099",
                    name="External Mutual Aid Org",
                )
            )
        if session.get(UserModel, "40000000-0000-4000-8000-000000000098") is None:
            session.add(
                UserModel(
                    id="40000000-0000-4000-8000-000000000098",
                    organization_id="20000000-0000-4000-8000-000000000099",
                    email="ext-shelter-op@example.org",
                    password_hash=hash_password(demo_password),
                    role="rescue_operator",
                    is_active=True,
                )
            )
        session.commit()
    return _login(client, "ext-shelter-op@example.org", demo_password)


def test_seeded_shelters_and_safe_zones_separation_and_public_redaction(
    client: TestClient,
) -> None:
    # Public listing only returns verified shelters/safe zones and redacts internal notes
    pub_list = client.get("/api/v1/shelters")
    assert pub_list.status_code == 200, pub_list.text
    payload = pub_list.json()
    items = payload["data"]
    assert payload["meta"]["total"] == 2
    assert len(items) == 2
    kinds = {item["location_kind"] for item in items}
    assert kinds == {"shelter", "safe_zone"}
    for row in items:
        assert row["verification_status"] == "verified"
        assert row["private_fields_redacted"] is True
        assert row["organization_id"] is None
        assert row["internal_operational_note"] is None
        assert set(row["essential_capabilities"].keys()) == set(ESSENTIAL_CAPABILITY_KEYS)

    # Dedicated /safe-zones route only returns safe_zone entries
    sz_list = client.get("/api/v1/safe-zones")
    assert sz_list.status_code == 200
    assert sz_list.json()["meta"]["total"] == 1
    assert sz_list.json()["data"][0]["location_kind"] == "safe_zone"

    # Shelter ID queried under /safe-zones/{id} -> 404
    shelter_id = "60000000-0000-4000-8000-000000000001"
    assert client.get(f"/api/v1/safe-zones/{shelter_id}").status_code == 404

    # Pending shelter is hidden from public list & public detail
    pending_id = "60000000-0000-4000-8000-000000000003"
    assert client.get(f"/api/v1/shelters/{pending_id}").status_code == 404
    assert client.get(f"/api/v1/shelters/{pending_id}/flood-risk").status_code == 404


def test_shelter_crud_capability_quad_states_and_capacity_invariants(
    client: TestClient,
    demo_password: str,
) -> None:
    citizen_hdr = _login(client, "citizen@demo.resqnet.local", demo_password)
    op_hdr = _login(client, "operator@demo.resqnet.local", demo_password)
    verifier_hdr = _login(client, "verifier@demo.resqnet.local", demo_password)

    # Citizen cannot create shelter -> 403
    forbidden = client.post(
        "/api/v1/shelters",
        headers=citizen_hdr,
        json={
            "location_kind": "shelter",
            "facility_type": "government_shelter",
            "name": "Unauthorized Citizen Shelter",
            "latitude": 12.96,
            "longitude": 77.60,
            "reason": "Citizen attempt",
        },
    )
    assert forbidden.status_code == 403

    # Mismatched location_kind vs safe_zone facility_type -> 422
    mismatch = client.post(
        "/api/v1/shelters",
        headers=op_hdr,
        json={
            "location_kind": "shelter",
            "facility_type": "designated_safe_zone",
            "name": "Mismatched Safe Zone",
            "latitude": 12.96,
            "longitude": 77.60,
            "reason": "Should fail validation",
        },
    )
    assert mismatch.status_code == 422

    # Operator creates a shelter with partial capabilities -> missing stay 'unknown'
    create_res = client.post(
        "/api/v1/shelters",
        headers=op_hdr,
        json={
            "location_kind": "shelter",
            "facility_type": "relief_camp",
            "external_source_id": "CAMP-EAST-01",
            "name": "East Canal Relief Camp",
            "city": "Bengaluru",
            "latitude": 12.972,
            "longitude": 77.609,
            "operational_status": "operational",
            "essential_capabilities": {
                "drinking_water": "available",
                "wheelchair_accessibility": "available",
            },
            "internal_operational_note": "INTERNAL GATE KEYBOX 441",
            "provenance_source": "official_registry_import",
            "source_name": "District Registry",
            "submit_for_verification": True,
            "is_demo": False,
            "reason": "Register relief camp for Phase 6 tests.",
        },
    )
    assert create_res.status_code == 201, create_res.text
    created = create_res.json()["data"]
    sid = created["id"]
    assert created["verification_status"] == "pending_verification"
    assert created["physical_safety_assessed"] is False
    assert created["internal_operational_note"] == "INTERNAL GATE KEYBOX 441"
    assert created["capacity"]["total_capacity"] is None
    assert created["capacity"]["current_occupancy"] is None
    assert created["capacity"]["available_capacity"] is None
    assert created["capacity"]["capacity_verification_status"] == "unavailable"
    assert created["capacity"]["freshness"] == "unknown"
    assert created["essential_capabilities"]["drinking_water"] == "available"
    assert created["essential_capabilities"]["toilets"] == "unknown"
    assert created["essential_capabilities"]["sleeping_arrangements"] == "unknown"

    # Duplicate external_source_id in same org -> 409
    dup_res = client.post(
        "/api/v1/shelters",
        headers=op_hdr,
        json={
            "location_kind": "shelter",
            "facility_type": "relief_camp",
            "external_source_id": "CAMP-EAST-01",
            "name": "Duplicate Camp",
            "latitude": 12.972,
            "longitude": 77.609,
            "reason": "Duplicate external key test",
        },
    )
    assert dup_res.status_code == 409

    # Partial PATCH on capabilities preserves drinking_water & updates medical_support
    cap_patch = client.patch(
        f"/api/v1/shelters/{sid}/capabilities",
        headers=op_hdr,
        json={
            "essential_capabilities": {
                "medical_support": "unavailable",
                "toilets": "available",
            },
            "reason": "Field survey confirmed toilets operational, no medical unit.",
        },
    )
    assert cap_patch.status_code == 200
    caps = cap_patch.json()["data"]["essential_capabilities"]
    assert caps["drinking_water"] == "available"
    assert caps["toilets"] == "available"
    assert caps["medical_support"] == "unavailable"
    assert caps["electricity"] == "unknown"

    # Capacity invariants
    assert (
        client.post(
            f"/api/v1/shelters/{sid}/capacity",
            headers=op_hdr,
            json={
                "total_capacity": 100,
                "current_occupancy": 120,
                "reason": "Invalid overflow",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/shelters/{sid}/capacity",
            headers=op_hdr,
            json={
                "total_capacity": 100,
                "current_occupancy": 30,
                "available_capacity": 60,
                "reason": "Invalid arithmetic sum",
            },
        ).status_code
        == 422
    )

    now = datetime.now(timezone.utc)
    assert (
        client.post(
            f"/api/v1/shelters/{sid}/capacity",
            headers=op_hdr,
            json={
                "total_capacity": 100,
                "observed_at": now.isoformat(),
                "expires_at": (now - timedelta(minutes=10)).isoformat(),
                "reason": "Invalid expires_at before observed_at",
            },
        ).status_code
        == 422
    )

    # Explicit 0 available spots preserved cleanly, missing occupancy stays null
    cap_ok = client.post(
        f"/api/v1/shelters/{sid}/capacity",
        headers=op_hdr,
        json={
            "total_capacity": 100,
            "current_occupancy": None,
            "available_capacity": 0,
            "operational_status_snapshot": "limited_capacity",
            "reason": "Shelter reached full capacity; exact occupancy ledger pending.",
        },
    )
    assert cap_ok.status_code == 201, cap_ok.text
    obs = cap_ok.json()["data"]
    assert obs["total_capacity"] == 100
    assert obs["current_occupancy"] is None
    assert obs["available_capacity"] == 0
    assert obs["capacity_verification_status"] == "unverified"

    # Verifier verifies capacity -> current; operator attempting to verify capacity -> 403
    assert (
        client.patch(
            f"/api/v1/shelters/{sid}/capacity/{obs['id']}/verification",
            headers=op_hdr,
            json={
                "capacity_verification_status": "verified",
                "reason": "Operator cannot verify",
            },
        ).status_code
        == 403
    )
    ver_cap = client.patch(
        f"/api/v1/shelters/{sid}/capacity/{obs['id']}/verification",
        headers=verifier_hdr,
        json={
            "capacity_verification_status": "verified",
            "reason": "Verified occupancy check against camp desk.",
        },
    )
    assert ver_cap.status_code == 200
    assert ver_cap.json()["data"]["freshness"] == "current"

    # Staleness test (>6h old observation -> is_stale=True, freshness=stale)
    stale_cap = client.post(
        f"/api/v1/shelters/{sid}/capacity",
        headers=op_hdr,
        json={
            "total_capacity": 100,
            "current_occupancy": 25,
            "available_capacity": 75,
            "observed_at": (now - timedelta(hours=8)).isoformat(),
            "reason": "Delayed ledger upload.",
        },
    )
    assert stale_cap.status_code == 201
    assert stale_cap.json()["data"]["is_stale"] is True
    assert stale_cap.json()["data"]["freshness"] == "stale"


def test_verification_separation_coordinate_reverification_and_idor_fencing(
    client: TestClient,
    demo_password: str,
) -> None:
    op_hdr = _login(client, "operator@demo.resqnet.local", demo_password)
    coord_hdr = _login(client, "coordinator@demo.resqnet.local", demo_password)
    verifier_hdr = _login(client, "verifier@demo.resqnet.local", demo_password)
    ext_op_hdr = _seed_external_org_operator(client, demo_password)

    sz_create = client.post(
        "/api/v1/safe-zones",
        headers=coord_hdr,
        json={
            "location_kind": "safe_zone",
            "facility_type": "emergency_assembly_point",
            "name": "Highland Public Ground",
            "latitude": 12.981,
            "longitude": 77.601,
            "operational_status": "operational",
            "submit_for_verification": True,
            "reason": "Register Highland safe plaza.",
        },
    )
    assert sz_create.status_code == 201, sz_create.text
    sz_data = sz_create.json()["data"]
    sz_id = sz_data["id"]
    assert sz_data["essential_capabilities"]["sleeping_arrangements"] == "not_applicable"

    # Coordinator cannot verify a shelter/safe zone -> 403
    assert (
        client.patch(
            f"/api/v1/shelters/{sz_id}/verification",
            headers=coord_hdr,
            json={"verification_status": "verified", "reason": "Coordinator cannot self-verify"},
        ).status_code
        == 403
    )

    # Cross-org operator IDOR -> 404 across every nested resource
    assert client.get(f"/api/v1/shelters/{sz_id}", headers=ext_op_hdr).status_code == 404
    assert client.get(f"/api/v1/safe-zones/{sz_id}", headers=ext_op_hdr).status_code == 404
    assert client.get(f"/api/v1/shelters/{sz_id}/flood-risk", headers=ext_op_hdr).status_code == 404
    assert client.get(f"/api/v1/shelters/{sz_id}/audit", headers=ext_op_hdr).status_code == 404
    assert (
        client.patch(
            f"/api/v1/shelters/{sz_id}/status",
            headers=ext_op_hdr,
            json={"operational_status": "closed", "reason": "IDOR attempt"},
        ).status_code
        == 404
    )

    # Verifier verifies safe zone with physical_safety_assessed=True
    ver_res = client.patch(
        f"/api/v1/shelters/{sz_id}/verification",
        headers=verifier_hdr,
        json={
            "verification_status": "verified",
            "physical_safety_assessed": True,
            "physical_safety_note": "Structural perimeter verified above flood datum.",
            "reason": "Verified by civil inspector.",
        },
    )
    assert ver_res.status_code == 200
    assert ver_res.json()["data"]["verification_status"] == "verified"
    assert ver_res.json()["data"]["physical_safety_assessed"] is True
    assert ver_res.json()["data"]["verified_at"] is not None

    # Coordinate change forces needs_reverification and clears verified_at + physical_safety_assessed
    move_res = client.patch(
        f"/api/v1/shelters/{sz_id}",
        headers=op_hdr,
        json={
            "latitude": 12.985,
            "longitude": 77.605,
            "reason": "Corrected assembly gate entrance coordinates.",
        },
    )
    assert move_res.status_code == 200
    moved = move_res.json()["data"]
    assert moved["verification_status"] == "needs_reverification"
    assert moved["verified_at"] is None
    assert moved["physical_safety_assessed"] is False

    # Rejecting clears verified_at and blocks subsequent operational/capacity writes (409)
    rej = client.patch(
        f"/api/v1/shelters/{sz_id}/verification",
        headers=verifier_hdr,
        json={"verification_status": "rejected", "reason": "Site permanently closed for construction."},
    )
    assert rej.status_code == 200
    assert rej.json()["data"]["verified_at"] is None
    assert (
        client.patch(
            f"/api/v1/shelters/{sz_id}/status",
            headers=op_hdr,
            json={"operational_status": "operational", "reason": "Should fail after rejection"},
        ).status_code
        == 409
    )


def test_flood_intelligence_routing_and_advisory_task_association(
    client: TestClient,
    demo_password: str,
    monkeypatch,
) -> None:
    op_hdr = _login(client, "operator@demo.resqnet.local", demo_password)
    coord_hdr = _login(client, "coordinator@demo.resqnet.local", demo_password)
    verifier_hdr = _login(client, "verifier@demo.resqnet.local", demo_password)

    # Seed a persisted low-risk flood assessment at a shelter location + corroborated incident for rescue task
    db = client.app.state.database
    now = datetime.now(timezone.utc)
    shelter_lat = 12.988
    shelter_lon = 77.611
    with db.session() as session:
        session.add(
            FloodRiskAssessmentModel(
                id="fa-shelter-low-1",
                area_key=area_key_for(shelter_lat, shelter_lon),
                area_name="Dry Ridge Hall",
                latitude=shelter_lat,
                longitude=shelter_lon,
                risk_score=0.14,
                risk_level="low",
                confidence_score=0.72,
                confidence_level="medium",
                observation_at=now - timedelta(minutes=20),
                calculated_at=now - timedelta(minutes=15),
                freshness="current",
                method_version="flood-heuristic-v1.0",
                weather_inputs={
                    "status": "available",
                    "freshness": "current",
                    "provider": "open_meteo_test",
                    "observation_at": (now - timedelta(minutes=20)).isoformat(),
                    "recent_24h_precipitation_mm": 1.2,
                },
                observed_evidence={
                    "official_events_count": 0,
                    "official_flood_events_count": 0,
                    "verified_incidents_count": 0,
                    "corroborated_incidents_count": 0,
                    "under_review_incidents_count": 0,
                    "unverified_incidents_count": 0,
                    "satellite_extents_count": 0,
                },
                contributing_factors=[],
                missing_inputs=[],
                limitations=["Modelled flood score never proves structural building safety."],
                explanation="Low modelled surface runoff; no building engineering review performed.",
                alert_threshold_status="below_threshold",
                is_demo=False,
            )
        )
        session.commit()

    # Create shelter at low-flood-risk coordinates -> remains pending_verification & physical_safety_assessed=False
    sh_res = client.post(
        "/api/v1/shelters",
        headers=op_hdr,
        json={
            "location_kind": "shelter",
            "facility_type": "government_shelter",
            "name": "Dry Ridge Community Hall",
            "latitude": shelter_lat,
            "longitude": shelter_lon,
            "operational_status": "operational",
            "submit_for_verification": True,
            "reason": "Register Dry Ridge shelter.",
        },
    )
    assert sh_res.status_code == 201, sh_res.text
    shelter = sh_res.json()["data"]
    sid = shelter["id"]
    assert shelter["flood_risk_context"]["status"] == "assessed"
    assert shelter["flood_risk_context"]["risk_level"] == "low"
    assert shelter["flood_risk_context"]["physical_safety_verified"] is False
    assert shelter["verification_status"] == "pending_verification"
    assert shelter["physical_safety_assessed"] is False

    # Dedicated /flood-risk endpoint distinguishes live Flood Intelligence assessment from physical safety
    fr_detail = client.get(f"/api/v1/shelters/{sid}/flood-risk", headers=coord_hdr)
    assert fr_detail.status_code == 200, fr_detail.text
    fr_data = fr_detail.json()["data"]
    assert fr_data["physical_safety_assessed"] is False
    assert fr_data["persisted_assessment"]["risk_level"] == "low"
    assert "physical" in fr_data["safety_distinction_notice"].lower()

    # Verify shelter so it can be routed and linked cleanly
    assert (
        client.patch(
            f"/api/v1/shelters/{sid}/verification",
            headers=verifier_hdr,
            json={"verification_status": "verified", "reason": "Verified municipal hall."},
        ).status_code
        == 200
    )

    # Create RescueTask on seeded verified incident with advisory destination_shelter_id -> task stays 'pending'
    task_res = client.post(
        "/api/v1/rescue-tasks",
        headers=coord_hdr,
        json={
            "incident_id": "10000000-0000-4000-8000-000000000001",
            "title": "Evacuate North Canal Sector",
            "priority": "high",
            "initial_status": "pending",
            "destination_shelter_id": sid,
            "reason": "Create task with advisory shelter destination.",
        },
    )
    assert task_res.status_code == 201, task_res.text
    task = task_res.json()["data"]
    assert task["destination_shelter_id"] == sid
    assert task["status"] == "pending"
    assert task["assigned_team_id"] is None

    # Clear & re-link via PATCH /rescue-tasks/{id}/shelter
    clear_res = client.patch(
        f"/api/v1/rescue-tasks/{task['id']}/shelter",
        headers=op_hdr,
        json={
            "destination_shelter_id": None,
            "reason": "Clear destination pending road access check.",
            "expected_version": task["version"],
        },
    )
    assert clear_res.status_code == 200
    assert clear_res.json()["data"]["destination_shelter_id"] is None
    assert clear_res.json()["data"]["status"] == "pending"

    relink_res = client.patch(
        f"/api/v1/rescue-tasks/{task['id']}/shelter",
        headers=coord_hdr,
        json={
            "destination_shelter_id": sid,
            "reason": "Re-link advisory shelter destination.",
            "expected_version": clear_res.json()["data"]["version"],
        },
    )
    assert relink_res.status_code == 200
    assert relink_res.json()["data"]["destination_shelter_id"] == sid

    # With default disabled routing provider, shelter route calculation fails closed (503) rather than fabricating routes
    disabled_route = client.post(
        "/api/v1/routing/calculate",
        headers=coord_hdr,
        json={
            "origin": {"latitude": 12.9716, "longitude": 77.5946, "label": "North Canal"},
            "destination_shelter_id": sid,
            "travel_mode": "heavy_rescue",
        },
    )
    assert disabled_route.status_code == 503

    # Routing with stub provider resolves destination_shelter_id -> returns destination_type="shelter"
    class StubShelterRoutingProvider:
        name = "stub_shelter_router"
        supports_avoidance = True

        def status_summary(self) -> RoutingProviderStatus:
            return RoutingProviderStatus(
                provider="stub_shelter_router",
                configured=True,
                status="ready",
                attribution="Stub double",
                license="Test",
                supports_alternatives=False,
                supports_avoidance=True,
                supported_travel_modes=["driving", "heavy_rescue"],
                limitations=["Deterministic test double"],
                note="Test double",
            )

        def calculate_routes(self, *, points, travel_mode, alternatives, avoid_polygons):
            coords = [[p.longitude, p.latitude] for p in points]
            return ProviderRoutingResult(
                provider="stub_shelter_router",
                provider_status="ready",
                attribution="Stub double",
                avoidance_enforced=False,
                routes=[
                    ProviderRouteOption(
                        geometry_coordinates=coords,
                        distance_meters=2500.0,
                        duration_seconds=360.0,
                        steps=[
                            ProviderRouteStep(
                                road_name="Ridge Approach Rd",
                                distance_meters=2500.0,
                                duration_seconds=360.0,
                                coordinates=coords,
                            )
                        ],
                    )
                ],
            )

    monkeypatch.setattr(
        client.app.state,
        "routing_provider",
        StubShelterRoutingProvider(),
        raising=False,
    )

    routed = client.post(
        "/api/v1/routing/calculate",
        headers=coord_hdr,
        json={
            "origin": {"latitude": 12.9716, "longitude": 77.5946, "label": "North Canal"},
            "destination_shelter_id": sid,
            "rescue_task_id": task["id"],
            "travel_mode": "heavy_rescue",
        },
    )
    assert routed.status_code == 200, routed.text
    rdata = routed.json()["data"]
    assert rdata["destination_type"] == "shelter"
    assert rdata["routes"][0]["geometry"]["coordinates"][-1] == [shelter_lon, shelter_lat]

    # Audit endpoint records lifecycle transitions
    audit_res = client.get(f"/api/v1/shelters/{sid}/audit", headers=coord_hdr)
    assert audit_res.status_code == 200
    assert len(audit_res.json()["data"]) >= 2

    # Summary counts & pagination
    summary_res = client.get("/api/v1/shelters/summary", headers=coord_hdr)
    assert summary_res.status_code == 200
    assert summary_res.json()["data"]["verified_locations"] >= 3

    # Rejected shelter blocked from routing (422) and task association (409)
    client.patch(
        f"/api/v1/shelters/{sid}/verification",
        headers=verifier_hdr,
        json={"verification_status": "rejected", "reason": "Roof damage reported."},
    )
    assert (
        client.post(
            "/api/v1/routing/calculate",
            headers=op_hdr,
            json={
                "origin": {"latitude": 12.9716, "longitude": 77.5946},
                "destination_shelter_id": sid,
                "travel_mode": "driving",
            },
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/rescue-tasks/{task['id']}/shelter",
            headers=coord_hdr,
            json={
                "destination_shelter_id": sid,
                "reason": "Should fail for rejected shelter",
            },
        ).status_code
        == 409
    )


def test_alembic_migration_20261206_0016_reversible_on_sqlite(tmp_path: Path) -> None:
    import sqlite3

    db_file = tmp_path / "alembic_phase6_pytest.db"
    backend_dir = Path(__file__).resolve().parents[1]
    env = {
        **os.environ,
        "RESQNET_DATABASE_URL": f"sqlite:///{db_file.as_posix()}",
        "PYTHONPATH": str(backend_dir),
    }

    up_p6 = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "20261206_0016"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert up_p6.returncode == 0, up_p6.stderr

    conn = sqlite3.connect(db_file.as_posix())
    tables_at_p6 = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    conn.close()
    assert "shelters_safe_zones" in tables_at_p6
    assert "shelter_capacity_observations" in tables_at_p6
    assert "resources_catalog" not in tables_at_p6

    cur_p6 = subprocess.run(
        [sys.executable, "-m", "alembic", "current"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert cur_p6.returncode == 0, cur_p6.stderr
    assert "20261206_0016" in cur_p6.stdout

    down = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "20261206_0015"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert down.returncode == 0, down.stderr

    conn = sqlite3.connect(db_file.as_posix())
    tables_after_down = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    conn.close()
    assert "shelters_safe_zones" not in tables_after_down

    up_p6_again = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "20261206_0016"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert up_p6_again.returncode == 0, up_p6_again.stderr

    cur_p6_again = subprocess.run(
        [sys.executable, "-m", "alembic", "current"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert cur_p6_again.returncode == 0, cur_p6_again.stderr
    assert "20261206_0016" in cur_p6_again.stdout

    # Separately advance to current head (Phase 7) and verify sole head
    up_head = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert up_head.returncode == 0, up_head.stderr

    cur_head = subprocess.run(
        [sys.executable, "-m", "alembic", "current"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert cur_head.returncode == 0, cur_head.stderr
    assert "20261207_0017 (head)" in cur_head.stdout

    heads = subprocess.run(
        [sys.executable, "-m", "alembic", "heads"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert heads.returncode == 0, heads.stderr
    assert heads.stdout.strip() == "20261207_0017 (head)"


def test_independent_verification_hardening_edges(
    client: TestClient,
    demo_password: str,
) -> None:
    op_hdr = _login(client, "operator@demo.resqnet.local", demo_password)
    coord_hdr = _login(client, "coordinator@demo.resqnet.local", demo_password)
    verifier_hdr = _login(client, "verifier@demo.resqnet.local", demo_password)
    ext_op_hdr = _seed_external_org_operator(client, demo_password)

    # Seed a STALE (>6h) flood assessment to verify explicit staleness disclosure
    db = client.app.state.database
    now = datetime.now(timezone.utc)
    sz_lat = 12.963
    sz_lon = 77.622
    with db.session() as session:
        session.add(
            FloodRiskAssessmentModel(
                id="fa-stale-zone-1",
                area_key=area_key_for(sz_lat, sz_lon),
                area_name="East Assembly Ground",
                latitude=sz_lat,
                longitude=sz_lon,
                risk_score=0.18,
                risk_level="low",
                confidence_score=0.6,
                confidence_level="medium",
                observation_at=now - timedelta(hours=10),
                calculated_at=now - timedelta(hours=9),
                freshness="stale",
                method_version="flood-heuristic-v1.0",
                weather_inputs={
                    "status": "available",
                    "freshness": "stale",
                    "provider": "open_meteo_test",
                    "observation_at": (now - timedelta(hours=10)).isoformat(),
                },
                observed_evidence={
                    "official_events_count": 0,
                    "official_flood_events_count": 0,
                    "verified_incidents_count": 0,
                    "corroborated_incidents_count": 0,
                    "under_review_incidents_count": 0,
                    "unverified_incidents_count": 0,
                    "satellite_extents_count": 0,
                },
                contributing_factors=[],
                missing_inputs=["terrain_dem_unconfigured"],
                limitations=["Stale weather snapshot."],
                explanation="Aged assessment.",
                alert_threshold_status="below_threshold",
                is_demo=False,
            )
        )
        session.commit()

    # Create safe zone via /safe-zones + verify parity routes (/capabilities, /status, /capacity, /capacity-history, /audit)
    sz_res = client.post(
        "/api/v1/safe-zones",
        headers=op_hdr,
        json={
            "location_kind": "safe_zone",
            "facility_type": "designated_safe_zone",
            "name": "East Park Safe Plaza",
            "latitude": sz_lat,
            "longitude": sz_lon,
            "operational_status": "operational",
            "submit_for_verification": True,
            "reason": "Hardening check creation.",
        },
    )
    assert sz_res.status_code == 201, sz_res.text
    sz_id = sz_res.json()["data"]["id"]
    assert sz_res.json()["data"]["flood_risk_context"]["is_stale"] is True
    assert sz_res.json()["data"]["flood_risk_context"]["freshness"] == "stale"
    assert "stale" in sz_res.json()["data"]["flood_risk_context"]["safety_limitation"].lower()

    # Negative capacity rejected (422)
    assert (
        client.post(
            f"/api/v1/safe-zones/{sz_id}/capacity",
            headers=op_hdr,
            json={"total_capacity": -5, "reason": "Negative count test"},
        ).status_code
        == 422
    )

    # Capabilities & status update via /safe-zones/{id}/* parity routes
    assert (
        client.patch(
            f"/api/v1/safe-zones/{sz_id}/capabilities",
            headers=op_hdr,
            json={"essential_capabilities": {"drinking_water": "available"}, "reason": "Tap installed"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/safe-zones/{sz_id}/status",
            headers=op_hdr,
            json={"operational_status": "limited_capacity", "reason": "Partial barrier work"},
        ).status_code
        == 200
    )

    # Verify safe zone + physical safety, then revert via verifier -> must clear verified_at & physical_safety_assessed
    ver_res = client.patch(
        f"/api/v1/safe-zones/{sz_id}/verification",
        headers=verifier_hdr,
        json={
            "verification_status": "verified",
            "physical_safety_assessed": True,
            "reason": "Verified initial survey",
        },
    )
    assert ver_res.status_code == 200
    assert ver_res.json()["data"]["verified_at"] is not None
    assert ver_res.json()["data"]["physical_safety_assessed"] is True

    rev_res = client.patch(
        f"/api/v1/safe-zones/{sz_id}/verification",
        headers=verifier_hdr,
        json={
            "verification_status": "needs_reverification",
            "reason": "Seismic check required after heavy rain",
        },
    )
    assert rev_res.status_code == 200
    assert rev_res.json()["data"]["verification_status"] == "needs_reverification"
    assert rev_res.json()["data"]["verified_at"] is None
    assert rev_res.json()["data"]["physical_safety_assessed"] is False

    # Re-verify safe zone for public/capacity history checks
    assert (
        client.patch(
            f"/api/v1/safe-zones/{sz_id}/verification",
            headers=verifier_hdr,
            json={"verification_status": "verified", "reason": "Re-verified cleanly"},
        ).status_code
        == 200
    )

    # Historical capacity preservation: record verified obs1 (T-2m), then newer unverified obs2 (T-0)
    obs1 = client.post(
        f"/api/v1/safe-zones/{sz_id}/capacity",
        headers=op_hdr,
        json={
            "total_capacity": 300,
            "current_occupancy": 50,
            "observed_at": (now - timedelta(minutes=2)).isoformat(),
            "reason": "Morning count",
        },
    )
    assert obs1.status_code == 201
    assert obs1.json()["data"]["available_capacity"] == 250
    obs1_id = obs1.json()["data"]["id"]

    assert (
        client.patch(
            f"/api/v1/safe-zones/{sz_id}/capacity/{obs1_id}/verification",
            headers=verifier_hdr,
            json={"capacity_verification_status": "verified", "reason": "Count verified"},
        ).status_code
        == 200
    )

    obs2 = client.post(
        f"/api/v1/safe-zones/{sz_id}/capacity",
        headers=op_hdr,
        json={
            "total_capacity": 300,
            "current_occupancy": None,
            "observed_at": now.isoformat(),
            "reason": "Later partial update without occupancy count",
        },
    )
    assert obs2.status_code == 201
    assert obs2.json()["data"]["available_capacity"] is None

    # Historical preservation: both observations preserved for privileged operator; public history shows only verified obs1
    op_hist = client.get(f"/api/v1/safe-zones/{sz_id}/capacity-history", headers=coord_hdr)
    assert op_hist.status_code == 200
    assert op_hist.json()["meta"]["total"] == 2

    pub_hist = client.get(f"/api/v1/safe-zones/{sz_id}/capacity-history")
    assert pub_hist.status_code == 200
    assert pub_hist.json()["meta"]["total"] == 1
    assert pub_hist.json()["data"][0]["id"] == obs1_id

    # Cross-org IDOR across capacity write, verification, history, and task shelter association
    assert (
        client.post(
            f"/api/v1/shelters/{sz_id}/capacity",
            headers=ext_op_hdr,
            json={"total_capacity": 10, "reason": "Cross-org capacity injection"},
        ).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/shelters/{sz_id}/capacity-history", headers=ext_op_hdr).status_code
        == 404
    )
    assert client.get(f"/api/v1/safe-zones/{sz_id}/audit", headers=coord_hdr).status_code == 200
    assert (
        client.get("/api/v1/safe-zones/60000000-0000-4000-8000-000000000001/audit", headers=coord_hdr).status_code
        == 404
    )
