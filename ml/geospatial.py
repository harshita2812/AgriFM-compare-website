"""Small dependency-free GeoJSON validation helpers for WGS84 study AOIs."""
from __future__ import annotations

from math import cos, pi
from typing import Any


def _ring_area(ring: list[list[float]]) -> float:
    # Equirectangular approximation is suitable for AOI summaries, not geodesy.
    lat0 = sum(point[1] for point in ring[:-1]) / (len(ring) - 1) * pi / 180
    points = [(point[0] * 111.32 * cos(lat0), point[1] * 110.574) for point in ring]
    return abs(sum(
        points[i][0] * points[i + 1][1] - points[i + 1][0] * points[i][1]
        for i in range(len(points) - 1)
    )) / 2


def _orientation(a: list[float], b: list[float], c: list[float]) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _segments_intersect(a: list[float], b: list[float], c: list[float], d: list[float]) -> bool:
    return (_orientation(a, b, c) * _orientation(a, b, d) < 0
            and _orientation(c, d, a) * _orientation(c, d, b) < 0)


def validate_geojson(value: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Geometry must be a GeoJSON object.")
    if value.get("type") == "Feature":
        value = value.get("geometry") or {}
    geometry_type = value.get("type")
    coordinates = value.get("coordinates")
    polygons = [coordinates] if geometry_type == "Polygon" else coordinates if geometry_type == "MultiPolygon" else None
    if not isinstance(polygons, list) or not polygons:
        raise ValueError("AOI geometry must be a GeoJSON Polygon or MultiPolygon.")

    all_points: list[list[float]] = []
    area_km2 = 0.0
    for polygon in polygons:
        if not isinstance(polygon, list) or not polygon:
            raise ValueError("Each polygon must contain an exterior ring.")
        for ring_index, ring in enumerate(polygon):
            if not isinstance(ring, list) or len(ring) < 4:
                raise ValueError("Every linear ring must contain at least four coordinates.")
            normalized = []
            for point in ring:
                if not isinstance(point, (list, tuple)) or len(point) < 2:
                    raise ValueError("Coordinates must be [longitude, latitude] pairs.")
                lon, lat = point[:2]
                if not isinstance(lon, (int, float)) or not isinstance(lat, (int, float)):
                    raise ValueError("Longitude and latitude must be numeric WGS84 coordinates.")
                if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                    raise ValueError("Coordinates fall outside WGS84 longitude/latitude bounds.")
                normalized.append([float(lon), float(lat)])
                all_points.append([float(lon), float(lat)])
            if normalized[0] != normalized[-1]:
                raise ValueError("Every linear ring must be closed (first and last coordinate must match).")
            if len({(p[0], p[1]) for p in normalized[:-1]}) < 3:
                raise ValueError("Every linear ring must contain at least three distinct vertices.")
            segments = list(zip(normalized[:-1], normalized[1:]))
            for first in range(len(segments)):
                for second in range(first + 1, len(segments)):
                    if second in {first + 1, len(segments) - 1 if first == 0 else -1}:
                        continue
                    if _segments_intersect(*segments[first], *segments[second]):
                        raise ValueError("Polygon ring self-intersects and is not a valid AOI.")
            ring_area = _ring_area(normalized)
            area_km2 += ring_area if ring_index == 0 else -ring_area
    if area_km2 <= 0:
        raise ValueError("AOI polygon has zero or invalid area.")
    return {
        "geometry": value,
        "area_km2": round(area_km2, 3),
        "bounds": [
            min(p[0] for p in all_points), min(p[1] for p in all_points),
            max(p[0] for p in all_points), max(p[1] for p in all_points),
        ],
        "crs": "OGC:CRS84",
        "area_method": "equirectangular approximation; summary only",
    }


def validate_spatial_assignments(samples: list[dict[str, Any]]) -> dict[str, Any]:
    if not samples:
        raise ValueError("At least one sample is required to build a split.")
    ids = [sample.get("sample_id") for sample in samples]
    if any(not isinstance(sample_id, str) or not sample_id.strip() for sample_id in ids):
        raise ValueError("Every sample must have a non-empty sample_id.")
    if len(ids) != len(set(ids)):
        raise ValueError("Sample IDs must be unique.")
    allowed = {"train", "validation", "test"}
    invalid = sorted({str(sample.get("split")) for sample in samples if sample.get("split") not in allowed})
    if invalid:
        raise ValueError(f"Each sample split must be train, validation, or test; invalid: {', '.join(invalid)}.")
    groups: dict[str, set[str]] = {}
    for sample in samples:
        block = sample.get("spatial_block_id")
        if not isinstance(block, str) or not block.strip():
            raise ValueError(f"Sample {sample['sample_id']} is missing spatial_block_id.")
        groups.setdefault(block, set()).add(sample["split"])
    leaked = sorted(block for block, assignments in groups.items() if len(assignments) > 1)
    return {
        "valid": not leaked,
        "leakage_detected": bool(leaked),
        "leaked_spatial_blocks": leaked,
        "sample_count": len(samples),
        "counts": {split: sum(sample["split"] == split for sample in samples) for split in sorted(allowed)},
        "message": "Spatial blocks are isolated across splits." if not leaked else "Spatial leakage detected: a spatial block occurs in multiple splits.",
    }


def point_in_geojson(lon: float, lat: float, geometry: dict[str, Any]) -> bool:
    """Return whether a WGS84 point lies in the GeoJSON polygon (holes excluded)."""
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        return False
    if geometry.get("type") == "Feature":
        geometry = geometry.get("geometry") or {}
    polygons = [geometry.get("coordinates")] if geometry.get("type") == "Polygon" else geometry.get("coordinates", [])

    def in_ring(ring: list[list[float]]) -> bool:
        inside = False
        previous = ring[-1]
        for current in ring:
            x1, y1 = previous[:2]
            x2, y2 = current[:2]
            cross = (lon - x1) * (y2 - y1) - (lat - y1) * (x2 - x1)
            if abs(cross) < 1e-10 and min(x1, x2) - 1e-10 <= lon <= max(x1, x2) + 1e-10 and min(y1, y2) - 1e-10 <= lat <= max(y1, y2) + 1e-10:
                return True
            if (y1 > lat) != (y2 > lat):
                crossing_lon = (x2 - x1) * (lat - y1) / (y2 - y1) + x1
                if lon < crossing_lon:
                    inside = not inside
            previous = current
        return inside

    for polygon in polygons:
        if polygon and in_ring(polygon[0]) and not any(in_ring(hole) for hole in polygon[1:]):
            return True
    return False
