"""RESQNET-AI Milestone 7.3: GeoAlert & Notification System Backend Integration Tests.

Validates the full alert lifecycle, geographic targeting, recipient consent filtering,
provider abstraction, simulation safeguards, audit trails, and multi-tenant isolation:
1. Alert draft creation with incident verification eligibility checks
2. RBAC: Operator draft, Coordinator approval, Citizen read-only inbox
3. Pure Python geodesic Haversine distance calculations
4. Recipient targeting with explicit SMS/Push consent filtering
5. Idempotent dispatch & delivery attempt logging
6. Hard simulation safeguards: skipped_simulation marker, zero real delivery
7. Citizen notification preferences management
8. Delivery stats aggregation and audit trail verification
9. Multi-tenant organization isolation
"""

from __future__ import annotations

import uuid
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.auth.security import hash_password
from app.core.models import (
    AlertDeliveryAttemptModel,
    AlertModel,
    CitizenNotificationPreferenceModel,
    IncidentModel,
    OrganizationModel,
    UserModel,
)
from app.incidents.seed import DEMO_ORGANIZATION_ID
from app.notifications.targeting import haversine_distance_km, mask_contact
from tests.conftest import settings_for


OTHER_ORG_ID = "88888888-8888-4888-8888-888888888888"
OTHER_COORDINATOR_ID = "88888888-8888-4888-8888-888888888884"


