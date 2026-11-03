from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re

from fastapi.testclient import TestClient

from app.auth.security import hash_password
from app.core.models import IncidentModel, OrganizationModel, UserModel


CONTRACT_PATH = (
    Path(__file__).resolve().parents[2]
    / "shared"
    / "contracts"
    / "public_incident.v1.json"
)


VERIFIED_INCIDENT_ID = "10000000-0000-4000-8000-000000000001"
CORROBORATED_INCIDENT_ID = "10000000-0000-4000-8000-000000000002"
UNVERIFIED_INCIDENT_ID = "10000000-0000-4000-8000-000000000003"
UNDER_REVIEW_INCIDENT_ID = "10000000-0000-4000-8000-000000000004"

OTHER_ORGANIZATION_ID = "71000000-0000-4000-8000-000000000001"
OTHER_VERIFIER_ID = "71000000-0000-4000-8000-000000000002"
OTHER_VERIFIED_INCIDENT_ID = "71000000-0000-4000-8000-000000000003"
OTHER_REJECTED_INCIDENT_ID = "71000000-0000-4000-8000-000000000004"

PUBLIC_KEYS = {
    "id",
    "category",
    "summary",
    "location",
    "observed_at",
    "reported_at",
    "observed_status",
    "estimated_risk",
    "verification_status",
    "is_demo",
    "data_classification",
}
PUBLIC_LOCATION_KEYS = {
    "label",
    "latitude",
    "longitude",
    "precision",
    "precision_meters",
}
PROTECTED_KEYS = {
    "description",
    "source",
    "reporter_user_id",
    "organization_id",
    "location_wkt",
}
EXACT_COORDINATES = {
    VERIFIED_INCIDENT_ID: (12.9716, 77.5946),
    CORROBORATED_INCIDENT_ID: (12.9782, 77.6071),
    UNVERIFIED_INCIDENT_ID: (12.9661, 77.6014),
    UNDER_REVIEW_INCIDENT_ID: (12.9859, 77.5887),
    OTHER_VERIFIED_INCIDENT_ID: (12.9012, 77.5034),
    OTHER_REJECTED_INCIDENT_ID: (12.9117, 77.5148),
}
TIMESTAMP_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$")


