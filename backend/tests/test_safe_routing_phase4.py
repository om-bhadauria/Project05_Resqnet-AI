from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient
import httpx
import pytest

from app.api.routes.routing import get_routing_now, get_routing_provider
from app.auth.security import hash_password
from app.core.models import (
    Base,
    FloodRiskAssessmentModel,
    OrganizationModel,
    RescueTaskModel,
    RescueTeamModel,
    UserModel,
)
from app.main import create_app
from app.routing.providers import (
    OpenRouteServiceProvider,
    OsrmRoutingProvider,
    ProviderRouteOption,
    ProviderRouteStep,
    ProviderRoutingResult,
    RoutingConfigurationError,
    RoutingMalformedResponseError,
    RoutingNoRouteFoundError,
    RoutingProviderUnavailableError,
    RoutingRateLimitError,
    RoutingTimeoutError,
)
from app.routing.schemas import RoutingProviderStatus, RouteWaypoint, TravelMode
from tests.conftest import DEMO_PASSWORD, settings_for


SECOND_ORG_ID = "91000000-0000-4000-8000-000000000009"
VERIFIED_INCIDENT_ID = "10000000-0000-4000-8000-000000000001"


class ControlledTestRoutingProvider:
    """Explicit controlled test double for deterministic Phase 4 tests."""

    name = "controlled_test_double"
    supports_avoidance = True

    def __init__(
        self,
        routes: list[ProviderRouteOption],
        *,
        supports_avoidance: bool = True,
    ) -> None:
        self._routes = routes
        self.supports_avoidance = supports_avoidance
        self.last_avoid_polygons = None

    def status_summary(self) -> RoutingProviderStatus:
        return RoutingProviderStatus(
            provider=self.name,
            configured=True,
            status="ready",
            attribution="Controlled Test Double (non-production)",
            license="Test Fixture",
            supports_alternatives=True,
            supports_avoidance=self.supports_avoidance,
            supported_travel_modes=["driving", "heavy_rescue", "walking", "cycling"],
            limitations=["Controlled test double only; not a live road server."],
            note="Controlled test double active for local verification.",
        )

    def calculate_routes(
        self,
        *,
        points: list[RouteWaypoint],
        travel_mode: TravelMode,
        alternatives: bool,
        avoid_polygons: dict | None,
    ) -> ProviderRoutingResult:
        self.last_avoid_polygons = avoid_polygons
        selected = self._routes if alternatives else self._routes[:1]
        enforced = bool(avoid_polygons) and self.supports_avoidance
        return ProviderRoutingResult(
            provider=self.name,
            provider_status="test_double",
            attribution="Controlled Test Double (non-production)",
            routes=selected,
            avoidance_enforced=enforced,
            avoidance_note=(
                "Avoidance polygons applied by test double."
                if enforced
                else ("Avoidance unsupported by provider." if avoid_polygons else None)
            ),
        )


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['data']['access_token']}"}


def _seed_second_org(client: TestClient, password: str) -> dict[str, str]:
    with client.app.state.database.transaction() as session:
        session.add(
            OrganizationModel(
                id=SECOND_ORG_ID, name="Other Routing Authority", is_demo=False
            )
        )
        session.flush()
        session.add(
            UserModel(
                id="91000000-0000-4000-8000-000000000091",
                organization_id=SECOND_ORG_ID,
                email="routing-other@second.resqnet.local",
                password_hash=hash_password(password),
                role="rescue_operator",
                is_active=True,
            )
        )
    return _login(client, "routing-other@second.resqnet.local", password)


def test_unconfigured_provider_reports_readiness_honestly_and_fails_closed(
    client: TestClient,
) -> None:
    status_res = client.get("/api/v1/routing/provider")
    assert status_res.status_code == 200
    status_data = status_res.json()["data"]
    assert status_data["provider"] == "disabled"
    assert status_data["configured"] is False
    assert status_data["status"] == "unconfigured"

    calc_res = client.post(
        "/api/v1/routing/calculate",
        json={
            "origin": {"latitude": 12.9782, "longitude": 77.6071, "label": "Start"},
            "destination": {"latitude": 12.9716, "longitude": 77.5946, "label": "End"},
            "travel_mode": "driving",
        },
    )
    assert calc_res.status_code == 503
    assert calc_res.json()["error"]["code"] == "routing_not_configured"


