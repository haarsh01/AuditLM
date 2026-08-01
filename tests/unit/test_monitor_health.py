"""Continuous health/rollback signal (§5f/§9): a seeded drift/failure breach ->
HealthSignal=rollback_recommended; within bounds -> healthy. Reuses evaluate_gate unmodified.
"""

from __future__ import annotations

from datetime import UTC, datetime

from auditlm_core.schemas.entities import EvalRun, Policy
from auditlm_core.schemas.enums import RunStatus
from auditlm_core.schemas.ids import (
    ApplicationVersionId,
    EvaluationSuiteId,
    PolicyId,
    ProjectId,
    RunId,
)
from auditlm_core.schemas.monitoring import DriftMetric, DriftReport, HealthStatus
from auditlm_monitor.health import compute_health_signal

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _run(cases: list[dict[str, object]] | None = None) -> EvalRun:
    return EvalRun(
        id=RunId("run_window"),
        project_id=ProjectId("proj_1"),
        suite_id=EvaluationSuiteId("production-online-eval"),
        application_version_id=ApplicationVersionId("v1"),
        status=RunStatus.SUCCEEDED,
        started_at=NOW,
        completed_at=NOW,
        metadata={"cases": cases or [], "findings": []},
    )


def _passing_case() -> dict[str, object]:
    return {
        "case_id": "case_1",
        "risk_level": "medium",
        "tags": [],
        "target_status": "success",
        "target_error": None,
        "results": [{"evaluator_id": "exact_match", "value": True, "failure_codes": []}],
    }


def _policy(spec: dict[str, object] | None = None) -> Policy:
    return Policy(
        id=PolicyId("policy_1"),
        project_id=ProjectId("proj_1"),
        name="health-test-policy",
        version="1.0.0",
        spec=spec or {},
        created_at=NOW,
        metadata={},
    )


def _drift(
    *, drifted: bool, failure_delta: float = 0.0, injection_delta: float = 0.0
) -> DriftReport:
    return DriftReport(
        id="drift_1",
        project_id="proj_1",
        baseline_window_start=NOW,
        baseline_window_end=NOW,
        current_window_start=NOW,
        current_window_end=NOW,
        metrics=[
            DriftMetric(
                metric="exact_match",
                baseline_n=100,
                current_n=100,
                baseline_mean=0.9,
                current_mean=0.5 if drifted else 0.9,
                psi=0.5 if drifted else 0.0,
                ks_statistic=0.4 if drifted else 0.0,
                ks_p_value=0.001 if drifted else 1.0,
                effect_size=1.0 if drifted else 0.0,
                drifted=drifted,
            )
        ],
        baseline_failure_rate=0.05,
        current_failure_rate=0.05 + failure_delta,
        failure_rate_delta=failure_delta,
        baseline_injection_rate=0.0,
        current_injection_rate=injection_delta,
        injection_rate_delta=injection_delta,
        generated_at=NOW,
    )


class TestComputeHealthSignal:
    def test_no_drift_and_passing_window_is_healthy(self) -> None:
        signal = compute_health_signal(
            _run([_passing_case()]),
            _policy({"healthDriftRules": [{"id": "h1", "metric": "any"}]}),
            project_id="proj_1",
            window_start=NOW,
            window_end=NOW,
            drift=_drift(drifted=False),
        )
        assert signal.status == HealthStatus.HEALTHY
        assert signal.drift_report_id == "drift_1"

    def test_drifted_metric_at_block_severity_recommends_rollback(self) -> None:
        signal = compute_health_signal(
            _run([_passing_case()]),
            _policy({"healthDriftRules": [{"id": "h1", "metric": "any", "severity": "block"}]}),
            project_id="proj_1",
            window_start=NOW,
            window_end=NOW,
            drift=_drift(drifted=True),
        )
        assert signal.status == HealthStatus.ROLLBACK_RECOMMENDED
        assert any(
            "health_drift" in o.rule or o.family == "health_drift" for o in signal.rule_outcomes
        )

    def test_drifted_metric_at_warn_severity_only_degrades(self) -> None:
        signal = compute_health_signal(
            _run([_passing_case()]),
            _policy({"healthDriftRules": [{"id": "h1", "metric": "any", "severity": "warn"}]}),
            project_id="proj_1",
            window_start=NOW,
            window_end=NOW,
            drift=_drift(drifted=True),
        )
        assert signal.status == HealthStatus.DEGRADING

    def test_failure_rate_breach_without_metric_drift_still_recommends_rollback(self) -> None:
        signal = compute_health_signal(
            _run([_passing_case()]),
            _policy(
                {
                    "healthDriftRules": [
                        {"id": "h1", "metric": "any", "max_failure_rate_increase": 0.02}
                    ]
                }
            ),
            project_id="proj_1",
            window_start=NOW,
            window_end=NOW,
            drift=_drift(drifted=False, failure_delta=0.10),
        )
        assert signal.status == HealthStatus.ROLLBACK_RECOMMENDED

    def test_no_drift_report_is_still_healthy_when_nothing_else_fails(self) -> None:
        signal = compute_health_signal(
            _run([_passing_case()]),
            _policy({"healthDriftRules": [{"id": "h1", "metric": "any"}]}),
            project_id="proj_1",
            window_start=NOW,
            window_end=NOW,
            drift=None,
        )
        assert signal.status == HealthStatus.HEALTHY
        assert signal.drift_report_id is None

    def test_a_critical_finding_still_recommends_rollback_via_existing_guard(self) -> None:
        # No health/drift rule involved at all — the pre-existing critical-Finding guard alone
        # must be enough to recommend rollback, proving "run the gate continuously" really does
        # reuse every existing guard, not just the new rule.
        run = _run([_passing_case()])
        run.metadata["findings"] = [
            {
                "id": "finding_1",
                "run_id": "run_window",
                "evaluator_id": "provenance_injection",
                "severity": "critical",
                "title": "Confirmed injection",
                "description": "x",
                "evidence_refs": [],
                "tags": [],
                "created_at": NOW.isoformat(),
                "metadata": {},
            }
        ]
        signal = compute_health_signal(
            run,
            _policy({}),
            project_id="proj_1",
            window_start=NOW,
            window_end=NOW,
            drift=None,
        )
        assert signal.status == HealthStatus.ROLLBACK_RECOMMENDED
