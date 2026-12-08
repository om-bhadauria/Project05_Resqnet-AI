from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient

from app.auth.security import hash_password
from app.core.models import (
    OrganizationModel,
    RescueTaskModel,
    UserModel,
)


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['data']['access_token']}"}


def _seed_external_org_users(client: TestClient, demo_password: str) -> dict[str, str]:
    db = client.app.state.database
    with db.session() as session:
        if session.get(OrganizationModel, "20000000-0000-4000-8000-000000000097") is None:
            session.add(
                OrganizationModel(
                    id="20000000-0000-4000-8000-000000000097",
                    name="External Mutual Aid Org P7",
                )
            )
        if session.get(UserModel, "40000000-0000-4000-8000-000000000097") is None:
            session.add(
                UserModel(
                    id="40000000-0000-4000-8000-000000000097",
                    organization_id="20000000-0000-4000-8000-000000000097",
                    email="ext-res-coord@example.org",
                    password_hash=hash_password(demo_password),
                    role="coordinator",
                    is_active=True,
                )
            )
        session.commit()
    return _login(client, "ext-res-coord@example.org", demo_password)


def test_seeded_demo_resources_rbac_and_monitoring_privacy(
    client: TestClient,
    demo_password: str,
) -> None:
    # Unauthenticated and citizen callers cannot view operational resource inventories
    assert client.get("/api/v1/resources").status_code == 401
    assert client.get("/api/v1/resources/inventory").status_code == 401
    assert client.get("/api/v1/resources/monitoring").status_code == 401

    citizen_hdr = _login(client, "citizen@demo.resqnet.local", demo_password)
    assert client.get("/api/v1/resources", headers=citizen_hdr).status_code == 403
    assert client.get("/api/v1/resources/inventory", headers=citizen_hdr).status_code == 403
    assert client.get("/api/v1/resources/requests", headers=citizen_hdr).status_code == 403

    op_hdr = _login(client, "operator@demo.resqnet.local", demo_password)
    cat = client.get("/api/v1/resources", headers=op_hdr)
    assert cat.status_code == 200, cat.text
    assert cat.json()["meta"]["total"] >= 3
    names = {r["name"] for r in cat.json()["data"]}
    assert "Potable Drinking Water Canisters (Demo)" in names
    assert "Emergency Trauma First-Aid Kits (Demo)" in names
    assert "Portable Dewatering Pumps (Demo)" in names

    inv = client.get("/api/v1/resources/inventory", headers=op_hdr)
    assert inv.status_code == 200, inv.text
    lots = {row["resource_name"]: row for row in inv.json()["data"]}
    # Seeded pump lot must stay Unknown (None), never coerced to 0
    pump_lot = lots["Portable Dewatering Pumps (Demo)"]
    assert pump_lot["available_quantity"] is None
    assert pump_lot["total_recorded_quantity"] is None
    assert "unknown" in pump_lot["stock_disclosure"].lower()

    mon = client.get("/api/v1/resources/monitoring", headers=op_hdr)
    assert mon.status_code == 200, mon.text
    summary = mon.json()["data"]
    assert summary["unknown_stock_lots"] >= 1
    assert summary["expiring_soon_lots"] >= 1
    assert "notification" in summary["notification_status_note"].lower()


