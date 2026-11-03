"""Own-report history for the authenticated citizen.

Ownership is established by the server-side incident writer, which records the
authenticated actor as ``reporter_user_id``. These tests prove the read route
uses only that verified identity and never request-supplied identifiers.
"""

from fastapi.testclient import TestClient

from app.auth.security import hash_password
from app.core.models import OrganizationModel, UserModel

from tests.conftest import DEMO_PASSWORD
from tests.test_operational_foundation import login, submit_operational_report


DEMO_ORGANIZATION_ID = "20000000-0000-4000-8000-000000000001"
OTHER_ORGANIZATION_ID = "91000000-0000-4000-8000-000000000001"
OTHER_CITIZEN_ID = "91000000-0000-4000-8000-000000000002"
SECOND_CITIZEN_ID = "41000000-0000-4000-8000-000000000002"

SECOND_EMAIL = "citizen.two@demo.resqnet.local"
OTHER_EMAIL = "citizen.other@operational.resqnet.local"


def add_citizens(client: TestClient) -> None:
    with client.app.state.database.transaction() as session:
        session.add(
            UserModel(
                id=SECOND_CITIZEN_ID,
                organization_id=DEMO_ORGANIZATION_ID,
                email=SECOND_EMAIL,
                password_hash=hash_password(DEMO_PASSWORD),
                role="citizen",
                is_active=True,
            )
        )
        session.add(
            OrganizationModel(
                id=OTHER_ORGANIZATION_ID,
                name="Other Citizen Organization",
                is_demo=True,
            )
        )
        session.add(
            UserModel(
                id=OTHER_CITIZEN_ID,
                organization_id=OTHER_ORGANIZATION_ID,
                email=OTHER_EMAIL,
                password_hash=hash_password(DEMO_PASSWORD),
                role="citizen",
                is_active=True,
            )
        )


