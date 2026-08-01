"""``execute_monitor_cycle_task`` (Phase 8, ADR 0016 §5b-§5f) — eager/synchronous (see
``conftest.celery_eager``). Reuses the real ``run_suite``/``evaluate_gate``/``ingest_report``; the
default ``ONLINE_EVAL_EVALUATORS`` config uses the offline ``FakeProvider`` (a constant, always-
passing heuristic — see its own module docstring), so most scenarios here exercise the *pipeline*
end to end without needing every grading outcome to vary; the flagged-case/capture/alert scenarios
monkeypatch ``get_evaluator`` with a deterministic stub evaluator to force a specific outcome.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import respx
from httpx import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from auditlm_api.models import (
    AnnotationRow,
    DriftReportRow,
    HealthSignalRow,
    ProductionTraceRow,
    RunRow,
)
from auditlm_api.tasks import execute_monitor_cycle_task
from auditlm_core.schemas.enums import SpanKind
from auditlm_core.schemas.ids import ApplicationVersionId, CaseId, ProjectId, SpanId, TraceId
from auditlm_core.schemas.monitoring import ProductionTraceRecord, TraceSource
from auditlm_core.schemas.trace import Span, Trace

PROJECT = "monitor-cycle-test"


def _seed_trace(db_session: Session, n: int, *, minutes_ago: int = 0) -> None:
    # Must be real "now" (not a fixed historical constant, unlike most other fixture factories in
    # this repo) — the task's own rolling-window filter (ingested_at >= real_now - window_days)
    # would otherwise exclude every seeded row.
    ingested_at = datetime.now(UTC) - timedelta(minutes=minutes_ago)
    span = Span(
        span_id=SpanId(f"span_{n}"),
        kind=SpanKind.MODEL,
        name="chat",
        start_time=ingested_at,
        end_time=ingested_at,
        status="ok",
    )
    trace = Trace(
        trace_id=TraceId(f"trace_{n}"),
        project_id=ProjectId(PROJECT),
        target_version_id=ApplicationVersionId("v1"),
        case_id=CaseId(f"prod_{n}"),
        start_time=ingested_at,
        end_time=ingested_at,
        status="ok",
        spans=[span],
    )
    record = ProductionTraceRecord(
        id=f"ptrace_{n}", trace=trace, source=TraceSource.OTLP, ingested_at=ingested_at
    )
    db_session.add(
        ProductionTraceRow(
            id=record.id,
            project_id=PROJECT,
            trace_id=str(trace.trace_id),
            source="otlp",
            status="ok",
            sampled_for_eval=False,
            ingested_at=ingested_at,
            data=record.model_dump(mode="json"),
        )
    )
    db_session.commit()


@pytest.fixture(autouse=True)
def _small_window(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("AUDITLM_API_PRODUCTION_MIN_SAMPLES", "2")
    monkeypatch.setenv("AUDITLM_API_PRODUCTION_SAMPLE_FRACTION", "1.0")
    monkeypatch.setenv("AUDITLM_API_PRODUCTION_OUTPUT_DIR", str(tmp_path / "monitor"))
    monkeypatch.setenv("AUDITLM_API_PRODUCTION_CORPUS_PATH", str(tmp_path / "corpus.jsonl"))


class TestBelowMinSamples:
    def test_skips_when_too_few_traces(self, db_session: Session) -> None:
        _seed_trace(db_session, 1)
        execute_monitor_cycle_task.delay(PROJECT, seed=0)
        assert db_session.execute(select(RunRow)).scalars().all() == []


class TestFirstCycle:
    def test_ingests_run_and_produces_a_health_signal(self, db_session: Session) -> None:
        for i in range(3):
            _seed_trace(db_session, i)

        execute_monitor_cycle_task.delay(PROJECT, seed=0)

        runs = db_session.execute(select(RunRow)).scalars().all()
        assert len(runs) == 1
        assert runs[0].suite_id == "production-online-eval"
        assert runs[0].project_id == PROJECT

        signals = db_session.execute(select(HealthSignalRow)).scalars().all()
        assert len(signals) == 1
        # "degrading", not "healthy": ONLINE_EVAL_EVALUATORS' rubric_judge has no configured
        # Reliability Certificate, so every case carries untrusted_judge (Phase 2's own
        # can-never-PASS-uncertified guard) — this is the pre-existing gate guard firing exactly
        # as designed, not a defect in this phase's own logic.
        assert signals[0].status == "degrading"
        assert signals[0].drift_report_id is None  # first cycle — no prior window

        assert db_session.execute(select(DriftReportRow)).scalars().all() == []

        sampled_rows = (
            db_session.execute(
                select(ProductionTraceRow).where(ProductionTraceRow.sampled_for_eval.is_(True))
            )
            .scalars()
            .all()
        )
        assert len(sampled_rows) == 3


class TestSecondCycleComputesDrift:
    def test_drift_report_and_health_signal_link(self, db_session: Session) -> None:
        for i in range(3):
            _seed_trace(db_session, i)
        execute_monitor_cycle_task.delay(PROJECT, seed=0)

        for i in range(3, 6):
            _seed_trace(db_session, i)
        execute_monitor_cycle_task.delay(PROJECT, seed=1)

        runs = db_session.execute(select(RunRow)).scalars().all()
        assert len(runs) == 2

        drift_reports = db_session.execute(select(DriftReportRow)).scalars().all()
        assert len(drift_reports) == 1

        signals = (
            db_session.execute(select(HealthSignalRow).order_by(HealthSignalRow.evaluated_at))
            .scalars()
            .all()
        )
        assert len(signals) == 2
        assert signals[1].drift_report_id == drift_reports[0].id


class _AlwaysFlagEvaluator:
    """A deterministic stub `Evaluator` that always reports failure — decouples the capture/
    alert scenarios from `FakeProvider`'s constant-passing rubric heuristic. ``emit_critical``
    additionally attaches a critical `Finding` (via the same `metadata["findings"]` convention
    `auditlm_core.runner.local` reads), which forces the gate's unconditional
    `no_critical_findings` guard to BLOCK regardless of the case's own risk_level — the online-eval
    pipeline's cases are always `RiskLevel.MEDIUM` (`online_eval.build_case_from_record`), so a
    plain failure alone would only ever reach WARN, not BLOCK."""

    def __init__(self, *, emit_critical: bool = False) -> None:
        from auditlm_core.schemas.result import EvaluatorMetadata

        self.emit_critical = emit_critical
        self.metadata = EvaluatorMetadata(
            id="always_flag",
            version="1.0.0",
            display_name="Always Flag",
            description="Test double that always fails.",
            subject_types=["output"],
            output_type="boolean",
            deterministic=True,
            requires_reference=False,
            requires_judge=False,
            tags=["test"],
        )

    def evaluate(self, case: object, result: object) -> object:
        from auditlm_core.schemas.result import EvaluationResult

        findings = (
            [
                {
                    "severity": "critical",
                    "title": "Simulated critical finding (test double)",
                    "description": "Forces a BLOCK gate decision for test purposes.",
                    "evidence_refs": [],
                    "tags": ["test"],
                    "metadata": {},
                }
            ]
            if self.emit_critical
            else []
        )
        return EvaluationResult(
            evaluator_id=self.metadata.id,
            evaluator_version=self.metadata.version,
            subject_id=str(case.id),  # type: ignore[attr-defined]
            status="success",
            value=False,
            normalized_score=0.0,
            label="fail",
            confidence=1.0,
            rationale="always fails (test double)",
            evidence_refs=[],
            failure_codes=["always_flag"],
            metadata={"findings": findings},
        )


class TestFlaggedCaseCapture:
    def test_flagged_case_routes_to_review_queue(
        self, db_session: Session, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "auditlm_api.tasks.get_evaluator",
            lambda *a, **k: _AlwaysFlagEvaluator(),  # noqa: ARG005
        )
        for i in range(3):
            _seed_trace(db_session, i)

        execute_monitor_cycle_task.delay(PROJECT, seed=0)

        annotations = db_session.execute(select(AnnotationRow)).scalars().all()
        assert len(annotations) == 3
        assert all(a.label == "pending_review" for a in annotations)

    def test_approved_capture_is_promoted_on_next_cycle(
        self, db_session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setattr(
            "auditlm_api.tasks.get_evaluator",
            lambda *a, **k: _AlwaysFlagEvaluator(),  # noqa: ARG005
        )
        for i in range(3):
            _seed_trace(db_session, i)
        execute_monitor_cycle_task.delay(PROJECT, seed=0)

        annotation = db_session.execute(select(AnnotationRow)).scalars().first()
        assert annotation is not None
        annotation.label = "approve"
        annotation.reviewer = "reviewer_1"
        db_session.commit()

        # A second cycle needs fresh, unsampled traces to clear the min-samples bar again — the
        # promotion sweep itself runs unconditionally at the start of every cycle regardless.
        for i in range(3, 6):
            _seed_trace(db_session, i)
        execute_monitor_cycle_task.delay(PROJECT, seed=1)

        corpus_path = Path(tmp_path / "corpus.jsonl")
        assert corpus_path.exists()
        assert annotation.subject_id in corpus_path.read_text()


class TestAlertOnBreach:
    @respx.mock
    def test_rollback_recommended_sends_an_alert(
        self, db_session: Session, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "auditlm_api.tasks.get_evaluator",
            lambda *a, **k: _AlwaysFlagEvaluator(emit_critical=True),  # noqa: ARG005
        )
        monkeypatch.setenv("AUDITLM_API_ALERT_WEBHOOK_URL", "http://8.8.8.8/webhook")
        route = respx.post("http://8.8.8.8/webhook").mock(return_value=Response(200))

        for i in range(3):
            _seed_trace(db_session, i)
        execute_monitor_cycle_task.delay(PROJECT, seed=0)

        signals = db_session.execute(select(HealthSignalRow)).scalars().all()
        assert signals[0].status == "rollback_recommended"
        assert route.called


class TestNeverRaises:
    def test_evaluator_setup_failure_is_logged_not_raised(
        self, db_session: Session, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _boom(*args: object, **kwargs: object) -> None:
            raise RuntimeError("simulated evaluator setup crash")

        monkeypatch.setattr("auditlm_api.tasks.get_evaluator", _boom)
        for i in range(3):
            _seed_trace(db_session, i)

        execute_monitor_cycle_task.delay(PROJECT, seed=0)  # must not raise

        assert db_session.execute(select(RunRow)).scalars().all() == []
