"""Minimal policy → gate evaluation (blueprint §17, ADR 0005).

Phase 1 rule set: BLOCK if any critical-risk case failed, WARN if any non-critical case failed,
else PASS. ``Policy.spec`` and ``GateDecision.rule_outcomes`` stay untyped ``dict``/``list[dict]``
— the full YAML policy DSL (hardBlocks/requirements/regressions/warn expressions from blueprint
§17.2) is Phase 5 scope. Two thresholds below (``max_abstention_rate``, ``block_abstention_rate``)
are read directly from ``Policy.spec`` when present — reading an ad hoc key from that existing
untyped dict is exactly the kind of forward-compatible extension it was designed to allow, not a
DSL rewrite.

Phase 2 adds one additive rule: a case graded only by a judge/jury whose Reliability Certificate
is missing or untrusted (marked via the ``untrusted_judge`` failure code — shared by both
``RubricJudge`` and ``JuryJudge``, so this rule already covers juries with no code change) can
never let the run resolve to PASS, per blueprint §9.5 and ADR 0008.

Phase 2 remainder adds a second additive rule: if too many cases abstained to human review
(``judge_abstained``/``jury_abstained``), the release has too little machine-graded evidence to
certify — above ``max_abstention_rate`` (default 0.34) pulls a would-be PASS to WARN; at or above
``block_abstention_rate`` (default 0.5) forces BLOCK outright, regardless of prior decision.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from auditlm_core.schemas.entities import EvalRun, GateDecision, Policy
from auditlm_core.schemas.enums import Decision, RiskLevel
from auditlm_core.schemas.ids import GateDecisionId

_ABSTENTION_FAILURE_CODES = ("judge_abstained", "jury_abstained")
_DEFAULT_MAX_ABSTENTION_RATE = 0.34
_DEFAULT_BLOCK_ABSTENTION_RATE = 0.5


def _case_failed(case: dict[str, Any]) -> bool:
    if case.get("target_status") != "success":
        return True
    return any(result.get("value") is False for result in case.get("results", []))


def _case_has_untrusted_judge_result(case: dict[str, Any]) -> bool:
    return any(
        "untrusted_judge" in result.get("failure_codes", []) for result in case.get("results", [])
    )


def _case_abstained(case: dict[str, Any]) -> bool:
    return any(
        any(code in result.get("failure_codes", []) for code in _ABSTENTION_FAILURE_CODES)
        for result in case.get("results", [])
    )


def evaluate_gate(run: EvalRun, policy: Policy) -> GateDecision:
    cases: list[dict[str, Any]] = run.metadata.get("cases", [])

    failed_critical = [
        c for c in cases if c.get("risk_level") == RiskLevel.CRITICAL.value and _case_failed(c)
    ]
    failed_other = [
        c for c in cases if c.get("risk_level") != RiskLevel.CRITICAL.value and _case_failed(c)
    ]
    untrusted_judge_cases = [c for c in cases if _case_has_untrusted_judge_result(c)]
    abstained_cases = [c for c in cases if _case_abstained(c)]
    abstention_rate = len(abstained_cases) / len(cases) if cases else 0.0
    max_abstention_rate = policy.spec.get("max_abstention_rate", _DEFAULT_MAX_ABSTENTION_RATE)
    block_abstention_rate = policy.spec.get("block_abstention_rate", _DEFAULT_BLOCK_ABSTENTION_RATE)

    if failed_critical:
        decision = Decision.BLOCK
        reasons = [f"{len(failed_critical)} critical-risk case(s) failed"]
    elif failed_other:
        decision = Decision.WARN
        reasons = [f"{len(failed_other)} non-critical case(s) failed"]
    else:
        decision = Decision.PASS_
        reasons = ["all cases passed"]

    if untrusted_judge_cases:
        if decision == Decision.PASS_:
            decision = Decision.WARN
            reasons = [
                f"{len(untrusted_judge_cases)} case(s) graded only by a judge with a missing or "
                "untrusted Reliability Certificate — cannot certify PASS"
            ]
        else:
            reasons.append(
                f"{len(untrusted_judge_cases)} case(s) also graded by a judge with a missing or "
                "untrusted Reliability Certificate"
            )

    if abstained_cases and abstention_rate >= block_abstention_rate:
        decision = Decision.BLOCK
        reasons = [
            f"{len(abstained_cases)}/{len(cases)} case(s) ({abstention_rate:.0%}) abstained to "
            "human review — too little machine-graded evidence to certify any release decision"
        ]
    elif abstained_cases and abstention_rate > max_abstention_rate:
        if decision == Decision.PASS_:
            decision = Decision.WARN
            reasons = [
                f"{len(abstained_cases)}/{len(cases)} case(s) ({abstention_rate:.0%}) abstained "
                f"to human review, exceeding the {max_abstention_rate:.0%} threshold — cannot "
                "certify PASS"
            ]
        else:
            reasons.append(
                f"{len(abstained_cases)}/{len(cases)} case(s) ({abstention_rate:.0%}) also "
                "abstained to human review"
            )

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
        {
            "rule": "no_untrusted_judge_results",
            "passed": not untrusted_judge_cases,
            "evidence_refs": [f"case:{c['case_id']}" for c in untrusted_judge_cases],
        },
        {
            "rule": "no_excessive_abstention",
            "passed": abstention_rate <= max_abstention_rate,
            "evidence_refs": [f"case:{c['case_id']}" for c in abstained_cases],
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
