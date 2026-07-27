"""Unit tests for the Phase 1 minimal policy gate (auditlm_core.policy.gate)."""

from __future__ import annotations

from datetime import UTC, datetime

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


def _run(cases: list[dict[str, object]]) -> EvalRun:
    return EvalRun(
        id=RunId("run_1"),
        project_id=ProjectId("proj_1"),
        suite_id=EvaluationSuiteId("suite_1"),
        application_version_id=ApplicationVersionId("version_1"),
        status=RunStatus.SUCCEEDED,
        started_at=NOW,
        completed_at=NOW,
        metadata={"cases": cases},
    )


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
    critical_rule = next(r for r in gate.rule_outcomes if r["rule"] == "no_critical_failures")
    assert critical_rule["passed"] is False
    assert critical_rule["evidence_refs"] == ["case:case_001"]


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
    rule = next(r for r in gate.rule_outcomes if r["rule"] == "no_untrusted_judge_results")
    assert rule["passed"] is False
    assert rule["evidence_refs"] == ["case:case_001"]


def test_no_untrusted_judge_rule_passes_when_absent() -> None:
    run = _run([_passing_case("case_001", "low")])
    gate = evaluate_gate(run, _policy())
    rule = next(r for r in gate.rule_outcomes if r["rule"] == "no_untrusted_judge_results")
    assert rule["passed"] is True
    assert rule["evidence_refs"] == []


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
    rule = next(r for r in gate.rule_outcomes if r["rule"] == "no_excessive_abstention")
    assert rule["passed"] is False
    assert rule["evidence_refs"] == ["case:case_001"]


def test_no_excessive_abstention_rule_passes_when_absent() -> None:
    run = _run([_passing_case("case_001", "low")])
    gate = evaluate_gate(run, _policy())
    rule = next(r for r in gate.rule_outcomes if r["rule"] == "no_excessive_abstention")
    assert rule["passed"] is True
