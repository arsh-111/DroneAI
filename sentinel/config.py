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
    anthropic_model: str = field(default=os.getenv("ANTHROPIC_MODEL", ""), repr=False)
    groq_api_key: str = field(default=os.getenv("GROQ_API_KEY", ""), repr=False)
    groq_model: str = field(default=os.getenv("GROQ_MODEL", ""), repr=False)
    llm_provider: str = os.getenv("LLM_PROVIDER", "anthropic").strip().lower()
    # LLM mode is OFF unless an app-wide spend cap is configured (D-024).
    llm_spend_cap_usd: float = float(os.getenv("LLM_SPEND_CAP_USD", "0") or 0)
    # Extra browser origins allowed on mutating requests (comma-separated); same-origin always allowed.
    allowed_origins: tuple[str, ...] = tuple(
        o.strip()
        for o in os.getenv("SENTINEL_ALLOWED_ORIGINS", "http://localhost:5173").split(",")
        if o.strip()
    )

    @property
    def llm_configured(self) -> bool:
        key = self.groq_api_key if self.llm_provider == "groq" else self.anthropic_api_key
        model = self.groq_model if self.llm_provider == "groq" else self.anthropic_model
        return bool(key and model and self.llm_spend_cap_usd > 0)


settings = Settings()


@dataclass(frozen=True)
class AnalystLimits:
    """Bounds of the analyst loop (CLAUDE.md §6) and the approved Phase 3 budget."""

    max_rounds: int = 4
    max_tool_calls: int = 8
    max_records: int = 50
    recent_messages: int = 12
    deadline_s: float = 20.0
    request_timeout_s: float = 8.0  # per provider request; SDK retries disabled
    max_output_tokens: int = 2048  # per round (Anthropic max_tokens / Groq max_completion_tokens)
    effort: str = "low"
    session_queries: int = 15  # LLM-attempted analyst queries per session
    session_summaries: int = 3  # LLM summaries per session (cached by mission revision)
    max_in_flight: int = 2  # provider calls in flight per process; over it -> fallback "busy"
    question_max_chars: int = 500


ANALYST = AnalystLimits()

# USD per million tokens: (prompt-token ceiling of the tier, input, output). Verified 2026-12-09:
# Anthropic https://platform.claude.com/docs/en/about-claude/pricing (Haiku 5.5, two tiers);
# Groq https://console.groq.com/docs/models (gpt-oss). Spend = actual usage tokens x these prices.
# A model without a listed price cannot run in LLM mode (spend could not be bounded).
PRICES: dict[tuple[str, str], tuple[tuple[float, float, float], ...]] = {
    ("anthropic", "claude-haiku-5-5"): ((100_000, 0.10, 0.50), (float("inf"), 0.50, 2.50)),
    ("groq", "openai/gpt-oss-120b"): ((float("inf"), 0.33, 0.71),),
    ("groq", "openai/gpt-oss-20b"): ((float("inf"), 0.17, 0.36),),
}
# Production Groq models confirmed tool-capable in Groq's docs (approved allowlist).
GROQ_MODELS: tuple[str, ...] = ("openai/gpt-oss-120b", "openai/gpt-oss-20b")


def request_cost_usd(provider: str, model: str, input_tokens: int, output_tokens: int) -> float:
    for ceiling, inp, out in PRICES[(provider, model)]:
        if input_tokens <= ceiling:
            return (input_tokens * inp + output_tokens * out) / 1_000_000
    raise ValueError("no price tier")  # unreachable: last tier is unbounded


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
