"""Shared fixtures. Runs against a real PostgreSQL database — JSONB behavior is not faked on
SQLite. Set ``AUDITLM_API_TEST_DATABASE_URL`` to point elsewhere; defaults to a local
``auditlm_api_test`` database (see apps/api/README.md)."""

from __future__ import annotations

import os
from collections.abc import Generator

os.environ.setdefault(
    "AUDITLM_API_DATABASE_URL",
    os.environ.get(
        "AUDITLM_API_TEST_DATABASE_URL", "postgresql+psycopg://localhost/auditlm_api_test"
    ),
)
os.environ["AUDITLM_API_TOKEN"] = "test-token"
os.environ["AUDITLM_API_REQUIRE_AUTH_FOR_READS"] = "false"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Engine, create_engine, text  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from auditlm_api import models  # noqa: E402,F401  (registers tables on Base.metadata)
from auditlm_api.db import Base, get_db  # noqa: E402
from auditlm_api.main import app  # noqa: E402
from auditlm_api.settings import get_settings  # noqa: E402


@pytest.fixture(scope="session")
def engine() -> Generator[Engine, None, None]:
    eng = create_engine(get_settings().database_url)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def db_session(engine: Engine) -> Generator[Session, None, None]:
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        # Reset for the next test — truncate rather than drop/recreate, so table structure is
        # only paid for once per session-scoped `engine`.
        with engine.begin() as conn:
            for table in reversed(Base.metadata.sorted_tables):
                conn.execute(text(f'TRUNCATE TABLE "{table.name}" CASCADE'))


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session
        db_session.commit()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {get_settings().token}"}
