"""Server-side settings. Secrets are read here only and never returned, logged or exposed."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent

# Real environment variables win over .env (platform secrets in production).
load_dotenv(ROOT / ".env", override=False)


@dataclass(frozen=True)
class Settings:
    port: int = int(os.getenv("PORT", "8000"))
    static_dir: Path = Path(os.getenv("SENTINEL_STATIC_DIR", str(ROOT / "frontend" / "dist")))
    data_dir: Path = Path(os.getenv("SENTINEL_DATA_DIR", str(ROOT / "data" / "runtime")))
    property_timezone: str = "Asia/Kolkata"
    # repr=False keeps the key out of any accidental print/log of Settings.
    anthropic_api_key: str = field(default=os.getenv("ANTHROPIC_API_KEY", ""), repr=False)
    anthropic_model: str = os.getenv("ANTHROPIC_MODEL", "")
    # Extra browser origins allowed on mutating requests (comma-separated); same-origin always allowed.
    allowed_origins: tuple[str, ...] = tuple(
        o.strip()
        for o in os.getenv("SENTINEL_ALLOWED_ORIGINS", "http://localhost:5173").split(",")
        if o.strip()
    )

    @property
    def llm_configured(self) -> bool:
        return bool(self.anthropic_api_key and self.anthropic_model)


settings = Settings()


@dataclass(frozen=True)
class Policy:
    """Rule thresholds and configuration (policy-v1, synthetic demo policies; ARCHITECTURE §5).

    Any change here changes `policy_hash()`, which gates held-out evaluation runs (D-019).
    """

    version: str = "policy-v1"
    timezone: str = "Asia/Kolkata"
    max_observation_gap_s: float = 45.0
    telemetry_max_skew_s: float = 10.0
    loiter_zone: str = "main_gate"
    loiter_min_span_s: float = 90.0
    night_start_hour: int = 22  # restricted hours: 22:00 <= local time < 06:00
    night_end_hour: int = 6
    battery_low_pct: float = 15.0  # low: critical < b <= low
    battery_critical_pct: float = 5.0  # critical: b <= critical
    battery_recover_pct: float = 20.0  # an open battery incident closes when b > recover
    telemetry_gap_s: float = 60.0  # interruption: no valid fresh telemetry for > gap
    repeat_visit_min_episodes: int = 2
    repeat_visit_attributes: tuple[str, ...] = ("color", "make", "model")
    # Rules that need a zone named in the frame text (never the telemetry fallback; D-020).
    text_zone_rules: tuple[str, ...] = ("night_loitering", "restricted_entry")


POLICY = Policy()


def policy_hash(policy: Policy = POLICY) -> str:
    """SHA-256 over every threshold, the rule table and the restricted zones of the property."""
    from sentinel.rules import RULES  # local import: rules imports config
    from sentinel.spatial import PROPERTY

    blob = {
        "policy": asdict(policy),
        "rules": {k: asdict(v) for k, v in sorted(RULES.items())},
        "property": [PROPERTY.property_id, PROPERTY.version],
        "restricted_zones": sorted(z.zone_id for z in PROPERTY.zones if z.restricted),
    }
    return hashlib.sha256(json.dumps(blob, sort_keys=True).encode()).hexdigest()
