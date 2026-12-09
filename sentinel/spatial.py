"""Synthetic property definition and the one coordinate contract (docs/ARCHITECTURE.md §4).

ENU meters (x east, y north, z up) around a SYNTHETIC WGS84 anchor. Altitudes in telemetry are
above the flat synthetic ground; ellipsoid height = anchor.ground_ellipsoid_h_m + altitude_m.
"""

from __future__ import annotations

import math

from sentinel.schemas import Anchor, Building, PropertyScene, Zone

# WGS84
_A = 6378137.0
_F = 1 / 298.257223563
_E2 = _F * (2 - _F)


def _rect(e0: float, n0: float, e1: float, n1: float) -> list[tuple[float, float]]:
    return [(e0, n0), (e1, n0), (e1, n1), (e0, n1)]


PROPERTY = PropertyScene(
    property_id="prop-1",
    version=1,
    anchor=Anchor(lon=-20.0, lat=-30.0, ground_ellipsoid_h_m=50.0),  # open South Atlantic
    buildings=[
        Building(
            building_id="warehouse",
            name="Warehouse",
            footprint_enu=_rect(30, 70, 80, 120),
            height_m=9,
        ),
        Building(
            building_id="garage", name="Garage", footprint_enu=_rect(112, 55, 140, 80), height_m=5
        ),
    ],
    # Order matters: specific zones first, the property-wide perimeter last.
    zones=[
        Zone(
            zone_id="main_gate",
            name="Main gate",
            restricted=False,
            polygon_enu=_rect(88, 0, 112, 12),
        ),
        Zone(
            zone_id="warehouse",
            name="Warehouse (restricted)",
            restricted=True,
            polygon_enu=_rect(25, 65, 85, 125),
        ),
        Zone(
            zone_id="garage", name="Garage", restricted=False, polygon_enu=_rect(108, 50, 145, 85)
        ),
        Zone(
            zone_id="driveway",
            name="Driveway",
            restricted=False,
            polygon_enu=_rect(92, 12, 108, 70),
        ),
        Zone(
            zone_id="dock", name="Drone dock", restricted=False, polygon_enu=_rect(160, 15, 175, 30)
        ),
        Zone(
            zone_id="perimeter",
            name="Perimeter",
            restricted=False,
            polygon_enu=_rect(0, 0, 200, 140),
        ),
    ],
    dock_enu=(167.5, 22.5),
)
ZONE_IDS = frozenset(z.zone_id for z in PROPERTY.zones)


def _geodetic_to_ecef(lon: float, lat: float, h: float) -> tuple[float, float, float]:
    lam, phi = math.radians(lon), math.radians(lat)
    n = _A / math.sqrt(1 - _E2 * math.sin(phi) ** 2)
    return (
        (n + h) * math.cos(phi) * math.cos(lam),
        (n + h) * math.cos(phi) * math.sin(lam),
        (n * (1 - _E2) + h) * math.sin(phi),
    )


def _ecef_to_geodetic(x: float, y: float, z: float) -> tuple[float, float, float]:
    lon = math.atan2(y, x)
    p = math.hypot(x, y)
    lat = math.atan2(z, p * (1 - _E2))
    for _ in range(6):  # converges to < 1e-12 rad well before 6 iterations near the surface
        n = _A / math.sqrt(1 - _E2 * math.sin(lat) ** 2)
        h = p / math.cos(lat) - n
        lat = math.atan2(z, p * (1 - _E2 * n / (n + h)))
    n = _A / math.sqrt(1 - _E2 * math.sin(lat) ** 2)
    h = p / math.cos(lat) - n
    return math.degrees(lon), math.degrees(lat), h


def _basis(anchor: Anchor):
    lam, phi = math.radians(anchor.lon), math.radians(anchor.lat)
    east = (-math.sin(lam), math.cos(lam), 0.0)
    north = (-math.sin(phi) * math.cos(lam), -math.sin(phi) * math.sin(lam), math.cos(phi))
    up = (math.cos(phi) * math.cos(lam), math.cos(phi) * math.sin(lam), math.sin(phi))
    origin = _geodetic_to_ecef(anchor.lon, anchor.lat, anchor.ground_ellipsoid_h_m)
    return origin, east, north, up


def enu_to_wgs84(e: float, n: float, u: float = 0.0, anchor: Anchor = PROPERTY.anchor):
    """ENU meters (u = altitude above synthetic ground) -> (lon, lat, ellipsoid_h)."""
    o, ex, nx, ux = _basis(anchor)
    x, y, z = (o[i] + e * ex[i] + n * nx[i] + u * ux[i] for i in range(3))
    return _ecef_to_geodetic(x, y, z)


def wgs84_to_enu(lon: float, lat: float, ellipsoid_h: float, anchor: Anchor = PROPERTY.anchor):
    o, ex, nx, ux = _basis(anchor)
    d = [a - b for a, b in zip(_geodetic_to_ecef(lon, lat, ellipsoid_h), o, strict=True)]
    dot = lambda v: sum(a * b for a, b in zip(d, v, strict=True))  # noqa: E731
    return dot(ex), dot(nx), dot(ux)


def altitude_to_ellipsoid(altitude_m: float, anchor: Anchor = PROPERTY.anchor) -> float:
    return anchor.ground_ellipsoid_h_m + altitude_m


def _inside(e: float, n: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    j = len(poly) - 1
    for i, (xi, yi) in enumerate(poly):
        xj, yj = poly[j]
        if (yi > n) != (yj > n) and e < (xj - xi) * (n - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def zone_at(e: float, n: float, scene: PropertyScene = PROPERTY) -> str | None:
    """First matching zone in declared order; None outside the property."""
    return next((z.zone_id for z in scene.zones if _inside(e, n, z.polygon_enu)), None)


def zone_centroid(
    zone_id: str | None, scene: PropertyScene = PROPERTY
) -> tuple[float, float] | None:
    """Vertex-mean centroid (exact for the rectangles used here). Unknown zone -> None (no marker)."""
    zone = next((z for z in scene.zones if z.zone_id == zone_id), None)
    if zone is None:
        return None
    pts = zone.polygon_enu
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
