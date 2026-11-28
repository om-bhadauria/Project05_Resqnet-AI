"""Tests for Phase 3 PostgreSQL & PostGIS Spatial Infrastructure Readiness.

Validates:
1. Dual-database spatial compatibility (SQLite portable vs PostgreSQL/PostGIS).
2. Spatial query expression building for bounding box (including antimeridian crossing).
3. SQL compilation of PostGIS queries against PostgreSQL dialect without requiring native PostGIS binary.
4. Idempotent PostGIS DDL generation (CREATE EXTENSION, functional GiST indexes).
5. Safe handling and fallback when PostGIS is unavailable.
6. Environment-gated live PostGIS integration tests (skipped cleanly when live PostGIS DB is not configured).
7. db_check utility integration with spatial_backend reporting.
"""

from __future__ import annotations

import os
from pathlib import Path
import pytest
from sqlalchemy import Column, Float, Integer, String, create_engine, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from app.core.db_check import check_database
from app.core.models import Base as AppBase, IncidentModel
from app.core.spatial import (
    apply_postgis_ddl_if_supported,
    build_bounding_box_filter,
    build_distance_dwithin_filter,
    build_point_in_geometry_filter,
    get_postgis_ddl,
    get_spatial_backend,
    is_postgis_available,
)
from app.incidents.repository import SqlAlchemyIncidentRepository

Base = declarative_base()


class SpatialTestRecord(Base):
    __tablename__ = "spatial_test_records"
    id = Column(Integer, primary_key=True)
    name = Column(String(50))
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)


@pytest.fixture
def sqlite_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    try:
        # Seed test points
        # 1: Bengaluru (12.97, 77.59)
        # 2: London (51.50, -0.12)
        # 3: Suva, Fiji (-18.14, 178.44) - Near antimeridian
        # 4: Apia, Samoa (-13.83, -171.77) - Across antimeridian
        session.add_all([
            SpatialTestRecord(id=1, name="Bengaluru", latitude=12.97, longitude=77.59),
            SpatialTestRecord(id=2, name="London", latitude=51.50, longitude=-0.12),
            SpatialTestRecord(id=3, name="Fiji", latitude=-18.14, longitude=178.44),
            SpatialTestRecord(id=4, name="Samoa", latitude=-13.83, longitude=-171.77),
        ])
        session.commit()
        yield session
    finally:
        session.close()


def test_sqlite_spatial_backend_detection(sqlite_session: Session):
    assert get_spatial_backend("sqlite:///:memory:") == "sqlite"
    assert get_spatial_backend(sqlite_session) == "sqlite"
    assert is_postgis_available(sqlite_session) is False


def test_sqlite_bounding_box_standard(sqlite_session: Session):
    # Filter around South Asia: [60, 5, 90, 30] -> matches Bengaluru only
    bbox_filter = build_bounding_box_filter(
        60.0, 5.0, 90.0, 30.0,
        lat_col=SpatialTestRecord.latitude,
        lon_col=SpatialTestRecord.longitude,
        use_postgis=False,
    )
    stmt = select(SpatialTestRecord).where(bbox_filter)
    results = sqlite_session.scalars(stmt).all()
    assert len(results) == 1
    assert results[0].name == "Bengaluru"


def test_sqlite_bounding_box_antimeridian(sqlite_session: Session):
    # Bounding box crossing antimeridian: min_lon=170, max_lon=-160, lat between -25 and 0
    # Spans longitude 170..180 and -180..-160
    # Matches Fiji (178.44) and Samoa (-171.77)
    bbox_filter = build_bounding_box_filter(
        170.0, -25.0, -160.0, 0.0,
        lat_col=SpatialTestRecord.latitude,
        lon_col=SpatialTestRecord.longitude,
        use_postgis=False,
    )
    stmt = select(SpatialTestRecord).where(bbox_filter).order_by(SpatialTestRecord.id)
    results = sqlite_session.scalars(stmt).all()
    assert len(results) == 2
    names = {r.name for r in results}
    assert names == {"Fiji", "Samoa"}


