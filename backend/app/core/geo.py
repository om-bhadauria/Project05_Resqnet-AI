from __future__ import annotations

import math


def parse_bbox(value: str | None) -> tuple[float, float, float, float] | None:
    """Parse ``min_lon,min_lat,max_lon,max_lat`` into validated bounds.

    Raises ValueError with a caller-safe message; API routes translate it into
    their structured validation error.
    """

    if value is None:
        return None
    try:
        parts = [part.strip() for part in value.split(",")]
        if len(parts) != 4:
            raise ValueError("bbox must contain exactly 4 comma-separated values")
        floats = [float(part) for part in parts]
        if not all(math.isfinite(number) for number in floats):
            raise ValueError("bbox coordinates must be finite numbers")
        min_longitude, min_latitude, max_longitude, max_latitude = floats
    except ValueError as exc:
        raise ValueError(
            "bbox must contain min_longitude,min_latitude,max_longitude,max_latitude."
        ) from exc

    if not (
        -180 <= min_longitude <= 180
        and -180 <= max_longitude <= 180
        and -90 <= min_latitude <= 90
        and -90 <= max_latitude <= 90
        and min_longitude <= max_longitude
        and min_latitude <= max_latitude
    ):
        raise ValueError("bbox coordinates are invalid or reversed.")
    return min_longitude, min_latitude, max_longitude, max_latitude


EARTH_RADIUS_KM = 6371.0088


def haversine_km(
    latitude_a: float,
    longitude_a: float,
    latitude_b: float,
    longitude_b: float,
) -> float:
    """Great-circle distance in kilometres for two WGS84 points."""

    lat_a = math.radians(latitude_a)
    lat_b = math.radians(latitude_b)
    delta_lat = lat_b - lat_a
    delta_lon = math.radians(longitude_b - longitude_a)
    hav = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat_a) * math.cos(lat_b) * math.sin(delta_lon / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(hav)))
