"""Supplementary spatial verification (Phase 5). Read-only against the frozen backend.

1. Replays dev missions through the real API (TestClient, deterministic mode) and checks, at several
   inspection times: trail cutoff (no sample after min(at, watermark)), trail == stored telemetry,
   incident_refs == stored alerts up to the cutoff with the same zones, marker label iff zone.
2. Writes a fixture of sampled points (trail positions, zone vertices, zone centroids, altitudes)
   computed with the backend's exact ECEF transform, for the frontend test
   frontend/src/features/spatial/geo.fixture.test.ts (TS transform vs Python, within 5 cm).

Usage: python scripts/verify_spatial.py
Output: artifacts/evaluation/spatial_verification.json, frontend/src/features/spatial/geo.fixture.ts
"""

from __future__ import annotations

import json
import platform
import sqlite3
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from sentinel.agent import LLMRuntime, SpendLedger  # noqa: E402
from sentinel.api.main import create_app  # noqa: E402
from sentinel.api.routes.missions import TRAIL_LIMIT  # noqa: E402
from sentinel.spatial import PROPERTY, altitude_to_ellipsoid, wgs84_to_enu, zone_centroid  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "artifacts" / "evaluation" / "spatial_verification.json"
FIXTURE = ROOT / "frontend" / "src" / "features" / "spatial" / "geo.fixture.ts"
MISSIONS = ["D2", "D3", "D5", "D6"]  # vehicles, night gate, restricted + smoke zones, health alerts


def t(s: str) -> datetime:
    return datetime.fromisoformat(s)


def replay(c: TestClient, sid: str) -> str:
    mid = c.post("/api/v1/missions", json={"scenario_id": sid}).json()["mission"]["mission_id"]
    rev = 0
    for i in range(200):
        r = c.post(f"/api/v1/missions/{mid}/replay/step",
                   json={"request_id": f"sp-{i:05d}", "expected_revision": rev, "frames": 20})  # fmt: skip
        snap = r.json()["snapshot"]
        rev = snap["mission"]["revision"]
        if snap["done"]:
            return mid
    raise SystemExit(f"replay of {sid} did not finish")


