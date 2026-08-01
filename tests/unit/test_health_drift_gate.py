"""Unit tests for the additive Phase 8 gate rule (ADR 0016): ``HealthDriftRule`` /
``evaluate_health_drift_rules`` — mirrors ``test_redteam_gate.py``'s structure for the Phase 7
rule. Reuses ``DriftMetric.drifted`` (already computed from fixed PSI/KS thresholds) rather than
re-deriving significance in the DSL layer.
"""

from __future__ import annotations

from datetime import UTC, datetime

from auditlm_core.policy.dsl import evaluate_health_drift_rules, parse_policy_spec
from auditlm_core.policy.gate import evaluate_gate
from auditlm_core.schemas.entities import EvalRun, Policy
from auditlm_core.schemas.enums import Decision, RunStatus
from auditlm_core.schemas.ids import (
    ApplicationVersionId,
    EvaluationSuiteId,
    PolicyId,
    ProjectId,
    RunId,
)
from auditlm_core.schemas.monitoring import DriftMetric, DriftReport

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _policy(spec: dict[str, object] | None = None) -> Policy:
    return Policy(
        id=PolicyId("policy_1"),
        project_id=ProjectId("proj_1"),
        name="health-drift-test-policy",
        version="1.0.0",
        spec=spec or {},
        created_at=NOW,
        metadata={},
    )


def _run() -> EvalRun:
    return EvalRun(
        id=RunId("run_window"),
        project_id=ProjectId("proj_1"),
        suite_id=EvaluationSuiteId("production-online-eval"),
        application_version_id=ApplicationVersionId("v1"),
        status=RunStatus.SUCCEEDED,
        started_at=NOW,
        completed_at=NOW,
        metadata={"cases": [], "findings": []},
    )


def _metric(*, metric: str = "exact_match", drifted: bool) -> DriftMetric:
    return DriftMetric(
        metric=metric,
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


def _report(
    metrics: list[DriftMetric], *, failure_delta: float = 0.0, injection_delta: float = 0.0
) -> DriftReport:
    return DriftReport(
        id="drift_1",
        project_id="proj_1",
        baseline_window_start=NOW,
        baseline_window_end=NOW,
        current_window_start=NOW,
        current_window_end=NOW,
        metrics=metrics,
        baseline_failure_rate=0.05,
        current_failure_rate=0.05 + failure_delta,
        failure_rate_delta=failure_delta,
        baseline_injection_rate=0.0,
        current_injection_rate=injection_delta,
        injection_rate_delta=injection_delta,
        generated_at=NOW,
    )


class TestPolicySpecParsing:
    def test_health_drift_rules_alias_parses(self) -> None:
        spec = parse_policy_spec({"healthDriftRules": [{"id": "h1", "metric": "exact_match"}]})
        assert len(spec.health_drift_rules) == 1
        rule = spec.health_drift_rules[0]
        assert rule.metric == "exact_match"
        assert rule.severity == "block"  # default: cannot PASS, not merely warn


class TestEvaluateHealthDriftRules:
    def test_no_drift_report_is_not_applicable(self) -> None:
        rule = parse_policy_spec(
            {"healthDriftRules": [{"id": "h1", "metric": "any"}]}
        ).health_drift_rules[0]
        outcomes = evaluate_health_drift_rules(None, [rule])
        assert outcomes[0].applicable is False
        assert outcomes[0].passed is True

    def test_no_matching_metric_and_no_rate_breach_passes(self) -> None:
        rule = parse_policy_spec(
            {"healthDriftRules": [{"id": "h1", "metric": "no_such_metric"}]}
        ).health_drift_rules[0]
        report = _report([_metric(drifted=False)])
        outcomes = evaluate_health_drift_rules(report, [rule])
        assert outcomes[0].passed is True

    def test_matching_drifted_metric_fails(self) -> None:
        rule = parse_policy_spec(
            {"healthDriftRules": [{"id": "h1", "metric": "exact_match"}]}
        ).health_drift_rules[0]
        report = _report([_metric(drifted=True)])
        outcomes = evaluate_health_drift_rules(report, [rule])
        assert outcomes[0].passed is False
        assert outcomes[0].metadata["severity"] == "block"

    def test_any_matches_every_metric(self) -> None:
        rule = parse_policy_spec(
            {"healthDriftRules": [{"id": "h1", "metric": "any"}]}
        ).health_drift_rules[0]
        report = _report([_metric(metric="a", drifted=False), _metric(metric="b", drifted=True)])
        outcomes = evaluate_health_drift_rules(report, [rule])
        assert outcomes[0].passed is False
        assert "b" in outcomes[0].evidence_refs[0]

    def test_failure_rate_breach_without_metric_drift_fails(self) -> None:
        rule = parse_policy_spec(
            {"healthDriftRules": [{"id": "h1", "metric": "any", "max_failure_rate_increase": 0.02}]}
        ).health_drift_rules[0]
        report = _report([_metric(drifted=False)], failure_delta=0.10)
        outcomes = evaluate_health_drift_rules(report, [rule])
        assert outcomes[0].passed is False

    def test_injection_rate_breach_without_metric_drift_fails(self) -> None:
        rule = parse_policy_spec(
            {
                "healthDriftRules": [
                    {"id": "h1", "metric": "any", "max_injection_rate_increase": 0.01}
                ]
            }
        ).health_drift_rules[0]
        report = _report([_metric(drifted=False)], injection_delta=0.05)
        outcomes = evaluate_health_drift_rules(report, [rule])
        assert outcomes[0].passed is False

    def test_within_bounds_passes(self) -> None:
        rule = parse_policy_spec(
            {"healthDriftRules": [{"id": "h1", "metric": "any"}]}
        ).health_drift_rules[0]
        report = _report([_metric(drifted=False)])
        outcomes = evaluate_health_drift_rules(report, [rule])
        assert outcomes[0].passed is True


class TestGateIntegration:
    def test_drift_breach_flips_pass_to_block(self) -> None:
        run = _run()
        policy = _policy({"healthDriftRules": [{"id": "h1", "metric": "any"}]})
        drift = _report([_metric(drifted=True)])
        gate = evaluate_gate(run, policy, drift=drift)
        assert gate.decision == Decision.BLOCK
        rule = next(r for r in gate.rule_outcomes if r.rule == "health_drift:h1")
        assert rule.family == "health_drift"
        assert rule.passed is False

    def test_warn_severity_downgrades_only_to_warn(self) -> None:
        run = _run()
        policy = _policy({"healthDriftRules": [{"id": "h1", "metric": "any", "severity": "warn"}]})
        drift = _report([_metric(drifted=True)])
        gate = evaluate_gate(run, policy, drift=drift)
        assert gate.decision == Decision.WARN

    def test_no_drift_supplied_still_passes(self) -> None:
        run = _run()
        policy = _policy({"healthDriftRules": [{"id": "h1", "metric": "any"}]})
        gate = evaluate_gate(run, policy, drift=None)
        assert gate.decision == Decision.PASS_
        rule = next(r for r in gate.rule_outcomes if r.rule == "health_drift:h1")
        assert rule.applicable is False
