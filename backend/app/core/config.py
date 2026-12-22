from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
SEED_DATA_DIR = BACKEND_DIR / "data" / "seed"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    app_env: str = "development"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    service_name: str = "twiggy-genie"

    database_url: str = "postgresql+psycopg://postgres:CHANGE_ME@localhost:5432/twiggy_genie"
    test_database_url: str | None = None

    # Reserved for upcoming phases (not used in Phase 1).
    jwt_secret_key: str = "replace-with-a-strong-random-secret-key"
    gemini_api_key: str = ""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