def test_osrm_and_ors_adapters_error_handling_and_normalization() -> None:
    points = [
        RouteWaypoint(latitude=12.9782, longitude=77.6071),
        RouteWaypoint(latitude=12.9716, longitude=77.5946),
    ]

    # 1. OSRM valid GeoJSON response
    osrm_payload = {
        "code": "Ok",
        "routes": [
            {
                "distance": 2400.0,
                "duration": 360.0,
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[77.6071, 12.9782], [77.5946, 12.9716]],
                },
                "legs": [
                    {
                        "steps": [
                            {
                                "name": "River Road",
                                "distance": 2400.0,
                                "duration": 360.0,
                                "geometry": {
                                    "type": "LineString",
                                    "coordinates": [[77.6071, 12.9782], [77.5946, 12.9716]],
                                },
                            }
                        ]
                    }
                ],
            }
        ],
    }
    osrm = OsrmRoutingProvider(
        base_url="https://osrm.example.test",
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json=osrm_payload)
            )
        ),
    )
    res_osrm = osrm.calculate_routes(
        points=points,
        travel_mode="driving",
        alternatives=True,
        avoid_polygons={"type": "MultiPolygon", "coordinates": []},
    )
    assert res_osrm.provider == "osrm"
    assert res_osrm.avoidance_enforced is False
    assert len(res_osrm.routes) == 1
    assert res_osrm.routes[0].steps[0].road_name == "River Road"

    # 2. Timeout / 429 / 503 / Malformed / Empty routes
    def _raise_timeout(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=req)

    with pytest.raises(RoutingTimeoutError):
        OsrmRoutingProvider(
            base_url="https://osrm.example.test",
            client=httpx.Client(transport=httpx.MockTransport(_raise_timeout)),
        ).calculate_routes(
            points=points, travel_mode="driving", alternatives=False, avoid_polygons=None
        )

    with pytest.raises(RoutingRateLimitError):
        OsrmRoutingProvider(
            base_url="https://osrm.example.test",
            client=httpx.Client(
                transport=httpx.MockTransport(
                    lambda req: httpx.Response(429, headers={"Retry-After": "15"})
                )
            ),
        ).calculate_routes(
            points=points, travel_mode="driving", alternatives=False, avoid_polygons=None
        )

    with pytest.raises(RoutingProviderUnavailableError):
        OsrmRoutingProvider(
            base_url="https://osrm.example.test",
            client=httpx.Client(
                transport=httpx.MockTransport(lambda req: httpx.Response(503))
            ),
        ).calculate_routes(
            points=points, travel_mode="driving", alternatives=False, avoid_polygons=None
        )

    with pytest.raises(RoutingMalformedResponseError):
        OsrmRoutingProvider(
            base_url="https://osrm.example.test",
            client=httpx.Client(
                transport=httpx.MockTransport(
                    lambda req: httpx.Response(200, content=b"not-json")
                )
            ),
        ).calculate_routes(
            points=points, travel_mode="driving", alternatives=False, avoid_polygons=None
        )

    with pytest.raises(RoutingNoRouteFoundError):
        OsrmRoutingProvider(
            base_url="https://osrm.example.test",
            client=httpx.Client(
                transport=httpx.MockTransport(
                    lambda req: httpx.Response(200, json={"routes": []})
                )
            ),
        ).calculate_routes(
            points=points, travel_mode="driving", alternatives=False, avoid_polygons=None
        )

    # 3. OpenRouteService valid GeoJSON + avoid_polygons + auth failure
    ors_payload = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[77.6071, 12.9782], [77.602, 12.976], [77.5946, 12.9716]],
                },
                "properties": {
                    "summary": {"distance": 2100.0, "duration": 290.0},
                    "segments": [
                        {
                            "steps": [
                                {
                                    "name": "Bypass Avenue",
                                    "distance": 2100.0,
                                    "duration": 290.0,
                                    "way_points": [0, 2],
                                }
                            ]
                        }
                    ],
                },
            }
        ],
    }
    captured_body: dict = {}

    def _ors_handler(req: httpx.Request) -> httpx.Response:
        nonlocal captured_body
        captured_body = json.loads(req.content.decode("utf-8"))
        return httpx.Response(200, json=ors_payload)

    ors = OpenRouteServiceProvider(
        base_url="https://api.openrouteservice.org",
        api_key="test-key-never-logged",
        client=httpx.Client(transport=httpx.MockTransport(_ors_handler)),
    )
    res_ors = ors.calculate_routes(
        points=points,
        travel_mode="heavy_rescue",
        alternatives=True,
        avoid_polygons={"type": "MultiPolygon", "coordinates": [[[[77.5, 12.9], [77.51, 12.9], [77.51, 12.91], [77.5, 12.91], [77.5, 12.9]]]]},
    )
    assert res_ors.avoidance_enforced is True
    assert "avoid_polygons" in captured_body.get("options", {})

    with pytest.raises(RoutingConfigurationError):
        OpenRouteServiceProvider(
            base_url="https://api.openrouteservice.org",
            api_key="bad",
            client=httpx.Client(
                transport=httpx.MockTransport(lambda req: httpx.Response(403))
            ),
        ).calculate_routes(
            points=points, travel_mode="driving", alternatives=False, avoid_polygons=None
        )


