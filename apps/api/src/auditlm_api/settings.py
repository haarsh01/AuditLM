"""Service configuration (env-only, per ADR 0012/0013/0014 — no secret ever committed).

Per-principal API keys (ADR 0014) replace the Phase 6B/6C shared ``AUDITLM_API_TOKEN``: every
endpoint is guarded by ``auth.require_permission``, which resolves a bearer token against the
``api_keys`` table — deny by default, no configurable "reads are open" mode. ``admin_bootstrap_key``
(``AUDITLM_API_ADMIN_BOOTSTRAP_KEY``) unset means no admin key exists until an operator sets it and
runs the bootstrap command — there is no default admin credential.

``content_capture_enabled`` defaults ``False`` (ADR 0006's off-by-default posture) — even when an
ingested case carries ``artifact_refs``, the evidence endpoint only resolves them when this is
explicitly turned on.
"""

from __future__ import annotations

from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AUDITLM_API_", extra="ignore")

    database_url: str = "postgresql+psycopg://localhost/auditlm"
    admin_bootstrap_key: str | None = None
    cors_origins: list[str] = ["http://localhost:3000"]

    # --- Phase 6C: worker/queue (ADR 0013) ---
    redis_url: str = "redis://localhost:6379/0"
    run_task_time_limit_seconds: int = 300
    run_task_soft_time_limit_seconds: int = 270
    max_queued_run_requests: int = 50
    default_run_max_cost_usd: float = 1.0

    # --- Phase 6C: object storage (ADR 0003/0013) ---
    storage_backend: Literal["local", "s3"] = "local"
    local_storage_path: str = ".auditlm/artifacts"
    s3_bucket: str = "auditlm-artifacts"
    s3_endpoint_url: str | None = None
    s3_region: str | None = None
    content_capture_enabled: bool = False

    # --- Phase 7: red-team service-mode trigger (ADR 0015) ---
    # A single, persistent path so the regression suite accumulates across triggers — never a
    # per-request scratch path, which would defeat the point of a re-test/comparison baseline.
    redteam_regression_suite_path: str = "evals/adversarial/redteam_confirmed.jsonl"
    redteam_output_dir: str = ".auditlm/redteam"


def get_settings() -> Settings:
    return Settings()


__all__ = ["Settings", "get_settings"]
