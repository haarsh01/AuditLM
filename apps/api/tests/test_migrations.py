"""Alembic upgrade/downgrade applies cleanly to an empty database (ADR 0012 §8/§9). Uses its own
throwaway database — never the shared ``auditlm_api_test`` database the other fixtures manage via
``Base.metadata.create_all``/``drop_all``, so the two schema-management strategies never collide.
"""

from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

APPS_API_DIR = Path(__file__).resolve().parents[1]
MAINTENANCE_URL = "postgresql://localhost/postgres"
MIGRATION_TEST_DB = "auditlm_api_migration_test"
MIGRATION_TEST_URL = f"postgresql+psycopg://localhost/{MIGRATION_TEST_DB}"


@pytest.fixture
def migration_db_url() -> Generator[str, None, None]:
    with psycopg.connect(MAINTENANCE_URL, autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{MIGRATION_TEST_DB}"')
        conn.execute(f'CREATE DATABASE "{MIGRATION_TEST_DB}"')
    # env.py resolves its connection URL from Settings (env-var-driven), not from whatever the
    # Config object is handed — swap the env var for the duration of the test so it targets this
    # throwaway database instead of the shared `auditlm_api_test` one conftest.py points at.
    previous = os.environ.get("AUDITLM_API_DATABASE_URL")
    os.environ["AUDITLM_API_DATABASE_URL"] = MIGRATION_TEST_URL
    try:
        yield MIGRATION_TEST_URL
    finally:
        if previous is not None:
            os.environ["AUDITLM_API_DATABASE_URL"] = previous
        with psycopg.connect(MAINTENANCE_URL, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{MIGRATION_TEST_DB}"')


def _alembic_config(db_url: str) -> Config:
    cfg = Config(str(APPS_API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(APPS_API_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def test_upgrade_head_creates_every_table(migration_db_url: str) -> None:
    command.upgrade(_alembic_config(migration_db_url), "head")

    engine = create_engine(migration_db_url)
    tables = set(inspect(engine).get_table_names())
    engine.dispose()

    assert {
        "runs",
        "findings",
        "comparisons",
        "judge_certificates",
        "human_annotations",
        "policies",
        "run_requests",
        "api_keys",
        "audit_log",
        "redteam_requests",
        "production_traces",
        "feedback_events",
        "drift_reports",
        "health_signals",
        "scheduled_jobs",
        "rate_limit_counters",
        "alembic_version",
    } <= tables


def test_downgrade_base_removes_every_table(migration_db_url: str) -> None:
    cfg = _alembic_config(migration_db_url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")

    engine = create_engine(migration_db_url)
    tables = set(inspect(engine).get_table_names())
    engine.dispose()

    assert tables == {"alembic_version"} or tables == set()
