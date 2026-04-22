"""Environment-level settings.

Identity, personality, and place live in `entity/config.yaml` (see
`foundation/core/entity_config.py`). Only API keys, URLs, and
infrastructure knobs belong here.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment configuration."""

    # ── Database ─────────────────────────────────────────
    DATABASE_URL: str = ""

    # ── Model providers ──────────────────────────────────
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""

    # ── Service / callback ───────────────────────────────
    AGENTS_API_KEY: str = ""
    AGENTS_BASE_URL: str = "http://localhost:8001"

    # ── Chat UI auth ─────────────────────────────────────
    CHAT_USERNAME: str = "admin"
    CHAT_PASSWORD: str = ""

    # ── Intuno network ───────────────────────────────────
    INTUNO_URL: str = "http://localhost:8000"
    INTUNO_API_KEY: str = ""
    INTUNO_TOKEN: str = ""

    # ── Optional environmental ───────────────────────────
    OPENWEATHERMAP_API_KEY: str = ""

    # ── Entity config location ───────────────────────────
    # Path to the directory containing config.yaml and
    # identity/appearance/style markdown + seeds JSON.
    ENTITY_DIR: str = "./entity"

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        case_sensitive=False,
    )


settings = Settings()
