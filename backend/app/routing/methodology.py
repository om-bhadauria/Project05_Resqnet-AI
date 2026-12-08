from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from typing import Any

from app.core.geo import haversine_km
from app.core.timeutil import ensure_utc
from app.routing.providers import ProviderRouteOption
from app.routing.schemas import (
    AssessedRouteOption,
    EvaluatedRouteSegment,
    HazardFreshness,
    HazardSourceFreshnessRecord,
    RouteClassification,
    RoutePreference,
    SegmentHazardCategory,
    SegmentHazardHit,
)


ROUTE_RISK_METHOD_VERSION = "route-risk-v1.0"
MAX_SEGMENT_LENGTH_KM = 0.5
EARTH_KM_PER_DEG_LAT = 111.32

# Spatial thresholds (km)
VERIFIED_CLOSURE_IMPACT_KM = 0.08
REPORTED_OBSTRUCTION_KM = 0.12
FLOOD_INCIDENT_IMPACT_KM = 0.15
FLOOD_ZONE_PROXIMITY_KM = 0.25
EVENT_PROXIMITY_KM = 0.50

# Freshness windows (hours)
CLOSURE_STALE_HOURS = 24
INCIDENT_STALE_HOURS = 24
FLOOD_ASSESSMENT_STALE_HOURS = 12
SATELLITE_STALE_HOURS = 72
EVENT_STALE_HOURS = 72


@dataclass(frozen=True)
class HazardFeature:
    hazard_id: str
    hazard_type: str  # verified_closure | reported_obstruction | flood_incident | satellite_extent | flood_prediction | disaster_event
    title: str
    source: str
    verification_status: str
    observation_at: datetime | None
    freshness: HazardFreshness
    severity_weight: float  # 0..1
    latitude: float | None
    longitude: float | None
    radius_km: float
    geometry: dict[str, Any] | None
    is_predicted_only: bool
    is_demo: bool


def _point_to_xy_km(lon: float, lat: float, ref_lat: float) -> tuple[float, float]:
    scale_lon = EARTH_KM_PER_DEG_LAT * max(0.05, math.cos(math.radians(ref_lat)))
    return lon * scale_lon, lat * EARTH_KM_PER_DEG_LAT


def distance_point_to_segment_km(
    pt_lon: float,
    pt_lat: float,
    a_lon: float,
    a_lat: float,
    b_lon: float,
    b_lat: float,
) -> float:
    """Minimum WGS84 planar approximation distance (km) from point to segment A-B."""
    ref_lat = (a_lat + b_lat + pt_lat) / 3.0
    px, py = _point_to_xy_km(pt_lon, pt_lat, ref_lat)
    ax, ay = _point_to_xy_km(a_lon, a_lat, ref_lat)
    bx, by = _point_to_xy_km(b_lon, b_lat, ref_lat)
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    if denom <= 1e-12:
        return haversine_km(pt_lat, pt_lon, a_lat, a_lon)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / denom))
    proj_x = ax + t * dx
    proj_y = ay + t * dy
    return math.hypot(px - proj_x, py - proj_y)


def _orientation(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _on_segment(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> bool:
    return (
        min(ax, cx) - 1e-11 <= bx <= max(ax, cx) + 1e-11
        and min(ay, cy) - 1e-11 <= by <= max(ay, cy) + 1e-11
    )


def _segments_intersect(
    a_lon: float,
    a_lat: float,
    b_lon: float,
    b_lat: float,
    c_lon: float,
    c_lat: float,
    d_lon: float,
    d_lat: float,
) -> bool:
    o1 = _orientation(a_lon, a_lat, b_lon, b_lat, c_lon, c_lat)
    o2 = _orientation(a_lon, a_lat, b_lon, b_lat, d_lon, d_lat)
    o3 = _orientation(c_lon, c_lat, d_lon, d_lat, a_lon, a_lat)
    o4 = _orientation(c_lon, c_lat, d_lon, d_lat, b_lon, b_lat)
    if (o1 > 0) != (o2 > 0) and (o3 > 0) != (o4 > 0):
        return True
    if abs(o1) <= 1e-11 and _on_segment(a_lon, a_lat, c_lon, c_lat, b_lon, b_lat):
        return True
    if abs(o2) <= 1e-11 and _on_segment(a_lon, a_lat, d_lon, d_lat, b_lon, b_lat):
        return True
    if abs(o3) <= 1e-11 and _on_segment(c_lon, c_lat, a_lon, a_lat, d_lon, d_lat):
        return True
    if abs(o4) <= 1e-11 and _on_segment(c_lon, c_lat, b_lon, b_lat, d_lon, d_lat):
        return True
    return False


def point_in_ring(lon: float, lat: float, ring: list[list[float]]) -> bool:
    if len(ring) < 3:
        return False
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = float(ring[i][0]), float(ring[i][1])
        xj, yj = float(ring[j][0]), float(ring[j][1])
        if ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-15) + xi
        ):
            inside = not inside
        j = i
    return inside


