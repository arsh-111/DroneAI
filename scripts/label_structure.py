"""Print ONLY the structure of a labels JSON file: key names and value types, never values or counts.

Used once (Phase 5, D-028) so the held-out loader could be written without reading label values.
Keys that could themselves be label data (anything with a digit, '-', ':' or a space, or equal to a
known rule ID or zone ID) are masked as <id-key>; same-shaped sibling records are merged.

Usage: python scripts/label_structure.py data/evaluation/heldout_labels.json
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel.rules import RULES  # noqa: E402
from sentinel.spatial import PROPERTY  # noqa: E402

VOCAB = set(RULES) | {z.zone_id for z in PROPERTY.zones}
SAFE_KEY = re.compile(r"^[a-z][a-z_]*$")


def key_name(k: str) -> str:
    return k if SAFE_KEY.match(k) and k not in VOCAB else "<id-key>"


def shape(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return type(v).__name__
    if isinstance(v, str):
        return "str"
    if isinstance(v, list):
        return ["list", merge([shape(x) for x in v])]
    out: dict = {}
    for k, x in v.items():
        name = key_name(k)
        out[name] = merge([out[name], shape(x)]) if name in out else shape(x)
    return out


def merge(shapes: list):
    """Union of shapes without multiplicity (no counts)."""
    flat: list = []
    for s in shapes:  # unions are tuples; flatten so they merge like their members
        flat.extend(s if isinstance(s, tuple) else [s])
    shapes = [s for s in flat if s != "empty"] or flat  # "empty" only if nothing else (no counts)
    if not shapes or shapes == ["empty"] * len(shapes):
        return "empty"
    dicts = [s for s in shapes if isinstance(s, dict)]
    lists = [s for s in shapes if isinstance(s, list)]
    prims = sorted({s for s in shapes if isinstance(s, str)})
    parts: list = list(prims)
    if dicts:
        keys = {k for d in dicts for k in d}
        parts.append(
            {
                k: merge(
                    [d[k] for d in dicts if k in d]
                    + (["absent"] if any(k not in d for d in dicts) else [])
                )
                for k in sorted(keys)
            }
        )
    if lists:
        parts.append(["list", merge([x[1] for x in lists])])
    return parts[0] if len(parts) == 1 else tuple(parts)


def render(s, indent: int = 0) -> str:
    pad = "  " * indent
    if isinstance(s, str):
        return s
    if isinstance(s, tuple):
        return " | ".join(render(x, indent) for x in s)
    if isinstance(s, list):
        return "list of " + render(s[1], indent)
    return (
        "{\n" + "".join(f"{pad}  {k}: {render(v, indent + 1)}\n" for k, v in s.items()) + pad + "}"
    )


if __name__ == "__main__":
    print(render(shape(json.loads(Path(sys.argv[1]).read_text("utf-8")))))
