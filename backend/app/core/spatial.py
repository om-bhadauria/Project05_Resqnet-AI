"""Spatial infrastructure abstraction and PostGIS readiness for RESQNET-AI.

Provides configuration-driven spatial capabilities supporting:
- SQLite (local development, tests, and offline resilience):
  uses bounding-box scalar queries, in-memory ray-casting, and Haversine math.
- PostgreSQL + PostGIS (production spatial database):
  uses native ST_Intersects, ST_MakeEnvelope, ST_SetSRID, ST_MakePoint, ST_DWithin,
  and functional GiST indexes for sub-millisecond geospatial filtering.

Dual-database compatibility is strictly maintained: SQLite local development
requires zero native GIS C libraries, while production PostGIS instances achieve
accelerated index scans.
"""

from __future__ import annotations

import logging
from typing import Any, Sequence
from sqlalchemy import ColumnElement, and_, func, or_, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.types import UserDefinedType

logger = logging.getLogger("resqnet.spatial")

DEFAULT_SRID = 4326


class Geography(UserDefinedType):
    """PostGIS Geography type specification for SQLAlchemy without external C extensions."""

    def __init__(self, srid: int = DEFAULT_SRID) -> None:
        self.srid = srid

    def get_col_spec(self, **kw: Any) -> str:
        return f"geography(Point, {self.srid})" if self.srid else "geography"


class Geometry(UserDefinedType):
    """PostGIS Geometry type specification for SQLAlchemy without external C extensions."""

    def __init__(self, geometry_type: str = "GEOMETRY", srid: int = DEFAULT_SRID) -> None:
        self.geometry_type = geometry_type
        self.srid = srid

    def get_col_spec(self, **kw: Any) -> str:
        return f"geometry({self.geometry_type}, {self.srid})"


def get_spatial_backend(target: Engine | Session | str | None) -> str:
    """Determine the spatial capabilities of the target engine, session, or URL.

    Returns:
        "postgis" if PostgreSQL dialect and PostGIS extension is installed and responding.
        "standard_postgresql" if PostgreSQL dialect but PostGIS extension is absent.
        "sqlite" if SQLite dialect.
        "unknown" for unrecognized backends.
    """
    if target is None:
        return "sqlite"

    dialect_name = ""
    engine: Engine | None = None

    if isinstance(target, str):
        if target.startswith("sqlite"):
            return "sqlite"
        if target.startswith("postgres"):
            dialect_name = "postgresql"
    elif isinstance(target, Session):
        bind = target.get_bind()
        if bind is not None:
            dialect_name = bind.dialect.name
            if isinstance(bind, Engine):
                engine = bind
    elif isinstance(target, Engine):
        dialect_name = target.dialect.name
        engine = target

    if dialect_name == "sqlite":
        return "sqlite"

    if dialect_name == "postgresql":
        # Check cached detection if engine is available
        if engine is not None and hasattr(engine, "_resqnet_spatial_backend"):
            return getattr(engine, "_resqnet_spatial_backend")

        # Probe PostGIS version
        try:
            if isinstance(target, Session):
                res = target.execute(text("SELECT postgis_version();")).scalar()
                if res:
                    return "postgis"
            elif engine is not None:
                with engine.connect() as conn:
                    res = conn.execute(text("SELECT postgis_version();")).scalar()
                    if res:
                        engine._resqnet_spatial_backend = "postgis"  # type: ignore[attr-defined]
                        return "postgis"
        except Exception:
            if engine is not None:
                engine._resqnet_spatial_backend = "standard_postgresql"  # type: ignore[attr-defined]
            return "standard_postgresql"

    return "sqlite" if dialect_name == "sqlite" else (dialect_name or "unknown")


def is_postgis_available(target: Engine | Session | str | None) -> bool:
    """Return True if the target database supports PostGIS spatial functions."""
    return get_spatial_backend(target) == "postgis"


def build_bounding_box_filter(
    min_lon: float,
    min_lat: float,
    max_lon: float,
    max_lat: float,
    *,
    lat_col: Any,
    lon_col: Any,
    geom_col: Any = None,
    use_postgis: bool = False,
    srid: int = DEFAULT_SRID,
) -> ColumnElement[bool]:
    """Construct an SQL boolean filter for bounding-box queries.

    Handles normal bounding boxes (min_lon <= max_lon) as well as
    antimeridian-crossing bounding boxes (min_lon > max_lon, e.g. spanning
    Fiji or the Pacific).

    When ``use_postgis=True`` and ``geom_col`` is supplied, native PostGIS
    ``ST_Intersects`` + ``ST_MakeEnvelope`` expressions are generated.
    Otherwise, scalar coordinate range comparisons are used.
    """
    if use_postgis:
        point_expr = geom_col if geom_col is not None else func.ST_SetSRID(func.ST_MakePoint(lon_col, lat_col), srid)
        if min_lon <= max_lon:
            envelope = func.ST_MakeEnvelope(min_lon, min_lat, max_lon, max_lat, srid)
            return func.ST_Intersects(point_expr, envelope)
        else:
            # Antimeridian crossing: split into [min_lon, 180] and [-180, max_lon]
            env_west = func.ST_MakeEnvelope(min_lon, min_lat, 180.0, max_lat, srid)
            env_east = func.ST_MakeEnvelope(-180.0, min_lat, max_lon, max_lat, srid)
            return or_(
                func.ST_Intersects(point_expr, env_west),
                func.ST_Intersects(point_expr, env_east),
            )

    # Standard / SQLite portable scalar filter
    base_conditions = [
        lat_col.is_not(None),
        lon_col.is_not(None),
        lat_col >= min_lat,
        lat_col <= max_lat,
    ]
    if min_lon <= max_lon:
        base_conditions.extend([lon_col >= min_lon, lon_col <= max_lon])
    else:
        # Crosses antimeridian: point is either >= min_lon OR <= max_lon
        base_conditions.append(or_(lon_col >= min_lon, lon_col <= max_lon))

    return and_(*base_conditions)