def test_coordinate_and_waypoint_validation(client: TestClient) -> None:
    provider = ControlledTestRoutingProvider(
        [
            ProviderRouteOption(
                geometry_coordinates=[[77.60, 12.97], [77.61, 12.98]],
                distance_meters=1500.0,
                duration_seconds=200.0,
            )
        ]
    )
    client.app.dependency_overrides[get_routing_provider] = lambda: provider
    try:
        bad_lat = client.post(
            "/api/v1/routing/calculate",
            json={
                "origin": {"latitude": 99.0, "longitude": 77.6},
                "destination": {"latitude": 12.97, "longitude": 77.59},
            },
        )
        assert bad_lat.status_code == 422

        dup_stop = client.post(
            "/api/v1/routing/calculate",
            json={
                "origin": {"latitude": 12.97, "longitude": 77.59},
                "destination": {"latitude": 12.97, "longitude": 77.59},
            },
        )
        assert dup_stop.status_code == 422
    finally:
        client.app.dependency_overrides.clear()


def test_alternative_comparison_closure_blocking_flood_zones_stale_and_insufficient_data(
    client: TestClient,
    demo_password: str,
) -> None:
    verifier = _login(client, "verifier@demo.resqnet.local", demo_password)
    operator = _login(client, "operator@demo.resqnet.local", demo_password)
    fixed_now = datetime(2026, 10, 27, 8, 0, tzinfo=timezone.utc)

    # 1. Missing hazard coverage -> insufficient_data (outside seeded coordinates, e.g. offshore / unmapped 0.0..0.05)
    single_clear_coords = ProviderRouteOption(
        geometry_coordinates=[[40.000, 10.000], [40.020, 10.020]],
        distance_meters=3100.0,
        duration_seconds=300.0,
        steps=[
            ProviderRouteStep(
                road_name="Remote Highway",
                distance_meters=3100.0,
                duration_seconds=300.0,
                coordinates=[[40.000, 10.000], [40.020, 10.020]],
            )
        ],
    )
    client.app.dependency_overrides[get_routing_provider] = lambda: ControlledTestRoutingProvider(
        [single_clear_coords]
    )
    client.app.dependency_overrides[get_routing_now] = lambda: fixed_now

    insufficient_res = client.post(
        "/api/v1/routing/calculate",
        json={
            "origin": {"latitude": 10.000, "longitude": 40.000},
            "destination": {"latitude": 10.020, "longitude": 40.020},
        },
    )
    assert insufficient_res.status_code == 200
    ins_data = insufficient_res.json()["data"]
    assert ins_data["overall_classification"] == "insufficient_data"
    assert ins_data["alternative_count"] == 1
    assert "no alternative route" in ins_data["alternatives_note"].lower()
    assert "NOT a guarantee" in ins_data["safety_disclaimer"]

    # 2. Seed a verified closure across Route A (shorter) and a Flood Intelligence zone,
    # while Route B avoids both -> verifies safety-over-distance ranking & avoidance reporting!
    closure_res = client.post(
        "/api/v1/routing/closures",
        headers=operator,
        json={
            "title": "Main Bridge Submersion",
            "closure_type": "bridge_out",
            "severity": "high",
            "latitude": 12.9750,
            "longitude": 77.6000,
            "radius_meters": 150.0,
            "reason": "Field scout reported impassable bridge deck.",
            "is_demo": True,
        },
    )
    assert closure_res.status_code == 201
    closure_id = closure_res.json()["data"]["id"]
    # Unverified initially -> operator cannot force verified, verifier confirms it
    assert (
        client.patch(
            f"/api/v1/routing/closures/{closure_id}/verification",
            headers=operator,
            json={"verification_status": "verified", "reason": "Unauthorized self-verify."},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/routing/closures/{closure_id}/verification",
            headers=verifier,
            json={"verification_status": "verified", "reason": "Verifier corroborated bridge closure."},
        ).status_code
        == 200
    )

    # Also add an unverified reported obstruction near Route C corridor
    client.post(
        "/api/v1/routing/closures",
        headers=operator,
        json={
            "title": "Unconfirmed Tree Fallen Near South Ring Rd",
            "closure_type": "debris",
            "severity": "moderate",
            "latitude": 12.9480,
            "longitude": 77.6000,
            "radius_meters": 120.0,
            "reason": "Citizen phone tip unverified.",
            "is_demo": True,
        },
    )

    # Add Flood Intelligence monitoring zone (predicted only!) across Route C too
    with client.app.state.database.transaction() as session:
        session.add(
            FloodRiskAssessmentModel(
                id="f0000000-0000-4000-8000-000000000044",
                area_key="phase4-corridor",
                area_name="Predicted Flood Zone South",
                latitude=12.9480,
                longitude=77.6120,
                geometry={
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [77.608, 12.945],
                            [77.616, 12.945],
                            [77.616, 12.951],
                            [77.608, 12.951],
                            [77.608, 12.945],
                        ]
                    ],
                },
                geometry_kind="monitoring_cell",
                is_extent_polygon=False,
                risk_level="high",
                risk_score=0.72,
                confidence_score=0.70,
                confidence_level="medium",
                observation_at=fixed_now - timedelta(hours=1),
                calculated_at=fixed_now - timedelta(minutes=30),
                freshness="current",
                method_version="flood-heuristic-v1.0",
                source_identifiers=["open_meteo"],
                weather_inputs={"status": "available", "freshness": "current", "provider": "open_meteo"},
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
                limitations=[],
                explanation="Test flood zone.",
                alert_threshold_status="high_threshold_crossed",
                is_demo=True,
            )
        )

    route_short_blocked = ProviderRouteOption(
        geometry_coordinates=[[77.575, 12.975], [77.600, 12.975], [77.625, 12.975]],
        distance_meters=2000.0,
        duration_seconds=240.0,
        steps=[
            ProviderRouteStep(
                road_name="Main Bridge Approach",
                distance_meters=2000.0,
                duration_seconds=240.0,
                coordinates=[[77.575, 12.975], [77.600, 12.975], [77.625, 12.975]],
            )
        ],
    )
    route_longer_clear = ProviderRouteOption(
        geometry_coordinates=[[77.575, 12.975], [77.575, 13.005], [77.625, 13.005], [77.625, 12.975]],
        distance_meters=4200.0,
        duration_seconds=420.0,
        steps=[
            ProviderRouteStep(
                road_name="North Ridge Bypass",
                distance_meters=4200.0,
                duration_seconds=420.0,
                coordinates=[[77.575, 12.975], [77.575, 13.005], [77.625, 13.005], [77.625, 12.975]],
            )
        ],
    )
    route_predicted_and_reported = ProviderRouteOption(
        geometry_coordinates=[[77.575, 12.975], [77.600, 12.948], [77.612, 12.948], [77.625, 12.975]],
        distance_meters=3500.0,
        duration_seconds=380.0,
        steps=[
            ProviderRouteStep(
                road_name="South Lowland Rd",
                distance_meters=3500.0,
                duration_seconds=380.0,
                coordinates=[[77.575, 12.975], [77.600, 12.948], [77.612, 12.948], [77.625, 12.975]],
            )
        ],
    )

    test_provider = ControlledTestRoutingProvider(
        [route_short_blocked, route_longer_clear, route_predicted_and_reported],
        supports_avoidance=False,
    )
    client.app.dependency_overrides[get_routing_provider] = lambda: test_provider

    comp_res = client.post(
        "/api/v1/routing/calculate",
        headers=operator,
        json={
            "origin": {"latitude": 12.975, "longitude": 77.575},
            "destination": {"latitude": 12.975, "longitude": 77.625},
            "avoid_verified_closures": True,
        },
    )
    assert comp_res.status_code == 200
    comp = comp_res.json()["data"]
    assert comp["alternative_count"] == 3
    assert comp["avoidance_requested"] is True
    assert comp["avoidance_enforced"] is False  # honest disclosure when provider cannot avoid polygons
    assert comp["recommended_route_index"] == 1  # bypass selected, NOT shortest blocked route 0!
    assert comp["routes"][0]["classification"] == "blocked_or_confirmed_affected"
    assert comp["routes"][1]["classification"] == "lower_observed_risk"
    assert comp["routes"][2]["reported_obstruction_segments"] >= 1
    assert comp["routes"][2]["predicted_flood_segments"] >= 1
    # Route C with only predicted/reported hazards is high_risk, NOT classified blocked_or_confirmed_affected!
    assert comp["routes"][2]["classification"] == "high_risk"

    # 3. Stale hazard check (+48 hours forward): stale sources disclosed & confidence reduced
    stale_now = fixed_now + timedelta(hours=48)
    client.app.dependency_overrides[get_routing_now] = lambda: stale_now
    stale_res = client.post(
        "/api/v1/routing/calculate",
        headers=operator,
        json={
            "origin": {"latitude": 12.975, "longitude": 77.575},
            "destination": {"latitude": 12.975, "longitude": 77.625},
        },
    )
    assert stale_res.status_code == 200
    stale_data = stale_res.json()["data"]
    assert any(rec["freshness"] == "stale" for rec in stale_data["source_freshness"])
    client.app.dependency_overrides.clear()


