import math

import pytest

from sentinel.spatial import (
    PROPERTY,
    altitude_to_ellipsoid,
    enu_to_wgs84,
    wgs84_to_enu,
    zone_at,
    zone_centroid,
)


def test_anchor_maps_to_synthetic_origin():
    lon, lat, h = enu_to_wgs84(0, 0, 0)
    assert (round(lon, 9), round(lat, 9)) == (-20.0, -30.0)
    assert h == pytest.approx(50.0, abs=1e-6)


@pytest.mark.parametrize(
    "e,n,u", [(0, 0, 0), (200, 140, 35), (-50, 300, 120), (167.5, 22.5, 0), (1000, -1000, 5)]
)
def test_enu_round_trip_within_1cm(e, n, u):
    lon, lat, h = enu_to_wgs84(e, n, u)
    assert all(math.isfinite(v) for v in (lon, lat, h))
    e2, n2, u2 = wgs84_to_enu(lon, lat, h)
    assert math.dist((e, n, u), (e2, n2, u2)) < 0.01


def test_altitude_datum_is_above_synthetic_ground():
    assert altitude_to_ellipsoid(35.0) == 85.0
    _, _, h = enu_to_wgs84(10, 10, 35.0)
    assert h == pytest.approx(85.0, abs=0.01)  # flat ground over a 200 m site: drop < 1 cm


def test_offsets_have_expected_direction_and_scale():
    lon_e, lat_e, _ = enu_to_wgs84(100, 0)
    lon_n, lat_n, _ = enu_to_wgs84(0, 100)
    assert lon_e > -20.0 and lat_e == pytest.approx(-30.0, abs=1e-6)
    assert lat_n > -30.0 and lon_n == pytest.approx(-20.0, abs=1e-9)
    assert (lat_n + 30.0) * 111_000 == pytest.approx(100, rel=0.01)


def test_zone_lookup_priority_and_outside():
    assert zone_at(100, 5) == "main_gate"
    assert zone_at(50, 90) == "warehouse"
    assert zone_at(100, 40) == "driveway"
    assert zone_at(5, 5) == "perimeter"
    assert zone_at(-5, 5) is None


def test_zone_centroids():
    assert zone_centroid("main_gate") == (100, 6)
    assert zone_centroid("nope") is None
    assert zone_centroid(None) is None
    for z in PROPERTY.zones:
        c = zone_centroid(z.zone_id)
        assert c is not None and all(math.isfinite(v) for v in c)
