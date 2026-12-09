"""Plain 960x540 schematic of a frame (boxes and labels only).

It visualizes scene geometry, the frame's own text and its matched telemetry. It is NOT camera
footage and NOT evidence of computer-vision detection; perception works on the text.
"""

from __future__ import annotations

import io
import textwrap
import threading
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

from sentinel.schemas import Frame
from sentinel.spatial import PROPERTY, altitude_to_ellipsoid, wgs84_to_enu

RENDERER_VERSION = 1
SIZE = (960, 540)
LABEL = "SIMULATED - NOT CAMERA FOOTAGE"  # ASCII: Pillow's bundled font has no em dash
_SCALE = 3.0  # px per meter; property is 200 m x 140 m
_MAP_ORIGIN = (20, 460)  # pixel of ENU (0, 0); north is up
_DAY = {"bg": "#182435", "ground": "#1f3a2c", "line": "#9BAEC4", "text": "#E5EDF7"}
_NIGHT = {"bg": "#0B111B", "ground": "#121C2A", "line": "#6B7E94", "text": "#E5EDF7"}
_RESTRICTED = "#F87171"
_DRONE = "#60A5FA"


def _px(e: float, n: float) -> tuple[float, float]:
    return _MAP_ORIGIN[0] + e * _SCALE, _MAP_ORIGIN[1] - n * _SCALE


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size=size)


def render_frame(frame: Frame, timezone: str) -> bytes:
    local = frame.captured_at.astimezone(ZoneInfo(timezone))
    pal = _NIGHT if local.hour < 6 or local.hour >= 18 else _DAY
    img = Image.new("RGB", SIZE, pal["bg"])
    d = ImageDraw.Draw(img)
    small, normal, big = _font(12), _font(14), _font(16)

    d.rectangle((0, 0, SIZE[0], 30), fill="#000000")
    d.text((12, 7), LABEL, fill="#F5B74A", font=big)
    d.text(
        (560, 9), f"{frame.frame_id}  {local:%Y-%m-%d %H:%M:%S %Z}", fill=pal["text"], font=small
    )

    ground = next(z for z in PROPERTY.zones if z.zone_id == "perimeter").polygon_enu
    d.polygon([_px(*p) for p in ground], fill=pal["ground"], outline=pal["line"])
    for z in PROPERTY.zones:
        if z.zone_id == "perimeter":
            continue
        color = _RESTRICTED if z.restricted else pal["line"]
        d.polygon([_px(*p) for p in z.polygon_enu], outline=color, width=2 if z.restricted else 1)
        x, y = _px(z.polygon_enu[3][0], z.polygon_enu[3][1])
        d.text(
            (x + 3, y + 2),
            z.name.upper(),
            fill=color,
            font=small,
        )
    for b in PROPERTY.buildings:
        d.polygon([_px(*p) for p in b.footprint_enu], fill="#27364A", outline=pal["line"])

    tel = frame.telemetry
    hud_x = 650
    d.text((hud_x, 50), "DRONE TELEMETRY (SIMULATED)", fill=pal["text"], font=normal)
    if tel is None or tel.lat is None or tel.lon is None or tel.altitude_m is None:
        d.text((hud_x, 80), "TELEMETRY UNKNOWN (missing or stale)", fill="#F5B74A", font=normal)
    else:
        e, n, _ = wgs84_to_enu(tel.lon, tel.lat, altitude_to_ellipsoid(tel.altitude_m))
        cx, cy = _px(e, n)
        d.ellipse((cx - 7, cy - 7, cx + 7, cy + 7), outline=_DRONE, width=3)
        d.text((cx + 10, cy - 8), "DRONE", fill=_DRONE, font=small)
        rows = [
            ("state", tel.drone_state.value),
            ("zone", tel.zone or "unknown"),
            ("altitude", f"{tel.altitude_m:.1f} m AGL"),
            ("heading", "unknown" if tel.heading_deg is None else f"{tel.heading_deg:.0f}°"),
            (
                "battery",
                "unknown" if tel.battery_percent is None else f"{tel.battery_percent:.0f} %",
            ),
            ("lat / lon", f"{tel.lat:.5f}, {tel.lon:.5f}"),
        ]
        for i, (k, v) in enumerate(rows):
            d.text((hud_x, 80 + i * 22), f"{k:<10} {v}", fill=pal["text"], font=normal)
    d.text((hud_x, 230), f"status: {frame.status.value}", fill=pal["text"], font=small)

    d.rectangle((0, 470, SIZE[0], SIZE[1]), fill="#000000")
    text = frame.raw_description or "(empty description)"
    for i, line in enumerate(textwrap.wrap(text, 110)[:3]):
        d.text((12, 478 + i * 18), line, fill=pal["text"], font=normal)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False)
    return buf.getvalue()


class RenderCache:
    """Disk cache keyed by scenario/property version/renderer version/frame; bounded file count."""

    def __init__(self, root: Path, max_files: int = 2000):
        self.root = root
        self.max_files = max_files

    def path(self, scenario_id: str, property_version: int, frame_id: str) -> Path:
        return (
            self.root / scenario_id / f"p{property_version}-r{RENDERER_VERSION}" / f"{frame_id}.png"
        )

    def get_or_render(
        self, scenario_id: str, property_version: int, frame: Frame, timezone: str
    ) -> bytes:
        p = self.path(scenario_id, property_version, frame.frame_id)
        if p.is_file():
            return p.read_bytes()
        data = render_frame(frame, timezone)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(
            f".{threading.get_ident()}.tmp"
        )  # concurrent renders never share a temp file
        tmp.write_bytes(data)
        tmp.replace(p)
        self._evict()
        return data

    def _evict(self) -> None:
        files = sorted(self.root.rglob("*.png"), key=lambda f: f.stat().st_mtime)
        for f in files[: max(0, len(files) - self.max_files)]:
            f.unlink(missing_ok=True)