def _polygon_rings(geometry: dict[str, Any] | None) -> list[list[list[float]]]:
    if not isinstance(geometry, dict):
        return []
    gtype = geometry.get("type")
    coords = geometry.get("coordinates")
    if not isinstance(coords, list):
        return []
    rings: list[list[list[float]]] = []
    if gtype == "Polygon" and coords:
        outer = coords[0]
        if isinstance(outer, list) and len(outer) >= 3:
            rings.append(outer)
    elif gtype == "MultiPolygon":
        for poly in coords:
            if isinstance(poly, list) and poly:
                outer = poly[0]
                if isinstance(outer, list) and len(outer) >= 3:
                    rings.append(outer)
    return rings


def _segment_distance_to_geometry_km(
    seg_coords: list[list[float]],
    hazard: HazardFeature,
) -> tuple[float | None, bool]:
    if len(seg_coords) < 2:
        return None, False

    min_dist: float | None = None
    intersects = False

    rings = _polygon_rings(hazard.geometry)
    if rings:
        for i in range(len(seg_coords) - 1):
            a_lon, a_lat = seg_coords[i]
            b_lon, b_lat = seg_coords[i + 1]
            mid_lon, mid_lat = (a_lon + b_lon) / 2.0, (a_lat + b_lat) / 2.0
            for ring in rings:
                if (
                    point_in_ring(a_lon, a_lat, ring)
                    or point_in_ring(b_lon, b_lat, ring)
                    or point_in_ring(mid_lon, mid_lat, ring)
                ):
                    intersects = True
                    return 0.0, True
                for k in range(len(ring) - 1):
                    r1_lon, r1_lat = float(ring[k][0]), float(ring[k][1])
                    r2_lon, r2_lat = float(ring[k + 1][0]), float(ring[k + 1][1])
                    if _segments_intersect(
                        a_lon, a_lat, b_lon, b_lat, r1_lon, r1_lat, r2_lon, r2_lat
                    ):
                        return 0.0, True
                    d = distance_point_to_segment_km(r1_lon, r1_lat, a_lon, a_lat, b_lon, b_lat)
                    min_dist = d if min_dist is None else min(min_dist, d)
        return min_dist, intersects

    if (
        isinstance(hazard.geometry, dict)
        and hazard.geometry.get("type") == "LineString"
        and isinstance(hazard.geometry.get("coordinates"), list)
    ):
        line_coords = hazard.geometry["coordinates"]
        for i in range(len(seg_coords) - 1):
            a_lon, a_lat = seg_coords[i]
            b_lon, b_lat = seg_coords[i + 1]
            for k in range(len(line_coords) - 1):
                l1_lon, l1_lat = float(line_coords[k][0]), float(line_coords[k][1])
                l2_lon, l2_lat = float(line_coords[k + 1][0]), float(line_coords[k + 1][1])
                if _segments_intersect(
                    a_lon, a_lat, b_lon, b_lat, l1_lon, l1_lat, l2_lon, l2_lat
                ):
                    return 0.0, True
                d = distance_point_to_segment_km(l1_lon, l1_lat, a_lon, a_lat, b_lon, b_lat)
                min_dist = d if min_dist is None else min(min_dist, d)
        return min_dist, False

    if hazard.latitude is not None and hazard.longitude is not None:
        for i in range(len(seg_coords) - 1):
            a_lon, a_lat = seg_coords[i]
            b_lon, b_lat = seg_coords[i + 1]
            d = distance_point_to_segment_km(
                hazard.longitude, hazard.latitude, a_lon, a_lat, b_lon, b_lat
            )
            min_dist = d if min_dist is None else min(min_dist, d)
        return min_dist, bool(min_dist is not None and min_dist <= hazard.radius_km)

    return None, False


