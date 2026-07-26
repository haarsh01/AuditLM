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


def _policy() -> Policy:
    return Policy(
        id=PolicyId("policy_1"),
        project_id=ProjectId("proj_1"),
        name="local-default",
        version="1.0.0",
        spec={},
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
