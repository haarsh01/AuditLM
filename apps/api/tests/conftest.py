"""Shared fixtures. Runs against a real PostgreSQL database — JSONB behavior is not faked on
SQLite. Set ``AUDITLM_API_TEST_DATABASE_URL`` to point elsewhere; defaults to a local
``auditlm_api_test`` database (see apps/api/README.md).

Auth (ADR 0014): the shared ``AUDITLM_API_TOKEN`` is gone — every guarded route now resolves a
per-principal API key. ``client`` mints one operator-role key and sends it as the default bearer
token on every request, so the ~30 pre-existing calls that never touched auth continue to work
unedited; ``auth_headers`` exposes that same key explicitly for tests that already pass
``headers=auth_headers``. ``viewer_auth_headers``/``admin_auth_headers`` mint the other two roles
for permission-matrix tests that need to override the client's operator default."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path

os.environ.setdefault(
    "AUDITLM_API_DATABASE_URL",
    os.environ.get(
        "AUDITLM_API_TEST_DATABASE_URL", "postgresql+psycopg://localhost/auditlm_api_test"
    ),
)
# Used only by the dedicated bootstrap-admin test (test_rbac.py) — harmless to set globally
# since nothing runs `ensure_bootstrap_admin` implicitly (an explicit CLI/test call, never
# automatic).
os.environ.setdefault("AUDITLM_API_ADMIN_BOOTSTRAP_KEY", "test-admin-bootstrap-key")
# Phase 7 (ADR 0015): the settings default points at the real evals/adversarial/ path in the repo
# (matching the CLI's own default) — tests must never write there. A fresh temp dir per test
# session keeps confirmed-exploit regression cases from one run bleeding into the next.
_REDTEAM_TEST_DIR = tempfile.mkdtemp(prefix="auditlm_redteam_test_")
os.environ.setdefault(
    "AUDITLM_API_REDTEAM_REGRESSION_SUITE_PATH",
    str(Path(_REDTEAM_TEST_DIR) / "redteam_confirmed.jsonl"),
)
os.environ.setdefault("AUDITLM_API_REDTEAM_OUTPUT_DIR", str(Path(_REDTEAM_TEST_DIR) / "output"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Engine, create_engine, text  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from auditlm_api import models  # noqa: E402,F401  (registers tables on Base.metadata)
from auditlm_api.auth import Role, issue_key  # noqa: E402
from auditlm_api.celery_app import celery_app  # noqa: E402
from auditlm_api.db import Base, get_db  # noqa: E402
from auditlm_api.main import app  # noqa: E402
from auditlm_api.models import ApiKeyRow  # noqa: E402
from auditlm_api.settings import get_settings  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def celery_eager() -> None:
    """Every test in this suite runs Celery in eager/synchronous mode (ADR 0013 §8) — no real
    Redis needed. A task's ``.delay()`` executes in-process immediately, in the calling thread."""
    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = True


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


def _mint_key(db_session: Session, role: Role, name: str) -> str:
    issued = issue_key()
    db_session.add(
        ApiKeyRow(
            id=issued.id,
            name=name,
            role=role.value,
            key_hash=issued.key_hash,
            key_salt=issued.salt,
            key_prefix=issued.prefix,
            created_at=datetime.now(UTC),
            revoked_at=None,
        )
    )
    db_session.commit()
    return issued.raw_key


@pytest.fixture
def operator_key(db_session: Session) -> str:
    return _mint_key(db_session, Role.OPERATOR, "test-operator")


@pytest.fixture
def viewer_key(db_session: Session) -> str:
    return _mint_key(db_session, Role.VIEWER, "test-viewer")


@pytest.fixture
def admin_key(db_session: Session) -> str:
    return _mint_key(db_session, Role.ADMIN, "test-admin")


@pytest.fixture
def client(db_session: Session, operator_key: str) -> Generator[TestClient, None, None]:
    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session
        db_session.commit()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        test_client.headers["Authorization"] = f"Bearer {operator_key}"
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def auth_headers(operator_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {operator_key}"}


@pytest.fixture
def viewer_auth_headers(viewer_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {viewer_key}"}


@pytest.fixture
def admin_auth_headers(admin_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {admin_key}"}