def build_avoidance_geojson_polygon(
    closures: list[HazardFeature],
) -> dict[str, Any] | None:
    """Build a GeoJSON MultiPolygon covering verified closure buffers for routing avoidance."""
    polys: list[list[list[list[float]]]] = []
    for item in closures:
        rings = _polygon_rings(item.geometry)
        if rings:
            for ring in rings:
                polys.append([ring])
        elif item.latitude is not None and item.longitude is not None:
            radius_km = max(0.05, item.radius_km)
            dlat = radius_km / EARTH_KM_PER_DEG_LAT
            dlon = radius_km / (
                EARTH_KM_PER_DEG_LAT * max(0.1, math.cos(math.radians(item.latitude)))
            )
            ring = [
                [round(item.longitude - dlon, 6), round(item.latitude - dlat, 6)],
                [round(item.longitude + dlon, 6), round(item.latitude - dlat, 6)],
                [round(item.longitude + dlon, 6), round(item.latitude + dlat, 6)],
                [round(item.longitude - dlon, 6), round(item.latitude + dlat, 6)],
                [round(item.longitude - dlon, 6), round(item.latitude - dlat, 6)],
            ]
            polys.append([ring])
    if not polys:
        return None
    return {"type": "MultiPolygon", "coordinates": polys}


def split_route_into_segments(
    route: ProviderRouteOption,
    *,
    max_segment_km: float = MAX_SEGMENT_LENGTH_KM,
) -> list[tuple[str | None, float | None, list[list[float]]]]:
    """Split provider steps or full polyline into bounded sub-segments (~<=500m)."""
    raw_spans: list[tuple[str | None, float | None, list[list[float]]]] = []
    if route.steps:
        for step in route.steps:
            if len(step.coordinates) >= 2:
                raw_spans.append((step.road_name, step.duration_seconds, step.coordinates))
    if not raw_spans:
        raw_spans.append((None, route.duration_seconds, route.geometry_coordinates))

    output: list[tuple[str | None, float | None, list[list[float]]]] = []
    for road_name, span_duration, coords in raw_spans:
        span_len = sum(
            haversine_km(coords[i][1], coords[i][0], coords[i + 1][1], coords[i + 1][0])
            for i in range(len(coords) - 1)
        )
        if span_len <= max_segment_km:
            output.append((road_name, span_duration, coords))
            continue

        for i in range(len(coords) - 1):
            a_lon, a_lat = coords[i]
            b_lon, b_lat = coords[i + 1]
            edge_km = haversine_km(a_lat, a_lon, b_lat, b_lon)
            sub_count = max(1, math.ceil(edge_km / max_segment_km))
            for idx in range(sub_count):
                t0 = idx / sub_count
                t1 = (idx + 1) / sub_count
                p0 = [a_lon + (b_lon - a_lon) * t0, a_lat + (b_lat - a_lat) * t0]
                p1 = [a_lon + (b_lon - a_lon) * t1, a_lat + (b_lat - a_lat) * t1]
                part_dur = (
                    span_duration * ((edge_km / sub_count) / span_len)
                    if span_duration is not None and span_len > 0
                    else None
                )
                output.append((road_name, part_dur, [p0, p1]))
    return output


def classify_freshness(
    observation_at: datetime | None,
    *,
    now: datetime,
    stale_after_hours: int,
    explicit_freshness: HazardFreshness | None = None,
) -> HazardFreshness:
    if explicit_freshness is not None:
        return explicit_freshness
    if observation_at is None:
        return "unavailable"
    obs_utc = ensure_utc(observation_at)
    if obs_utc is None:
        return "unavailable"
    if now - obs_utc > timedelta(hours=stale_after_hours):
        return "stale"
    return "current"