def login(client: TestClient, email: str, password: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def add_other_organization(client: TestClient, password: str) -> None:
    with client.app.state.database.transaction() as session:
        session.add(
            OrganizationModel(
                id=OTHER_ORGANIZATION_ID,
                name="Other Public Projection Organization",
                is_demo=True,
            )
        )
        # Foreign keys are enforced on every SQLite connection, and the models
        # declare no ORM relationships, so parents must be flushed explicitly
        # before children in the same unit of work.
        session.flush()
        session.add(
            UserModel(
                id=OTHER_VERIFIER_ID,
                organization_id=OTHER_ORGANIZATION_ID,
                email="other.public.verifier@demo.resqnet.local",
                password_hash=hash_password(password),
                role="verifier",
                is_active=True,
            )
        )
        session.add(
            IncidentModel(
                id=OTHER_VERIFIED_INCIDENT_ID,
                organization_id=OTHER_ORGANIZATION_ID,
                reporter_user_id=None,
                category="flood",
                description="Other organization verified observation with a sensitive narrative.",
                location_label="Other Organization Public Ward",
                latitude=12.9012,
                longitude=77.5034,
                location_wkt="POINT(77.5034 12.9012)",
                observed_at=datetime(2026, 10, 27, 6, 0, tzinfo=timezone.utc),
                reported_at=datetime(2026, 10, 27, 6, 5, tzinfo=timezone.utc),
                observed_status="reported",
                estimated_risk="elevated",
                verification_status="verified",
                source="other_org_demo",
                is_demo=True,
            )
        )
        session.add(
            IncidentModel(
                id=OTHER_REJECTED_INCIDENT_ID,
                organization_id=OTHER_ORGANIZATION_ID,
                reporter_user_id=None,
                category="urban_waterlogging",
                description="Other organization rejected observation that must not be public.",
                location_label="Other Organization Rejected Ward",
                latitude=12.9117,
                longitude=77.5148,
                location_wkt="POINT(77.5148 12.9117)",
                observed_at=datetime(2026, 10, 27, 6, 10, tzinfo=timezone.utc),
                reported_at=datetime(2026, 10, 27, 6, 15, tzinfo=timezone.utc),
                observed_status="reported",
                estimated_risk="unknown",
                verification_status="rejected",
                source="other_org_demo",
                is_demo=True,
            )
        )


def assert_no_protected_fields(value: object) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            assert key not in PROTECTED_KEYS, f"protected key leaked: {key}"
            assert_no_protected_fields(item)
    elif isinstance(value, list):
        for item in value:
            assert_no_protected_fields(item)


def assert_public_shape(record: dict) -> None:
    assert set(record) == PUBLIC_KEYS
    assert set(record["location"]) == PUBLIC_LOCATION_KEYS
    assert_no_protected_fields(record)


def assert_utc_timestamp(value: str) -> None:
    assert TIMESTAMP_PATTERN.match(value), value


def test_public_feed_projects_records_and_excludes_rejected(
    client: TestClient,
    demo_password: str,
) -> None:
    add_other_organization(client, demo_password)

    response = client.get("/api/v1/incidents")
    assert response.status_code == 200
    body = response.json()
    records = body["data"]
    assert len(records) == 5

    ids = {record["id"] for record in records}
    assert OTHER_VERIFIED_INCIDENT_ID in ids
    assert OTHER_REJECTED_INCIDENT_ID not in ids
    assert "Demo report:" not in response.text
    assert "Other organization rejected observation" not in response.text
    assert body["meta"]["request_id"]

    for record in records:
        assert_public_shape(record)
        assert record["is_demo"] is True
        assert record["data_classification"] == "demo"
        assert_utc_timestamp(record["observed_at"])
        assert_utc_timestamp(record["reported_at"])

        latitude = record["location"]["latitude"]
        longitude = record["location"]["longitude"]
        if latitude is None or longitude is None:
            assert record["location"]["precision"] == "unavailable"
            assert record["location"]["precision_meters"] is None
            continue

        assert (latitude, longitude) != EXACT_COORDINATES[record["id"]]
        if record["verification_status"] in {"unverified", "under_review"}:
            assert record["location"]["precision"] == "coarse"
            assert record["location"]["precision_meters"] == 1100
            assert latitude == round(EXACT_COORDINATES[record["id"]][0], 2)
            assert longitude == round(EXACT_COORDINATES[record["id"]][1], 2)
            assert record["location"]["label"].startswith("Approximate area")
        else:
            assert record["location"]["precision"] == "approximate"
            assert record["location"]["precision_meters"] == 110
            assert latitude == round(EXACT_COORDINATES[record["id"]][0], 3)
            assert longitude == round(EXACT_COORDINATES[record["id"]][1], 3)


def test_public_detail_privacy_by_verification_state(
    client: TestClient,
    demo_password: str,
) -> None:
    expected = {
        VERIFIED_INCIDENT_ID: (
            "verified",
            "approximate",
            "Approximate area — verified flood observation",
        ),
        CORROBORATED_INCIDENT_ID: (
            "corroborated",
            "approximate",
            "Approximate area — corroborated urban waterlogging observation",
        ),
        UNVERIFIED_INCIDENT_ID: (
            "unverified",
            "coarse",
            "Approximate area — flood report",
        ),
        UNDER_REVIEW_INCIDENT_ID: (
            "under_review",
            "coarse",
            "Approximate area — urban waterlogging report",
        ),
    }

    for incident_id, (status, precision, label) in expected.items():
        response = client.get("/api/v1/incidents/" + incident_id)
        assert response.status_code == 200
        record = response.json()["data"]
        assert_public_shape(record)
        assert record["id"] == incident_id
        assert record["verification_status"] == status
        assert record["location"]["precision"] == precision
        assert record["location"]["label"] == label
        assert record["location"]["latitude"] != EXACT_COORDINATES[incident_id][0]
        assert record["location"]["longitude"] != EXACT_COORDINATES[incident_id][1]
        assert "Demo report:" not in response.text
        assert_utc_timestamp(record["observed_at"])
        assert_utc_timestamp(record["reported_at"])

    unverified = client.get("/api/v1/incidents/" + UNVERIFIED_INCIDENT_ID).json()["data"]
    assert unverified["summary"].startswith("Unverified flood report.")
    under_review = client.get("/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID).json()["data"]
    assert "under verification review" in under_review["summary"]

    # A newly submitted report without coordinates must not invent a public point.
    citizen = login(client, "citizen@demo.resqnet.local", demo_password)
    created = client.post(
        "/api/v1/incidents",
        headers=citizen,
        json={
            "category": "flood",
            "description": "Sensitive narrative that must stay out of the public detail.",
            "location_text": "Sensitive exact landmark",
        },
    )
    assert created.status_code == 201
    created_id = created.json()["data"]["id"]
    public_detail = client.get("/api/v1/incidents/" + created_id)
    assert public_detail.status_code == 200
    public_record = public_detail.json()["data"]
    assert_public_shape(public_record)
    assert public_record["verification_status"] == "unverified"
    assert public_record["location"]["latitude"] is None
    assert public_record["location"]["longitude"] is None
    assert public_record["location"]["precision"] == "unavailable"
    assert public_record["location"]["precision_meters"] is None
    assert "Sensitive narrative" not in public_detail.text
    assert "Sensitive exact landmark" not in public_detail.text


def test_public_verified_label_never_echoes_citizen_text(
    client: TestClient,
    demo_password: str,
) -> None:
    sensitive_label = "Flat 7B, 14 Sensitive Lane"
    citizen = login(client, "citizen@demo.resqnet.local", demo_password)
    created = client.post(
        "/api/v1/incidents",
        headers=citizen,
        json={
            "category": "flood",
            "description": "Sensitive narrative for the verified label regression.",
            "location_text": sensitive_label,
            "latitude": 12.9700,
            "longitude": 77.5900,
        },
    )
    assert created.status_code == 201
    created_id = created.json()["data"]["id"]

    verifier = login(client, "verifier@demo.resqnet.local", demo_password)
    for target in ("under_review", "verified"):
        transition = client.post(
            "/api/v1/incidents/" + created_id + "/verification",
            headers=verifier,
            json={"status": target, "reason": "Exercise public label privacy."},
        )
        assert transition.status_code == 200
        assert transition.json()["data"]["verification_status"] == target

    public_feed = client.get("/api/v1/incidents")
    assert public_feed.status_code == 200
    assert sensitive_label not in public_feed.text
    feed_record = next(
        record for record in public_feed.json()["data"] if record["id"] == created_id
    )
    assert feed_record["verification_status"] == "verified"
    assert feed_record["location"]["label"] == "Approximate area — verified flood observation"

    public_detail = client.get("/api/v1/incidents/" + created_id)
    assert public_detail.status_code == 200
    assert sensitive_label not in public_detail.text
    detail_record = public_detail.json()["data"]
    assert detail_record["location"]["label"] == "Approximate area — verified flood observation"

    queue = client.get("/api/v1/incidents/review-queue", headers=verifier)
    assert queue.status_code == 200
    queued_record = next(
        record for record in queue.json()["data"] if record["id"] == created_id
    )
    assert queued_record["location"]["label"] == sensitive_label


def test_rejected_record_is_hidden_but_retained_in_authorized_queue(
    client: TestClient,
    demo_password: str,
) -> None:
    add_other_organization(client, demo_password)

    rejected_detail = client.get("/api/v1/incidents/" + OTHER_REJECTED_INCIDENT_ID)
    assert rejected_detail.status_code == 404
    assert rejected_detail.json()["error"]["code"] == "not_found"
    assert "Other organization rejected observation" not in rejected_detail.text
    assert "Other Organization Rejected Ward" not in rejected_detail.text

    # Reject a demo incident through the real state machine.
    verifier = login(client, "verifier@demo.resqnet.local", demo_password)
    under_review = client.post(
        "/api/v1/incidents/" + UNVERIFIED_INCIDENT_ID + "/verification",
        headers=verifier,
        json={"status": "under_review", "reason": "Begin public projection test review."},
    )
    assert under_review.status_code == 200
    rejected = client.post(
        "/api/v1/incidents/" + UNVERIFIED_INCIDENT_ID + "/verification",
        headers=verifier,
        json={"status": "rejected", "reason": "Reject for public projection test."},
    )
    assert rejected.status_code == 200
    assert rejected.json()["data"]["verification_status"] == "rejected"

    public_feed = client.get("/api/v1/incidents")
    assert public_feed.status_code == 200
    assert UNVERIFIED_INCIDENT_ID not in {
        record["id"] for record in public_feed.json()["data"]
    }
    hidden_detail = client.get("/api/v1/incidents/" + UNVERIFIED_INCIDENT_ID)
    assert hidden_detail.status_code == 404

    queue = client.get("/api/v1/incidents/review-queue", headers=verifier)
    assert queue.status_code == 200
    queued = next(
        record
        for record in queue.json()["data"]
        if record["id"] == UNVERIFIED_INCIDENT_ID
    )
    assert queued["verification_status"] == "rejected"
    assert queued["description"]
    assert queued["source"]
    assert queued["location"]["latitude"] == EXACT_COORDINATES[UNVERIFIED_INCIDENT_ID][0]
    assert queued["location"]["longitude"] == EXACT_COORDINATES[UNVERIFIED_INCIDENT_ID][1]


def test_cross_organization_public_projection_and_operational_scoping(
    client: TestClient,
    demo_password: str,
) -> None:
    add_other_organization(client, demo_password)

    public_detail = client.get("/api/v1/incidents/" + OTHER_VERIFIED_INCIDENT_ID)
    assert public_detail.status_code == 200
    public_record = public_detail.json()["data"]
    assert_public_shape(public_record)
    assert public_record["location"]["label"] == "Approximate area — verified flood observation"
    assert "Other Organization Public Ward" not in public_detail.text
    assert "Other organization verified observation" not in public_detail.text

    demo_verifier = login(client, "verifier@demo.resqnet.local", demo_password)
    demo_queue = client.get("/api/v1/incidents/review-queue", headers=demo_verifier)
    assert demo_queue.status_code == 200
    demo_ids = {record["id"] for record in demo_queue.json()["data"]}
    assert OTHER_VERIFIED_INCIDENT_ID not in demo_ids
    assert OTHER_REJECTED_INCIDENT_ID not in demo_ids

    other_verifier = login(
        client,
        "other.public.verifier@demo.resqnet.local",
        demo_password,
    )
    other_queue = client.get("/api/v1/incidents/review-queue", headers=other_verifier)
    assert other_queue.status_code == 200
    other_records = {
        record["id"]: record for record in other_queue.json()["data"]
    }
    assert set(other_records) == {
        OTHER_VERIFIED_INCIDENT_ID,
        OTHER_REJECTED_INCIDENT_ID,
    }
    assert other_records[OTHER_VERIFIED_INCIDENT_ID]["description"]
    assert other_records[OTHER_VERIFIED_INCIDENT_ID]["source"] == "other_org_demo"
    assert other_records[OTHER_VERIFIED_INCIDENT_ID]["location"]["latitude"] == 12.9012


def test_public_bbox_filters_on_published_precision_not_exact_storage(
    client: TestClient,
) -> None:
    exact_latitude, exact_longitude = EXACT_COORDINATES[UNVERIFIED_INCIDENT_ID]
    assert (round(exact_latitude, 2), round(exact_longitude, 2)) != (
        exact_latitude,
        exact_longitude,
    )

    exact_only = client.get(
        "/api/v1/incidents?bbox="
        f"{exact_longitude - 0.0001:.4f},{exact_latitude - 0.0001:.4f},"
        f"{exact_longitude + 0.0001:.4f},{exact_latitude + 0.0001:.4f}"
    )
    assert exact_only.status_code == 200
    assert UNVERIFIED_INCIDENT_ID not in {
        record["id"] for record in exact_only.json()["data"]
    }

    published_only = client.get(
        "/api/v1/incidents?bbox="
        f"{round(exact_longitude, 2) - 0.001:.4f},"
        f"{round(exact_latitude, 2) - 0.001:.4f},"
        f"{round(exact_longitude, 2) + 0.001:.4f},"
        f"{round(exact_latitude, 2) + 0.001:.4f}"
    )
    assert published_only.status_code == 200
    bounded = {
        record["id"]: record for record in published_only.json()["data"]
    }
    assert UNVERIFIED_INCIDENT_ID in bounded
    record = bounded[UNVERIFIED_INCIDENT_ID]
    assert record["location"]["latitude"] == round(exact_latitude, 2)
    assert record["location"]["longitude"] == round(exact_longitude, 2)
    assert record["location"]["precision"] == "coarse"

    verified_latitude, verified_longitude = EXACT_COORDINATES[VERIFIED_INCIDENT_ID]
    verified_exact_only = client.get(
        "/api/v1/incidents?bbox="
        f"{verified_longitude - 0.0001:.4f},{verified_latitude - 0.0001:.4f},"
        f"{verified_longitude + 0.0001:.4f},{verified_latitude + 0.0001:.4f}"
    )
    assert verified_exact_only.status_code == 200
    assert VERIFIED_INCIDENT_ID not in {
        record["id"] for record in verified_exact_only.json()["data"]
    }


def test_public_contract_matches_serialized_projection(client: TestClient) -> None:
    contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    properties = contract["properties"]
    assert set(properties) == PUBLIC_KEYS
    assert not PROTECTED_KEYS.intersection(properties)

    location_schema = properties["location"]
    assert set(location_schema["properties"]) == PUBLIC_LOCATION_KEYS
    assert set(location_schema["required"]) == PUBLIC_LOCATION_KEYS

    record = client.get("/api/v1/incidents/" + VERIFIED_INCIDENT_ID).json()["data"]
    assert set(contract["required"]) == set(record)
    assert set(location_schema["required"]) == set(record["location"])
    assert record["verification_status"] in properties["verification_status"]["enum"]
    assert "rejected" not in properties["verification_status"]["enum"]
    assert record["location"]["precision"] in location_schema["properties"]["precision"]["enum"]
    assert record["data_classification"] in properties["data_classification"]["enum"]
    assert record["observed_status"] in properties["observed_status"]["enum"]
    assert record["estimated_risk"] in properties["estimated_risk"]["enum"]
    assert record["category"] in properties["category"]["enum"]
