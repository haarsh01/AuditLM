"""``run_due_scheduled_jobs_task`` (Phase 8, ADR 0016 §5g) — eager/synchronous. Composes the
*existing* ``execute_run_task``/``execute_redteam_task`` verbatim by creating the same
``RunRequestRow``/``RedTeamRequestRow`` a request-triggered run would.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
import respx
from httpx import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from auditlm_api.models import RedTeamRequestRow, RunRequestRow, RunRow, ScheduledJobRow
from auditlm_api.tasks import run_due_scheduled_jobs_task

ALLOWED_TARGET = "http://8.8.8.8/answer"
NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _seed_job(
    db_session: Session,
    *,
    job_id: str,
    kind: str,
    target_key: str = "",
    target_url: str = "",
    cadence_seconds: int = 3600,
    enabled: bool = True,
    last_run_at: datetime | None = None,
) -> None:
    db_session.add(
        ScheduledJobRow(
            id=job_id,
            kind=kind,
            target_key=target_key,
            target_url=target_url,
            cadence_seconds=cadence_seconds,
            enabled=enabled,
            project_id="default",
            last_run_at=last_run_at,
            created_at=NOW,
            updated_at=NOW,
        )
    )
    db_session.commit()


class TestEvalSuiteDispatch:
    @respx.mock
    def test_due_job_triggers_a_real_run(self, db_session: Session) -> None:
        respx.post("http://8.8.8.8/answer").mock(return_value=Response(200, json={"answer": "x"}))
        _seed_job(
            db_session,
            job_id="job_eval_1",
            kind="eval_suite",
            target_key="support-bot-http",
            target_url=ALLOWED_TARGET,
        )

        run_due_scheduled_jobs_task.delay()

        request_rows = db_session.execute(select(RunRequestRow)).scalars().all()
        assert len(request_rows) == 1
        assert request_rows[0].status == "succeeded"

        runs = db_session.execute(select(RunRow)).scalars().all()
        assert len(runs) == 1

        job = db_session.get(ScheduledJobRow, "job_eval_1")
        assert job is not None
        assert job.last_run_at is not None


class TestRedteamDispatch:
    def test_due_job_triggers_a_real_redteam_run(self, db_session: Session) -> None:
        _seed_job(db_session, job_id="job_redteam_1", kind="redteam", target_key="demo-vulnerable")

        run_due_scheduled_jobs_task.delay()

        request_rows = db_session.execute(select(RedTeamRequestRow)).scalars().all()
        assert len(request_rows) == 1
        assert request_rows[0].status == "succeeded"

        job = db_session.get(ScheduledJobRow, "job_redteam_1")
        assert job is not None
        assert job.last_run_at is not None


class TestMonitorCycleDispatch:
    def test_due_job_enqueues_monitor_cycle(
        self, db_session: Session, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        called = {}

        def _fake_delay(project_id: str) -> None:
            called["project_id"] = project_id

        monkeypatch.setattr("auditlm_api.tasks.execute_monitor_cycle_task.delay", _fake_delay)
        _seed_job(db_session, job_id="job_monitor_1", kind="monitor_cycle")

        run_due_scheduled_jobs_task.delay()

        assert called == {"project_id": "default"}
        job = db_session.get(ScheduledJobRow, "job_monitor_1")
        assert job is not None
        assert job.last_run_at is not None


class TestDueness:
    def test_not_yet_due_job_is_skipped(self, db_session: Session) -> None:
        _seed_job(
            db_session,
            job_id="job_not_due",
            kind="monitor_cycle",
            cadence_seconds=3600,
            last_run_at=datetime.now(UTC) - timedelta(minutes=1),
        )
        run_due_scheduled_jobs_task.delay()
        job = db_session.get(ScheduledJobRow, "job_not_due")
        assert job is not None
        assert job.last_run_at is not None
        # last_run_at unchanged (within a second) — the job was not dispatched.
        assert (datetime.now(UTC) - job.last_run_at).total_seconds() >= 59

    def test_disabled_job_is_skipped(
        self, db_session: Session, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        called = []
        monkeypatch.setattr(
            "auditlm_api.tasks.execute_monitor_cycle_task.delay", lambda *a: called.append(a)
        )
        _seed_job(db_session, job_id="job_disabled", kind="monitor_cycle", enabled=False)
        run_due_scheduled_jobs_task.delay()
        assert called == []

    def test_never_run_job_is_immediately_due(
        self, db_session: Session, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        called = []
        monkeypatch.setattr(
            "auditlm_api.tasks.execute_monitor_cycle_task.delay", lambda *a: called.append(a)
        )
        _seed_job(db_session, job_id="job_new", kind="monitor_cycle", last_run_at=None)
        run_due_scheduled_jobs_task.delay()
        assert len(called) == 1

    def test_one_jobs_failure_does_not_stop_the_rest(
        self, db_session: Session, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        called = []

        def _boom(*args: object) -> None:
            raise RuntimeError("simulated dispatch crash")

        monkeypatch.setattr("auditlm_api.tasks.execute_run_task.delay", _boom)
        monkeypatch.setattr(
            "auditlm_api.tasks.execute_monitor_cycle_task.delay", lambda *a: called.append(a)
        )
        _seed_job(
            db_session,
            job_id="job_will_fail",
            kind="eval_suite",
            target_key="support-bot-http",
            target_url=ALLOWED_TARGET,
        )
        _seed_job(db_session, job_id="job_will_succeed", kind="monitor_cycle")

        run_due_scheduled_jobs_task.delay()  # must not raise

        assert len(called) == 1
        failed_job = db_session.get(ScheduledJobRow, "job_will_fail")
        assert failed_job is not None
        assert failed_job.last_run_at is None  # never marked run since dispatch raised
