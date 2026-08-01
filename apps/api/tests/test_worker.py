"""``execute_run_task`` (ADR 0013 §4a/§8): runs Celery in eager/synchronous mode (see
``conftest.celery_eager``) — no real Redis needed. Reuses the real ``run_suite``/``evaluate_gate``/
``ingest_report``; the only thing mocked is the HTTP target's response (via ``respx``), so SSRF
validation runs for real against a genuine public IP literal.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
import respx
from httpx import Response
from sqlalchemy.orm import Session

from auditlm_api.models import RunRequestRow, RunRow
from auditlm_api.tasks import execute_run_task
from auditlm_core.schemas.enums import RunStatus

# A real public IP literal (Google DNS) — SSRF validation passes for real; respx intercepts the
# actual HTTP call so nothing is ever sent over the network.
ALLOWED_TARGET = "http://8.8.8.8/answer"


def _make_request_row(
    db_session: Session,
    *,
    suite_key: str = "support-bot-http",
    target_url: str = ALLOWED_TARGET,
) -> str:
    request_id = f"reqrun_{uuid4().hex[:8]}"
    now = datetime.now(UTC)
    db_session.add(
        RunRequestRow(
            id=request_id,
            client_request_id=None,
            status=RunStatus.PENDING.value,
            suite_key=suite_key,
            target_url=target_url,
            target_headers={},
            requested_by="test",
            run_id=None,
            error=None,
            created_at=now,
            updated_at=now,
        )
    )
    db_session.commit()
    return request_id


class TestWorkerSuccessPath:
    @respx.mock
    def test_triggered_run_executes_and_ingests(self, db_session: Session) -> None:
        respx.post("http://8.8.8.8/answer").mock(
            return_value=Response(200, json={"answer": "not the expected answer"})
        )
        request_id = _make_request_row(db_session)

        execute_run_task.delay(request_id)

        db_session.expire_all()
        row = db_session.get(RunRequestRow, request_id)
        assert row is not None
        assert row.status == RunStatus.SUCCEEDED.value
        assert row.run_id is not None
        assert row.error is None

        ingested = db_session.get(RunRow, row.run_id)
        assert ingested is not None
        assert ingested.case_count == 6
        assert ingested.suite_id == "support-bot-http"


class TestWorkerFailurePaths:
    def test_ssrf_blocked_target_fails_gracefully(self, db_session: Session) -> None:
        request_id = _make_request_row(db_session, target_url="http://127.0.0.1:9999/answer")

        execute_run_task.delay(request_id)  # must not raise

        db_session.expire_all()
        row = db_session.get(RunRequestRow, request_id)
        assert row is not None
        assert row.status == RunStatus.FAILED.value
        assert row.run_id is None
        assert "disallowed address" in (row.error or "")

    def test_unknown_suite_key_fails_gracefully(self, db_session: Session) -> None:
        request_id = _make_request_row(db_session, suite_key="does-not-exist")

        execute_run_task.delay(request_id)  # must not raise

        db_session.expire_all()
        row = db_session.get(RunRequestRow, request_id)
        assert row is not None
        assert row.status == RunStatus.FAILED.value
        assert "not registered" in (row.error or "")

    def test_run_suite_exception_fails_gracefully_and_worker_survives(
        self, db_session: Session, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _boom(*args: object, **kwargs: object) -> None:
            raise RuntimeError("simulated run_suite crash")

        monkeypatch.setattr("auditlm_api.tasks.run_suite", _boom)
        request_id = _make_request_row(db_session)

        execute_run_task.delay(request_id)  # must not raise — this is the "worker survives" proof

        db_session.expire_all()
        row = db_session.get(RunRequestRow, request_id)
        assert row is not None
        assert row.status == RunStatus.FAILED.value
        assert "run failed" in (row.error or "")

    def test_unknown_request_id_is_a_silent_no_op(self, db_session: Session) -> None:
        execute_run_task.delay("reqrun_does_not_exist")  # must not raise
