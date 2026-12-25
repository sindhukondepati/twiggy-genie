from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
SEED_DATA_DIR = BACKEND_DIR / "data" / "seed"


MIN_JWT_SECRET_BYTES = 32
_PRODUCTION_ENV_NAMES = frozenset({"production", "prod"})
_KNOWN_PLACEHOLDER_JWT_SECRETS = frozenset(
    {
        "replace-with-a-strong-random-secret-key",
        "replace-with-a-strong-random-secret",
        "change-me",
        "change_me",
        "changeme",
        "secret",
        "your-secret-key",
        "jwt-secret",
        "default-secret",
        "supersecret",
        "dev-secret",
    }
)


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
    # Comma-separated Host header allowlist for FastMCP DNS rebinding protection.
    # Supports exact hostnames ("mcp.example.com") or port wildcards ("127.0.0.1:*").
    mcp_allowed_hosts: str = "127.0.0.1:*,localhost:*,[::1]:*,testserver"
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

    def get_mcp_allowed_hosts(self) -> list[str]:
        """Parse comma-separated MCP Host allowlist; reject wildcards and empty lists."""
        hosts = [item.strip() for item in self.mcp_allowed_hosts.split(",") if item.strip()]
        if not hosts:
            raise ValueError("MCP_ALLOWED_HOSTS cannot be empty.")
        for host in hosts:
            if host in ("*", "*:*", ":*"):
                raise ValueError(f"MCP_ALLOWED_HOSTS cannot contain wildcard host '{host}'.")
            if "*" in host and not host.endswith(":*"):
                raise ValueError(
                    f"MCP_ALLOWED_HOSTS entry '{host}' only supports trailing ':*' port wildcards."
                )
            if host.endswith(":*") and not host[:-2].strip():
                raise ValueError(f"MCP_ALLOWED_HOSTS entry '{host}' is missing a base hostname.")
        return list(dict.fromkeys(hosts))

    def get_mcp_allowed_origins(self) -> list[str]:
        """Build explicit origin allowlist for FastMCP without wildcard origins."""
        defaults = ["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"]
        cors = self.get_cors_origins()
        return list(dict.fromkeys(defaults + cors))

    def validate_jwt_secret(self) -> str:
        """Validate JWT_SECRET_KEY without ever including secret values in errors.

        In production (`APP_ENV=production` or `prod`), rejects missing, blank,
        known placeholder, or weak (< 32 UTF-8 bytes) secrets. Non-production
        environments continue working with any explicitly configured non-empty secret.
        """
        secret = self.jwt_secret_key
        if not secret or not secret.strip():
            raise ValueError("JWT_SECRET_KEY must not be empty.")

        if self.app_env.strip().lower() in _PRODUCTION_ENV_NAMES:
            normalized = secret.strip().lower()
            if (
                normalized in _KNOWN_PLACEHOLDER_JWT_SECRETS
                or normalized.startswith("replace-with-")
            ):
                raise ValueError(
                    "JWT_SECRET_KEY must not use a placeholder or default value in production."
                )
            if len(secret.encode("utf-8")) < MIN_JWT_SECRET_BYTES:
                raise ValueError(
                    f"JWT_SECRET_KEY must be at least {MIN_JWT_SECRET_BYTES} bytes in production."
                )
        return secret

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
