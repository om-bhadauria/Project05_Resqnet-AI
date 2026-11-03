from __future__ import annotations

import pytest

from app.hazards.taxonomy import (
    HAZARDS,
    LEGACY_INCIDENT_CATEGORY_MAPPING,
    TAXONOMY_VERSION,
    UnknownHazardError,
    hazard_label,
    is_known_hazard,
    map_legacy_incident_category,
    normalize_hazard_id,
    taxonomy_payload,
)


REQUIRED_HAZARDS = {
    "cyclone",
    "tropical_storm",
    "flood",
    "urban_flood",
    "earthquake",
    "wildfire",
    "tsunami",
    "landslide",
    "volcanic_activity",
    "drought",
    "heatwave",
    "severe_storm",
    "extreme_weather",
    "other",
}


def test_taxonomy_contains_required_stable_identifiers() -> None:
    identifiers = [hazard.id for hazard in HAZARDS]
    assert REQUIRED_HAZARDS.issubset(set(identifiers))
    assert len(identifiers) == len(set(identifiers))
    assert all(identifier == identifier.lower() for identifier in identifiers)
    assert TAXONOMY_VERSION


def test_every_hazard_has_a_human_label_and_description() -> None:
    for hazard in HAZARDS:
        assert hazard.label.strip()
        assert hazard.description.strip()
        assert hazard_label(hazard.id) == hazard.label


def test_normalization_trims_and_lowercases_without_inventing_aliases() -> None:
    assert normalize_hazard_id("  Flood ") == "flood"
    assert normalize_hazard_id("URBAN_FLOOD") == "urban_flood"
    assert is_known_hazard("earthquake")
    assert not is_known_hazard("riverine inundation")
    with pytest.raises(UnknownHazardError):
        normalize_hazard_id("flooding")
    with pytest.raises(UnknownHazardError):
        hazard_label("")


def test_legacy_mapping_is_one_way_and_preserves_incident_values() -> None:
    assert map_legacy_incident_category("flood") == "flood"
    assert map_legacy_incident_category("urban_waterlogging") == "urban_flood"
    assert map_legacy_incident_category("earthquake") is None
    assert LEGACY_INCIDENT_CATEGORY_MAPPING == {
        "flood": "flood",
        "urban_waterlogging": "urban_flood",
    }
    flood = next(hazard for hazard in HAZARDS if hazard.id == "flood")
    urban = next(hazard for hazard in HAZARDS if hazard.id == "urban_flood")
    assert flood.legacy_incident_categories == ("flood",)
    assert urban.legacy_incident_categories == ("urban_waterlogging",)


def test_taxonomy_payload_matches_code_definitions() -> None:
    payload = taxonomy_payload()
    assert payload["version"] == TAXONOMY_VERSION
    assert [item["id"] for item in payload["hazards"]] == [
        hazard.id for hazard in HAZARDS
    ]
    assert payload["legacy_incident_category_mapping"] == LEGACY_INCIDENT_CATEGORY_MAPPING


def test_hazard_endpoint_returns_taxonomy_and_rejects_unknown_filter(client) -> None:
    response = client.get("/api/v1/hazards")
    assert response.status_code == 200
    body = response.json()
    assert body["data"]["version"] == TAXONOMY_VERSION
    assert {item["id"] for item in body["data"]["hazards"]} == set(
        hazard.id for hazard in HAZARDS
    )

    rejected = client.get("/api/v1/events", params={"hazard": "meteor_strike"})
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "validation_error"