def test_security_idor_sensitive_destinations_and_rate_limiting(
    client: TestClient,
    demo_password: str,
) -> None:
    operator = _login(client, "operator@demo.resqnet.local", demo_password)
    citizen = _login(client, "citizen@demo.resqnet.local", demo_password)
    other_org = _seed_second_org(client, demo_password)

    # Create a rescue team with base coordinates and linked task
    team = client.post(
        "/api/v1/rescue-teams",
        headers=operator,
        json={
            "name": "Route-Unit-01",
            "capability": "Water rescue",
            "latitude": 12.978,
            "longitude": 77.606,
            "is_demo": True,
            "reason": "Seeded base coords for Phase 4 routing test.",
        },
    ).json()["data"]
    task = client.post(
        "/api/v1/rescue-tasks",
        headers=operator,
        json={
            "incident_id": VERIFIED_INCIDENT_ID,
            "title": "Route-linked coordination task",
            "priority": "high",
            "initial_status": "pending",
            "team_id": team["id"],
            "reason": "Verify route assessment links cleanly without dispatching.",
        },
    ).json()["data"]

    provider = ControlledTestRoutingProvider(
        [
            ProviderRouteOption(
                geometry_coordinates=[[77.606, 12.978], [77.5946, 12.9716]],
                distance_meters=1700.0,
                duration_seconds=210.0,
            )
        ]
    )
    client.app.dependency_overrides[get_routing_provider] = lambda: provider
    try:
        # Unauthenticated or citizen user cannot query routes using rescue_task_id or team_id
        for unauth_headers in ({}, citizen):
            forbidden = client.post(
                "/api/v1/routing/calculate",
                headers=unauth_headers,
                json={"rescue_task_id": task["id"]},
            )
            assert forbidden.status_code == 403

        # Unauthenticated cannot read assessment history
        assert client.get("/api/v1/routing/assessments").status_code == 401

        # Public closures endpoint never leaks unverified citizen/operator reports
        client.post(
            "/api/v1/routing/closures",
            headers=operator,
            json={
                "title": "Private Unverified Tip",
                "latitude": 12.97,
                "longitude": 77.59,
                "reason": "Unverified tip.",
                "is_demo": True,
            },
        )
        public_closures = client.get("/api/v1/routing/closures").json()["data"]
        assert all(c["verification_status"] in {"verified", "corroborated"} for c in public_closures)

        # Operator plans advisory route for rescue task (and task status remains 'assigned', never auto-dispatched!)
        task_route = client.post(
            "/api/v1/routing/calculate",
            headers=operator,
            json={"rescue_task_id": task["id"], "travel_mode": "heavy_rescue"},
        )
        assert task_route.status_code == 200
        assessment_id = task_route.json()["data"]["assessment_id"]
        assert assessment_id is not None

        task_after = client.get(f"/api/v1/rescue-tasks/{task['id']}", headers=operator).json()["data"]
        assert task_after["status"] == "assigned"

        # Cross-org IDOR returns 404
        assert (
            client.get(
                f"/api/v1/routing/assessments/{assessment_id}", headers=other_org
            ).status_code
            == 404
        )
        assert (
            client.post(
                "/api/v1/routing/calculate",
                headers=other_org,
                json={"rescue_task_id": task["id"]},
            ).status_code
            == 404
        )
    finally:
        client.app.dependency_overrides.clear()