def assess_route_option(
    *,
    route_index: int,
    route: ProviderRouteOption,
    hazards: list[HazardFeature],
    source_freshness: list[HazardSourceFreshnessRecord],
    avoidance_enforced: bool,
    avoidance_note: str | None,
    include_predicted_flood_zones: bool,
) -> AssessedRouteOption:
    sub_segments = split_route_into_segments(route)
    has_any_current_evidence = any(rec.freshness == "current" and rec.record_count > 0 for rec in source_freshness)
    stale_sources = sorted(
        {rec.source_name for rec in source_freshness if rec.freshness == "stale" and rec.record_count > 0}
    )
    missing_sources = sorted(
        {rec.source_name for rec in source_freshness if rec.record_count == 0 or rec.freshness == "unavailable"}
    )

    evaluated_segments: list[EvaluatedRouteSegment] = []
    confirmed_count = 0
    reported_count = 0
    predicted_count = 0
    nearby_count = 0
    insufficient_count = 0
    clear_count = 0
    exposure_distance_km = 0.0
    insufficient_distance_km = 0.0
    weighted_risk_sum = 0.0
    total_len_km = 0.0

    for idx, (road_name, dur_sec, seg_coords) in enumerate(sub_segments):
        seg_len = sum(
            haversine_km(seg_coords[i][1], seg_coords[i][0], seg_coords[i + 1][1], seg_coords[i + 1][0])
            for i in range(len(seg_coords) - 1)
        )
        total_len_km += max(seg_len, 0.01)

        hits: list[SegmentHazardHit] = []
        seg_limitations: list[str] = []

        for hazard in hazards:
            if hazard.is_predicted_only and not include_predicted_flood_zones:
                continue
            dist_km, intersects = _segment_distance_to_geometry_km(seg_coords, hazard)
            if dist_km is None:
                continue

            matched_cat: SegmentHazardCategory | None = None
            conf_note = ""
            if hazard.hazard_type == "verified_closure":
                if intersects or dist_km <= max(VERIFIED_CLOSURE_IMPACT_KM, hazard.radius_km):
                    matched_cat = "verified_road_impact"
                    conf_note = "Verified road closure intersects or falls directly on this corridor."
            elif hazard.hazard_type == "reported_obstruction":
                if intersects or dist_km <= max(REPORTED_OBSTRUCTION_KM, hazard.radius_km):
                    matched_cat = "reported_obstruction"
                    conf_note = "Unverified citizen/field obstruction report near segment; requires verification."
            elif hazard.hazard_type == "flood_incident":
                if intersects or dist_km <= FLOOD_INCIDENT_IMPACT_KM:
                    matched_cat = "verified_road_impact"
                    conf_note = "Verified or corroborated flood incident directly adjacent to segment."
                elif dist_km <= EVENT_PROXIMITY_KM:
                    matched_cat = "nearby_hazard_unconfirmed"
                    conf_note = "Flood incident within 500 m; road passability not directly confirmed."
            elif hazard.hazard_type in {"flood_prediction", "satellite_extent"}:
                if intersects or dist_km <= FLOOD_ZONE_PROXIMITY_KM:
                    matched_cat = "predicted_flood_risk"
                    conf_note = (
                        "Satellite flood/water extent polygon intersection; ground road closure unconfirmed."
                        if hazard.hazard_type == "satellite_extent"
                        else "Predicted Flood Intelligence risk exposure; not proof of physical road inundation."
                    )
            elif hazard.hazard_type == "disaster_event":
                if intersects or dist_km <= EVENT_PROXIMITY_KM:
                    matched_cat = "nearby_hazard_unconfirmed"
                    conf_note = "Official disaster event proximity; does not confirm specific street closure."

            if matched_cat is not None:
                hits.append(
                    SegmentHazardHit(
                        hazard_id=hazard.hazard_id,
                        hazard_type=hazard.hazard_type,
                        category=matched_cat,
                        title=hazard.title,
                        source=hazard.source,
                        verification_status=hazard.verification_status,
                        observation_at=hazard.observation_at,
                        freshness=hazard.freshness,
                        distance_km=round(dist_km, 3),
                        intersects_geometry=intersects,
                        is_predicted_only=hazard.is_predicted_only,
                        confidence_note=conf_note,
                    )
                )

        categories = {hit.category for hit in hits}
        seg_freshness: HazardFreshness = "current"
        if hits:
            if any(h.freshness == "current" for h in hits):
                seg_freshness = "current"
            elif any(h.freshness == "stale" for h in hits):
                seg_freshness = "stale"
            else:
                seg_freshness = "unavailable"
        elif not has_any_current_evidence:
            seg_freshness = "stale" if stale_sources else "unavailable"

        if "verified_road_impact" in categories:
            seg_cat: SegmentHazardCategory = "verified_road_impact"
            seg_score = 0.95
            confirmed_count += 1
            exposure_distance_km += seg_len
        elif "reported_obstruction" in categories:
            seg_cat = "reported_obstruction"
            seg_score = 0.72
            reported_count += 1
            exposure_distance_km += seg_len
        elif "predicted_flood_risk" in categories:
            seg_cat = "predicted_flood_risk"
            seg_score = 0.55 if seg_freshness == "current" else 0.42
            predicted_count += 1
            exposure_distance_km += seg_len
        elif "nearby_hazard_unconfirmed" in categories:
            seg_cat = "nearby_hazard_unconfirmed"
            seg_score = 0.35
            nearby_count += 1
        elif not has_any_current_evidence:
            seg_cat = "insufficient_data"
            seg_score = 0.50
            insufficient_count += 1
            insufficient_distance_km += seg_len
            seg_limitations.append(
                "No current hazard observations cover this corridor segment; absence of reports does not mean safe."
            )
        else:
            seg_cat = "no_observed_hazard"
            seg_score = 0.10
            clear_count += 1
            seg_limitations.append(
                "No intersecting closure or flood zone in loaded feeds; unmapped local street flooding may still exist."
            )

        if seg_freshness == "stale":
            seg_limitations.append("Hazard data informing this segment is stale.")

        seg_conf: str = (
            "high"
            if seg_cat == "verified_road_impact" and seg_freshness == "current"
            else "medium"
            if hits and seg_freshness == "current"
            else "low"
            if hits or has_any_current_evidence
            else "insufficient"
        )
        weighted_risk_sum += seg_score * max(seg_len, 0.01)

        evaluated_segments.append(
            EvaluatedRouteSegment(
                segment_index=idx,
                segment_id=f"r{route_index}-seg-{idx + 1}",
                road_name=road_name,
                coordinates=seg_coords,
                length_km=round(seg_len, 3),
                duration_seconds=round(dur_sec, 1) if dur_sec is not None else None,
                category=seg_cat,
                risk_score=round(seg_score, 3),
                confidence=seg_conf,  # type: ignore[arg-type]
                hazard_hits=hits,
                freshness=seg_freshness,
                limitations=seg_limitations,
            )
        )

    avg_risk = min(1.0, max(0.0, weighted_risk_sum / max(total_len_km, 0.01)))
    if confirmed_count > 0:
        classification: RouteClassification = "blocked_or_confirmed_affected"
        route_risk_score = max(0.85, avg_risk)
    elif insufficient_count == len(evaluated_segments) or (not has_any_current_evidence and predicted_count == 0 and reported_count == 0 and nearby_count == 0):
        classification = "insufficient_data"
        route_risk_score = 0.5
    elif reported_count > 0 or predicted_count >= 2 or avg_risk >= 0.65:
        classification = "high_risk"
        route_risk_score = max(0.65, avg_risk)
    elif predicted_count > 0 or nearby_count > 0 or stale_sources:
        classification = "elevated_risk"
        route_risk_score = max(0.35, avg_risk)
    else:
        classification = "lower_observed_risk"
        route_risk_score = avg_risk

    if classification == "insufficient_data":
        conf_level = "insufficient"
    elif stale_sources or insufficient_count > 0:
        conf_level = "low"
    elif has_any_current_evidence and len(missing_sources) <= 2:
        conf_level = "high"
    else:
        conf_level = "medium"

    distance_km = round(route.distance_meters / 1000.0, 2) if route.distance_meters > 0 else round(total_len_km, 2)
    duration_min = round(route.duration_seconds / 60.0, 1) if route.duration_seconds is not None else None

    trade_offs: list[str] = [
        f"Distance {distance_km} km" + (f", est. {duration_min} min" if duration_min is not None else ", duration N/A")
    ]
    if confirmed_count:
        trade_offs.append(f"{confirmed_count} segment(s) hit verified closure or corroborated flood incident.")
    if reported_count:
        trade_offs.append(f"{reported_count} segment(s) near unverified obstruction report(s).")
    if predicted_count:
        trade_offs.append(f"{predicted_count} segment(s) cross predicted Flood Intelligence / satellite extent.")
    if stale_sources:
        trade_offs.append(f"Stale source(s): {', '.join(stale_sources)}.")
    if classification == "insufficient_data":
        trade_offs.append("Insufficient hazard evidence along corridor; manual field verification required.")

    return AssessedRouteOption(
        route_index=route_index,
        route_id=f"route-{route_index + 1}",
        is_recommended=False,
        recommendation_reason="",
        classification=classification,
        overall_risk_score=round(route_risk_score, 3),
        confidence_level=conf_level,  # type: ignore[arg-type]
        distance_km=distance_km,
        duration_minutes=duration_min,
        geometry={"type": "LineString", "coordinates": route.geometry_coordinates},
        segments=evaluated_segments,
        confirmed_impact_segments=confirmed_count,
        reported_obstruction_segments=reported_count,
        predicted_flood_segments=predicted_count,
        nearby_unconfirmed_segments=nearby_count,
        insufficient_data_segments=insufficient_count,
        clear_within_coverage_segments=clear_count,
        exposure_distance_km=round(exposure_distance_km, 2),
        insufficient_distance_km=round(insufficient_distance_km, 2),
        avoidance_enforced=avoidance_enforced and confirmed_count == 0,
        avoidance_warning=avoidance_note,
        stale_sources=stale_sources,
        missing_sources=missing_sources,
        trade_offs=trade_offs,
    )


