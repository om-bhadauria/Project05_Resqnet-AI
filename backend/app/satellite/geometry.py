from __future__ import annotations

from dataclasses import dataclass
import math


EARTH_RADIUS_KM = 6371.0088
MIN_AOI_AREA_KM2 = 0.01
MAX_AOI_AREA_KM2 = 20_000.0
MAX_RING_POSITIONS = 500


class InvalidAoiGeometryError(ValueError):
    pass


@dataclass(frozen=True)
class PolygonSummary:
    geometry: dict
    bbox_west: float
    bbox_south: float
    bbox_east: float
    bbox_north: float
    area_km2: float
    centroid_latitude: float
    centroid_longitude: float


def summarize_polygon(geometry: object) -> PolygonSummary:
    """Validate a single-ring WGS84 GeoJSON Polygon and derive server fields.

    This is deliberately not a full OGC geometry validator. It checks ring
    closure, coordinate ranges, a bounded vertex count, and an area envelope.
    Self-intersection and antimeridian crossing are not detected and are
    documented limitations.
    """

    if not isinstance(geometry, dict):
        raise InvalidAoiGeometryError("geometry must be a GeoJSON object.")
    if geometry.get("type") != "Polygon":
        raise InvalidAoiGeometryError("geometry.type must be Polygon.")
    coordinates = geometry.get("coordinates")
    if not isinstance(coordinates, (list, tuple)) or len(coordinates) != 1:
        raise InvalidAoiGeometryError(
            "geometry.coordinates must contain exactly one linear ring."
        )
    raw_ring = coordinates[0]
    if not isinstance(raw_ring, (list, tuple)):
        raise InvalidAoiGeometryError("The polygon ring must be a list of positions.")
    if len(raw_ring) < 4:
        raise InvalidAoiGeometryError("The polygon ring needs at least four positions.")
    if len(raw_ring) > MAX_RING_POSITIONS:
        raise InvalidAoiGeometryError(
            f"The polygon ring may contain at most {MAX_RING_POSITIONS} positions."
        )

    ring: list[list[float]] = []
    for position in raw_ring:
        if not isinstance(position, (list, tuple)) or len(position) != 2:
            raise InvalidAoiGeometryError(
                "Each position must be a [longitude, latitude] pair."
            )
        longitude, latitude = position
        if isinstance(longitude, bool) or isinstance(latitude, bool):
            raise InvalidAoiGeometryError("Coordinates must be finite numbers.")
        try:
            longitude = float(longitude)
            latitude = float(latitude)
        except (TypeError, ValueError):
            raise InvalidAoiGeometryError("Coordinates must be finite numbers.") from None
        if not (math.isfinite(longitude) and math.isfinite(latitude)):
            raise InvalidAoiGeometryError("Coordinates must be finite numbers.")
        if not -180.0 <= longitude <= 180.0:
            raise InvalidAoiGeometryError("Longitude must be between -180 and 180.")
        if not -90.0 <= latitude <= 90.0:
            raise InvalidAoiGeometryError("Latitude must be between -90 and 90.")
        ring.append([longitude, latitude])

    if ring[0] != ring[-1]:
        raise InvalidAoiGeometryError(
            "The polygon ring must be closed with the same first and last position."
        )

    unique_positions = ring[:-1]
    if len(unique_positions) < 3:
        raise InvalidAoiGeometryError("The polygon ring needs at least three unique positions.")
    if len({(position[0], position[1]) for position in unique_positions}) < 3:
        raise InvalidAoiGeometryError("The polygon ring needs three distinct positions.")

    longitudes = [position[0] for position in unique_positions]
    latitudes = [position[1] for position in unique_positions]
    bbox_west = min(longitudes)
    bbox_south = min(latitudes)
    bbox_east = max(longitudes)
    bbox_north = max(latitudes)
    area_km2 = _ring_area_km2(ring)
    if area_km2 < MIN_AOI_AREA_KM2:
        raise InvalidAoiGeometryError(
            f"The polygon area must be at least {MIN_AOI_AREA_KM2} km2."
        )
    if area_km2 > MAX_AOI_AREA_KM2:
        raise InvalidAoiGeometryError(
            f"The polygon area must be at most {MAX_AOI_AREA_KM2} km2."
        )

    centroid_longitude = sum(longitudes) / len(longitudes)
    centroid_latitude = sum(latitudes) / len(latitudes)

    return PolygonSummary(
        geometry={"type": "Polygon", "coordinates": [ring]},
        bbox_west=bbox_west,
        bbox_south=bbox_south,
        bbox_east=bbox_east,
        bbox_north=bbox_north,
        area_km2=round(area_km2, 6),
        centroid_latitude=round(centroid_latitude, 6),
        centroid_longitude=round(centroid_longitude, 6),
    )


def _ring_area_km2(ring: list[list[float]]) -> float:
    """Approximate geodesic area with a local equirectangular projection.

    The ring is small enough for a flood AOI that this approximation is
    adequate for metadata and display. It is not a survey-grade area.
    """

    mean_latitude = math.radians(
        sum(position[1] for position in ring[:-1]) / (len(ring) - 1)
    )
    km_per_degree_latitude = math.radians(1.0) * EARTH_RADIUS_KM
    km_per_degree_longitude = km_per_degree_latitude * math.cos(mean_latitude)

    projected = [
        (position[0] * km_per_degree_longitude, position[1] * km_per_degree_latitude)
        for position in ring
    ]
    twice_area = 0.0
    for index in range(len(projected) - 1):
        x1, y1 = projected[index]
        x2, y2 = projected[index + 1]
        twice_area += (x1 * y2) - (x2 * y1)
    return abs(twice_area) / 2.0
