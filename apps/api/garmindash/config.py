"""Application settings (pydantic-settings), env-driven.

One cached :class:`Settings` instance is the single source of runtime
configuration. Everything reads from the environment / ``.env`` so no secret or
host-specific value is ever hard-coded. See docs/ARCHITECTURE.md §2, §8.2.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Known-insecure default so dev "just works". ``create_app`` refuses to start a
# prod app while this (or any <32-byte value) is the active SESSION_SECRET.
DEV_SESSION_SECRET = "dev-insecure-session-secret-change-me-please-32b"


class Settings(BaseSettings):
    """Runtime configuration resolved from environment / ``.env``."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Environment / logging -------------------------------------------
    environment: Literal["dev", "prod", "test"] = "dev"
    log_level: str = "INFO"

    # --- Database --------------------------------------------------------
    database_url: str = Field(
        default="postgresql+asyncpg://garmindash:garmindash@timescaledb:5432/garmindash",
        description="Async SQLAlchemy DSN (asyncpg driver).",
    )

    # --- Auth / session --------------------------------------------------
    session_secret: str = Field(
        default=DEV_SESSION_SECRET,
        description=(
            "HMAC key signing our own 'gd.session.*' cookies (not iron-session "
            "Fe26.2 seals). MUST be >=32 bytes and non-default in prod; "
            "create_app refuses to start otherwise."
        ),
    )
    session_cookie_name: str = "garmindash_session"
    owner_password: str = Field(
        default="",
        description=(
            "Single-user login password for POST /api/auth/login. Empty in prod "
            "means login is disabled (endpoint returns 503) — set it to enable "
            "auth. In dev the default password 'dev' is also accepted."
        ),
    )

    # --- Feature flags (default OFF / fail-closed) -----------------------
    enable_sync: bool = False
    enable_egress: bool = False
    enable_metrics: bool = False

    # Serve deterministic mock data instead of querying the DB. Default True so
    # the app + unit tests run without a database; production sets
    # USE_MOCK_DATA=false (with DATABASE_URL) to serve real ingested data.
    use_mock_data: bool = True

    # --- LLM model aliases (§8.2) ----------------------------------------
    llm_default_alias: str = "local-qwen"
    llm_local_model: str = "ollama_chat/qwen3:32b"
    ollama_host: str = "http://localhost:11434"
    anthropic_model: str = "claude-haiku-4-5"
    anthropic_model_high: str = "claude-opus-4-8"
    openai_model: str = "gpt-4.1-mini"
    anthropic_api_key: str = ""
    openai_api_key: str = ""

    # --- Paths -----------------------------------------------------------
    data_dir: Path = Path("/data")
    tokenstore_path: Path = Path("/data/garminconnect")
    upload_dir: Path = Path("/data/uploads")

    # --- CORS ------------------------------------------------------------
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"],
    )

    @property
    def is_prod(self) -> bool:
        return self.environment == "prod"

    @property
    def is_dev(self) -> bool:
        return self.environment == "dev"


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide cached :class:`Settings` instance."""
    return Settings()