def test_resource_catalog_storage_locations_and_inventory_invariants(
    client: TestClient,
    demo_password: str,
) -> None:
    op_hdr = _login(client, "operator@demo.resqnet.local", demo_password)
    verifier_hdr = _login(client, "verifier@demo.resqnet.local", demo_password)
    coord_hdr = _login(client, "coordinator@demo.resqnet.local", demo_password)
    ext_coord_hdr = _seed_external_org_users(client, demo_password)

    # Create non-expiring rescue equipment in units & expiring medicines in boxes
    eqp = client.post(
        "/api/v1/resources",
        headers=op_hdr,
        json={
            "sku_or_reference": "GEN-15KVA-01",
            "name": "Diesel Field Generator 15kVA",
            "category": "power_lighting_equipment",
            "unit_of_measurement": "units",
            "criticality": "high",
            "expiry_applicable": False,
            "low_stock_threshold": 2,
            "provenance_source": "manual_operator_entry",
            "reason": "Register heavy generator equipment for flood shelters.",
        },
    )
    assert eqp.status_code == 201, eqp.text
    eqp_id = eqp.json()["data"]["id"]

    # Duplicate SKU in same org -> 409
    dup = client.post(
        "/api/v1/resources",
        headers=op_hdr,
        json={
            "sku_or_reference": "GEN-15KVA-01",
            "name": "Duplicate Generator",
            "category": "power_lighting_equipment",
            "unit_of_measurement": "units",
            "reason": "Duplicate SKU test.",
        },
    )
    assert dup.status_code == 409

    # Update catalog item
    upd = client.patch(
        f"/api/v1/resources/{eqp_id}",
        headers=op_hdr,
        json={"low_stock_threshold": 3, "reason": "Raise low stock threshold to 3 units."},
    )
    assert upd.status_code == 200
    assert upd.json()["data"]["low_stock_threshold"] == 3

    # Storage location rejects unpaired coordinates -> 422
    bad_coords = client.post(
        "/api/v1/resources/storage-locations",
        headers=op_hdr,
        json={
            "name": "Bad Coordinate Depot",
            "location_type": "regional_warehouse",
            "latitude": 12.97,
            "reason": "Missing longitude test.",
        },
    )
    assert bad_coords.status_code == 422

    loc_res = client.post(
        "/api/v1/resources/storage-locations",
        headers=op_hdr,
        json={
            "name": "South Sector Logistics Depot",
            "location_type": "regional_warehouse",
            "city": "Bengaluru",
            "latitude": 12.935,
            "longitude": 77.614,
            "operational_status": "operational",
            "submit_for_verification": True,
            "reason": "Establish South Sector emergency supply warehouse.",
        },
    )
    assert loc_res.status_code == 201, loc_res.text
    loc_id = loc_res.json()["data"]["id"]
    assert loc_res.json()["data"]["verification_status"] == "pending_verification"

    # Coordinator cannot verify storage location -> 403; verifier succeeds -> 200
    assert (
        client.patch(
            f"/api/v1/resources/storage-locations/{loc_id}/verification",
            headers=coord_hdr,
            json={"verification_status": "verified", "reason": "Coordinator cannot verify"},
        ).status_code
        == 403
    )
    ver_loc = client.patch(
        f"/api/v1/resources/storage-locations/{loc_id}/verification",
        headers=verifier_hdr,
        json={"verification_status": "verified", "reason": "On-site physical inspection verified."},
    )
    assert ver_loc.status_code == 200
    assert ver_loc.json()["data"]["verification_status"] == "verified"

    # Assigning expiry date to non-expiring equipment (expiry_applicable=False) -> 422
    bad_exp = client.post(
        "/api/v1/resources/inventory/observations",
        headers=op_hdr,
        json={
            "resource_id": eqp_id,
            "storage_location_id": loc_id,
            "batch_lot_number": "GEN-LOT-1",
            "expiry_date": (datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
            "total_recorded_quantity": 5,
            "available_quantity": 5,
            "reason": "Should reject expiry on hardware item.",
        },
    )
    assert bad_exp.status_code == 422

    # Record valid observation -> starts unverified
    obs = client.post(
        "/api/v1/resources/inventory/observations",
        headers=op_hdr,
        json={
            "resource_id": eqp_id,
            "storage_location_id": loc_id,
            "batch_lot_number": "GEN-LOT-1",
            "total_recorded_quantity": 6,
            "available_quantity": 6,
            "reason": "Initial physical warehouse intake count.",
        },
    )
    assert obs.status_code == 201, obs.text
    inv_id = obs.json()["data"]["id"]
    assert obs.json()["data"]["verification_status"] == "unverified"
    assert obs.json()["data"]["available_quantity"] == 6

    # Explicit zero observation vs Unknown (None)
    zero_obs = client.post(
        "/api/v1/resources/inventory/observations",
        headers=op_hdr,
        json={
            "resource_id": eqp_id,
            "storage_location_id": loc_id,
            "batch_lot_number": "GEN-LOT-ZERO",
            "total_recorded_quantity": 0,
            "available_quantity": 0,
            "reason": "Confirmed empty backup bay.",
        },
    )
    assert zero_obs.status_code == 201
    assert zero_obs.json()["data"]["available_quantity"] == 0
    assert "explicitly zero" in zero_obs.json()["data"]["stock_disclosure"].lower()

    # Only verifier can verify stock -> 403 for operator
    assert (
        client.patch(
            f"/api/v1/resources/inventory/{inv_id}/verification",
            headers=op_hdr,
            json={"verification_status": "verified", "reason": "Operator cannot verify"},
        ).status_code
        == 403
    )
    ver_inv = client.patch(
        f"/api/v1/resources/inventory/{inv_id}/verification",
        headers=verifier_hdr,
        json={"verification_status": "verified", "reason": "Verified generator serial count."},
    )
    assert ver_inv.status_code == 200
    assert ver_inv.json()["data"]["verification_status"] == "verified"
    ver_after_verify = ver_inv.json()["data"]["version"]

    # Adjustment RBAC: rescue_operator -> 403; coordinator -> 200
    assert (
        client.post(
            f"/api/v1/resources/inventory/{inv_id}/adjustments",
            headers=op_hdr,
            json={"adjustment_type": "mark_damaged", "quantity": 1, "reason": "Op adjust blocked"},
        ).status_code
        == 403
    )
    adj_dmg = client.post(
        f"/api/v1/resources/inventory/{inv_id}/adjustments",
        headers=coord_hdr,
        json={
            "adjustment_type": "mark_damaged",
            "quantity": 1,
            "expected_version": ver_after_verify,
            "reason": "1 unit alternator fault isolated from usable stock.",
        },
    )
    assert adj_dmg.status_code == 200
    assert adj_dmg.json()["data"]["available_quantity"] == 5
    assert adj_dmg.json()["data"]["damaged_quantity"] == 1
    assert adj_dmg.json()["data"]["version"] == ver_after_verify + 1

    # Stale expected_version or negative stock attempt -> 409
    assert (
        client.post(
            f"/api/v1/resources/inventory/{inv_id}/adjustments",
            headers=coord_hdr,
            json={
                "adjustment_type": "remove_usable",
                "quantity": 1,
                "expected_version": ver_after_verify,
                "reason": "Stale version test",
            },
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/v1/resources/inventory/{inv_id}/adjustments",
            headers=coord_hdr,
            json={
                "adjustment_type": "remove_usable",
                "quantity": 99,
                "reason": "Cannot make stock negative",
            },
        ).status_code
        == 409
    )

    # Immutable movement history recorded
    movs = client.get(f"/api/v1/resources/movements?inventory_item_id={inv_id}", headers=coord_hdr)
    assert movs.status_code == 200
    types = [m["movement_type"] for m in movs.json()["data"]]
    assert "observation" in types
    assert "damaged_marked" in types

    # Cross-org IDOR blocked -> 404 everywhere
    assert client.get(f"/api/v1/resources/{eqp_id}", headers=ext_coord_hdr).status_code == 404
    assert (
        client.get(
            f"/api/v1/resources/movements?inventory_item_id={inv_id}",
            headers=ext_coord_hdr,
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/resources/storage-locations/{loc_id}/status",
            headers=ext_coord_hdr,
            json={"operational_status": "closed", "reason": "Cross-org IDOR attempt"},
        ).status_code
        == 404
    )


def test_request_approval_atomic_allocation_release_dispatch_and_verified_delivery(
    client: TestClient,
    demo_password: str,
) -> None:
    op_hdr = _login(client, "operator@demo.resqnet.local", demo_password)
    coord_hdr = _login(client, "coordinator@demo.resqnet.local", demo_password)
    verifier_hdr = _login(client, "verifier@demo.resqnet.local", demo_password)
    ext_coord_hdr = _seed_external_org_users(client, demo_password)

    # Use seeded demo potable water resource (70000000-...1) & lot (72000000-...1)
    water_res_id = "70000000-0000-4000-8000-000000000001"
    water_lot_id = "72000000-0000-4000-8000-000000000001"

    # Also register an expiring medicine + expired lot to ensure expired stock cannot be allocated
    med = client.post(
        "/api/v1/resources",
        headers=op_hdr,
        json={
            "name": "Oral Rehydration Salts",
            "category": "medicines",
            "unit_of_measurement": "packs",
            "expiry_applicable": True,
            "reason": "Track expiring ORS packs.",
        },
    )
    assert med.status_code == 201
    med_id = med.json()["data"]["id"]
    expired_lot = client.post(
        "/api/v1/resources/inventory/observations",
        headers=op_hdr,
        json={
            "resource_id": med_id,
            "storage_location_id": "71000000-0000-4000-8000-000000000001",
            "batch_lot_number": "ORS-OLD-01",
            "expiry_date": (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(),
            "total_recorded_quantity": 100,
            "available_quantity": 100,
            "reason": "Intake count showing passed expiry date.",
        },
    )
    assert expired_lot.status_code == 201
    expired_lot_id = expired_lot.json()["data"]["id"]
    assert expired_lot.json()["data"]["is_expired"] is True

    # Create resource request with Idempotency-Key -> deduplicates safely
    idem_key = "req-water-shelter-001"
    req_payload = {
        "origin_type": "shelter",
        "shelter_id": "60000000-0000-4000-8000-000000000001",
        "priority": "critical",
        "justification": "Emergency drinking water and ORS packs for relief camp.",
        "submit_immediately": True,
        "items": [
            {"resource_id": water_res_id, "requested_quantity": 200},
            {"resource_id": med_id, "requested_quantity": 50},
        ],
    }
    r1 = client.post(
        "/api/v1/resources/requests",
        headers={**op_hdr, "Idempotency-Key": idem_key},
        json=req_payload,
    )
    assert r1.status_code == 201, r1.text
    r2 = client.post(
        "/api/v1/resources/requests",
        headers={**op_hdr, "Idempotency-Key": idem_key},
        json=req_payload,
    )
    assert r2.status_code == 201
    req_id = r1.json()["data"]["id"]
    assert r2.json()["data"]["id"] == req_id

    water_item_id = next(
        it["id"] for it in r1.json()["data"]["items"] if it["resource_id"] == water_res_id
    )
    med_item_id = next(
        it["id"] for it in r1.json()["data"]["items"] if it["resource_id"] == med_id
    )

    # Operator cannot approve request -> 403
    assert (
        client.post(
            f"/api/v1/resources/requests/{req_id}/review",
            headers=op_hdr,
            json={"decision": "approved", "reason": "Operator approval disallowed"},
        ).status_code
        == 403
    )

    # Coordinator partially approves 120 litres water + 30 packs ORS
    rev = client.post(
        f"/api/v1/resources/requests/{req_id}/review",
        headers=coord_hdr,
        json={
            "decision": "partially_approved",
            "item_decisions": [
                {"request_item_id": water_item_id, "approved_quantity": 120},
                {"request_item_id": med_item_id, "approved_quantity": 30},
            ],
            "reason": "Partial approval within available corridor stock.",
        },
    )
    assert rev.status_code == 200, rev.text
    assert rev.json()["data"]["status"] == "partially_approved"

    # Cannot allocate expired lot -> 409
    assert (
        client.post(
            f"/api/v1/resources/requests/{req_id}/allocations",
            headers=coord_hdr,
            json={
                "request_item_id": med_item_id,
                "inventory_item_id": expired_lot_id,
                "quantity": 10,
                "reason": "Expired lot must not allocate",
            },
        ).status_code
        == 409
    )

    # Read current lot version
    inv_before = client.get("/api/v1/resources/inventory", headers=coord_hdr).json()["data"]
    w_before = next(i for i in inv_before if i["id"] == water_lot_id)
    avail_start = w_before["available_quantity"]
    ver_start = w_before["version"]

    # Partial allocation (80 of 120 approved) with Idempotency-Key + expected_inventory_version
    alloc_res = client.post(
        f"/api/v1/resources/requests/{req_id}/allocations",
        headers={**coord_hdr, "Idempotency-Key": "alloc-water-1"},
        json={
            "request_item_id": water_item_id,
            "inventory_item_id": water_lot_id,
            "quantity": 80,
            "expected_inventory_version": ver_start,
            "reason": "Allocate first 80L batch.",
        },
    )
    assert alloc_res.status_code == 201, alloc_res.text
    alloc_id = alloc_res.json()["data"]["id"]

    # Duplicate idempotent retry returns same allocation without double-deducting
    alloc_dup = client.post(
        f"/api/v1/resources/requests/{req_id}/allocations",
        headers={**coord_hdr, "Idempotency-Key": "alloc-water-1"},
        json={
            "request_item_id": water_item_id,
            "inventory_item_id": water_lot_id,
            "quantity": 80,
            "expected_inventory_version": ver_start,
            "reason": "Idempotent retry.",
        },
    )
    assert alloc_dup.status_code == 201
    assert alloc_dup.json()["data"]["id"] == alloc_id

    # Stale expected_inventory_version simulating concurrent allocator -> 409!
    stale_alloc = client.post(
        f"/api/v1/resources/requests/{req_id}/allocations",
        headers=coord_hdr,
        json={
            "request_item_id": water_item_id,
            "inventory_item_id": water_lot_id,
            "quantity": 20,
            "expected_inventory_version": ver_start,
            "reason": "Stale concurrent allocator should be rejected",
        },
    )
    assert stale_alloc.status_code == 409

    # Dispatch 50 of 80 allocated, then release the remaining 30 back to available
    disp_res = client.post(
        f"/api/v1/resources/allocations/{alloc_id}/dispatch",
        headers=op_hdr,
        json={
            "quantity": 50,
            "destination_kind": "shelter",
            "destination_shelter_id": "60000000-0000-4000-8000-000000000001",
            "destination_label": "Koramangala Community Relief Shelter",
            "transport_reference": "VAN-TEST-04",
            "reason": "Dispatched 50L water canisters to shelter.",
        },
    )
    assert disp_res.status_code == 201, disp_res.text
    disp_id = disp_res.json()["data"]["id"]
    assert disp_res.json()["data"]["status"] == "dispatched"

    # Dispatched != delivered: cannot verify delivery before delivery confirmation
    assert (
        client.patch(
            f"/api/v1/resources/dispatches/{disp_id}/verify-delivery",
            headers=verifier_hdr,
            json={"reason": "Cannot verify prior to delivery"},
        ).status_code
        == 409
    )

    # Release remaining 30L un-dispatched allocation
    rel = client.post(
        f"/api/v1/resources/allocations/{alloc_id}/release",
        headers=coord_hdr,
        json={"reason": "Release unneeded 30L reservation."},
    )
    assert rel.status_code == 200
    assert rel.json()["data"]["allocated_quantity"] == 50

    # Transition dispatched -> in_transit -> delivered (45 good, 3 damaged, 2 shortage)
    in_t = client.patch(
        f"/api/v1/resources/dispatches/{disp_id}/in-transit",
        headers=op_hdr,
        json={"reason": "Convoy departed Central Depot."},
    )
    assert in_t.status_code == 200
    assert in_t.json()["data"]["status"] == "in_transit"

    deliv = client.patch(
        f"/api/v1/resources/dispatches/{disp_id}/deliver",
        headers=op_hdr,
        json={
            "delivered_quantity": 45,
            "damaged_in_transit_quantity": 3,
            "delivery_notes": "2 canisters unsealed/shortage reported.",
            "reason": "Shelter handoff logged.",
        },
    )
    assert deliv.status_code == 200, deliv.text
    assert deliv.json()["data"]["status"] == "delivered"
    assert deliv.json()["data"]["shortage_quantity"] == 2
    assert deliv.json()["data"]["delivery_verified_at"] is None

    # Only verifier can verify delivery receipt -> 403 for operator and coordinator
    assert (
        client.patch(
            f"/api/v1/resources/dispatches/{disp_id}/verify-delivery",
            headers=coord_hdr,
            json={"reason": "Coordinator cannot verify receipt"},
        ).status_code
        == 403
    )
    ver_del = client.patch(
        f"/api/v1/resources/dispatches/{disp_id}/verify-delivery",
        headers=verifier_hdr,
        json={"verification_notes": "Signed manifest checked.", "reason": "Receipt verified."},
    )
    assert ver_del.status_code == 200, ver_del.text
    assert ver_del.json()["data"]["status"] == "delivery_verified"

    # Verify inventory math: available decreased by 50 (80 allocated - 30 released), delivered += 45, damaged += 3
    inv_after = client.get("/api/v1/resources/inventory", headers=coord_hdr).json()["data"]
    w_after = next(i for i in inv_after if i["id"] == water_lot_id)
    assert w_after["available_quantity"] == avail_start - 50
    assert w_after["delivered_quantity"] == 45
    assert w_after["damaged_quantity"] >= 3

    # Verify request/audit cross-org IDOR blocked -> 404
    assert client.get(f"/api/v1/resources/requests/{req_id}", headers=ext_coord_hdr).status_code == 404
    audit_res = client.get("/api/v1/resources/audit", headers=coord_hdr)
    assert audit_res.status_code == 200
    assert audit_res.json()["meta"]["count"] >= 5


def test_rescue_task_and_hospital_integration_safety_boundaries(
    client: TestClient,
    demo_password: str,
) -> None:
    op_hdr = _login(client, "operator@demo.resqnet.local", demo_password)
    coord_hdr = _login(client, "coordinator@demo.resqnet.local", demo_password)
    ext_coord_hdr = _seed_external_org_users(client, demo_password)

    # Ensure a rescue task exists in the demo organization
    task_res = client.post(
        "/api/v1/rescue-tasks",
        headers=coord_hdr,
        json={
            "incident_id": "10000000-0000-4000-8000-000000000001",
            "title": "Pump & Trauma Supply Support",
            "priority": "high",
            "reason": "Create task to verify Phase 7 linkage without side effects.",
        },
    )
    assert task_res.status_code == 201, task_res.text
    task = task_res.json()["data"]
    orig_status = task["status"]
    orig_priority = task["priority"]
    orig_team = task["assigned_team_id"]

    req = client.post(
        "/api/v1/resources/requests",
        headers=op_hdr,
        json={
            "origin_type": "hospital",
            "facility_id": "50000000-0000-4000-8000-000000000001",
            "priority": "critical",
            "justification": "Critical trauma supplies for linked hospital staging.",
            "items": [
                {
                    "resource_id": "70000000-0000-4000-8000-000000000001",
                    "requested_quantity": 25,
                }
            ],
        },
    )
    assert req.status_code == 201
    req_id = req.json()["data"]["id"]

    # Link request to rescue task
    linked = client.patch(
        f"/api/v1/resources/requests/{req_id}/task",
        headers=op_hdr,
        json={"rescue_task_id": task["id"], "reason": "Link supply request to field rescue task."},
    )
    assert linked.status_code == 200
    assert linked.json()["data"]["rescue_task_id"] == task["id"]

    # Verify rescue task status, priority, and assigned_team_id were NOT silently altered
    db = client.app.state.database
    with db.session() as session:
        refetched_task = session.get(RescueTaskModel, task["id"])
        assert refetched_task is not None
        assert refetched_task.status == orig_status
        assert refetched_task.priority == orig_priority
        assert refetched_task.assigned_team_id == orig_team

    # External org cannot link its task or access this request -> 404
    assert (
        client.patch(
            f"/api/v1/resources/requests/{req_id}/task",
            headers=ext_coord_hdr,
            json={"rescue_task_id": None, "reason": "Cross-org unlink IDOR attempt"},
        ).status_code
        == 404
    )


def test_alembic_migration_20261207_0017_reversible_on_sqlite(tmp_path: Path) -> None:
    db_file = tmp_path / "alembic_phase7_pytest.db"
    backend_dir = Path(__file__).resolve().parents[1]
    env = {
        **os.environ,
        "RESQNET_DATABASE_URL": f"sqlite:///{db_file.as_posix()}",
        "PYTHONPATH": str(backend_dir),
    }

    up1 = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert up1.returncode == 0, up1.stderr

    down = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "20261206_0016"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert down.returncode == 0, down.stderr

    up2 = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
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
    assert "20261207_0017 (head)" in cur.stdout

    heads = subprocess.run(
        [sys.executable, "-m", "alembic", "heads"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert heads.returncode == 0, heads.stderr
    assert heads.stdout.strip() == "20261207_0017 (head)"


def test_independent_review_hardening_multi_dispatch_and_rollback_atomicity(
    client: TestClient,
    demo_password: str,
) -> None:
    op_hdr = _login(client, "operator@demo.resqnet.local", demo_password)
    coord_hdr = _login(client, "coordinator@demo.resqnet.local", demo_password)
    water_res_id = "70000000-0000-4000-8000-000000000001"
    water_lot_id = "72000000-0000-4000-8000-000000000001"

    req = client.post(
        "/api/v1/resources/requests",
        headers=op_hdr,
        json={
            "origin_type": "coordination_centre",
            "priority": "high",
            "justification": "Test partial dispatches and failed transaction atomicity.",
            "items": [{"resource_id": water_res_id, "requested_quantity": 60}],
        },
    )
    assert req.status_code == 201
    req_data = req.json()["data"]
    req_id = req_data["id"]
    item_id = req_data["items"][0]["id"]

    # Unknown item_decisions ID rejected with 422
    bad_review = client.post(
        f"/api/v1/resources/requests/{req_id}/review",
        headers=coord_hdr,
        json={
            "decision": "partially_approved",
            "item_decisions": [{"request_item_id": "nonexistent-item-id", "approved_quantity": 10}],
            "reason": "Reject unknown item ID",
        },
    )
    assert bad_review.status_code == 422

    # Approve 40L cleanly
    assert (
        client.post(
            f"/api/v1/resources/requests/{req_id}/review",
            headers=coord_hdr,
            json={
                "decision": "partially_approved",
                "item_decisions": [{"request_item_id": item_id, "approved_quantity": 40}],
                "reason": "Approve 40L only.",
            },
        ).status_code
        == 200
    )

    # Snapshot lot state before allocation
    inv_before = next(
        i for i in client.get("/api/v1/resources/inventory", headers=coord_hdr).json()["data"] if i["id"] == water_lot_id
    )
    mov_before = client.get(
        f"/api/v1/resources/movements?inventory_item_id={water_lot_id}", headers=coord_hdr
    ).json()["meta"]["total"]

    # Failing allocation (> approved 40L) must leave lot quantities & movement ledger untouched
    over_alloc = client.post(
        f"/api/v1/resources/requests/{req_id}/allocations",
        headers=coord_hdr,
        json={
            "request_item_id": item_id,
            "inventory_item_id": water_lot_id,
            "quantity": 50,
            "reason": "Over-allocation must roll back cleanly",
        },
    )
    assert over_alloc.status_code == 409
    inv_still = next(
        i for i in client.get("/api/v1/resources/inventory", headers=coord_hdr).json()["data"] if i["id"] == water_lot_id
    )
    mov_still = client.get(
        f"/api/v1/resources/movements?inventory_item_id={water_lot_id}", headers=coord_hdr
    ).json()["meta"]["total"]
    assert inv_still["available_quantity"] == inv_before["available_quantity"]
    assert inv_still["reserved_quantity"] == inv_before["reserved_quantity"]
    assert mov_still == mov_before

    # Valid allocation of 40L, then two partial dispatches (15L and 25L) on the same allocation
    alloc = client.post(
        f"/api/v1/resources/requests/{req_id}/allocations",
        headers=coord_hdr,
        json={
            "request_item_id": item_id,
            "inventory_item_id": water_lot_id,
            "quantity": 40,
            "reason": "Allocate 40L",
        },
    )
    assert alloc.status_code == 201
    alloc_id = alloc.json()["data"]["id"]

    d1 = client.post(
        f"/api/v1/resources/allocations/{alloc_id}/dispatch",
        headers=op_hdr,
        json={
            "quantity": 15,
            "destination_kind": "shelter",
            "destination_shelter_id": "60000000-0000-4000-8000-000000000001",
            "destination_label": "First tranche dispatch",
            "reason": "Dispatch first 15L tranche.",
        },
    )
    assert d1.status_code == 201
    d1_id = d1.json()["data"]["id"]
    assert d1.json()["data"]["dispatched_quantity"] == 15

    d2 = client.post(
        f"/api/v1/resources/allocations/{alloc_id}/dispatch",
        headers=op_hdr,
        json={
            "quantity": 25,
            "destination_kind": "shelter",
            "destination_shelter_id": "60000000-0000-4000-8000-000000000001",
            "destination_label": "Second tranche dispatch",
            "reason": "Dispatch remaining 25L tranche.",
        },
    )
    assert d2.status_code == 201
    d2_id = d2.json()["data"]["id"]
    # Must return the newly created second dispatch, NOT dispatches[0]
    assert d2_id != d1_id
    assert d2.json()["data"]["dispatched_quantity"] == 25
    assert d2.json()["data"]["destination_label"] == "Second tranche dispatch"

    # Concurrent double-delivery prevention: deliver d1 once -> 200, deliver d1 again -> 409
    assert (
        client.patch(
            f"/api/v1/resources/dispatches/{d1_id}/deliver",
            headers=op_hdr,
            json={"delivered_quantity": 15, "reason": "Delivered tranche 1"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/resources/dispatches/{d1_id}/deliver",
            headers=op_hdr,
            json={"delivered_quantity": 15, "reason": "Duplicate delivery attempt"},
        ).status_code
        == 409
    )
