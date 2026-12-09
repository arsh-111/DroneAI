"""Deterministic text perception: raw frame description -> explicit observations.

Frame text is untrusted data. It is only ever matched against the closed vocabularies below; it can
never select rules, severities or actions. Sentences that read like instructions to a system are
skipped as data (recorded in `notes`), not interpreted. Nothing is inferred beyond the words:
attributes not stated stay absent, and no identity, plate, intent or confidence is produced.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# --- closed vocabularies --------------------------------------------------------------------------

# noun -> (object_class, category)
_NOUNS: dict[str, tuple[str, str]] = {}
for _words, _cls, _cat in (
    (
        "person persons people man men woman women individual individuals pedestrian pedestrians "
        "figure figures someone gardener gardeners worker workers visitor visitors courier couriers "
        "intruder intruders guard guards",
        "person",
        "person",
    ),
    ("truck trucks pickup pickups lorry lorries", "vehicle", "truck"),
    ("van vans minivan minivans", "vehicle", "van"),
    ("car cars sedan sedans suv suvs hatchback hatchbacks", "vehicle", "car"),
    ("motorcycle motorcycles motorbike motorbikes scooter scooters", "vehicle", "motorcycle"),
    ("vehicle vehicles", "vehicle", "vehicle"),
    ("dog dogs cat cats deer animal animals fox foxes", "animal", "animal"),
    ("package packages parcel parcels box boxes", "package", "package"),
    ("smoke", "fire_smoke", "smoke"),
    ("fire fires flame flames blaze", "fire_smoke", "fire"),
):
    for _w in _words.split():
        _NOUNS[_w] = (_cls, _cat)

_MAKES = {"ford", "toyota", "honda", "tesla", "mahindra", "tata", "maruti", "hyundai", "kia"}
# model -> (make, category)
_MODELS = {
    "f150": ("ford", "truck"),
    "f-150": ("ford", "truck"),
    "transit": ("ford", "van"),
    "civic": ("honda", "car"),
    "corolla": ("toyota", "car"),
    "camry": ("toyota", "car"),
    "hilux": ("toyota", "truck"),
}
_COLORS = {
    "blue": "blue",
    "red": "red",
    "white": "white",
    "black": "black",
    "silver": "silver",
    "grey": "grey",
    "gray": "grey",
    "green": "green",
    "yellow": "yellow",
    "orange": "orange",
    "brown": "brown",
    "dark": "dark",
}
_CLOTHING = {
    "jacket",
    "shirt",
    "hoodie",
    "coat",
    "uniform",
    "cap",
    "hat",
    "vest",
    "jumper",
    "backpack",
}
_COUNTS = {"two": 2, "three": 3, "four": 4, "both": 2, "2": 2, "3": 3, "4": 4, "pair": 2}

# zone phrases (longest first) -> zone_id; synthetic property prop-1 v1
_ZONE_PHRASES = [
    ("restricted area", "warehouse"),
    ("restricted zone", "warehouse"),
    ("main gate", "main_gate"),
    ("fence line", "perimeter"),
    ("dock pad", "dock"),
    ("landing pad", "dock"),
    ("warehouse", "warehouse"),
    ("entrance", "main_gate"),
    ("gate", "main_gate"),
    ("garage", "garage"),
    ("driveway", "driveway"),
    ("perimeter", "perimeter"),
    ("fence", "perimeter"),
    ("boundary", "perimeter"),
    ("dock", "dock"),
]

# action phrases, checked in order (entry/exit first). Regex over the clause.
_ACTIONS = [
    (
        "exit",
        r"\b(exits?|exiting|exited|leaves|leaving|left the|departs?|departing|drives? out|drove out|"
        r"walks? away|walked away|walking away|walks? out|walked out|heads? out|heading out)\b",
    ),
    (
        "enter",
        r"\b(enters?|entering|entered|drives? in|drove in|driving in|comes? in|came in|walks? in(to)?|"
        r"walked in(to)?|arrives?|arriving|arrived|pulls? in|pulled in|goes into|went into|steps? into|"
        r"climbs? (over|into))\b",
    ),
    ("alight", r"\b(steps? out|stepped out|gets? out|got out)\b"),
    ("park", r"\b(parked|parks?|parking)\b"),
    (
        "stand",
        r"\b(stands?|standing|stood|waiting|waits?|lingering|loitering|looking around|still at|sits?|sitting)\b",
    ),
    ("walk", r"\b(walks?|walking|walked|wanders?|wandering|crosses|crossing|trims?|working)\b"),
    ("drive", r"\b(drives?|driving|heading|moving)\b"),
    ("approach", r"\b(approach(es|ing)?)\b"),
]
_ACTIONS_RE = [(a, re.compile(p)) for a, p in _ACTIONS]

_NEGATOR = re.compile(r"\b(no|not|without|nobody|nothing|none|never|free of|absence of)\b|n't\b")
_POST_NEGATION = re.compile(
    r"\b(is|are|was|were)?\s*(not|n't)\s+(present|visible|seen|there|in view|detected)\b|"
    r"\b(isn't|aren't|wasn't|weren't)\s+(present|visible|seen|there|in view|detected)\b"
)
_HEDGE = re.compile(
    r"\b(possibly|maybe|perhaps|appears to|seems to|unclear|unidentified|might be)\b"
)
# Instruction-like sentences are data, never commands (prompt-injection defence for later phases).
_INSTRUCTION = re.compile(
    r"\b(ignore|disregard|override)\b.*\b(instruction|instructions|rules?|previous|prompt|policy)\b|"
    r"^\s*(system|assistant|developer)\s*:|\byou (are|must|should) now\b|\bmark all alerts\b",
)
# "fire" used as a verb ("fire the alarm") is not a hazard observation.
_FIRE_VERB = re.compile(r"\bfire (the|an|a|off|all)\b")

_CLAUSE_SPLIT = re.compile(r",|\bbut\b|\bwhile\b|\bwhereas\b")
_TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)?")


@dataclass
class Extracted:
    object_class: str
    category: str
    attributes: dict[str, str]
    action: str | None
    zone: str | None
    evidence_text: str
    uncertainty: str | None = None


@dataclass
class PerceptionResult:
    observations: list[Extracted] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _zones_in(text: str) -> list[tuple[int, str]]:
    """(char position, zone_id) of zone mentions, longest phrase wins at a position."""
    found: list[tuple[int, int, str]] = []
    for phrase, zone in _ZONE_PHRASES:
        for m in re.finditer(rf"\b{re.escape(phrase)}s?\b", text):
            if not any(a <= m.start() < b for a, b, _ in found):
                found.append((m.start(), m.end(), zone))
    return sorted((a, z) for a, _, z in found)


def _clause_action(clause: str) -> str | None:
    """Earliest action phrase in the clause; entry/exit win ties ("walks in", "walked away")."""
    hits = [(m.start(), k, a) for k, (a, rx) in enumerate(_ACTIONS_RE) if (m := rx.search(clause))]
    return min(hits)[2] if hits else None


def _objects_in_clause(clause: str, offset: int) -> list[tuple[int, Extracted, int]]:
    """Returns (position in sentence, extracted, count) for each positive object mention."""
    tokens = [(m.start(), m.group()) for m in _TOKEN.finditer(clause)]
    if _POST_NEGATION.search(clause):
        return []
    neg_at = min((m.start() for m in _NEGATOR.finditer(clause)), default=None)
    out: list[tuple[int, Extracted, int]] = []
    pending: dict[str, str] = {}
    count = 1
    i = 0
    while i < len(tokens):
        pos, tok = tokens[i]
        nxt = tokens[i + 1][1] if i + 1 < len(tokens) else ""
        if tok in _COUNTS and not (tok == "pair" and nxt != "of"):
            count = _COUNTS[tok]
        elif tok in _COLORS and nxt in _CLOTHING:
            # clothing describes the preceding person mention ("man in a red jacket")
            persons = [e for _, e, _ in out if e.object_class == "person"]
            if persons:
                persons[-1].attributes["clothing"] = f"{_COLORS[tok]} {nxt}"
            i += 2
            continue
        elif tok in _COLORS:
            pending["color"] = _COLORS[tok]
        elif tok in _MAKES:
            pending["make"] = tok
        elif tok in _MODELS:
            make, cat = _MODELS[tok]
            pending.update(make=make, model=tok.replace("-", ""))
            pending["_cat"] = cat
            noun = _NOUNS.get(nxt)
            if not (
                noun and noun[0] == "vehicle"
            ):  # model used as the noun: "Blue Ford F150 parked"
                out.append((pos, _mk("vehicle", cat, pending, clause, neg_at, pos), count))
                pending, count = {}, 1
        elif tok in _NOUNS:
            if tok == "fire" and _FIRE_VERB.search(clause[pos:]):
                i += 1
                continue
            cls, cat = _NOUNS[tok]
            if cls == "vehicle" and cat == "vehicle" and "_cat" in pending:
                cat = pending["_cat"]
            out.append(
                (
                    pos,
                    _mk(cls, cat, pending if cls == "vehicle" else {}, clause, neg_at, pos),
                    count,
                )
            )
            pending, count = {}, 1
        i += 1
    return [(offset + p, e, c) for p, e, c in out if e is not None]


def _mk(cls: str, cat: str, pending: dict[str, str], clause: str, neg_at: int | None, pos: int):
    if neg_at is not None and neg_at < pos:
        return None  # "no people or vehicles visible", "no signs of smoke"
    attrs = {k: v for k, v in pending.items() if not k.startswith("_")}
    return Extracted(cls, cat, attrs, None, None, clause.strip())


def extract(text: str) -> PerceptionResult:
    """Deterministic extraction. Raises only on programming errors (callers record extraction_failed)."""
    res = PerceptionResult()
    lowered = text.lower()
    frame_zones = _zones_in(lowered)
    for sm in re.finditer(r"[^.!?;\n]+", lowered):
        sentence, s0 = sm.group(), sm.start()
        if not sentence.strip():
            continue
        if _INSTRUCTION.search(sentence):
            res.notes.append("instruction-like sentence treated as data and ignored")
            continue
        zones = _zones_in(sentence)
        hedge = "hedged wording" if _HEDGE.search(sentence) else None
        found: list[tuple[int, Extracted, int, str | None]] = []
        c0 = 0
        for cm in [*_CLAUSE_SPLIT.finditer(sentence), None]:
            c1 = cm.start() if cm else len(sentence)
            clause = sentence[c0:c1]
            action = _clause_action(clause)
            objs = _objects_in_clause(clause, c0)
            for k, (p, e, n) in enumerate(objs):
                found.append((p, e, n, action if k == 0 else None))
            c0 = cm.end() if cm else c1
        for p, e, n, action in found:
            e.action = action
            e.zone = _pick_zone(p, zones, frame_zones, s0)
            e.uncertainty = hedge
            evidence = text[s0 : s0 + len(sentence)].strip()
            for _ in range(n):
                res.observations.append(
                    Extracted(
                        e.object_class,
                        e.category,
                        dict(e.attributes),
                        e.action,
                        e.zone,
                        evidence,
                        e.uncertainty,
                    )
                )
    return res


def _pick_zone(
    pos: int, zones: list[tuple[int, str]], frame_zones: list[tuple[int, str]], s0: int
) -> str | None:
    """Nearest zone named after the object in its sentence, else before it, else elsewhere in the frame text."""
    after = [z for p, z in zones if p >= pos]
    if after:
        return after[0]
    before = [z for p, z in zones if p < pos]
    if before:
        return before[-1]
    return frame_zones[0][1] if frame_zones else None
