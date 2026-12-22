"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the AI interviewer server."""

    gemini_api_key: str
    live_model: str
    eval_model: str
    host: str
    port: int
    db_path: Path

    @property
    def live_enabled(self) -> bool:
        """Return True when a non-placeholder Gemini API key is configured."""
        key = self.gemini_api_key.strip()
        return bool(key) and key != "your_gemini_api_key_here"


def get_settings() -> Settings:
    """Read settings from the current process environment."""
    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
        live_model=os.getenv("LIVE_MODEL", "gemini-3.8-live"),
        eval_model=os.getenv("EVAL_MODEL", "gemini-4-hydrogen"),
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        db_path=Path(os.getenv("DB_PATH", "interviews.db")),
    )
