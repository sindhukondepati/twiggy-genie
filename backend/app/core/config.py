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

    # Authentication (Phase 2)
    jwt_secret_key: str = "replace-with-a-strong-random-secret-key"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60

    # Order confirmations (Phase 4)
    order_confirmation_expire_minutes: int = 15

    # MCP & AI Agent (Phase 6 - configurable provider, Groq default)
    llm_provider: str = "groq"
    llm_timeout_seconds: float = 30.0

    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_max_retries: int = 0

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_timeout_seconds: float = 30.0

    mcp_server_url: str = "http://127.0.0.1:8000/mcp"
    mcp_timeout_seconds: float = 30.0
    high_value_order_threshold: int = 2000

    # Evaluation token safeguard (Phase 8)
    eval_token_rate_limit_per_minute: int = 120

    # CORS configuration (comma-separated origins; never use "*" with credentials)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    def get_cors_origins(self) -> list[str]:
        """Parse comma-separated CORS origins and disallow wildcard with credentials."""
        if self.app_env.strip().lower() == "production" and "cors_origins" not in self.model_fields_set:
            return []
        origins = [item.strip().rstrip("/") for item in self.cors_origins.split(",") if item.strip()]
        if "*" in origins:
            raise ValueError("CORS_ORIGINS cannot contain '*' when credentialed requests are enabled.")
        return origins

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