def test_postgis_bounding_box_sql_compilation():
    # Verify PostGIS SQL dialect compilation produces ST_Intersects and ST_MakeEnvelope
    pg_dialect = postgresql.dialect()

    # 1. Standard bounding box
    bbox_filter = build_bounding_box_filter(
        60.0, 5.0, 90.0, 30.0,
        lat_col=SpatialTestRecord.latitude,
        lon_col=SpatialTestRecord.longitude,
        use_postgis=True,
    )
    stmt = select(SpatialTestRecord).where(bbox_filter)
    sql_text = str(stmt.compile(dialect=pg_dialect))

    assert "ST_Intersects" in sql_text
    assert "ST_MakeEnvelope" in sql_text
    assert "ST_SetSRID" in sql_text
    assert "ST_MakePoint" in sql_text

    # 2. Antimeridian crossing bounding box
    antimeridian_filter = build_bounding_box_filter(
        170.0, -25.0, -160.0, 0.0,
        lat_col=SpatialTestRecord.latitude,
        lon_col=SpatialTestRecord.longitude,
        use_postgis=True,
    )
    stmt_anti = select(SpatialTestRecord).where(antimeridian_filter)
    sql_anti = str(stmt_anti.compile(dialect=pg_dialect))

    # Must contain OR separating the two ST_Intersects envelopes
    assert "ST_Intersects" in sql_anti
    assert " OR " in sql_anti
    assert "ST_MakeEnvelope" in sql_anti


def test_postgis_point_in_geometry_sql_compilation():
    pg_dialect = postgresql.dialect()
    geom_col = SpatialTestRecord.name  # Dummy column standing in for geometry
    pt_filter = build_point_in_geometry_filter(77.59, 12.97, geom_col, use_postgis=True)
    stmt = select(SpatialTestRecord).where(pt_filter)
    sql_text = str(stmt.compile(dialect=pg_dialect))

    assert "ST_Intersects" in sql_text
    assert "ST_SetSRID" in sql_text
    assert "ST_MakePoint" in sql_text


def test_postgis_distance_sql_compilation():
    pg_dialect = postgresql.dialect()
    dist_filter = build_distance_dwithin_filter(
        SpatialTestRecord.latitude,
        SpatialTestRecord.longitude,
        target_lat=12.97,
        target_lon=77.59,
        distance_meters=5000.0,
        use_postgis=True,
    )
    stmt = select(SpatialTestRecord).where(dist_filter)
    sql_text = str(stmt.compile(dialect=pg_dialect))

    assert "ST_DWithin" in sql_text
    assert "geography" in sql_text


def test_postgis_ddl_statements():
    ddl = get_postgis_ddl()
    assert len(ddl) >= 3
    assert any("CREATE EXTENSION IF NOT EXISTS postgis" in s for s in ddl)
    assert any("USING GIST" in s and "disaster_events" in s for s in ddl)
    assert any("USING GIST" in s and "incidents" in s for s in ddl)


def test_apply_postgis_ddl_sqlite_safe_fallback():
    engine = create_engine("sqlite:///:memory:")
    summary = apply_postgis_ddl_if_supported(engine)
    assert summary["applied"] is False
    assert "sqlite" in summary["error"]


def test_db_check_reports_spatial_backend():
    res = check_database("sqlite:///:memory:")
    assert "spatial_backend" in res
    assert res["spatial_backend"] == "sqlite"
    assert res["postgis_available"] is False


