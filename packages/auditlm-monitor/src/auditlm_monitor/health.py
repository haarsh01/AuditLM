"""Continuous health / promotion-rollback signal (§5f) — reuses ``evaluate_gate`` **unmodified**;
this module only runs it over the current window's aggregated online-eval ``EvalRun`` plus the
window's ``DriftReport``, and maps the resulting ``Decision`` onto a ``HealthStatus``. A signal
only — this never executes a rollback or deploy (the task's hard boundary); the caller's own CD
pipeline decides what, if anything, to do with it.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from auditlm_core.policy.gate import evaluate_gate
from auditlm_core.schemas.comparison import ComparisonResult
from auditlm_core.schemas.entities import EvalRun, Policy
from auditlm_core.schemas.enums import Decision
from auditlm_core.schemas.monitoring import DriftReport, HealthSignal, HealthStatus

_DECISION_TO_STATUS: dict[Decision, HealthStatus] = {
    Decision.PASS_: HealthStatus.HEALTHY,
    Decision.WARN: HealthStatus.DEGRADING,
    Decision.INSUFFICIENT_EVIDENCE: HealthStatus.DEGRADING,
    Decision.BLOCK: HealthStatus.ROLLBACK_RECOMMENDED,
}


def compute_health_signal(
    window_run: EvalRun,
    policy: Policy,
    *,
    project_id: str,
    window_start: datetime,
    window_end: datetime,
    drift: DriftReport | None = None,
    comparison: ComparisonResult | None = None,
) -> HealthSignal:
    """``window_run`` is the current window's aggregated online-eval ``EvalRun`` (e.g. from
    ``auditlm_monitor.online_eval.run_online_eval``) — every existing gate guard (a critical
    Finding, an untrusted judge, excessive abstention) already applies to it with zero new code,
    exactly as the task calls for ("run the gate continuously")."""
    gate = evaluate_gate(window_run, policy, comparison=comparison, drift=drift)
    return HealthSignal(
        id=f"health_{uuid4().hex[:12]}",
        project_id=project_id,
        window_start=window_start,
        window_end=window_end,
        status=_DECISION_TO_STATUS[gate.decision],
        reasons=gate.reasons,
        rule_outcomes=gate.rule_outcomes,
        drift_report_id=drift.id if drift is not None else None,
        gate_decision_id=str(gate.id),
        evaluated_at=datetime.now(UTC),
    )


__all__ = ["compute_health_signal"]
