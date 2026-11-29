"""Application configuration using Pydantic Settings."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "FootprintX API"
    app_version: str = "0.1.0"
    environment: str = "development"

    database_url: str = Field(
        "sqlite+aiosqlite:///./footprintx.db",
        description="SQLAlchemy async database URL",
    )

    cors_origins: list[str] = Field(
        ["http://localhost:5173", "http://127.0.0.1:5173"],
        description="Allowed CORS origins",
    )

    # Connector timeouts (seconds)
    connector_request_timeout: int = Field(10, description="Per-request timeout")
    connector_total_timeout: int = Field(30, description="Total investigation timeout")

    # Investigation depth limits (max connectors queried)
    depth_quick_limit: int = 3
    depth_standard_limit: int = 5
    depth_deep_limit: int = 7

    # Data retention (days)
    default_retention_days: int = 90

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