def test_incident_repository_bounding_box_sqlite():
    from datetime import datetime, timezone
    import uuid

    engine = create_engine("sqlite:///:memory:")
    AppBase.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    try:
        now = datetime.now(timezone.utc)
        session.add_all([
            IncidentModel(
                id=str(uuid.uuid4()),
                organization_id="org-south-asia",
                category="flood",
                description="Bengaluru urban waterlogging",
                location_label="Bengaluru",
                latitude=12.97,
                longitude=77.59,
                observed_at=now,
                source="citizen_report",
                is_demo=False,
            ),
            IncidentModel(
                id=str(uuid.uuid4()),
                organization_id="org-pacific",
                category="flood",
                description="Fiji cyclone damage",
                location_label="Suva, Fiji",
                latitude=-18.14,
                longitude=178.44,
                observed_at=now,
                source="citizen_report",
                is_demo=False,
            ),
            IncidentModel(
                id=str(uuid.uuid4()),
                organization_id="org-pacific",
                category="urban_waterlogging",
                description="Samoa severe coastal surge",
                location_label="Apia, Samoa",
                latitude=-13.83,
                longitude=-171.77,
                observed_at=now,
                source="citizen_report",
                is_demo=False,
            ),
        ])
        session.commit()

        repo = SqlAlchemyIncidentRepository(session)

        # 1. Standard bbox around South Asia
        sa_results = repo.list(bounds=(60.0, 5.0, 90.0, 30.0))
        assert len(sa_results) == 1
        assert sa_results[0].location.label == "Bengaluru"

        # 2. Antimeridian crossing bbox across Pacific (170° to -160°)
        pacific_results = repo.list(bounds=(170.0, -25.0, -160.0, 0.0))
        assert len(pacific_results) == 2
        labels = {r.location.label for r in pacific_results}
        assert labels == {"Suva, Fiji", "Apia, Samoa"}

        # 3. list_for_organization with bbox
        org_sa_results = repo.list_for_organization("org-south-asia", bounds=(60.0, 5.0, 90.0, 30.0))
        assert len(org_sa_results) == 1
        assert org_sa_results[0].location.label == "Bengaluru"

        # 4. list_public with antimeridian crossing
        pub_pacific = repo.list_public(bounds=(170.0, -25.0, -160.0, 0.0))
        assert len(pub_pacific) == 2

    finally:
        session.close()


def test_incident_repository_postgis_sql_compilation():
    pg_dialect = postgresql.dialect()
    bbox_filter = build_bounding_box_filter(
        60.0, 5.0, 90.0, 30.0,
        lat_col=IncidentModel.latitude,
        lon_col=IncidentModel.longitude,
        use_postgis=True,
    )
    stmt = select(IncidentModel).where(bbox_filter)
    sql_text = str(stmt.compile(dialect=pg_dialect))

    assert "ST_Intersects" in sql_text
    assert "ST_MakeEnvelope" in sql_text
    assert "incidents.latitude" in sql_text or "incidents" in sql_text


@pytest.mark.skipif(
    not os.getenv("RESQNET_POSTGIS_TEST_URL"),
    reason="Environment-gated: RESQNET_POSTGIS_TEST_URL not set; skipping live PostGIS execution.",
)
def test_live_postgis_integration():
    """Environment-gated live PostGIS integration test.

    Runs only when RESQNET_POSTGIS_TEST_URL is configured pointing to a PostgreSQL
    instance with the PostGIS extension installed.
    """
    pg_url = os.environ["RESQNET_POSTGIS_TEST_URL"]
    engine = create_engine(pg_url)
    backend = get_spatial_backend(engine)
    assert backend in {"postgis", "standard_postgresql"}
    if backend == "postgis":
        assert is_postgis_available(engine) is True
        summary = apply_postgis_ddl_if_supported(engine)
        assert summary["applied"] is True

        # Verify spatial GiST queries work on live database
        session_factory = sessionmaker(bind=engine)
        with session_factory() as session:
            repo = SqlAlchemyIncidentRepository(session)
            results = repo.list(bounds=(60.0, 5.0, 90.0, 30.0))
            assert isinstance(results, list)
            anti_results = repo.list(bounds=(170.0, -25.0, -160.0, 0.0))
            assert isinstance(anti_results, list)