def login(client: TestClient, email: str, password: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, f"Login failed for {email}: {response.text}"
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def seed_second_org_coordinator(client: TestClient, password: str) -> None:
    with client.app.state.database.transaction() as session:
        session.add(
            OrganizationModel(
                id=OTHER_ORG_ID,
                name="Second Regional Authority",
                is_demo=False,
            )
        )
        session.add(
            UserModel(
                id=OTHER_COORDINATOR_ID,
                organization_id=OTHER_ORG_ID,
                email="coordinator@second.resqnet.local",
                password_hash=hash_password(password),
                role="coordinator",
                is_active=True,
            )
        )


def test_haversine_distance_math():
    """Verify pure Python Haversine calculation with known geographic points."""
    # Bangalore City Center to Whitefield: ~18 km
    lat1, lon1 = 12.9716, 77.5946
    lat2, lon2 = 12.9698, 77.7499
    dist = haversine_distance_km(lat1, lon1, lat2, lon2)
    assert 16.0 <= dist <= 18.0

    # Same point distance is 0.0
    assert haversine_distance_km(lat1, lon1, lat1, lon1) == 0.0

    # Contact masking privacy verification
    assert mask_contact("+919876543210", "sms") == "+91****3210"
    assert mask_contact("fcm_token_very_long_string_12345", "push") == "fcm:fcm_to...2345"


def test_alert_draft_creation_eligible_incident(client: TestClient, demo_password: str):
    """Operator drafts an alert for a verified incident -> 201 Created in draft state."""
    operator_headers = login(client, "operator@demo.resqnet.local", demo_password)

    # 10000000-0000-4000-8000-000000000001 is seeded as verified
    payload = {
        "supporting_incident_id": "10000000-0000-4000-8000-000000000001",
        "title": "Severe Flash Flood Warning",
        "message": "Water levels rising rapidly along Riverside Ward 4. Evacuate low-lying areas.",
        "severity": "critical",
        "target_area_type": "radius",
        "center_latitude": 12.9716,
        "center_longitude": 77.5946,
        "radius_km": 5.0,
        "target_zone": "Riverside Ward 4",
        "channels": ["sms", "push"],
        "reason": "Verified flooding requires immediate public safety alert.",
    }
    response = client.post("/api/v1/alerts", json=payload, headers=operator_headers)
    assert response.status_code == 201, response.text
    data = response.json()["data"]
    assert data["status"] == "draft"
    assert data["severity"] == "critical"
    assert data["title"] == "Severe Flash Flood Warning"
    assert data["radius_km"] == 5.0
    assert data["channels"] == ["sms", "push"]
    assert data["is_simulation"] is True  # Seeded incident is demo, so alert inherits simulation


def test_alert_draft_creation_unverified_incident_rejected(client: TestClient, demo_password: str):
    """Attempting to draft an alert for an unverified or under_review incident must be rejected (409 Conflict)."""
    operator_headers = login(client, "operator@demo.resqnet.local", demo_password)

    # 10000000-0000-4000-8000-000000000003 is seeded as unverified
    payload = {
        "supporting_incident_id": "10000000-0000-4000-8000-000000000003",
        "title": "Unverified Report Warning",
        "message": "Warning for unverified incident.",
        "severity": "warning",
        "target_area_type": "radius",
        "center_latitude": 12.9661,
        "center_longitude": 77.6014,
        "radius_km": 3.0,
        "channels": ["sms"],
        "reason": "Test draft for unverified report.",
    }
    response = client.post("/api/v1/alerts", json=payload, headers=operator_headers)
    assert response.status_code == 409, response.text
    err_msg = response.json().get("error", {}).get("message", "")
    assert "only corroborated or verified incidents can trigger" in err_msg.lower()

    # 10000000-0000-4000-8000-000000000004 is seeded as under_review
    payload["supporting_incident_id"] = "10000000-0000-4000-8000-000000000004"
    response = client.post("/api/v1/alerts", json=payload, headers=operator_headers)
    assert response.status_code == 409, response.text


def test_alert_draft_rbac(client: TestClient, demo_password: str):
    """Citizen and verifier roles cannot create alert drafts; unauthenticated gets 401."""
    # Unauthenticated
    payload = {
        "supporting_incident_id": "10000000-0000-4000-8000-000000000001",
        "title": "Test Alert",
        "message": "Test Message",
        "severity": "warning",
        "target_area_type": "radius",
        "center_latitude": 12.9716,
        "center_longitude": 77.5946,
        "radius_km": 2.0,
        "reason": "Testing RBAC protection.",
    }
    res_unauth = client.post("/api/v1/alerts", json=payload)
    assert res_unauth.status_code == 401

    # Citizen
    citizen_headers = login(client, "citizen@demo.resqnet.local", demo_password)
    res_citizen = client.post("/api/v1/alerts", json=payload, headers=citizen_headers)
    assert res_citizen.status_code == 403

    # Verifier
    verifier_headers = login(client, "verifier@demo.resqnet.local", demo_password)
    res_verifier = client.post("/api/v1/alerts", json=payload, headers=verifier_headers)
    assert res_verifier.status_code == 403


def test_alert_approval_workflow(client: TestClient, demo_password: str):
    """Only coordinator/administrator can approve alerts; operator cannot approve."""
    operator_headers = login(client, "operator@demo.resqnet.local", demo_password)
    coordinator_headers = login(client, "coordinator@demo.resqnet.local", demo_password)

    # Operator creates draft for verified incident
    draft_res = client.post(
        "/api/v1/alerts",
        json={
            "supporting_incident_id": "10000000-0000-4000-8000-000000000001",
            "title": "Approval Test Alert",
            "message": "Testing approval transition.",
            "severity": "warning",
            "target_area_type": "radius",
            "center_latitude": 12.9716,
            "center_longitude": 77.5946,
            "radius_km": 4.0,
            "channels": ["push"],
            "reason": "Creating draft for approval workflow test.",
        },
        headers=operator_headers,
    )
    assert draft_res.status_code == 201
    alert_id = draft_res.json()["data"]["id"]

    # Operator tries to approve -> 403 Forbidden
    op_appr_res = client.post(
        f"/api/v1/alerts/{alert_id}/approve",
        json={"reason": "Operator trying to approve"},
        headers=operator_headers,
    )
    assert op_appr_res.status_code == 403

    # Coordinator approves -> 200 OK
    coord_appr_res = client.post(
        f"/api/v1/alerts/{alert_id}/approve",
        json={"reason": "Approved by emergency incident commander."},
        headers=coordinator_headers,
    )
    assert coord_appr_res.status_code == 200
    appr_data = coord_appr_res.json()["data"]
    assert appr_data["status"] == "approved"
    assert appr_data["approved_at"] is not None
    assert appr_data["approved_by_user_id"] == "40000000-0000-4000-8000-000000000004"

    # Cannot re-approve an already approved alert -> 409 Conflict
    re_appr_res = client.post(
        f"/api/v1/alerts/{alert_id}/approve",
        json={"reason": "Duplicate approval attempt"},
        headers=coordinator_headers,
    )
    assert re_appr_res.status_code == 409


def test_geographic_targeting_and_consent_filtering(client: TestClient, demo_password: str):
    """Recipients are resolved using Haversine geodesic distance AND explicit consent."""
    # Seed 4 citizen user accounts with varying locations and consent
    with client.app.state.database.transaction() as session:
        session.add(
            OrganizationModel(
                id=OTHER_ORG_ID,
                name="Other Org",
                is_demo=False,
            )
        )
        session.flush()

        u1_id = "50000000-0000-4000-8000-000000000001"
        u2_id = "50000000-0000-4000-8000-000000000002"
        u3_id = "50000000-0000-4000-8000-000000000003"
        u4_id = "50000000-0000-4000-8000-000000000004"

        session.add_all(
            [
                UserModel(
                    id=u1_id,
                    organization_id=DEMO_ORGANIZATION_ID,
                    email="citizen.in.radius@demo.resqnet.local",
                    password_hash=hash_password(demo_password),
                    role="citizen",
                    is_active=True,
                ),
                UserModel(
                    id=u2_id,
                    organization_id=DEMO_ORGANIZATION_ID,
                    email="citizen.optout@demo.resqnet.local",
                    password_hash=hash_password(demo_password),
                    role="citizen",
                    is_active=True,
                ),
                UserModel(
                    id=u3_id,
                    organization_id=DEMO_ORGANIZATION_ID,
                    email="citizen.far@demo.resqnet.local",
                    password_hash=hash_password(demo_password),
                    role="citizen",
                    is_active=True,
                ),
                UserModel(
                    id=u4_id,
                    organization_id=OTHER_ORG_ID,
                    email="citizen.otherorg@demo.resqnet.local",
                    password_hash=hash_password(demo_password),
                    role="citizen",
                    is_active=True,
                ),
            ]
        )
        session.flush()

        session.add_all(
            [
                CitizenNotificationPreferenceModel(
                    user_id=u1_id,
                    organization_id=DEMO_ORGANIZATION_ID,
                    sms_consent=True,
                    push_consent=True,
                    phone_number="+919876543211",
                    fcm_token="fcm_token_citizen_1",
                    home_latitude=12.9750,
                    home_longitude=77.6000,
                    monitoring_radius_km=3.0,
                ),
                CitizenNotificationPreferenceModel(
                    user_id=u2_id,
                    organization_id=DEMO_ORGANIZATION_ID,
                    sms_consent=False,
                    push_consent=False,
                    phone_number="+919876543212",
                    fcm_token="fcm_token_citizen_2",
                    home_latitude=12.9720,
                    home_longitude=77.5950,
                    monitoring_radius_km=2.0,
                ),
                CitizenNotificationPreferenceModel(
                    user_id=u3_id,
                    organization_id=DEMO_ORGANIZATION_ID,
                    sms_consent=True,
                    push_consent=True,
                    phone_number="+919876543213",
                    fcm_token="fcm_token_citizen_3",
                    home_latitude=13.1367,
                    home_longitude=78.1291,
                    monitoring_radius_km=2.0,
                ),
                CitizenNotificationPreferenceModel(
                    user_id=u4_id,
                    organization_id=OTHER_ORG_ID,
                    sms_consent=True,
                    push_consent=True,
                    phone_number="+919876543214",
                    fcm_token="fcm_token_citizen_4",
                    home_latitude=12.9716,
                    home_longitude=77.5946,
                    monitoring_radius_km=5.0,
                ),
            ]
        )
        session.flush()

    operator_headers = login(client, "operator@demo.resqnet.local", demo_password)
    coordinator_headers = login(client, "coordinator@demo.resqnet.local", demo_password)

    # 1. Draft alert centered at (12.9716, 77.5946) with radius 5.0 km
    draft_res = client.post(
        "/api/v1/alerts",
        json={
            "supporting_incident_id": "10000000-0000-4000-8000-000000000001",
            "title": "Geotargeted Evacuation Advisory",
            "message": "Immediate evacuation for Riverside sector.",
            "severity": "critical",
            "target_area_type": "radius",
            "center_latitude": 12.9716,
            "center_longitude": 77.5946,
            "radius_km": 5.0,
            "channels": ["sms", "push"],
            "reason": "Emergency evacuation targeting Riverside residents.",
        },
        headers=operator_headers,
    )
    assert draft_res.status_code == 201
    alert_id = draft_res.json()["data"]["id"]

    # 2. Coordinator approves
    appr_res = client.post(
        f"/api/v1/alerts/{alert_id}/approve",
        json={"reason": "Approved for dispatch"},
        headers=coordinator_headers,
    )
    assert appr_res.status_code == 200

    # 3. Coordinator dispatches
    disp_res = client.post(
        f"/api/v1/alerts/{alert_id}/dispatch",
        json={"reason": "Dispatched to targeted residents in Riverside zone."},
        headers=coordinator_headers,
    )
    assert disp_res.status_code == 200
    disp_data = disp_res.json()["data"]
    stats = disp_data["stats"]
    attempts = disp_data["attempts"]

    # Verify alert status transitioned to 'sent'
    alert_check = client.get(f"/api/v1/alerts/{alert_id}", headers=coordinator_headers)
    assert alert_check.status_code == 200
    assert alert_check.json()["data"]["status"] == "sent"
    assert alert_check.json()["data"]["dispatched_at"] is not None

    # 4. Check delivery records and stats
    deliv_res = client.get(f"/api/v1/alerts/{alert_id}/deliveries", headers=coordinator_headers)
    assert deliv_res.status_code == 200
    deliveries = deliv_res.json()["data"]["attempts"]
    stats = deliv_res.json()["data"]["stats"]

    # Only Citizen 1 matched (both SMS and push channels = 2 attempts)
    recipient_ids = [d["recipient_user_id"] for d in deliveries]
    assert all(r_id == "50000000-0000-4000-8000-000000000001" for r_id in recipient_ids)
    assert len(deliveries) == 2
    assert stats["total_recipients"] == 2
    # Because seeded incident is demo, is_simulation is True -> skipped_simulation status
    assert stats["skipped_simulation_count"] == 2

    # Check contact masking
    contacts = [d["recipient_contact"] for d in deliveries]
    for c in contacts:
        assert "****" in c or "..." in c


def test_cannot_dispatch_unapproved_alert(client: TestClient, demo_password: str):
    """Attempting to dispatch a draft alert must fail with 409 Conflict."""
    operator_headers = login(client, "operator@demo.resqnet.local", demo_password)
    coordinator_headers = login(client, "coordinator@demo.resqnet.local", demo_password)

    draft_res = client.post(
        "/api/v1/alerts",
        json={
            "supporting_incident_id": "10000000-0000-4000-8000-000000000001",
            "title": "Unapproved Alert",
            "message": "Cannot dispatch yet",
            "severity": "warning",
            "target_area_type": "radius",
            "center_latitude": 12.9716,
            "center_longitude": 77.5946,
            "radius_km": 2.0,
            "channels": ["sms"],
            "reason": "Drafting alert to test unapproved dispatch rejection.",
        },
        headers=operator_headers,
    )
    assert draft_res.status_code == 201
    alert_id = draft_res.json()["data"]["id"]

    # Try dispatch directly without approval
    disp_res = client.post(
        f"/api/v1/alerts/{alert_id}/dispatch",
        json={"reason": "Attempting early dispatch"},
        headers=coordinator_headers,
    )
    assert disp_res.status_code == 409
    err_msg = disp_res.json().get("error", {}).get("message", "")
    assert "approved" in err_msg.lower()


def test_dispatch_idempotency(client: TestClient, demo_password: str):
    """Calling dispatch twice on an alert must be idempotent and not create duplicate attempts."""
    operator_headers = login(client, "operator@demo.resqnet.local", demo_password)
    coordinator_headers = login(client, "coordinator@demo.resqnet.local", demo_password)

    draft_res = client.post(
        "/api/v1/alerts",
        json={
            "supporting_incident_id": "10000000-0000-4000-8000-000000000001",
            "title": "Idempotent Alert",
            "message": "Testing duplicate dispatch calls.",
            "severity": "critical",
            "target_area_type": "radius",
            "center_latitude": 12.9716,
            "center_longitude": 77.5946,
            "radius_km": 2.0,
            "channels": ["sms"],
            "reason": "Creating alert for idempotency testing.",
        },
        headers=operator_headers,
    )
    alert_id = draft_res.json()["data"]["id"]

    client.post(f"/api/v1/alerts/{alert_id}/approve", json={"reason": "Approved for dispatch"}, headers=coordinator_headers)

    # First dispatch
    disp1 = client.post(f"/api/v1/alerts/{alert_id}/dispatch", json={"reason": "Initial dispatch"}, headers=coordinator_headers)
    assert disp1.status_code == 200

    # Second dispatch
    disp2 = client.post(f"/api/v1/alerts/{alert_id}/dispatch", json={"reason": "Duplicate dispatch"}, headers=coordinator_headers)
    assert disp2.status_code == 200

    # Verify deliveries count didn't double
    deliv_res = client.get(f"/api/v1/alerts/{alert_id}/deliveries", headers=coordinator_headers)
    assert deliv_res.status_code == 200
    count1 = len(deliv_res.json()["data"]["attempts"])

    disp3 = client.post(f"/api/v1/alerts/{alert_id}/dispatch", json={"reason": "Third dispatch call"}, headers=coordinator_headers)
    assert disp3.status_code == 200
    deliv_res2 = client.get(f"/api/v1/alerts/{alert_id}/deliveries", headers=coordinator_headers)
    assert len(deliv_res2.json()["data"]["attempts"]) == count1


def test_citizen_notification_preferences_crud(client: TestClient, demo_password: str):
    """Citizen can read and update their notification consent and coordinates."""
    citizen_headers = login(client, "citizen@demo.resqnet.local", demo_password)

    # 1. Initial read (creates default preferences with push consent True, SMS consent False)
    get_res = client.get("/api/v1/notifications/preferences", headers=citizen_headers)
    assert get_res.status_code == 200
    prefs = get_res.json()["data"]
    assert prefs["sms_consent"] is False
    assert prefs["push_consent"] is True

    # 2. Update preferences
    update_res = client.put(
        "/api/v1/notifications/preferences",
        json={
            "sms_consent": True,
            "push_consent": False,
            "phone_number": "+919876500001",
            "fcm_token": "fcm_citizen_mobile_token_xyz",
            "home_latitude": 12.9716,
            "home_longitude": 77.5946,
            "monitoring_radius_km": 15.0,
            "preferred_language": "en",
        },
        headers=citizen_headers,
    )
    assert update_res.status_code == 200
    updated = update_res.json()["data"]
    assert updated["sms_consent"] is True
    assert updated["push_consent"] is False
    assert updated["masked_phone_number"] is not None
    assert updated["monitoring_radius_km"] == 15.0

    # 3. Read again to confirm persistence
    get_res2 = client.get("/api/v1/notifications/preferences", headers=citizen_headers)
    assert get_res2.status_code == 200
    assert get_res2.json()["data"]["sms_consent"] is True
    assert get_res2.json()["data"]["push_consent"] is False


def test_public_alert_inbox_visibility(client: TestClient, demo_password: str):
    """Public citizen inbox only lists published (sent) alerts, not internal drafts."""
    operator_headers = login(client, "operator@demo.resqnet.local", demo_password)
    coordinator_headers = login(client, "coordinator@demo.resqnet.local", demo_password)
    citizen_headers = login(client, "citizen@demo.resqnet.local", demo_password)

    # Operator drafts an alert
    draft_res = client.post(
        "/api/v1/alerts",
        json={
            "supporting_incident_id": "10000000-0000-4000-8000-000000000001",
            "title": "Secret Draft Warning",
            "message": "Internal preparation message",
            "severity": "warning",
            "target_area_type": "radius",
            "center_latitude": 12.9716,
            "center_longitude": 77.5946,
            "radius_km": 5.0,
            "channels": ["sms"],
            "reason": "Creating draft to test inbox filtering.",
        },
        headers=operator_headers,
    )
    draft_id = draft_res.json()["data"]["id"]

    # Public citizen lists alerts -> draft MUST NOT be visible
    pub_res = client.get("/api/v1/alerts", headers=citizen_headers)
    assert pub_res.status_code == 200
    public_alert_ids = [a["id"] for a in pub_res.json()["data"]]
    assert draft_id not in public_alert_ids

    # Unauthenticated user lists alerts -> draft MUST NOT be visible
    unauth_res = client.get("/api/v1/alerts")
    assert unauth_res.status_code == 200
    assert draft_id not in [a["id"] for a in unauth_res.json()["data"]]

    # Coordinator approves and dispatches
    client.post(f"/api/v1/alerts/{draft_id}/approve", json={"reason": "Approved"}, headers=coordinator_headers)
    client.post(f"/api/v1/alerts/{draft_id}/dispatch", json={"reason": "Dispatched"}, headers=coordinator_headers)

    # Now the alert is published and visible to citizen
    pub_res2 = client.get("/api/v1/alerts", headers=citizen_headers)
    assert pub_res2.status_code == 200
    public_alert_ids2 = [a["id"] for a in pub_res2.json()["data"]]
    assert draft_id in public_alert_ids2


def test_alert_multi_tenant_isolation(client: TestClient, demo_password: str):
    """Alerts from Org 1 are invisible and inaccessible to operators/coordinators of Org 2."""
    seed_second_org_coordinator(client, demo_password)
    operator_org1_headers = login(client, "operator@demo.resqnet.local", demo_password)
    coordinator_org2_headers = login(client, "coordinator@second.resqnet.local", demo_password)

    # Org 1 creates draft
    draft_res = client.post(
        "/api/v1/alerts",
        json={
            "supporting_incident_id": "10000000-0000-4000-8000-000000000001",
            "title": "Org 1 Confidential Alert",
            "message": "Only for Org 1",
            "severity": "critical",
            "target_area_type": "radius",
            "center_latitude": 12.9716,
            "center_longitude": 77.5946,
            "radius_km": 5.0,
            "channels": ["sms"],
            "reason": "Creating confidential draft for isolation testing.",
        },
        headers=operator_org1_headers,
    )
    alert_id = draft_res.json()["data"]["id"]

    # Coordinator of Org 2 tries to read alert -> 404 Not Found
    get_res = client.get(f"/api/v1/alerts/{alert_id}", headers=coordinator_org2_headers)
    assert get_res.status_code == 404

    # Coordinator of Org 2 tries to approve alert -> 404 Not Found
    appr_res = client.post(
        f"/api/v1/alerts/{alert_id}/approve",
        json={"reason": "Illegal cross-org approval"},
        headers=coordinator_org2_headers,
    )
    assert appr_res.status_code == 404


def test_alert_retry_deliveries_workflow(client: TestClient, demo_password: str):
    """Test POST /api/v1/alerts/{alert_id}/retry workflow and bounded retry rules."""
    operator_headers = login(client, "operator@demo.resqnet.local", demo_password)
    coordinator_headers = login(client, "coordinator@demo.resqnet.local", demo_password)

    # 1. Create alert draft
    draft_res = client.post(
        "/api/v1/alerts",
        json={
            "supporting_incident_id": "10000000-0000-4000-8000-000000000001",
            "title": "Retry Test Alert",
            "message": "Testing delivery retry endpoints and bounds.",
            "severity": "warning",
            "target_area_type": "radius",
            "center_latitude": 12.9716,
            "center_longitude": 77.5946,
            "radius_km": 5.0,
            "channels": ["sms"],
            "reason": "Drafting alert for retry workflow verification.",
        },
        headers=operator_headers,
    )
    assert draft_res.status_code == 201
    alert_id = draft_res.json()["data"]["id"]

    # 2. Cannot retry draft before approval/dispatch (409 Conflict)
    retry_early = client.post(
        f"/api/v1/alerts/{alert_id}/retry",
        json={"reason": "Premature retry call"},
        headers=coordinator_headers,
    )
    assert retry_early.status_code == 409

    # 3. Approve and dispatch alert
    client.post(
        f"/api/v1/alerts/{alert_id}/approve",
        json={"reason": "Approved for dispatch"},
        headers=coordinator_headers,
    )
    disp = client.post(
        f"/api/v1/alerts/{alert_id}/dispatch",
        json={"reason": "Initial dispatch"},
        headers=coordinator_headers,
    )
    assert disp.status_code == 200

    # 4. Operator calls retry -> 200 OK
    retry_res = client.post(
        f"/api/v1/alerts/{alert_id}/retry",
        json={"reason": "Retry transient delivery failures"},
        headers=coordinator_headers,
    )
    assert retry_res.status_code == 200
    retry_data = retry_res.json()["data"]
    assert "stats" in retry_data
    assert "attempts" in retry_data

    # 5. Non-existent alert retry returns 404
    fake_retry = client.post(
        "/api/v1/alerts/00000000-0000-0000-0000-000000000099/retry",
        json={"reason": "Non-existent alert retry"},
        headers=coordinator_headers,
    )
    assert fake_retry.status_code == 404


def test_simulated_notification_provider_honesty():
    """SimulatedNotificationProvider must produce honest 'simulated' status, never claim real delivery."""
    from app.notifications.providers import SimulatedNotificationProvider

    sim = SimulatedNotificationProvider()

    # 1. Operational SMS in ₹0 simulated mode -> status is 'simulated', provider is 'simulated'
    res_sms = sim.send_sms(to_phone="+919876543210", message="Test alert", is_simulation=False)
    assert res_sms.success is True
    assert res_sms.status == "simulated"
    assert res_sms.provider == "simulated"
    assert res_sms.provider_message_id is not None
    assert "sim-sms-" in res_sms.provider_message_id

    # 2. Simulation incident SMS -> status is 'skipped_simulation'
    res_sim_sms = sim.send_sms(to_phone="+919876543210", message="Test sim", is_simulation=True)
    assert res_sim_sms.success is True
    assert res_sim_sms.status == "skipped_simulation"
    assert res_sim_sms.provider == "simulated"

    # 3. Operational Push in ₹0 simulated mode -> status is 'simulated'
    res_push = sim.send_push(to_token="device_fcm_token_123", title="Test", message="Test push", is_simulation=False)
    assert res_push.success is True
    assert res_push.status == "simulated"
    assert res_push.provider == "simulated"

    # 4. Simulation incident Push -> status is 'skipped_simulation'
    res_sim_push = sim.send_push(to_token="device_fcm_token_123", title="Test", message="Test sim push", is_simulation=True)
    assert res_sim_push.success is True
    assert res_sim_push.status == "skipped_simulation"

    # 5. Configured failure injection produces structured failure
    failing_sim = SimulatedNotificationProvider(fail_next=True, error_code="mock_provider_failure")
    fail_res = failing_sim.send_sms(to_phone="+919876543210", message="Fail", is_simulation=False)
    assert fail_res.success is False
    assert fail_res.status == "failed"
    assert fail_res.error_code == "mock_provider_failure"


def test_user_initiated_sms_intent_lifecycle(client: TestClient, demo_password: str):
    """User-initiated SMS intent transitions status to messaging_app_opened without false delivery claims."""
    operator_headers = login(client, "operator@demo.resqnet.local", demo_password)
    coordinator_headers = login(client, "coordinator@demo.resqnet.local", demo_password)
    citizen_headers = login(client, "citizen@demo.resqnet.local", demo_password)

    # 1. Draft and approve an alert
    draft_res = client.post(
        "/api/v1/alerts",
        json={
            "supporting_incident_id": "10000000-0000-4000-8000-000000000001",
            "title": "Intent Test Flash Flood",
            "message": "Testing client intent status transitions.",
            "severity": "critical",
            "target_area_type": "radius",
            "center_latitude": 12.9716,
            "center_longitude": 77.5946,
            "radius_km": 3.0,
            "channels": ["sms"],
            "reason": "Creating alert for user intent lifecycle test.",
        },
        headers=operator_headers,
    )
    assert draft_res.status_code == 201
    alert_id = draft_res.json()["data"]["id"]

    client.post(f"/api/v1/alerts/{alert_id}/approve", json={"reason": "Approved"}, headers=coordinator_headers)

    # 2. Citizen records that default messaging app was opened via user intent
    intent_res = client.post(
        f"/api/v1/alerts/{alert_id}/intent-status",
        json={
            "channel": "sms",
            "status": "messaging_app_opened",
            "recipient_contact": "+919876543210",
            "audit_reason": "Citizen opened default Android messaging app via intent preview.",
        },
        headers=citizen_headers,
    )
    assert intent_res.status_code == 200, intent_res.text
    intent_data = intent_res.json()["data"]
    assert intent_data["status"] == "messaging_app_opened"
    assert intent_data["provider"] == "sms_intent"
    assert intent_data["delivered_at"] is None  # Must NEVER claim delivered without authentic carrier confirmation
    assert "+91****3210" in intent_data["recipient_contact"]

    # 3. Deliveries inspection includes the intent attempt
    deliv_res = client.get(f"/api/v1/alerts/{alert_id}/deliveries", headers=coordinator_headers)
    assert deliv_res.status_code == 200
    attempts = deliv_res.json()["data"]["attempts"]
    assert any(a["status"] == "messaging_app_opened" and a["provider"] == "sms_intent" for a in attempts)
    stats = deliv_res.json()["data"]["stats"]
    assert stats["messaging_app_opened_count"] >= 1

    # 4. User cancellation lifecycle
    cancel_res = client.post(
        f"/api/v1/alerts/{alert_id}/intent-status",
        json={
            "channel": "sms",
            "status": "cancelled",
            "failure_code": "user_cancelled",
            "failure_detail": "Citizen cancelled SMS preview dialog.",
            "audit_reason": "User cancelled SMS intent preview.",
        },
        headers=citizen_headers,
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["data"]["status"] == "cancelled"
    assert cancel_res.json()["data"]["error_code"] == "user_cancelled"

    # 5. Verify audit event was recorded
    audit_res = client.get(f"/api/v1/alerts/{alert_id}/audit", headers=coordinator_headers)
    assert audit_res.status_code == 200
    actions = [e["action"] for e in audit_res.json()["data"]]
    assert "alert.intent_status_updated" in actions

    # 6. Verify client CANNOT arbitrarily report 'delivered' or 'confirmed'
    for forbidden_status in ["delivered", "confirmed", "simulated", "skipped_simulation"]:
        fraud_res = client.post(
            f"/api/v1/alerts/{alert_id}/intent-status",
            json={
                "channel": "sms",
                "status": forbidden_status,
                "recipient_contact": "+919876543210",
                "audit_reason": "Attempting arbitrary delivery status claim.",
            },
            headers=citizen_headers,
        )
        assert fraud_res.status_code == 422, f"Status {forbidden_status} must be rejected by client validator"
        assert "Only authorized providers can confirm delivery" in fraud_res.text




