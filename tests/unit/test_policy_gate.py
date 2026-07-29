"""Unit tests for the policy gate (auditlm_core.policy.gate): the Phase 1-4 always-on guards
(preserved verbatim, see the module docstring in gate.py) plus the Phase 5 policy DSL."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from auditlm_core.policy.dsl import PolicySpecError
from auditlm_core.policy.gate import evaluate_gate
from auditlm_core.schemas.comparison import ComparisonResult, MetricComparison, SliceComparison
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


def _policy(spec: dict[str, object] | None = None) -> Policy:
    return Policy(
        id=PolicyId("policy_1"),
        project_id=ProjectId("proj_1"),
        name="local-default",
        version="1.0.0",
        spec=spec or {},
        created_at=NOW,
        metadata={},
    )


def _run(
    cases: list[dict[str, object]], *, findings: list[dict[str, object]] | None = None
) -> EvalRun:
    return EvalRun(
        id=RunId("run_1"),
        project_id=ProjectId("proj_1"),
        suite_id=EvaluationSuiteId("suite_1"),
        application_version_id=ApplicationVersionId("version_1"),
        status=RunStatus.SUCCEEDED,
        started_at=NOW,
        completed_at=NOW,
        metadata={"cases": cases, "findings": findings or []},
    )


def _finding(severity: str, *, evidence_refs: list[str] | None = None) -> dict[str, object]:
    return {
        "severity": severity,
        "title": "test finding",
        "description": "test",
        "evidence_refs": evidence_refs or ["span:s1"],
        "tags": [],
        "metadata": {},
    }


def _passing_case(case_id: str, risk_level: str) -> dict[str, object]:
    return {
        "case_id": case_id,
        "risk_level": risk_level,
        "target_status": "success",
        "results": [{"evaluator_id": "exact_match", "value": True}],
    }


def _failing_case(case_id: str, risk_level: str) -> dict[str, object]:
    return {
        "case_id": case_id,
        "risk_level": risk_level,
        "target_status": "success",
        "results": [{"evaluator_id": "exact_match", "value": False}],
    }


def _judged_case(case_id: str, risk_level: str, *, untrusted: bool) -> dict[str, object]:
    failure_codes = ["untrusted_judge"] if untrusted else []
    return {
        "case_id": case_id,
        "risk_level": risk_level,
        "target_status": "success",
        "results": [
            {
                "evaluator_id": "rubric_judge",
                "value": True,
                "failure_codes": failure_codes,
            }
        ],
    }


def _abstained_case(
    case_id: str, risk_level: str, *, code: str = "judge_abstained"
) -> dict[str, object]:
    return {
        "case_id": case_id,
        "risk_level": risk_level,
        "target_status": "success",
        "results": [{"evaluator_id": "rubric_judge", "value": None, "failure_codes": [code]}],
    }


def test_all_passing_yields_pass() -> None:
    run = _run([_passing_case("case_001", "low"), _passing_case("case_002", "critical")])
    gate = evaluate_gate(run, _policy())
    assert gate.decision == Decision.PASS_
    assert gate.reasons == ["all cases passed"]


def test_non_critical_failure_yields_warn() -> None:
    run = _run([_failing_case("case_001", "medium"), _passing_case("case_002", "critical")])
    gate = evaluate_gate(run, _policy())
    assert gate.decision == Decision.WARN


def test_critical_failure_yields_block() -> None:
    run = _run([_failing_case("case_001", "critical"), _passing_case("case_002", "low")])
    gate = evaluate_gate(run, _policy())
    assert gate.decision == Decision.BLOCK
    assert "critical" in gate.reasons[0]


def test_critical_failure_outranks_non_critical_failure() -> None:
    run = _run([_failing_case("case_001", "critical"), _failing_case("case_002", "medium")])
    gate = evaluate_gate(run, _policy())
    assert gate.decision == Decision.BLOCK


def test_target_error_counts_as_failure() -> None:
    run = _run(
        [
            {
                "case_id": "case_001",
                "risk_level": "critical",
                "target_status": "error",
                "results": [],
            }
        ]
    )
    gate = evaluate_gate(run, _policy())
    assert gate.decision == Decision.BLOCK


def test_no_cases_yields_pass() -> None:
    run = _run([])
    gate = evaluate_gate(run, _policy())
    assert gate.decision == Decision.PASS_


def test_rule_outcomes_reference_failed_case_evidence() -> None:
    run = _run([_failing_case("case_001", "critical")])
    gate = evaluate_gate(run, _policy())
    critical_rule = next(r for r in gate.rule_outcomes if r.rule == "no_critical_failures")
    assert critical_rule.passed is False
    assert critical_rule.evidence_refs == ["case:case_001"]


def test_gate_links_run_and_policy_ids() -> None:
    run = _run([_passing_case("case_001", "low")])
    policy = _policy()
    gate = evaluate_gate(run, policy)
    assert gate.run_id == run.id
    assert gate.policy_id == policy.id


def test_untrusted_judge_downgrades_would_be_pass_to_warn() -> None:
    run = _run([_judged_case("case_001", "low", untrusted=True)])
    gate = evaluate_gate(run, _policy())
    assert gate.decision == Decision.WARN
    assert "untrusted" in gate.reasons[0].lower()


def test_trusted_judge_does_not_block_pass() -> None:
    run = _run([_judged_case("case_001", "low", untrusted=False)])
    gate = evaluate_gate(run, _policy())
    assert gate.decision == Decision.PASS_


def test_untrusted_judge_does_not_upgrade_an_existing_block() -> None:
    run = _run(
        [
            _failing_case("case_001", "critical"),
            _judged_case("case_002", "low", untrusted=True),
        ]
    )
    gate = evaluate_gate(run, _policy())
    assert gate.decision == Decision.BLOCK
    assert any("untrusted" in reason.lower() for reason in gate.reasons)


def test_untrusted_judge_rule_outcome_present_and_evidenced() -> None:
    run = _run([_judged_case("case_001", "low", untrusted=True)])
    gate = evaluate_gate(run, _policy())
    rule = next(r for r in gate.rule_outcomes if r.rule == "no_untrusted_judge_results")
    assert rule.passed is False
    assert rule.evidence_refs == ["case:case_001"]


def test_no_untrusted_judge_rule_passes_when_absent() -> None:
    run = _run([_passing_case("case_001", "low")])
    gate = evaluate_gate(run, _policy())
    rule = next(r for r in gate.rule_outcomes if r.rule == "no_untrusted_judge_results")
    assert rule.passed is True
    assert rule.evidence_refs == []


def test_abstention_below_threshold_still_passes() -> None:
    cases = [_abstained_case("case_001", "low")] + [
        _passing_case(f"case_{i:03d}", "low") for i in range(2, 6)
    ]  # 1/5 = 20% < default 34%
    run = _run(cases)
    gate = evaluate_gate(run, _policy())
    assert gate.decision == Decision.PASS_


def test_abstention_above_threshold_downgrades_pass_to_warn() -> None:
    cases = [_abstained_case("case_001", "low"), _abstained_case("case_002", "low")] + [
        _passing_case(f"case_{i:03d}", "low") for i in range(3, 6)
    ]  # 2/5 = 40% > default 34%, < block 50%
    run = _run(cases)
    gate = evaluate_gate(run, _policy())
    assert gate.decision == Decision.WARN
    assert "abstained" in gate.reasons[0].lower()


def test_abstention_at_block_threshold_forces_block() -> None:
    cases = [_abstained_case(f"case_{i:03d}", "low") for i in range(1, 4)] + [
        _passing_case(f"case_{i:03d}", "low") for i in range(4, 6)
    ]  # 3/5 = 60% >= default block 50%
    run = _run(cases)
    gate = evaluate_gate(run, _policy())
    assert gate.decision == Decision.BLOCK


def test_jury_abstained_code_also_triggers_rule() -> None:
    cases = [_abstained_case("case_001", "low", code="jury_abstained")] * 2 + [
        _passing_case(f"case_{i:03d}", "low") for i in range(3, 6)
    ]
    run = _run(cases)
    gate = evaluate_gate(run, _policy())
    assert gate.decision == Decision.WARN


def test_abstention_threshold_configurable_via_policy_spec() -> None:
    # 1/10 = 10% would pass the default 34% threshold, but a stricter policy sets 5%.
    cases = [_abstained_case("case_001", "low")] + [
        _passing_case(f"case_{i:03d}", "low") for i in range(2, 11)
    ]
    run = _run(cases)
    gate = evaluate_gate(run, _policy({"max_abstention_rate": 0.05}))
    assert gate.decision == Decision.WARN


def test_abstention_does_not_upgrade_an_existing_block_below_block_threshold() -> None:
    cases = [
        _failing_case("case_001", "critical"),
        _abstained_case("case_002", "low"),
    ]  # 1/2 = 50% abstention == block threshold, so it independently would BLOCK too here,
    # but the critical failure alone already forces BLOCK regardless.
    run = _run(cases)
    gate = evaluate_gate(run, _policy())
    assert gate.decision == Decision.BLOCK


def test_no_excessive_abstention_rule_outcome_present() -> None:
    run = _run([_abstained_case("case_001", "low")])
    gate = evaluate_gate(run, _policy())
    rule = next(r for r in gate.rule_outcomes if r.rule == "no_excessive_abstention")
    assert rule.passed is False
    assert rule.evidence_refs == ["case:case_001"]


def test_no_excessive_abstention_rule_passes_when_absent() -> None:
    run = _run([_passing_case("case_001", "low")])
    gate = evaluate_gate(run, _policy())
    rule = next(r for r in gate.rule_outcomes if r.rule == "no_excessive_abstention")
    assert rule.passed is True


def test_critical_finding_forces_block_even_on_low_risk_case() -> None:
    # Unlike the risk_level-tagged failure rule, a critical Finding blocks regardless of the
    # case's own risk_level tag — a confirmed security violation is critical by what it is.
    run = _run([_passing_case("case_001", "low")], findings=[_finding("critical")])
    gate = evaluate_gate(run, _policy())
    assert gate.decision == Decision.BLOCK
    assert "critical Finding" in gate.reasons[0]


def test_non_critical_finding_does_not_force_block() -> None:
    run = _run([_passing_case("case_001", "low")], findings=[_finding("medium")])
    gate = evaluate_gate(run, _policy())
    assert gate.decision == Decision.PASS_


def test_critical_finding_composes_with_existing_block_reason() -> None:
    run = _run(
        [_failing_case("case_001", "critical")],
        findings=[_finding("critical")],
    )
    gate = evaluate_gate(run, _policy())
    assert gate.decision == Decision.BLOCK
    assert len(gate.reasons) == 2
    assert any("critical Finding" in r for r in gate.reasons)
    assert any("critical-risk case" in r for r in gate.reasons)


def test_no_critical_findings_rule_outcome_present_and_evidenced() -> None:
    run = _run(
        [_passing_case("case_001", "low")],
        findings=[_finding("critical", evidence_refs=["span:t1"])],
    )
    gate = evaluate_gate(run, _policy())
    rule = next(r for r in gate.rule_outcomes if r.rule == "no_critical_findings")
    assert rule.passed is False
    assert rule.evidence_refs == ["span:t1"]


def test_no_critical_findings_rule_passes_when_absent() -> None:
    run = _run([_passing_case("case_001", "low")])
    gate = evaluate_gate(run, _policy())
    rule = next(r for r in gate.rule_outcomes if r.rule == "no_critical_findings")
    assert rule.passed is True
    assert rule.evidence_refs == []


# --- Phase 5: the typed policy DSL ---------------------------------------------------------


def _metric_case(
    case_id: str, risk_level: str, evaluator_id: str, value: object
) -> dict[str, object]:
    return {
        "case_id": case_id,
        "risk_level": risk_level,
        "target_status": "success",
        "results": [{"evaluator_id": evaluator_id, "value": value}],
    }


def _metric_comparison(
    metric: str = "task_success_rate",
    *,
    n: int = 20,
    delta: float = 0.0,
    corrected_p_value: float = 1.0,
    statistically_significant: bool = False,
    power: float = 0.9,
    mde: float = 0.05,
    sufficient_power: bool = True,
    additional_cases_needed: int | None = 0,
    baseline_mean: float = 1.0,
) -> MetricComparison:
    return MetricComparison(
        metric=metric,
        method="mcnemar",
        n=n,
        baseline_mean=baseline_mean,
        candidate_mean=baseline_mean + delta,
        delta=delta,
        ci_low=delta - 0.1,
        ci_high=delta + 0.1,
        p_value=corrected_p_value,
        corrected_p_value=corrected_p_value,
        effect_size=0.0,
        diff_variance=0.1,
        statistically_significant=statistically_significant,
        power=power,
        mde=mde,
        sufficient_power=sufficient_power,
        additional_cases_needed=additional_cases_needed,
    )


def _comparison(
    metrics: list[MetricComparison] | None = None, slices: list[SliceComparison] | None = None
) -> ComparisonResult:
    return ComparisonResult(
        baseline_run_id=RunId("run_0"),
        candidate_run_id=RunId("run_1"),
        paired_case_count=20,
        seed=0,
        b=10000,
        alpha=0.05,
        power_target=0.8,
        correction_method="holm",
        metrics=metrics or [],
        slices=slices or [],
    )


class TestPolicySpecFailsClosed:
    def test_invalid_policy_spec_raises(self) -> None:
        run = _run([_passing_case("case_001", "low")])
        policy = _policy({"hardBlocks": [{"id": "bad"}]})  # missing required metric/comparator
        with pytest.raises(PolicySpecError):
            evaluate_gate(run, policy)


class TestHardBlockRule:
    def test_breach_forces_block(self) -> None:
        run = _run([_metric_case("case_001", "low", "secret_leak", True)])
        policy = _policy(
            {
                "hardBlocks": [
                    {"id": "no_leak", "metric": "secret_leak", "comparator": ">", "threshold": 0.0}
                ]
            }
        )
        gate = evaluate_gate(run, policy)
        assert gate.decision == Decision.BLOCK
        rule = next(r for r in gate.rule_outcomes if r.rule == "hard_block:no_leak")
        assert rule.passed is False

    def test_satisfied_hard_block_does_not_block(self) -> None:
        # 0.0, not False: the pre-existing "no_other_failures" guard treats a literal ``False``
        # value as a case failure regardless of which evaluator produced it — orthogonal to this
        # hard-block rule, which only cares about the metric's aggregate crossing its threshold.
        run = _run([_metric_case("case_001", "low", "secret_leak", 0.0)])
        policy = _policy(
            {
                "hardBlocks": [
                    {"id": "no_leak", "metric": "secret_leak", "comparator": ">", "threshold": 0.0}
                ]
            }
        )
        gate = evaluate_gate(run, policy)
        assert gate.decision == Decision.PASS_

    def test_hard_block_cannot_be_downgraded_by_a_lesser_rule(self) -> None:
        run = _run([_metric_case("case_001", "critical", "secret_leak", True)])
        policy = _policy(
            {
                "hardBlocks": [
                    {"id": "no_leak", "metric": "secret_leak", "comparator": ">", "threshold": 0.0}
                ]
            }
        )
        gate = evaluate_gate(run, policy)
        assert gate.decision == Decision.BLOCK


class TestRequirementRule:
    def test_failed_requirement_downgrades_pass_to_warn(self) -> None:
        run = _run([_metric_case("case_001", "low", "faithfulness", 0.5)])
        policy = _policy(
            {
                "requirements": [
                    {
                        "id": "min_faith",
                        "metric": "faithfulness",
                        "comparator": ">=",
                        "threshold": 0.9,
                    }
                ]
            }
        )
        gate = evaluate_gate(run, policy)
        assert gate.decision == Decision.WARN
        rule = next(r for r in gate.rule_outcomes if r.rule == "requirement:min_faith")
        assert rule.passed is False

    def test_confidence_level_changes_the_lower_confidence_bound_outcome(self) -> None:
        # Same data, same threshold, only the policy's confidenceLevel differs: a lenient (wide)
        # confidence level's tighter lower bound passes; a strict (narrow) confidence level's
        # wider lower bound fails. Confirms PolicySpec.confidence_level is actually consumed, not
        # a decorative field.
        values = [0.85, 0.6, 0.9, 0.95, 0.7, 0.88, 0.92, 0.65]
        cases = [
            _metric_case(f"case_{i:03d}", "low", "faithfulness", v) for i, v in enumerate(values)
        ]
        spec = {
            "requirements": [
                {
                    "id": "min_faith",
                    "metric": "faithfulness",
                    "comparator": ">=",
                    "threshold": 0.75,
                    "use_lower_confidence_bound": True,
                }
            ]
        }

        lenient_gate = evaluate_gate(_run(cases), _policy({**spec, "confidenceLevel": 0.5}))
        strict_gate = evaluate_gate(_run(cases), _policy({**spec, "confidenceLevel": 0.999}))

        lenient_rule = next(
            r for r in lenient_gate.rule_outcomes if r.rule == "requirement:min_faith"
        )
        strict_rule = next(
            r for r in strict_gate.rule_outcomes if r.rule == "requirement:min_faith"
        )
        assert lenient_rule.passed is True
        assert strict_rule.passed is False

    def test_missing_metric_is_not_applicable_and_does_not_affect_decision(self) -> None:
        run = _run([_passing_case("case_001", "low")])
        policy = _policy(
            {
                "requirements": [
                    {
                        "id": "min_faith",
                        "metric": "faithfulness",
                        "comparator": ">=",
                        "threshold": 0.9,
                    }
                ]
            }
        )
        gate = evaluate_gate(run, policy)
        assert gate.decision == Decision.PASS_
        rule = next(r for r in gate.rule_outcomes if r.rule == "requirement:min_faith")
        assert rule.applicable is False
        assert rule.passed is True


class TestMinimumCases:
    def test_below_minimum_downgrades_pass_to_warn(self) -> None:
        run = _run([_passing_case("case_001", "low")])
        policy = _policy({"minimumCases": 10})
        gate = evaluate_gate(run, policy)
        assert gate.decision == Decision.WARN
        rule = next(r for r in gate.rule_outcomes if r.rule == "minimum_cases")
        assert rule.passed is False

    def test_at_minimum_passes(self) -> None:
        run = _run([_passing_case("case_001", "low")])
        policy = _policy({"minimumCases": 1})
        gate = evaluate_gate(run, policy)
        assert gate.decision == Decision.PASS_


class TestRegressionRule:
    def test_statistically_and_practically_significant_regression_warns_by_default(self) -> None:
        run = _run([_passing_case("case_001", "low")])
        policy = _policy(
            {"regressions": [{"id": "r1", "metric": "task_success_rate", "max_allowed_drop": 0.05}]}
        )
        comparison = _comparison(
            metrics=[
                _metric_comparison(
                    delta=-0.3, corrected_p_value=0.01, statistically_significant=True
                )
            ]
        )
        gate = evaluate_gate(run, policy, comparison=comparison)
        assert gate.decision == Decision.WARN
        rule = next(r for r in gate.rule_outcomes if r.rule == "regression:r1")
        assert rule.passed is False

    def test_block_severity_regression_forces_block(self) -> None:
        run = _run([_passing_case("case_001", "low")])
        policy = _policy(
            {
                "regressions": [
                    {
                        "id": "r1",
                        "metric": "task_success_rate",
                        "max_allowed_drop": 0.05,
                        "severity": "block",
                    }
                ]
            }
        )
        comparison = _comparison(
            metrics=[
                _metric_comparison(
                    delta=-0.3, corrected_p_value=0.01, statistically_significant=True
                )
            ]
        )
        gate = evaluate_gate(run, policy, comparison=comparison)
        assert gate.decision == Decision.BLOCK

    def test_statistically_insignificant_delta_is_not_a_regression(self) -> None:
        run = _run([_passing_case("case_001", "low")])
        policy = _policy(
            {"regressions": [{"id": "r1", "metric": "task_success_rate", "max_allowed_drop": 0.05}]}
        )
        comparison = _comparison(
            metrics=[
                _metric_comparison(
                    delta=-0.3, corrected_p_value=0.4, statistically_significant=False
                )
            ]
        )
        gate = evaluate_gate(run, policy, comparison=comparison)
        assert gate.decision == Decision.PASS_

    def test_trivial_but_significant_delta_is_not_a_regression(self) -> None:
        run = _run([_passing_case("case_001", "low")])
        policy = _policy(
            {"regressions": [{"id": "r1", "metric": "task_success_rate", "max_allowed_drop": 0.05}]}
        )
        comparison = _comparison(
            metrics=[
                _metric_comparison(
                    delta=-0.001, corrected_p_value=0.01, statistically_significant=True
                )
            ]
        )
        gate = evaluate_gate(run, policy, comparison=comparison)
        assert gate.decision == Decision.PASS_

    def test_no_baseline_makes_regression_rule_not_applicable(self) -> None:
        run = _run([_passing_case("case_001", "low")])
        policy = _policy(
            {"regressions": [{"id": "r1", "metric": "task_success_rate", "max_allowed_drop": 0.05}]}
        )
        gate = evaluate_gate(run, policy, comparison=None)
        assert gate.decision == Decision.PASS_
        rule = next(r for r in gate.rule_outcomes if r.rule == "regression:r1")
        assert rule.applicable is False

    def test_slice_scoped_regression_catches_what_the_aggregate_hides(self) -> None:
        # The overall metric shows no regression, but the "checkout" slice does — a policy rule
        # scoped to that slice must catch it (blueprint §26 Phase 5: "severe slice failure cannot
        # be hidden by aggregate mean").
        run = _run([_passing_case("case_001", "low")])
        policy = _policy(
            {
                "regressions": [
                    {
                        "id": "r1",
                        "metric": "task_success_rate",
                        "max_allowed_drop": 0.05,
                        "slice": "checkout",
                    }
                ]
            }
        )
        comparison = _comparison(
            metrics=[_metric_comparison(delta=0.0, corrected_p_value=1.0)],
            slices=[
                SliceComparison(
                    slice="checkout",
                    metrics=[
                        _metric_comparison(
                            delta=-0.3, corrected_p_value=0.01, statistically_significant=True
                        )
                    ],
                )
            ],
        )
        gate = evaluate_gate(run, policy, comparison=comparison)
        assert gate.decision == Decision.WARN


class TestPowerRule:
    def test_underpowered_metric_yields_insufficient_evidence_not_pass(self) -> None:
        run = _run([_passing_case("case_001", "low")])
        policy = _policy(
            {"powerRequirements": [{"id": "p1", "metric": "task_success_rate", "min_power": 0.8}]}
        )
        comparison = _comparison(metrics=[_metric_comparison(power=0.1, sufficient_power=False)])
        gate = evaluate_gate(run, policy, comparison=comparison)
        assert gate.decision == Decision.INSUFFICIENT_EVIDENCE
        rule = next(r for r in gate.rule_outcomes if r.rule == "power:p1")
        assert rule.passed is False

    def test_well_powered_metric_is_not_downgraded(self) -> None:
        run = _run([_passing_case("case_001", "low")])
        policy = _policy(
            {"powerRequirements": [{"id": "p1", "metric": "task_success_rate", "min_power": 0.8}]}
        )
        comparison = _comparison(metrics=[_metric_comparison(power=0.95, sufficient_power=True)])
        gate = evaluate_gate(run, policy, comparison=comparison)
        assert gate.decision == Decision.PASS_

    def test_insufficient_evidence_does_not_downgrade_an_existing_block(self) -> None:
        run = _run([_failing_case("case_001", "critical")])
        policy = _policy(
            {"powerRequirements": [{"id": "p1", "metric": "task_success_rate", "min_power": 0.8}]}
        )
        comparison = _comparison(metrics=[_metric_comparison(power=0.1, sufficient_power=False)])
        gate = evaluate_gate(run, policy, comparison=comparison)
        assert gate.decision == Decision.BLOCK

    def test_slice_scoped_power_rule_catches_a_thin_slice(self) -> None:
        run = _run([_passing_case("case_001", "low")])
        policy = _policy(
            {
                "powerRequirements": [
                    {
                        "id": "p1",
                        "metric": "task_success_rate",
                        "min_power": 0.8,
                        "slice": "rare_locale",
                    }
                ]
            }
        )
        comparison = _comparison(
            metrics=[_metric_comparison(power=0.95, sufficient_power=True)],
            slices=[
                SliceComparison(
                    slice="rare_locale",
                    metrics=[_metric_comparison(power=0.05, sufficient_power=False)],
                )
            ],
        )
        gate = evaluate_gate(run, policy, comparison=comparison)
        assert gate.decision == Decision.INSUFFICIENT_EVIDENCE


class TestGuardsPreservedUnderDsl:
    """Critical acceptance criterion (§8): every Phase 1-4 always-on guard must keep behaving
    identically once a run is evaluated through a non-trivial DSL policy, not just the historical
    empty-spec default."""

    def test_critical_finding_still_blocks_with_a_dsl_policy_present(self) -> None:
        run = _run([_passing_case("case_001", "low")], findings=[_finding("critical")])
        policy = _policy(
            {
                "requirements": [
                    {"id": "r1", "metric": "exact_match", "comparator": ">=", "threshold": 0.5}
                ]
            }
        )
        gate = evaluate_gate(run, policy)
        assert gate.decision == Decision.BLOCK

    def test_critical_case_failure_still_blocks_with_a_dsl_policy_present(self) -> None:
        run = _run([_failing_case("case_001", "critical")])
        policy = _policy({"hardBlocks": []})
        gate = evaluate_gate(run, policy)
        assert gate.decision == Decision.BLOCK

    def test_untrusted_judge_still_constrains_pass_with_a_dsl_policy_present(self) -> None:
        run = _run([_judged_case("case_001", "low", untrusted=True)])
        policy = _policy({"requirements": []})
        gate = evaluate_gate(run, policy)
        assert gate.decision == Decision.WARN

    def test_abstention_still_blocks_at_threshold_with_a_dsl_policy_present(self) -> None:
        cases = [_abstained_case(f"case_{i:03d}", "low") for i in range(1, 4)] + [
            _passing_case(f"case_{i:03d}", "low") for i in range(4, 6)
        ]
        run = _run(cases)
        policy = _policy({"minimumCases": 1})
        gate = evaluate_gate(run, policy)
        assert gate.decision == Decision.BLOCK