def main() -> int:
    checks: list[dict] = []
    samples: list[dict] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"check": name, "pass": bool(ok), "detail": detail})

    with tempfile.TemporaryDirectory() as tmp:
        rt = LLMRuntime(None, "llm_disabled", 0.0, SpendLedger(None))
        app = create_app(static_dir=Path(tmp), data_dir=Path(tmp) / "data", llm=rt)
        c = TestClient(app)
        for sid in MISSIONS:
            mid = replay(c, sid)
            base = f"/api/v1/missions/{mid}"
            full = c.get(f"{base}/spatial").json()["snapshot"]
            wm = t(full["processed_watermark"])
            alerts = c.get(f"{base}/alerts", params={"limit": 100}).json()["items"]
            trail = full["trail"]
            db = sqlite3.connect(app.state.sessions.db_path(c.cookies["sid"]))
            stored = [  # every accepted sample, oldest first (the reference for the cutoff check)
                t(r[0])
                for r in db.execute(
                    "SELECT observed_at_utc FROM telemetry WHERE mission_id = ? ORDER BY observed_at_utc",
                    (mid,),
                )
            ]
            db.close()
            first = stored[0] if stored else t(trail[0]["observed_at"])
            cursors = {
                "before_first_sample": first - timedelta(seconds=1),
                "first_sample": first,
                "between_samples": first + timedelta(seconds=75),
                "mid_mission": first + (wm - first) / 2,
                "watermark": wm,
                "after_watermark": wm + timedelta(hours=1),
            }
            for label, at in cursors.items():
                snap = c.get(f"{base}/spatial", params={"at": at.isoformat()}).json()["snapshot"]
                cut = min(at, wm)
                got = [t(x["observed_at"]) for x in snap["trail"]]
                want = [x for x in stored if x <= cut][-TRAIL_LIMIT:]  # route keeps the latest 500
                check(f"{sid} trail cutoff @{label}", all(g <= cut for g in got) and got == want,
                      f"{len(got)} samples <= cutoff; expected {len(want)}")  # fmt: skip
                check(f"{sid} inspection_time clamped @{label}",
                      t(snap["inspection_time"]) == cut if snap["inspection_time"] else False)  # fmt: skip
                refs = sorted((r["alert_id"], r["zone"]) for r in snap["incident_refs"])
                exp = sorted(
                    (a["alert_id"], a["zone"]) for a in alerts if t(a["event_time"]) <= cut
                )
                check(f"{sid} incident_refs == alerts <= cutoff (ids + zones) @{label}", refs == exp,
                      f"{len(refs)} refs, {len(exp)} expected")  # fmt: skip
                labels_ok = all(
                    (r["location"] == "Approximate zone location") == (r["zone"] is not None)
                    for r in snap["incident_refs"]
                )
                check(f"{sid} marker label iff zone @{label}", labels_ok)
            zones_known = {z.zone_id for z in PROPERTY.zones}
            check(f"{sid} alert zones are scene zones or null",
                  all(a["zone"] is None or a["zone"] in zones_known for a in alerts),
                  ", ".join(sorted({f"{a['rule_id']}:{a['zone']}" for a in alerts})))  # fmt: skip
            for x in trail[:: max(1, len(trail) // 8)]:
                if x["lon"] is None or x["lat"] is None:
                    continue
                e, n, _ = wgs84_to_enu(x["lon"], x["lat"], PROPERTY.anchor.ground_ellipsoid_h_m)
                samples.append({"source": f"{sid} trail {x['observed_at']}", "lon": x["lon"],
                                "lat": x["lat"], "e": e, "n": n})  # fmt: skip
            alts = [x["altitude_m"] for x in trail if x["altitude_m"] is not None]
            check(f"{sid} altitude datum: ellipsoid h = ground + altitude",
                  all(altitude_to_ellipsoid(a) == PROPERTY.anchor.ground_ellipsoid_h_m + a for a in alts),
                  f"{len(alts)} samples, ground {PROPERTY.anchor.ground_ellipsoid_h_m} m")  # fmt: skip

    from sentinel.spatial import enu_to_wgs84

    for z in PROPERTY.zones:
        for e, n in z.polygon_enu:
            lon, lat, _ = enu_to_wgs84(e, n)
            samples.append(
                {"source": f"zone {z.zone_id} vertex", "lon": lon, "lat": lat, "e": e, "n": n}
            )
    a = PROPERTY.anchor
    fixture = {
        "anchor": {"lon": a.lon, "lat": a.lat, "ground_ellipsoid_h_m": a.ground_ellipsoid_h_m},
        "points": samples,
        "centroids": {z.zone_id: list(zone_centroid(z.zone_id)) for z in PROPERTY.zones},
        "altitudes": [[alt, altitude_to_ellipsoid(alt)] for alt in (0.0, 12.5, 35.0, 120.0)],
    }
    FIXTURE.write_text(
        "// Generated by scripts/verify_spatial.py from the backend's exact transform. Do not edit.\n"
        f"export const GEO_FIXTURE = {json.dumps(fixture, indent=2)} as const\n",
        "utf-8",
    )
    passed = sum(x["pass"] for x in checks)
    OUT.write_text(json.dumps({
        "run_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "python": platform.python_version(), "missions": MISSIONS,
        "backend_checks": {"passed": passed, "failed": len(checks) - passed, "items": checks},
        "frontend_fixture": {"file": FIXTURE.relative_to(ROOT).as_posix(), "points": len(samples),
                             "test": "frontend/src/features/spatial/geo.fixture.test.ts"},
    }, indent=2) + "\n", "utf-8")  # fmt: skip
    print(f"backend checks {passed}/{len(checks)} passed; fixture points {len(samples)}")
    for x in checks:
        if not x["pass"]:
            print("FAIL", x["check"], x["detail"])
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
