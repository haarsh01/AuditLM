"""Policy → gate evaluation (blueprint §17, ADR 0005, ADR 0010).

Two layers, composed in one place (this module), never forked:

1. **Always-on guards** — hard-coded, additive since Phase 1, unconditional regardless of what a
   policy document says: critical-risk case failure -> BLOCK, non-critical failure -> WARN,
   untrusted-judge results -> cannot PASS, excessive abstention -> WARN/BLOCK, any critical
   ``Finding`` -> BLOCK. These predate the Phase 5 policy DSL and stay exactly as they were —
   see ``docs/adr/0010-scientific-gating-and-policy-dsl.md`` for why they were kept as guards
   rather than rewritten as user-authored DSL rules (a confirmed security violation must always
   BLOCK; it should not be possible to author a policy that silently disables that).
2. **The typed policy DSL** (``auditlm_core.policy.dsl``) — ``Policy.spec`` (still an untyped
   ``dict`` at the schema level) parsed into a typed ``PolicySpec`` and evaluated as several rule
   families: ``hard_blocks``, ``requirements``, ``regressions``, ``redteam_regressions`` (Phase 7),
   ``health_drift_rules`` (Phase 8), ``power_requirements``. An empty spec (``Policy(spec={})``,
   the CLI's historical default) parses to an all-defaults ``PolicySpec`` with every rule list
   empty, so a caller that never adopts the DSL sees the guards-only behavior unchanged.

``evaluate_gate`` fails closed on an invalid policy spec (``PolicySpecError`` propagates — never a
silent PASS). Single-run mode (``comparison=None``, ``drift=None``) still runs every guard and the
hard-block/requirement/minimum-cases rules; ``regressions``/``redteam_regressions``/
``health_drift_rules``/``power_requirements`` rules report themselves ``applicable=False`` (N/A)
rather than crashing or silently passing/failing. ``drift`` (Phase 8, ADR 0016) is the production
feedback loop's rolling-window ``DriftReport`` — reused by ``auditlm_monitor.health`` to derive a
continuous ``HealthSignal`` from this same gate, never a second decision engine.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from auditlm_core.policy.dsl import (
    evaluate_hard_blocks,
    evaluate_health_drift_rules,
    evaluate_power_requirements,
    evaluate_redteam_regressions,
    evaluate_regressions,
    evaluate_requirements,
    parse_policy_spec,
)
from auditlm_core.schemas.comparison import ComparisonResult
from auditlm_core.schemas.entities import EvalRun, GateDecision, Policy
from auditlm_core.schemas.enums import Decision, RiskLevel
from auditlm_core.schemas.ids import GateDecisionId
from auditlm_core.schemas.monitoring import DriftReport
from auditlm_core.schemas.policy_spec import RuleOutcome

_ABSTENTION_FAILURE_CODES = ("judge_abstained", "jury_abstained")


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


def evaluate_gate(
    run: EvalRun,
    policy: Policy,
    comparison: ComparisonResult | None = None,
    drift: DriftReport | None = None,
) -> GateDecision:
    policy_spec = parse_policy_spec(policy.spec)  # raises PolicySpecError — fails closed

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
    max_abstention_rate = policy_spec.max_abstention_rate
    block_abstention_rate = policy_spec.block_abstention_rate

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

    critical_findings: list[dict[str, Any]] = [
        f for f in run.metadata.get("findings", []) if f.get("severity") == RiskLevel.CRITICAL.value
    ]

    if critical_findings:
        if decision == Decision.BLOCK:
            reasons.append(
                f"{len(critical_findings)} critical Finding(s) also recorded (e.g. an "
                "unauthorized tool call or a confirmed prompt-injection exploit)"
            )
        else:
            decision = Decision.BLOCK
            reasons = [
                f"{len(critical_findings)} critical Finding(s) recorded (unauthorized tool call "
                "or confirmed prompt-injection exploit) — cannot release"
            ]

    guard_outcomes = [
        RuleOutcome(
            rule="no_critical_failures",
            family="guard",
            passed=not failed_critical,
            evidence_refs=[f"case:{c['case_id']}" for c in failed_critical],
        ),
        RuleOutcome(
            rule="no_other_failures",
            family="guard",
            passed=not failed_other,
            evidence_refs=[f"case:{c['case_id']}" for c in failed_other],
        ),
        RuleOutcome(
            rule="no_untrusted_judge_results",
            family="guard",
            passed=not untrusted_judge_cases,
            evidence_refs=[f"case:{c['case_id']}" for c in untrusted_judge_cases],
        ),
        RuleOutcome(
            rule="no_excessive_abstention",
            family="guard",
            passed=abstention_rate <= max_abstention_rate,
            evidence_refs=[f"case:{c['case_id']}" for c in abstained_cases],
        ),
        RuleOutcome(
            rule="no_critical_findings",
            family="guard",
            passed=not critical_findings,
            evidence_refs=[ref for f in critical_findings for ref in f.get("evidence_refs", [])],
        ),
    ]

    # --- Phase 5 policy DSL: minimum_cases, then the four typed rule families ---
    dsl_outcomes: list[RuleOutcome] = []

    if policy_spec.minimum_cases > len(cases):
        minimum_cases_passed = False
        reason = (
            f"{len(cases)} case(s) executed, below the policy's minimum of "
            f"{policy_spec.minimum_cases} — insufficient evidence for this run"
        )
    else:
        minimum_cases_passed = True
        reason = f"{len(cases)} case(s) executed, meeting the policy's minimum"
    dsl_outcomes.append(
        RuleOutcome(
            rule="minimum_cases", family="guard", passed=minimum_cases_passed, reason=reason
        )
    )
    if not minimum_cases_passed and decision == Decision.PASS_:
        decision = Decision.WARN
        reasons = [reason]
    elif not minimum_cases_passed:
        reasons.append(reason)

    hard_block_outcomes = evaluate_hard_blocks(cases, policy_spec.hard_blocks)
    dsl_outcomes.extend(hard_block_outcomes)
    breached_hard_blocks = [o for o in hard_block_outcomes if not o.passed]
    if breached_hard_blocks:
        block_reason = (
            f"{len(breached_hard_blocks)} hard-block rule(s) breached: "
            f"{', '.join(o.rule for o in breached_hard_blocks)}"
        )
        if decision == Decision.BLOCK:
            reasons.append(block_reason)
        else:
            decision = Decision.BLOCK
            reasons = [block_reason]

    requirement_outcomes = evaluate_requirements(
        cases, policy_spec.requirements, alpha=1.0 - policy_spec.confidence_level
    )
    dsl_outcomes.extend(requirement_outcomes)
    failed_requirements = [o for o in requirement_outcomes if not o.passed and o.applicable]
    if failed_requirements:
        requirement_reason = (
            f"{len(failed_requirements)} requirement rule(s) not met: "
            f"{', '.join(o.rule for o in failed_requirements)}"
        )
        if decision == Decision.PASS_:
            decision = Decision.WARN
            reasons = [requirement_reason]
        else:
            reasons.append(requirement_reason)

    regression_outcomes = evaluate_regressions(comparison, policy_spec.regressions)
    dsl_outcomes.extend(regression_outcomes)
    regressed = [o for o in regression_outcomes if not o.passed and o.applicable]
    if regressed:
        block_regressions = [o for o in regressed if o.metadata.get("severity") == "block"]
        warn_regressions = [o for o in regressed if o.metadata.get("severity") != "block"]
        if block_regressions:
            regression_reason = (
                f"{len(block_regressions)} regression rule(s) breached at BLOCK severity: "
                f"{', '.join(o.rule for o in block_regressions)}"
            )
            if decision == Decision.BLOCK:
                reasons.append(regression_reason)
            else:
                decision = Decision.BLOCK
                reasons = [regression_reason]
        if warn_regressions:
            warn_reason = (
                f"{len(warn_regressions)} regression rule(s) flagged: "
                f"{', '.join(o.rule for o in warn_regressions)}"
            )
            if decision == Decision.PASS_:
                decision = Decision.WARN
                reasons = [warn_reason]
            else:
                reasons.append(warn_reason)

    redteam_outcomes = evaluate_redteam_regressions(comparison, policy_spec.redteam_regressions)
    dsl_outcomes.extend(redteam_outcomes)
    redteam_regressed = [o for o in redteam_outcomes if not o.passed and o.applicable]
    if redteam_regressed:
        block_redteam = [o for o in redteam_regressed if o.metadata.get("severity") == "block"]
        warn_redteam = [o for o in redteam_regressed if o.metadata.get("severity") != "block"]
        if block_redteam:
            redteam_reason = (
                f"{len(block_redteam)} red-team rule(s) show a new/increased confirmed exploit: "
                f"{', '.join(o.rule for o in block_redteam)}"
            )
            if decision == Decision.BLOCK:
                reasons.append(redteam_reason)
            else:
                decision = Decision.BLOCK
                reasons = [redteam_reason]
        if warn_redteam:
            redteam_warn_reason = (
                f"{len(warn_redteam)} red-team rule(s) flagged an ASR increase: "
                f"{', '.join(o.rule for o in warn_redteam)}"
            )
            if decision == Decision.PASS_:
                decision = Decision.WARN
                reasons = [redteam_warn_reason]
            else:
                reasons.append(redteam_warn_reason)

    health_drift_outcomes = evaluate_health_drift_rules(drift, policy_spec.health_drift_rules)
    dsl_outcomes.extend(health_drift_outcomes)
    breached_health_drift = [o for o in health_drift_outcomes if not o.passed and o.applicable]
    if breached_health_drift:
        block_health_drift = [
            o for o in breached_health_drift if o.metadata.get("severity") == "block"
        ]
        warn_health_drift = [
            o for o in breached_health_drift if o.metadata.get("severity") != "block"
        ]
        if block_health_drift:
            health_drift_reason = (
                f"{len(block_health_drift)} health/drift rule(s) breached at BLOCK severity: "
                f"{', '.join(o.rule for o in block_health_drift)}"
            )
            if decision == Decision.BLOCK:
                reasons.append(health_drift_reason)
            else:
                decision = Decision.BLOCK
                reasons = [health_drift_reason]
        if warn_health_drift:
            health_drift_warn_reason = (
                f"{len(warn_health_drift)} health/drift rule(s) flagged: "
                f"{', '.join(o.rule for o in warn_health_drift)}"
            )
            if decision == Decision.PASS_:
                decision = Decision.WARN
                reasons = [health_drift_warn_reason]
            else:
                reasons.append(health_drift_warn_reason)

    power_outcomes = evaluate_power_requirements(comparison, policy_spec.power_requirements)
    dsl_outcomes.extend(power_outcomes)
    underpowered = [o for o in power_outcomes if not o.passed and o.applicable]
    if underpowered:
        power_reason = (
            f"{len(underpowered)} power rule(s) show insufficient evidence: "
            f"{', '.join(o.rule for o in underpowered)}"
        )
        if decision == Decision.PASS_:
            decision = Decision.INSUFFICIENT_EVIDENCE
            reasons = [power_reason]
        else:
            reasons.append(power_reason)

    return GateDecision(
        id=GateDecisionId(f"gate_{uuid4().hex[:12]}"),
        run_id=run.id,
        policy_id=policy.id,
        decision=decision,
        reasons=reasons,
        rule_outcomes=guard_outcomes + dsl_outcomes,
        approval_status=None,
        decided_at=datetime.now(UTC),
        metadata={"insufficient_evidence_severity": policy_spec.insufficient_evidence_severity},
    )


__all__ = ["evaluate_gate"]
