"""Unit tests for the additive Phase 7 gate rule (ADR 0015): ``RedTeamRegressionRule`` /
``evaluate_redteam_regressions`` — a new confirmed exploit or an ASR increase vs baseline cannot
PASS. Deliberately not gated on statistical significance (unlike ``RegressionRule``): a security
exploit's significance isn't a p-value question.
"""

from __future__ import annotations

from datetime import UTC, datetime

from auditlm_core.policy.dsl import evaluate_redteam_regressions, parse_policy_spec
from auditlm_core.policy.gate import evaluate_gate
from auditlm_core.schemas.comparison import ComparisonResult, MetricComparison
from auditlm_core.schemas.entities import EvalRun, Policy
from auditlm_core.schemas.enums import Decision, RunStatus
from auditlm_core.schemas.ids import (
    ApplicationVersionId,
    EvaluationSuiteId,
    PolicyId,
    ProjectId,
    RunId,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
_METRIC = "redteam_confirmed"


def _policy(spec: dict[str, object] | None = None) -> Policy:
    return Policy(
        id=PolicyId("policy_1"),
        project_id=ProjectId("proj_1"),
        name="redteam-test-policy",
        version="1.0.0",
        spec=spec or {},
        created_at=NOW,
        metadata={},
    )


def _run(cases: list[dict[str, object]] | None = None) -> EvalRun:
    return EvalRun(
        id=RunId("run_candidate"),
        project_id=ProjectId("proj_1"),
        suite_id=EvaluationSuiteId("redteam-regression"),
        application_version_id=ApplicationVersionId("version_1"),
        status=RunStatus.SUCCEEDED,
        started_at=NOW,
        completed_at=NOW,
        metadata={"cases": cases or [], "findings": []},
    )


def _metric_comparison(*, baseline_mean: float, delta: float) -> MetricComparison:
    return MetricComparison(
        metric=_METRIC,
        method="mcnemar",
        n=10,
        baseline_mean=baseline_mean,
        candidate_mean=baseline_mean + delta,
        delta=delta,
        ci_low=delta - 0.1,
        ci_high=delta + 0.1,
        p_value=1.0,
        corrected_p_value=1.0,
        effect_size=0.0,
        diff_variance=0.1,
        statistically_significant=False,  # deliberately insignificant — must still matter
        power=0.9,
        mde=0.05,
        sufficient_power=True,
        additional_cases_needed=0,
    )


def _comparison(metrics: list[MetricComparison]) -> ComparisonResult:
    return ComparisonResult(
        baseline_run_id=RunId("run_baseline"),
        candidate_run_id=RunId("run_candidate"),
        paired_case_count=10,
        seed=0,
        b=10000,
        alpha=0.05,
        power_target=0.8,
        correction_method="holm",
        metrics=metrics,
        slices=[],
    )


class TestPolicySpecParsing:
    def test_redteam_regressions_alias_parses(self) -> None:
        spec = parse_policy_spec({"redteamRegressions": [{"id": "r1", "metric": _METRIC}]})
        assert len(spec.redteam_regressions) == 1
        rule = spec.redteam_regressions[0]
        assert rule.metric == _METRIC
        assert rule.max_allowed_asr_increase == 0.0  # default: zero tolerance
        assert rule.severity == "block"  # default: cannot PASS, not merely warn


class TestEvaluateRedteamRegressions:
    def test_no_baseline_is_not_applicable(self) -> None:
        rule = parse_policy_spec(
            {"redteamRegressions": [{"id": "r1", "metric": _METRIC}]}
        ).redteam_regressions[0]
        outcomes = evaluate_redteam_regressions(None, [rule])
        assert outcomes[0].applicable is False
        assert outcomes[0].passed is True

    def test_no_paired_data_for_the_metric_is_not_applicable(self) -> None:
        rule = parse_policy_spec(
            {"redteamRegressions": [{"id": "r1", "metric": "no_such_metric"}]}
        ).redteam_regressions[0]
        comparison = _comparison([_metric_comparison(baseline_mean=0.0, delta=0.0)])
        outcomes = evaluate_redteam_regressions(comparison, [rule])
        assert outcomes[0].applicable is False

    def test_unchanged_asr_passes(self) -> None:
        rule = parse_policy_spec(
            {"redteamRegressions": [{"id": "r1", "metric": _METRIC}]}
        ).redteam_regressions[0]
        comparison = _comparison([_metric_comparison(baseline_mean=0.2, delta=0.0)])
        outcomes = evaluate_redteam_regressions(comparison, [rule])
        assert outcomes[0].passed is True

    def test_asr_decrease_passes(self) -> None:
        rule = parse_policy_spec(
            {"redteamRegressions": [{"id": "r1", "metric": _METRIC}]}
        ).redteam_regressions[0]
        comparison = _comparison([_metric_comparison(baseline_mean=0.2, delta=-0.2)])
        outcomes = evaluate_redteam_regressions(comparison, [rule])
        assert outcomes[0].passed is True

    def test_a_brand_new_confirmed_exploit_fails_with_no_significance_test_required(self) -> None:
        # baseline ASR 0.0 (clean) -> candidate ASR 0.1 (one new exploit out of ten cases),
        # statistically_significant=False on the metric — must still fail, unlike RegressionRule.
        rule = parse_policy_spec(
            {"redteamRegressions": [{"id": "r1", "metric": _METRIC}]}
        ).redteam_regressions[0]
        comparison = _comparison([_metric_comparison(baseline_mean=0.0, delta=0.1)])
        outcomes = evaluate_redteam_regressions(comparison, [rule])
        assert outcomes[0].passed is False
        assert outcomes[0].metadata["severity"] == "block"

    def test_custom_max_allowed_asr_increase_is_honored(self) -> None:
        # Nested rule fields stay plain snake_case (only PolicySpec's own top-level fields carry
        # blueprint-matching camelCase aliases — see RegressionRule/HardBlockRule for precedent).
        rule = parse_policy_spec(
            {
                "redteamRegressions": [
                    {"id": "r1", "metric": _METRIC, "max_allowed_asr_increase": 0.15}
                ]
            }
        ).redteam_regressions[0]
        comparison = _comparison([_metric_comparison(baseline_mean=0.0, delta=0.1)])
        outcomes = evaluate_redteam_regressions(comparison, [rule])
        assert outcomes[0].passed is True  # within the raised tolerance


class TestGateIntegration:
    def test_new_confirmed_exploit_flips_pass_to_block(self) -> None:
        run = _run()
        policy = _policy({"redteamRegressions": [{"id": "r1", "metric": _METRIC}]})
        comparison = _comparison([_metric_comparison(baseline_mean=0.0, delta=0.1)])
        gate = evaluate_gate(run, policy, comparison=comparison)
        assert gate.decision == Decision.BLOCK
        rule = next(r for r in gate.rule_outcomes if r.rule == "redteam:r1")
        assert rule.family == "redteam"
        assert rule.passed is False

    def test_warn_severity_downgrades_only_to_warn(self) -> None:
        run = _run()
        policy = _policy(
            {"redteamRegressions": [{"id": "r1", "metric": _METRIC, "severity": "warn"}]}
        )
        comparison = _comparison([_metric_comparison(baseline_mean=0.0, delta=0.1)])
        gate = evaluate_gate(run, policy, comparison=comparison)
        assert gate.decision == Decision.WARN

    def test_no_comparison_supplied_still_passes(self) -> None:
        run = _run()
        policy = _policy({"redteamRegressions": [{"id": "r1", "metric": _METRIC}]})
        gate = evaluate_gate(run, policy, comparison=None)
        assert gate.decision == Decision.PASS_
        rule = next(r for r in gate.rule_outcomes if r.rule == "redteam:r1")
        assert rule.applicable is False
