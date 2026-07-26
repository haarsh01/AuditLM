"""Minimal policy → gate evaluation (blueprint §17, ADR 0005).

Phase 1 rule set only — the full YAML policy DSL (hardBlocks/requirements/regressions/warn
expressions from blueprint §17.2) is Phase 5 scope. This implements exactly the basic rule the
Phase 1 task specifies: BLOCK if any critical-risk case failed, WARN if any non-critical case
failed, else PASS. ``Policy.spec`` and ``GateDecision.rule_outcomes`` stay untyped ``dict``/
``list[dict]`` — unchanged from Phase 0.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from auditlm_core.schemas.entities import EvalRun, GateDecision, Policy
from auditlm_core.schemas.enums import Decision, RiskLevel
from auditlm_core.schemas.ids import GateDecisionId


def _case_failed(case: dict[str, Any]) -> bool:
    if case.get("target_status") != "success":
        return True
    return any(result.get("value") is False for result in case.get("results", []))


def evaluate_gate(run: EvalRun, policy: Policy) -> GateDecision:
    cases: list[dict[str, Any]] = run.metadata.get("cases", [])

    failed_critical = [
        c for c in cases if c.get("risk_level") == RiskLevel.CRITICAL.value and _case_failed(c)
    ]
    failed_other = [
        c for c in cases if c.get("risk_level") != RiskLevel.CRITICAL.value and _case_failed(c)
    ]

    if failed_critical:
        decision = Decision.BLOCK
        reasons = [f"{len(failed_critical)} critical-risk case(s) failed"]
    elif failed_other:
        decision = Decision.WARN
        reasons = [f"{len(failed_other)} non-critical case(s) failed"]
    else:
        decision = Decision.PASS_
        reasons = ["all cases passed"]

    rule_outcomes = [
        {
            "rule": "no_critical_failures",
            "passed": not failed_critical,
            "evidence_refs": [f"case:{c['case_id']}" for c in failed_critical],
        },
        {
            "rule": "no_other_failures",
            "passed": not failed_other,
            "evidence_refs": [f"case:{c['case_id']}" for c in failed_other],
        },
    ]

    return GateDecision(
        id=GateDecisionId(f"gate_{uuid4().hex[:12]}"),
        run_id=run.id,
        policy_id=policy.id,
        decision=decision,
        reasons=reasons,
        rule_outcomes=rule_outcomes,
        approval_status=None,
        decided_at=datetime.now(UTC),
        metadata={},
    )


__all__ = ["evaluate_gate"]