def test_my_incidents_returns_only_the_authenticated_reporters_reports(
    client: TestClient,
) -> None:
    add_citizens(client)
    first = login(client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
    second = login(client, SECOND_EMAIL, DEMO_PASSWORD)

    first_report = submit_operational_report(
        client,
        first,
        description="Own history flood report from the first citizen.",
        location_text="First citizen crossing",
    )
    other_report = submit_operational_report(
        client,
        second,
        description="Own history waterlogging report from the second citizen.",
        location_text="Second citizen underpass",
        latitude=12.9701,
        longitude=77.6002,
    )

    mine = client.get("/api/v1/incidents/mine", headers=first)
    assert mine.status_code == 200
    body = mine.json()
    assert [record["id"] for record in body["data"]] == [first_report["id"]]
    assert body["meta"] == {
        "request_id": body["meta"]["request_id"],
        "limit": 20,
        "offset": 0,
        "count": 1,
        "total": 1,
    }
    record = body["data"][0]
    assert record["description"] == first_report["description"]
    assert record["location"]["latitude"] == first_report["location"]["latitude"]
    assert record["verification_status"] == "unverified"
    assert record["observed_status"] == "reported"
    assert record["is_demo"] is False
    # Internal linkage is not part of the response contract.
    assert "reporter_user_id" not in record
    assert "organization_id" not in record

    theirs = client.get("/api/v1/incidents/mine", headers=second)
    assert theirs.status_code == 200
    assert [record["id"] for record in theirs.json()["data"]] == [
        other_report["id"]
    ]
    # Seeded fixtures have no reporter and must never appear in an own history.
    assert all(
        record["id"] != "10000000-0000-4000-8000-000000000001"
        for record in theirs.json()["data"]
    )


def test_my_incidents_requires_a_valid_authenticated_session(
    client: TestClient,
) -> None:
    missing = client.get("/api/v1/incidents/mine")
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "unauthorized"

    invalid = client.get(
        "/api/v1/incidents/mine",
        headers={"Authorization": "Bearer not-a-valid-token"},
    )
    assert invalid.status_code == 401
    assert invalid.json()["error"]["code"] == "unauthorized"


def test_my_incidents_ignores_forged_identity_parameters(
    client: TestClient,
) -> None:
    add_citizens(client)
    first = login(client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
    second = login(client, SECOND_EMAIL, DEMO_PASSWORD)

    first_report = submit_operational_report(
        client,
        first,
        description="Identity check report owned by the first citizen.",
        location_text="Identity check crossing",
    )
    submit_operational_report(
        client,
        second,
        description="Identity check report owned by the second citizen.",
        location_text="Identity check underpass",
        latitude=12.9703,
        longitude=77.6004,
    )

    forged = client.get(
        "/api/v1/incidents/mine",
        headers=first,
        params={
            "user_id": SECOND_CITIZEN_ID,
            "reporter_user_id": SECOND_CITIZEN_ID,
            "organization_id": OTHER_ORGANIZATION_ID,
        },
    )
    assert forged.status_code == 200
    assert [record["id"] for record in forged.json()["data"]] == [
        first_report["id"]
    ]
    assert forged.json()["meta"]["total"] == 1


def test_my_incidents_empty_history_is_a_valid_empty_page(
    client: TestClient,
) -> None:
    add_citizens(client)
    second = login(client, SECOND_EMAIL, DEMO_PASSWORD)

    empty = client.get("/api/v1/incidents/mine", headers=second)
    assert empty.status_code == 200
    assert empty.json()["data"] == []
    assert empty.json()["meta"]["count"] == 0
    assert empty.json()["meta"]["total"] == 0


def test_my_incidents_paginates_newest_first_without_duplicates(
    client: TestClient,
) -> None:
    citizen = login(client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
    created = [
        submit_operational_report(
            client,
            citizen,
            description=f"Pagination history report number {index}.",
            location_text=f"Pagination crossing {index}",
            latitude=12.96 + index / 1000,
            longitude=77.59 + index / 1000,
        )
        for index in range(3)
    ]

    full = client.get(
        "/api/v1/incidents/mine",
        headers=citizen,
        params={"limit": 3, "offset": 0},
    )
    assert full.status_code == 200
    full_ids = [record["id"] for record in full.json()["data"]]
    assert full_ids == [record["id"] for record in reversed(created)]
    timestamps = [record["reported_at"] for record in full.json()["data"]]
    assert timestamps == sorted(timestamps, reverse=True)
    assert full.json()["meta"]["total"] == 3

    first_page = client.get(
        "/api/v1/incidents/mine",
        headers=citizen,
        params={"limit": 2, "offset": 0},
    ).json()
    second_page = client.get(
        "/api/v1/incidents/mine",
        headers=citizen,
        params={"limit": 2, "offset": 2},
    ).json()
    assert [record["id"] for record in first_page["data"]] == full_ids[:2]
    assert [record["id"] for record in second_page["data"]] == full_ids[2:]
    assert first_page["meta"]["total"] == second_page["meta"]["total"] == 3
    assert first_page["meta"]["count"] == 2
    assert second_page["meta"]["count"] == 1

    for params in ({"limit": 0}, {"limit": 101}, {"offset": -1}):
        invalid = client.get(
            "/api/v1/incidents/mine",
            headers=citizen,
            params=params,
        )
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "validation_error"


def test_my_incidents_preserves_role_and_organization_boundaries(
    client: TestClient,
) -> None:
    add_citizens(client)
    citizen = login(client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
    verifier = login(client, "verifier@demo.resqnet.local", DEMO_PASSWORD)
    operator = login(client, "operator@demo.resqnet.local", DEMO_PASSWORD)
    other_citizen = login(client, OTHER_EMAIL, DEMO_PASSWORD)

    demo_report = submit_operational_report(
        client,
        citizen,
        description="Demo organization report that other tenant must not see.",
        location_text="Demo tenant crossing",
    )
    other_report = submit_operational_report(
        client,
        other_citizen,
        description="Other organization report kept in its own tenant.",
        location_text="Other tenant crossing",
    )

    for headers in (verifier, operator):
        denied = client.get("/api/v1/incidents/mine", headers=headers)
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "forbidden"

    other_history = client.get("/api/v1/incidents/mine", headers=other_citizen)
    assert other_history.status_code == 200
    assert [record["id"] for record in other_history.json()["data"]] == [
        other_report["id"]
    ]
    assert demo_report["id"] not in {
        record["id"] for record in other_history.json()["data"]
    }


def test_my_incidents_reflects_review_progress_without_regressing_submission(
    client: TestClient,
) -> None:
    from tests.test_operational_foundation import corroborate

    citizen = login(client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
    verifier = login(client, "verifier@demo.resqnet.local", DEMO_PASSWORD)
    created = submit_operational_report(
        client,
        citizen,
        description="Review progress history report from a citizen.",
        location_text="Review progress crossing",
    )
    corroborate(created["id"], verifier, client)

    mine = client.get("/api/v1/incidents/mine", headers=citizen)
    assert mine.status_code == 200
    record = next(
        item for item in mine.json()["data"] if item["id"] == created["id"]
    )
    assert record["verification_status"] == "corroborated"
    assert record["reported_at"] == created["reported_at"]
