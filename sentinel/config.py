"""Server-side settings. Secrets are read here only and never returned, logged or exposed."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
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

    @property
    def llm_configured(self) -> bool:
        return bool(self.anthropic_api_key and self.anthropic_model)


settings = Settings()