def test_routing_rate_limit_enforced_with_retry_after(tmp_path: Path) -> None:
    db_file = tmp_path / "routing-ratelimit.db"
    base_settings = settings_for(db_file)
    app_settings = type(base_settings)(
        **{
            **base_settings.__dict__,
            "rate_limit_enabled": True,
            "rate_limit_routing_requests": 2,
        }
    )
    app = create_app(app_settings)
    Base.metadata.create_all(app.state.database.engine)
    provider = ControlledTestRoutingProvider(
        [
            ProviderRouteOption(
                geometry_coordinates=[[77.60, 12.97], [77.61, 12.98]],
                distance_meters=1200.0,
                duration_seconds=120.0,
            )
        ]
    )
    app.dependency_overrides[get_routing_provider] = lambda: provider
    body = {
        "origin": {"latitude": 12.97, "longitude": 77.60},
        "destination": {"latitude": 12.98, "longitude": 77.61},
        "persist_assessment": False,
    }
    with TestClient(app) as rl_client:
        assert rl_client.post("/api/v1/routing/calculate", json=body).status_code == 200
        assert rl_client.post("/api/v1/routing/calculate", json=body).status_code == 200
        blocked = rl_client.post("/api/v1/routing/calculate", json=body)
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "routing_rate_limited" or blocked.json()["error"]["code"] == "rate_limited"
        assert "Retry-After" in blocked.headers


def test_alembic_phase4_migration_upgrade_and_downgrade_roundtrip(tmp_path: Path) -> None:
    db_file = tmp_path / "alembic-phase4-roundtrip.db"
    env = dict(os.environ)
    env["DATABASE_URL"] = "sqlite:///" + db_file.as_posix()
    backend_dir = Path(__file__).resolve().parents[1]

    up = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert up.returncode == 0
    down = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "20261206_0013"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert down.returncode == 0
    re_up = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert re_up.returncode == 0
