"""Runtime configuration loaded from environment variables."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass


def _required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


@dataclass(frozen=True)
class Settings:
    """Configuration for the Telegram <-> Devin bridge."""

    telegram_bot_token: str
    devin_api_key: str
    devin_api_base: str
    webhook_secret: str
    db_path: str
    poll_interval_seconds: float
    poll_max_seconds: float
    log_level: str

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            telegram_bot_token=_required("TELEGRAM_BOT_TOKEN"),
            devin_api_key=_required("DEVIN_API_KEY"),
            devin_api_base=os.environ.get("DEVIN_API_BASE", "https://api.devin.ai"),
            webhook_secret=os.environ.get("WEBHOOK_SECRET") or secrets.token_urlsafe(32),
            db_path=os.environ.get("DB_PATH", "/data/state.sqlite3"),
            poll_interval_seconds=float(os.environ.get("POLL_INTERVAL_SECONDS", "4")),
            poll_max_seconds=float(os.environ.get("POLL_MAX_SECONDS", "1800")),
            log_level=os.environ.get("LOG_LEVEL", "INFO"),
        )