def compare_assessed_routes(
    options: list[AssessedRouteOption],
    preference: RoutePreference,
) -> tuple[list[AssessedRouteOption], int | None]:
    """Compare assessed routes honestly with safety-over-distance ranking."""
    if not options:
        return [], None

    classification_rank: dict[RouteClassification, int] = {
        "lower_observed_risk": 0,
        "elevated_risk": 1,
        "insufficient_data": 2,
        "high_risk": 3,
        "blocked_or_confirmed_affected": 4,
    }

    def sort_key(opt: AssessedRouteOption) -> tuple[Any, ...]:
        incomplete_penalty = 1 if opt.classification == "insufficient_data" else 0
        if preference == "fastest_avoiding_closures":
            return (
                1 if opt.classification == "blocked_or_confirmed_affected" else 0,
                incomplete_penalty,
                opt.duration_minutes is None,
                opt.duration_minutes or opt.distance_km,
                opt.overall_risk_score,
            )
        if preference == "balanced":
            return (
                1 if opt.classification == "blocked_or_confirmed_affected" else 0,
                classification_rank[opt.classification],
                round(opt.overall_risk_score * 100 + opt.distance_km, 2),
            )
        # safest_feasible default: completeness & hazard exposure before distance
        return (
            classification_rank[opt.classification],
            opt.confirmed_impact_segments,
            opt.reported_obstruction_segments,
            opt.predicted_flood_segments,
            opt.insufficient_data_segments,
            opt.distance_km,
        )

    best = min(options, key=sort_key)
    recommended_idx = best.route_index
    updated: list[AssessedRouteOption] = []
    for opt in options:
        is_rec = opt.route_index == recommended_idx
        if is_rec:
            if opt.classification == "blocked_or_confirmed_affected":
                reason = (
                    "Only or least-affected route, yet still intersects verified closure or confirmed hazard. "
                    "Do not treat as passable without field confirmation."
                )
            elif opt.classification == "insufficient_data":
                reason = (
                    "Lowest numerical conflict, but hazard coverage is incomplete/insufficient. "
                    "Verify road conditions locally before transit."
                )
            elif len(options) > 1:
                reason = (
                    f"Lowest assessed corridor risk ({opt.classification.replace('_', ' ')}) "
                    f"across {len(options)} evaluated alternatives."
                )
            else:
                reason = (
                    f"Single route returned by provider; assessed as {opt.classification.replace('_', ' ')}."
                )
        else:
            reason = (
                f"Alternative option ({opt.classification.replace('_', ' ')}, "
                f"{opt.distance_km} km, risk {opt.overall_risk_score})."
            )
        updated.append(
            opt.model_copy(
                update={"is_recommended": is_rec, "recommendation_reason": reason}
            )
        )
    return updated, recommended_idx
