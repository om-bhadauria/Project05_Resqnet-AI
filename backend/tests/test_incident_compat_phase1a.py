from __future__ import annotations


def login(client, email: str, password: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def test_legacy_flood_and_waterlogging_reporting_is_unchanged(client, demo_password) -> None:
    citizen = login(client, "citizen@demo.resqnet.local", demo_password)
    created_ids: dict[str, str] = {}

    for category in ("flood", "urban_waterlogging"):
        response = client.post(
            "/api/v1/incidents",
            headers=citizen,
            json={
                "category": category,
                "description": f"Citizen {category} report used by the Phase 1A compatibility test.",
                "location_text": "Compatibility test junction",
                "latitude": 12.9716,
                "longitude": 77.5946,
            },
        )
        assert response.status_code == 201, response.text
        body = response.json()["data"]
        assert body["category"] == category
        assert body["verification_status"] == "unverified"
        created_ids[category] = body["id"]

    public_feed = client.get("/api/v1/incidents")
    assert public_feed.status_code == 200
    categories = {item["category"] for item in public_feed.json()["data"]}
    assert {"flood", "urban_waterlogging"}.issubset(categories)

    detail = client.get(f"/api/v1/incidents/{created_ids['flood']}")
    assert detail.status_code == 200
    public_incident = detail.json()["data"]
    assert public_incident["category"] == "flood"
    assert "description" not in public_incident
    assert "reporter_user_id" not in public_incident

    # New events remain empty: citizen reports are never auto-converted.
    assert client.get("/api/v1/events").json()["meta"]["total"] == 0


def test_verification_workflow_and_role_boundaries_are_unchanged(client, demo_password) -> None:
    citizen = login(client, "citizen@demo.resqnet.local", demo_password)
    created = client.post(
        "/api/v1/incidents",
        headers=citizen,
        json={
            "category": "urban_waterlogging",
            "description": "Citizen report awaiting the existing verifier workflow.",
            "location_text": "Underpass compatibility check",
            "latitude": 12.9782,
            "longitude": 77.6071,
        },
    )
    incident_id = created.json()["data"]["id"]

    assert client.get("/api/v1/incidents/review-queue").status_code == 401
    verifier = login(client, "verifier@demo.resqnet.local", demo_password)
    reviewed = client.post(
        f"/api/v1/incidents/{incident_id}/verification",
        headers=verifier,
        json={"status": "under_review", "reason": "Starting the compatibility review."},
    )
    assert reviewed.status_code == 200
    verified = client.post(
        f"/api/v1/incidents/{incident_id}/verification",
        headers=verifier,
        json={"status": "verified", "reason": "Compatibility verification check."},
    )
    assert verified.status_code == 200
    assert verified.json()["data"]["verification_status"] == "verified"

    public_detail = client.get(f"/api/v1/incidents/{incident_id}").json()["data"]
    assert public_detail["verification_status"] == "verified"

    audit = client.get(
        f"/api/v1/incidents/{incident_id}/audit",
        headers=verifier,
    )
    assert audit.status_code == 200
    actions = {entry["action"] for entry in audit.json()["data"]}
    assert "incident.verification_changed" in actions
