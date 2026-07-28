"""
app/core/settings.py
────────────────────
Application settings loaded from environment variables / .env file.
Uses pydantic-settings so every value is typed, validated on startup,
and never hardcoded.
"""
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralised, immutable configuration for Social Media Studio.

    All values can be overridden via environment variables or a .env file.
    The class is intentionally flat — no nested models — for easy reference.
    """

    # ── Database ──────────────────────────────────────────────────────────────
    DATABASE_URL: str = "sqlite:///./social_studio.db"

    # ── AI Provider ───────────────────────────────────────────────────────────
    AI_PROVIDER: Literal["gemini", "openai", "mock", "groq"] = "gemini"
    GEMINI_API_KEY: str = ""
    OPENAI_API_KEY: str = ""
    GROQ_API_KEY: str = ""

    # ── Encryption ────────────────────────────────────────────────────────────
    # 32-byte key encoded as base64.
    # Generate: python -c "import os,base64; print(base64.b64encode(os.urandom(32)).decode())"
    ENCRYPTION_KEY: str = ""

    # ── Webhook ───────────────────────────────────────────────────────────────
    WEBHOOK_SECRET: str = "dev-webhook-secret"

    # ── Scheduler ─────────────────────────────────────────────────────────────
    SCHEDULER_POLL_INTERVAL: int = 5    # seconds (dev=5, prod=60)
    MAX_PUBLISH_RETRIES: int = 5

    # ── External Fake Platform ────────────────────────────────────────────────
    # Adapters connect to this URL as HTTP clients — we never implement the server.
    FAKE_PLATFORM_BASE_URL: str = "http://localhost:9000"

    # ── Image Processing ──────────────────────────────────────────────────────
    STORAGE_BASE_DIR: str = "storage"
    BRAND_OVERLAY_ENABLED: bool = True
    BRAND_NAME: str = "Social Studio"

    # ── App ───────────────────────────────────────────────────────────────────
    APP_NAME: str = "Social Media Studio"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        # Extra env vars are silently ignored — keeps things forward-compatible.
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return the cached singleton Settings instance.

    Using lru_cache ensures .env is parsed exactly once per process.
    In tests, call get_settings.cache_clear() to reload from a patched env.
    """
    return Settings()
