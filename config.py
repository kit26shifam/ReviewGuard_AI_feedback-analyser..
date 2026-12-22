"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    host: str = os.environ.get("REVIEWGUARD_HOST", "127.0.0.1")
    port: int = int(os.environ.get("REVIEWGUARD_PORT", "8000"))
    db_path: Path = Path(
        os.environ.get("REVIEWGUARD_DB_PATH", str(BASE_DIR / "data" / "reviewguard.db"))
    )
    ai_provider: str = os.environ.get("REVIEWGUARD_AI_PROVIDER", "auto").lower()
    openai_api_key: str = os.environ.get("OPENAI_API_KEY", "").strip()
    openai_model: str = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip()
    openai_base_url: str = os.environ.get(
        "OPENAI_BASE_URL", "https://api.openai.com/v1"
    ).rstrip("/")
    gemini_api_key: str = os.environ.get("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip()
    max_upload_bytes: int = int(
        os.environ.get("REVIEWGUARD_MAX_UPLOAD_BYTES", str(5 * 1024 * 1024))
    )

    @property
    def active_ai_mode(self) -> tuple[str, str]:
        """Return (mode, provider_label) without pretending live AI when unconfigured."""
        if self.ai_provider == "demo":
            return ("demo", "Deterministic Demo Engine")
        if self.ai_provider in ("openai", "auto") and self.openai_api_key:
            return ("live_ai", f"OpenAI ({self.openai_model})")
        if self.ai_provider in ("gemini", "auto") and self.gemini_api_key:
            return ("live_ai", f"Gemini ({self.gemini_model})")
        return ("demo", "Deterministic Demo Engine")


def get_settings() -> Settings:
    return Settings()
