"""Regression tests for production deployment, auth, RBAC, and CORS contracts."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.auth.security import hash_password
from app.core.config import Settings
from app.core.models import OrganizationModel, UserModel
from app.main import create_app


MAIN_WEB_ORIGIN = "https://resqnet-main-web.vercel.app"
RESCUE_ORIGIN = "https://resqnet-rescue-dashboard.vercel.app"


def _production_settings(db_path: Path) -> Settings:
    return Settings(
        app_name="RESQNET AI API",
        environment="production",
        database_url=f"sqlite:///{db_path.as_posix()}",
        token_secret="test-only-production-contract-secret-0123456789",
        token_ttl_minutes=60,
        cors_origins=(MAIN_WEB_ORIGIN, RESCUE_ORIGIN),
        seed_demo_data=False,
        demo_password="",
        demo_auto_login=False,
        weather_provider="disabled",
        storage_enabled=False,
        storage_root="/tmp/resqnet-storage",
    )


def _create_production_schema(app) -> None:
    from app.core.models import Base

    Base.metadata.create_all(bind=app.state.database.engine)


def test_production_health_cors_auth_and_rbac_contracts(tmp_path: Path) -> None:
    settings = _production_settings(tmp_path / "prod-contract.db")
    app = create_app(settings)
    _create_production_schema(app)

    with app.state.database.transaction() as session:
        org_a = OrganizationModel(name="Agency Alpha", is_demo=False)
        org_b = OrganizationModel(name="Agency Beta", is_demo=False)
        session.add_all([org_a, org_b])
        session.flush()

        session.add_all(
            [
                UserModel(
                    organization_id=org_a.id,
                    email="operator@alpha.test",
                    password_hash=hash_password("AlphaOperator!2026"),
                    role="rescue_operator",
                    is_active=True,
                ),
                UserModel(
                    organization_id=org_a.id,
                    email="citizen@alpha.test",
                    password_hash=hash_password("AlphaCitizen!2026"),
                    role="citizen",
                    is_active=True,
                ),
            ]
        )

    try:
        with TestClient(app) as client:
            # 1. Health probes work in production mode
            live = client.get("/health/live")
            assert live.status_code == 200
            assert live.json()["status"] == "ok"

            api_health = client.get("/api/v1/health")
            assert api_health.status_code == 200
            assert api_health.json()["data"]["mode"] == "production"

            # 2. Demo session endpoint fails closed in production
            demo = client.post("/api/v1/auth/demo-session")
            assert demo.status_code == 403

            # 3. CORS allows exact production Vercel origins and rejects unknown origins
            for origin in (MAIN_WEB_ORIGIN, RESCUE_ORIGIN):
                preflight = client.options(
                    "/api/v1/auth/login",
                    headers={
                        "Origin": origin,
                        "Access-Control-Request-Method": "POST",
                        "Access-Control-Request-Headers": "Content-Type,Authorization",
                    },
                )
                assert preflight.status_code == 200
                assert preflight.headers.get("access-control-allow-origin") == origin

            disallowed = client.options(
                "/api/v1/auth/login",
                headers={
                    "Origin": "https://untrusted.example.com",
                    "Access-Control-Request-Method": "POST",
                },
            )
            assert "access-control-allow-origin" not in disallowed.headers

            # 4. Invalid credentials return 401
            bad_login = client.post(
                "/api/v1/auth/login",
                json={"email": "operator@alpha.test", "password": "WrongPassword123"},
            )
            assert bad_login.status_code == 401

            # 5. Citizen account authenticates but is forbidden (403) on operator review queue
            cit_login = client.post(
                "/api/v1/auth/login",
                json={"email": "citizen@alpha.test", "password": "AlphaCitizen!2026"},
            )
            assert cit_login.status_code == 200
            cit_token = cit_login.json()["data"]["access_token"]
            cit_queue = client.get(
                "/api/v1/incidents/review-queue",
                headers={"Authorization": f"Bearer {cit_token}"},
            )
            assert cit_queue.status_code == 403

            # 6. Operator login matches frontend LoginData contract and unlocks review queue
            op_login = client.post(
                "/api/v1/auth/login",
                json={"email": "operator@alpha.test", "password": "AlphaOperator!2026"},
            )
            assert op_login.status_code == 200
            login_data = op_login.json()["data"]
            assert login_data["token_type"] == "bearer"
            assert login_data["expires_in"] > 0
            assert login_data["user"]["role"] == "rescue_operator"
            assert login_data["user"]["email"] == "operator@alpha.test"

            op_queue = client.get(
                "/api/v1/incidents/review-queue",
                headers={"Authorization": f"Bearer {login_data['access_token']}"},
            )
            assert op_queue.status_code == 200

            # 7. Missing/invalid bearer token returns 401
            unauth_queue = client.get("/api/v1/incidents/review-queue")
            assert unauth_queue.status_code == 401
            bad_token = client.get(
                "/api/v1/incidents/review-queue",
                headers={"Authorization": "Bearer invalid.token.value"},
            )
            assert bad_token.status_code == 401
    finally:
        app.state.database.engine.dispose()


def test_cross_organization_isolation_in_production(tmp_path: Path) -> None:
    settings = _production_settings(tmp_path / "prod-cross-org.db")
    app = create_app(settings)
    _create_production_schema(app)

    with app.state.database.transaction() as session:
        org_a = OrganizationModel(name="Agency Alpha", is_demo=False)
        org_b = OrganizationModel(name="Agency Beta", is_demo=False)
        session.add_all([org_a, org_b])
        session.flush()

        session.add_all(
            [
                UserModel(
                    organization_id=org_a.id,
                    email="citizen@alpha.test",
                    password_hash=hash_password("AlphaCitizen!2026"),
                    role="citizen",
                    is_active=True,
                ),
                UserModel(
                    organization_id=org_a.id,
                    email="operator@alpha.test",
                    password_hash=hash_password("AlphaOperator!2026"),
                    role="rescue_operator",
                    is_active=True,
                ),
                UserModel(
                    organization_id=org_b.id,
                    email="operator@beta.test",
                    password_hash=hash_password("BetaOperator!2026"),
                    role="rescue_operator",
                    is_active=True,
                ),
                UserModel(
                    organization_id=org_b.id,
                    email="verifier@beta.test",
                    password_hash=hash_password("BetaVerifier!2026"),
                    role="verifier",
                    is_active=True,
                ),
            ]
        )

    try:
        with TestClient(app) as client:
            cit_login = client.post(
                "/api/v1/auth/login",
                json={"email": "citizen@alpha.test", "password": "AlphaCitizen!2026"},
            )
            assert cit_login.status_code == 200
            cit_headers = {"Authorization": f"Bearer {cit_login.json()['data']['access_token']}"}

            created = client.post(
                "/api/v1/incidents",
                headers=cit_headers,
                json={
                    "category": "flood",
                    "description": "Rising floodwaters blocking Alpha sector bridge access.",
                    "location_text": "Alpha Sector Bridge",
                    "latitude": 12.9716,
                    "longitude": 77.5946,
                },
            )
            assert created.status_code == 201
            incident_id = created.json()["data"]["id"]

            op_alpha_login = client.post(
                "/api/v1/auth/login",
                json={"email": "operator@alpha.test", "password": "AlphaOperator!2026"},
            )
            assert op_alpha_login.status_code == 200
            alpha_headers = {
                "Authorization": f"Bearer {op_alpha_login.json()['data']['access_token']}"
            }

            alpha_queue = client.get("/api/v1/incidents/review-queue", headers=alpha_headers)
            assert alpha_queue.status_code == 200
            assert [item["id"] for item in alpha_queue.json()["data"]] == [incident_id]

            alpha_timeline = client.get(
                f"/api/v1/incidents/{incident_id}/timeline",
                headers=alpha_headers,
            )
            assert alpha_timeline.status_code == 200

            op_beta_login = client.post(
                "/api/v1/auth/login",
                json={"email": "operator@beta.test", "password": "BetaOperator!2026"},
            )
            assert op_beta_login.status_code == 200
            beta_op_headers = {
                "Authorization": f"Bearer {op_beta_login.json()['data']['access_token']}"
            }

            beta_queue = client.get("/api/v1/incidents/review-queue", headers=beta_op_headers)
            assert beta_queue.status_code == 200
            assert beta_queue.json()["data"] == []

            beta_timeline = client.get(
                f"/api/v1/incidents/{incident_id}/timeline",
                headers=beta_op_headers,
            )
            assert beta_timeline.status_code == 404

            beta_status = client.patch(
                f"/api/v1/incidents/{incident_id}/observed-status",
                headers=beta_op_headers,
                json={"status": "triaged", "reason": "Cross-organization isolation check"},
            )
            assert beta_status.status_code == 404

            ver_beta_login = client.post(
                "/api/v1/auth/login",
                json={"email": "verifier@beta.test", "password": "BetaVerifier!2026"},
            )
            assert ver_beta_login.status_code == 200
            beta_ver_headers = {
                "Authorization": f"Bearer {ver_beta_login.json()['data']['access_token']}"
            }

            beta_verify = client.post(
                f"/api/v1/incidents/{incident_id}/verification",
                headers=beta_ver_headers,
                json={"status": "under_review", "reason": "Cross-organization isolation check"},
            )
            assert beta_verify.status_code == 404
    finally:
        app.state.database.engine.dispose()


def test_production_startup_registers_providers_and_allows_operator_refresh(
    tmp_path: Path,
) -> None:
    import json

    from app.ingestion.errors import ProviderFetchError
    from app.ingestion.providers.eonet import EonetAdapter
    from app.ingestion.providers.gdacs import GdacsAdapter
    from app.ingestion.providers.usgs import UsgsAdapter
    from app.ingestion.registry import PROVIDER_IDS
    from app.ingestion.service import IngestionService
    from app.sources.schemas import SourceErrorCategory
    from tests.phase1b_support import (
        FakeHttpClient,
        eonet_document,
        eonet_event,
        http_response,
        usgs_collection,
        usgs_feature,
    )

    gdacs_url = "https://provider.test/gdacs"
    eonet_url = "https://provider.test/eonet"
    usgs_url = "https://provider.test/usgs"

    settings = _production_settings(tmp_path / "prod-refresh.db")
    app = create_app(settings)
    _create_production_schema(app)

    with app.state.database.transaction() as session:
        org = OrganizationModel(name="RESQNET Response Organization", is_demo=False)
        session.add(org)
        session.flush()
        session.add_all(
            [
                UserModel(
                    organization_id=org.id,
                    email="operator@resqnet.test",
                    password_hash=hash_password("ProdOperator!2026"),
                    role="rescue_operator",
                    is_active=True,
                ),
                UserModel(
                    organization_id=org.id,
                    email="citizen@resqnet.test",
                    password_hash=hash_password("ProdCitizen!2026"),
                    role="citizen",
                    is_active=True,
                ),
            ]
        )

    fake_http = FakeHttpClient(
        {
            gdacs_url: ProviderFetchError(
                SourceErrorCategory.timeout, "simulated upstream timeout"
            ),
            eonet_url: http_response(eonet_document([eonet_event()]), url=eonet_url),
            usgs_url: http_response(usgs_collection([usgs_feature()]), url=usgs_url),
        }
    )

    try:
        with TestClient(app) as client:
            # Startup registered all 3 provider metadata rows with honest null telemetry.
            sources = client.get("/api/v1/sources?limit=50")
            assert sources.status_code == 200
            rows = sources.json()["data"]
            assert {row["id"] for row in rows} == set(PROVIDER_IDS)
            for row in rows:
                assert row["enabled"] is True
                assert row["last_successful_ingestion_at"] is None
                assert row["last_ingestion_attempted_at"] is None
                assert row["last_error_category"] is None
                assert row["freshness"] == "unknown"

            # Swap ingestion factory for offline execution (no live external calls).
            app.state.refresh_service._ingestion_factory = lambda: IngestionService(
                app.state.database,
                adapters=(
                    GdacsAdapter(feed_url=gdacs_url),
                    EonetAdapter(feed_url=eonet_url),
                    UsgsAdapter(feed_url=usgs_url),
                ),
                http_client=fake_http,
            )

            # Anonymous and citizen callers cannot view refresh controls or trigger refresh.
            assert client.post("/api/v1/ingestion/refresh").status_code == 401
            citizen_login = client.post(
                "/api/v1/auth/login",
                json={"email": "citizen@resqnet.test", "password": "ProdCitizen!2026"},
            )
            citizen_headers = {
                "Authorization": f"Bearer {citizen_login.json()['data']['access_token']}"
            }
            assert (
                client.post("/api/v1/ingestion/refresh", headers=citizen_headers).status_code
                == 403
            )

            # Authorized operator can inspect status, start refresh (202), and poll result.
            op_login = client.post(
                "/api/v1/auth/login",
                json={"email": "operator@resqnet.test", "password": "ProdOperator!2026"},
            )
            assert op_login.status_code == 200
            op_headers = {
                "Authorization": f"Bearer {op_login.json()['data']['access_token']}"
            }

            status_resp = client.get(
                "/api/v1/ingestion/refresh/status", headers=op_headers
            )
            assert status_resp.status_code == 200
            assert status_resp.json()["data"]["allowed_providers"] == list(PROVIDER_IDS)

            trigger = client.post(
                "/api/v1/ingestion/refresh", json={}, headers=op_headers
            )
            assert trigger.status_code == 202
            job_id = trigger.json()["data"]["id"]

            # Wait briefly for the background thread pool executor to complete.
            app.state.refresh_service._executor.shutdown(wait=True)

            polled = client.get(
                f"/api/v1/ingestion/refresh/{job_id}", headers=op_headers
            )
            assert polled.status_code == 200
            job = polled.json()["data"]
            assert job["status"] == "partial"
            by_provider = {p["provider_id"]: p for p in job["providers"]}
            assert by_provider["gdacs"]["status"] == "failed"
            assert by_provider["eonet"]["status"] == "succeeded"
            assert by_provider["usgs"]["status"] == "succeeded"
            assert "http://" not in json.dumps(job)
    finally:
        app.state.database.engine.dispose()
