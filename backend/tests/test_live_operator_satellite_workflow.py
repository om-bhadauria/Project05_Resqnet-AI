"""Test live operator workflow satellite integration.

Verifies:
1. Satellite flood/water extents returned via /risk/assessments carry rich SatelliteEvidenceMetadata.
2. Incident satellite evidence endpoint /incidents/{id}/satellite-evidence returns structured context and mandatory safety disclaimer.
3. Verification status remains unverified on citizen submissions regardless of satellite evidence.
4. Baseline status distinguishes surface water observation from potential flood change.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


from app.core.models import (
    Base,
    IncidentModel,
    SatelliteFloodExtentModel,
    SatelliteProductModel,
    utc_now,
)
from app.main import create_app
from app.satellite.ingest import ingest_acquisition_to_database
from tests.conftest import settings_for


@pytest.fixture
def test_setup(tmp_path: Path):
    settings = settings_for(tmp_path / "resqnet-test.db")
    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path_storage = Path(tmp_dir)

        # Ingest a real extent using the tested ingestion bridge
        prod_id = f"S1A_IW_GRDH_TEST_{uuid4().hex[:6]}"
        derived_dir = tmp_path_storage / "derived" / prod_id
        derived_dir.mkdir(parents=True, exist_ok=True)
        gj_file = derived_dir / f"{prod_id}_water_polygons.geojson"
        fc_dict = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "id": f"{prod_id}-poly-0001",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [85.90, 20.50],
                                [85.95, 20.50],
                                [85.95, 20.55],
                                [85.90, 20.55],
                                [85.90, 20.50],
                            ]
                        ],
                    },
                    "properties": {"product_id": prod_id},
                }
            ],
            "properties": {"feature_count": 1, "total_area_km2": 18.5},
        }
        gj_file.write_text(json.dumps(fc_dict), encoding="utf-8")

        product = SatelliteProductModel(
            id=f"prod-{uuid4().hex[:12]}",
            organization_id="20000000-0000-4000-8000-000000000001",
            provider="mpc",
            collection="sentinel-1-grd",
            provider_product_id=prod_id,
            mission="Sentinel-1",
            product_type="GRD",
            platform="Sentinel-1A",
            instrument="C-SAR",
            acquired_at=datetime(2026, 11, 23, 0, 12, tzinfo=timezone.utc),
            bbox_west=85.80,
            bbox_south=20.40,
            bbox_east=86.10,
            bbox_north=20.65,
            storage_status="stored",
            storage_size_bytes=1024,
            storage_sha256="c" * 64,
        )

        crop_result = {
            "aoi_bbox": (85.80, 20.40, 86.10, 20.65),
            "acquired_assets": [
                {
                    "name": "vv",
                    "file_path": str(tmp_path_storage / "test_vv.tif"),
                    "size_bytes": 1024,
                    "sha256": "c" * 64,
                }
            ],
        }

        proc_result = {
            "method": "sar_backscatter_water_v0.2",
            "water_pixels": 5000,
            "total_valid_pixels": 60000,
            "water_fraction": 0.083,
            "estimated_water_area_km2": 18.5,
            "evidence_category": "surface_water_observation",
            "geojson": {
                "file_path": str(gj_file),
                "feature_count": 1,
                "total_area_km2": 18.5,
                "sha256": "d" * 64,
                "size_bytes": 500,
            },
        }

        with TestClient(app) as client:
            with app.state.database.session() as session:
                ingest_info = ingest_acquisition_to_database(
                    session=session,
                    product=product,
                    crop_result=crop_result,
                    proc_result=proc_result,
                    storage_root=tmp_path_storage,
                )

            yield client, app, ingest_info


def test_satellite_extents_in_risk_assessments(test_setup):
    client, app, ingest_info = test_setup

    resp = client.get("/api/v1/risk/assessments?bbox=85.80,20.40,86.10,20.65")
    assert resp.status_code == 200
    features = resp.json()["data"]["features"]
    extent_id = ingest_info["extent_id"]

    sat_feat = next((f for f in features if f["id"] == f"risk-satellite-{extent_id[:8]}"), None)
    assert sat_feat is not None
    props = sat_feat["properties"]
    assert props["risk_level"] == "elevated"  # surface water observation is elevated, not uncalibrated high
    assert props["satellite_evidence"] is not None
    sat_ev = props["satellite_evidence"]
    assert sat_ev["evidence_category"] == "surface_water_observation"
    assert sat_ev["baseline_status"] == "baseline_unavailable"
    assert sat_ev["area_km2"] == 18.5
    assert "surface water observation" in props["uncertainty_note"].lower()


def test_incident_satellite_evidence_endpoint(test_setup):
    client, app, ingest_info = test_setup

    # Login demo session to get auth token
    login_resp = client.post("/api/v1/auth/demo-session")
    assert login_resp.status_code == 200
    token = login_resp.json()["data"]["access_token"]
    user_data = login_resp.json()["data"]["user"]
    org_id = user_data["organization_id"]

    # Create an unverified incident inside the polygon (lat 20.52, lon 85.92)
    inc_id = str(uuid4())
    with app.state.database.session() as session:
        inc = IncidentModel(
            id=inc_id,
            organization_id=org_id,
            reporter_user_id=user_data["id"],
            category="flood",
            description="Waterlogging near riverbank",
            location_label="Mahanadi Bank",
            latitude=20.52,
            longitude=85.92,
            observed_at=utc_now(),
            source="citizen_report",
            verification_status="unverified",
            observed_status="active",
            estimated_risk="high",
            is_demo=False,
        )
        session.add(inc)
        session.commit()

    # Query /incidents/{inc_id}/satellite-evidence with auth
    resp = client.get(
        f"/api/v1/incidents/{inc_id}/satellite-evidence",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["incident_id"] == inc_id
    assert data["water_detected"] is True
    assert data["satellite_status"] == "available"
    assert data["evidence_category"] == "surface_water_observation"
    assert "Citizen reports start unverified" in data["disclaimer"]
    assert "Ground validation required" in data["disclaimer"]

    # Verify that incident verification status in DB remained untouched ("unverified")
    with app.state.database.session() as session:
        refreshed_inc = session.get(IncidentModel, inc_id)
        assert refreshed_inc.verification_status == "unverified"
