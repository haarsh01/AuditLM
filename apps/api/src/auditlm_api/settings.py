"""Service configuration (env-only, per ADR 0012 — no secret ever committed).

``AUDITLM_API_TOKEN`` unset means every write is rejected (fail closed, never an unauthenticated
default-on write path). ``AUDITLM_API_REQUIRE_AUTH_FOR_READS`` defaults ``False`` (single-org/local
dev posture, ADR 0012) but can be flipped on per-deployment.
"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AUDITLM_API_", extra="ignore")

    database_url: str = "postgresql+psycopg://localhost/auditlm"
    token: str | None = None
    require_auth_for_reads: bool = False
    cors_origins: list[str] = ["http://localhost:3000"]


def get_settings() -> Settings:
    return Settings()


__all__ = ["Settings", "get_settings"]
