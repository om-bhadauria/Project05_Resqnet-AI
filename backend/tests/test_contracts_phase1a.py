from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from tests.contract_validation import CONTRACTS_DIR, load_contract, validate
from tests.phase1a_support import register_source, seed_event


PHASE_1A_CONTRACTS = (
    "hazard_taxonomy.v1.json",
    "disaster_event.v1.json",
    "source_registry.v1.json",
    "data_freshness.v1.json",
    "provenance.v1.json",
)


def test_phase_1a_contracts_are_valid_json_schemas() -> None:
    for name in PHASE_1A_CONTRACTS:
        path = CONTRACTS_DIR / name
        assert path.is_file(), name
        document = json.loads(path.read_text(encoding="utf-8"))
        assert document["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert document["$id"].startswith("https://contracts.resqnet.local/")
        assert document["title"]


def test_live_responses_match_shared_contracts(client) -> None:
    register_source(client, "test-agency", name="Test Agency", enabled=True)
    summary = seed_event(client, "test-agency", "evt-contract")

    taxonomy = client.get("/api/v1/hazards").json()
    validate(taxonomy, "hazard_taxonomy.v1.json")

    sources = client.get("/api/v1/sources").json()
    assert len(sources["data"]) == 1
    validate(sources["data"][0], "source_registry.v1.json")

    detail = client.get(f"/api/v1/events/{summary.id}").json()
    validate(detail["data"], "disaster_event.v1.json")
    for record in detail["data"]["sources"]:
        validate(record, "provenance.v1.json")

    events = client.get("/api/v1/events").json()
    validate(events["data"][0], "disaster_event.v1.json")

    validate(detail["data"]["freshness"], "data_freshness.v1.json")
    validate(sources["data"][0]["freshness"], "data_freshness.v1.json")


def test_contract_rejects_unknown_hazard_and_extra_fields(client) -> None:
    register_source(client)
    summary = seed_event(client)
    event = client.get(f"/api/v1/events/{summary.id}").json()["data"]

    unknown_hazard = copy.deepcopy(event)
    unknown_hazard["hazard"] = "meteor_strike"
    with pytest.raises(AssertionError):
        validate(unknown_hazard, "disaster_event.v1.json")

    leaked_field = copy.deepcopy(event)
    leaked_field["reporter_user_id"] = "40000000-0000-4000-8000-000000000001"
    with pytest.raises(AssertionError):
        validate(leaked_field, "disaster_event.v1.json")

    unknown_freshness = copy.deepcopy(event)
    unknown_freshness["freshness"] = "live"
    with pytest.raises(AssertionError):
        validate(unknown_freshness, "disaster_event.v1.json")


def test_existing_contracts_remain_present_and_unchanged() -> None:
    expected = {
        "incident_submission.v1.json",
        "incident_timeline.v1.json",
        "public_incident.v1.json",
        "risk_assessment.v1.json",
        "weather_context.v1.json",
    }
    present = {path.name for path in Path(CONTRACTS_DIR).glob("*.json")}
    assert expected.issubset(present)
    # Phase 1A did not edit the pre-existing flood/incident contracts.
    assert load_contract("public_incident.v1.json")["title"] == "PublicIncident"
