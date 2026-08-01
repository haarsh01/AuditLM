"""``GET /production-traces``, ``GET /drift-reports[/:id]``, ``GET /health-signals[/:id]``
(Phase 8, ADR 0016) — read endpoints over what the monitor cycle produces, seeded directly here
since the monitor cycle itself is tested separately (``test_monitor_cycle_task.py``)."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from auditlm_api.models import DriftReportRow, HealthSignalRow, ProductionTraceRow
from auditlm_core.schemas.enums import SpanKind
from auditlm_core.schemas.ids import ApplicationVersionId, CaseId, ProjectId, SpanId, TraceId
from auditlm_core.schemas.monitoring import (
    DriftMetric,
    DriftReport,
    HealthSignal,
    HealthStatus,
    ProductionTraceRecord,
    TraceSource,
)
from auditlm_core.schemas.trace import Span, Trace

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _seed_production_trace(db_session: Session) -> None:
    span = Span(
        span_id=SpanId("span_1"),
        kind=SpanKind.MODEL,
        name="chat",
        start_time=NOW,
        end_time=NOW,
        status="ok",
    )
    trace = Trace(
        trace_id=TraceId("trace_1"),
        project_id=ProjectId("proj_1"),
        target_version_id=ApplicationVersionId("v1"),
        case_id=CaseId("prod_1"),
        start_time=NOW,
        end_time=NOW,
        status="ok",
        spans=[span],
    )
    record = ProductionTraceRecord(
        id="ptrace_trace_1", trace=trace, source=TraceSource.OTLP, ingested_at=NOW
    )
    db_session.add(
        ProductionTraceRow(
            id=record.id,
            project_id="proj_1",
            trace_id="trace_1",
            source="otlp",
            status="ok",
            sampled_for_eval=False,
            ingested_at=NOW,
            data=record.model_dump(mode="json"),
        )
    )
    db_session.commit()


def _seed_drift_report(db_session: Session) -> str:
    report = DriftReport(
        id="drift_1",
        project_id="proj_1",
        baseline_window_start=NOW,
        baseline_window_end=NOW,
        current_window_start=NOW,
        current_window_end=NOW,
        metrics=[
            DriftMetric(
                metric="rubric_judge",
                baseline_n=10,
                current_n=10,
                baseline_mean=0.9,
                current_mean=0.5,
                psi=0.5,
                ks_statistic=0.4,
                ks_p_value=0.01,
                effect_size=0.8,
                drifted=True,
            )
        ],
        baseline_failure_rate=0.05,
        current_failure_rate=0.2,
        failure_rate_delta=0.15,
        baseline_injection_rate=0.0,
        current_injection_rate=0.0,
        injection_rate_delta=0.0,
        generated_at=NOW,
    )
    db_session.add(
        DriftReportRow(
            id=report.id, project_id="proj_1", generated_at=NOW, data=report.model_dump(mode="json")
        )
    )
    db_session.commit()
    return report.id


def _seed_health_signal(db_session: Session, drift_report_id: str | None) -> str:
    signal = HealthSignal(
        id="health_1",
        project_id="proj_1",
        window_start=NOW,
        window_end=NOW,
        status=HealthStatus.ROLLBACK_RECOMMENDED,
        reasons=["1 metric drifted"],
        rule_outcomes=[],
        drift_report_id=drift_report_id,
        gate_decision_id="gate_1",
        evaluated_at=NOW,
    )
    db_session.add(
        HealthSignalRow(
            id=signal.id,
            project_id="proj_1",
            status=signal.status.value,
            evaluated_at=NOW,
            drift_report_id=drift_report_id,
            data=signal.model_dump(mode="json"),
        )
    )
    db_session.commit()
    return signal.id


class TestProductionTraces:
    def test_list_returns_seeded_trace(
        self, client: TestClient, db_session: Session, auth_headers: dict[str, str]
    ) -> None:
        _seed_production_trace(db_session)
        response = client.get("/production-traces", headers=auth_headers)
        assert response.status_code == 200
        assert len(response.json()) == 1

    def test_viewer_can_read(
        self, client: TestClient, db_session: Session, viewer_auth_headers: dict[str, str]
    ) -> None:
        _seed_production_trace(db_session)
        response = client.get("/production-traces", headers=viewer_auth_headers)
        assert response.status_code == 200

    def test_without_token_is_401(self, client: TestClient) -> None:
        assert client.get("/production-traces", headers={"Authorization": ""}).status_code == 401


class TestDriftReports:
    def test_list_and_get(
        self, client: TestClient, db_session: Session, auth_headers: dict[str, str]
    ) -> None:
        report_id = _seed_drift_report(db_session)
        listed = client.get("/drift-reports", headers=auth_headers)
        assert listed.status_code == 200
        assert any(r["id"] == report_id for r in listed.json())

        fetched = client.get(f"/drift-reports/{report_id}", headers=auth_headers)
        assert fetched.status_code == 200
        assert fetched.json()["metrics"][0]["drifted"] is True

    def test_get_unknown_is_404(self, client: TestClient, auth_headers: dict[str, str]) -> None:
        assert client.get("/drift-reports/does-not-exist", headers=auth_headers).status_code == 404


class TestHealthSignals:
    def test_list_and_get(
        self, client: TestClient, db_session: Session, auth_headers: dict[str, str]
    ) -> None:
        report_id = _seed_drift_report(db_session)
        signal_id = _seed_health_signal(db_session, report_id)

        listed = client.get("/health-signals", headers=auth_headers)
        assert listed.status_code == 200
        assert any(s["id"] == signal_id for s in listed.json())

        fetched = client.get(f"/health-signals/{signal_id}", headers=auth_headers)
        assert fetched.status_code == 200
        assert fetched.json()["status"] == "rollback_recommended"
        assert fetched.json()["drift_report_id"] == report_id

    def test_get_unknown_is_404(self, client: TestClient, auth_headers: dict[str, str]) -> None:
        assert client.get("/health-signals/does-not-exist", headers=auth_headers).status_code == 404