def build_point_in_geometry_filter(
    lon: float,
    lat: float,
    geom_col: Any,
    *,
    use_postgis: bool = False,
    srid: int = DEFAULT_SRID,
) -> ColumnElement[bool]:
    """Construct an SQL filter checking whether a given point intersects a geometry column."""
    if use_postgis:
        pt = func.ST_SetSRID(func.ST_MakePoint(lon, lat), srid)
        return func.ST_Intersects(geom_col, pt)

    raise NotImplementedError("Point-in-geometry SQL filtering requires PostGIS; on SQLite, use Python ray-casting.")


def build_distance_dwithin_filter(
    lat_col: Any,
    lon_col: Any,
    target_lat: float,
    target_lon: float,
    distance_meters: float,
    *,
    use_postgis: bool = False,
    srid: int = DEFAULT_SRID,
) -> ColumnElement[bool]:
    """Construct an SQL distance filter within a specified radius in meters."""
    if use_postgis:
        pt1 = func.ST_SetSRID(func.ST_MakePoint(lon_col, lat_col), srid)
        pt2 = func.ST_SetSRID(func.ST_MakePoint(target_lon, target_lat), srid)
        return func.ST_DWithin(
            pt1.cast(Geography(srid)),
            pt2.cast(Geography(srid)),
            distance_meters,
        )

    # Approximate bounding box on SQLite
    # 1 deg latitude ~= 111,000 meters
    delta_lat = distance_meters / 111_000.0
    delta_lon = distance_meters / (111_000.0 * max(0.01, abs(func.cos(func.radians(target_lat)))))
    return and_(
        lat_col.is_not(None),
        lon_col.is_not(None),
        lat_col >= target_lat - delta_lat,
        lat_col <= target_lat + delta_lat,
        lon_col >= target_lon - delta_lon,
        lon_col <= target_lon + delta_lon,
    )


def get_postgis_ddl() -> list[str]:
    """Return SQL DDL statements for enabling PostGIS and creating spatial GiST indexes.

    These statements are idempotent (IF NOT EXISTS) and safe to apply to any
    PostgreSQL instance with the PostGIS extension package installed.
    """
    return [
        "CREATE EXTENSION IF NOT EXISTS postgis;",
        # Functional GiST index on disaster_events (longitude, latitude)
        "CREATE INDEX IF NOT EXISTS ix_disaster_events_spatial_gist ON disaster_events "
        "USING GIST (ST_SetSRID(ST_MakePoint(longitude, latitude), 4326));",
        # Functional GiST index on incidents (longitude, latitude)
        "CREATE INDEX IF NOT EXISTS ix_incidents_spatial_gist ON incidents "
        "USING GIST (ST_SetSRID(ST_MakePoint(longitude, latitude), 4326));",
        # Functional GiST index on citizen_notification_preferences (home_longitude, home_latitude)
        "CREATE INDEX IF NOT EXISTS ix_citizen_prefs_spatial_gist ON citizen_notification_preferences "
        "USING GIST (ST_SetSRID(ST_MakePoint(home_longitude, home_latitude), 4326));",
    ]


def apply_postgis_ddl_if_supported(engine: Engine) -> dict[str, Any]:
    """Attempt to apply PostGIS extension and spatial indexes if running on PostgreSQL.

    Returns a summary dictionary reporting the outcome without raising exceptions.
    """
    summary: dict[str, Any] = {
        "applied": False,
        "dialect": engine.dialect.name,
        "statements_executed": [],
        "error": None,
    }

    if engine.dialect.name != "postgresql":
        summary["error"] = f"Dialect '{engine.dialect.name}' does not support PostGIS extension."
        return summary

    try:
        with engine.begin() as conn:
            for stmt in get_postgis_ddl():
                conn.execute(text(stmt))
                summary["statements_executed"].append(stmt)
        summary["applied"] = True
    except Exception as exc:
        summary["error"] = str(exc)
        logger.warning(f"Could not apply PostGIS DDL: {exc}")

    return summary
