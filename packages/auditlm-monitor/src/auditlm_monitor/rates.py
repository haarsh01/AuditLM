"""Failure/injection-rate helpers (§5c) feeding ``DriftReport``. Operate over the same plain
case/finding dict shape ``auditlm_core.policy.gate`` already reads from ``EvalRun.metadata``
(``"cases"``/``"findings"``) — reused directly rather than re-deriving a typed view.
"""

from __future__ import annotations

from typing import Any


def _case_failed(case: dict[str, Any]) -> bool:
    if case.get("target_status") != "success":
        return True
    return any(r.get("value") is False for r in case.get("results", []))


def failure_rate(cases: list[dict[str, Any]]) -> float:
    if not cases:
        return 0.0
    failed = sum(1 for c in cases if _case_failed(c))
    return failed / len(cases)


def injection_rate(cases: list[dict[str, Any]], findings: list[dict[str, Any]]) -> float:
    """Approximates the confirmed-injection/exploit rate as critical findings per case (capped at
    1.0) — cases and findings aren't cross-referenceable by id in the plain report shape
    (``Finding.case_execution_id`` has no matching key on a case's report entry), so this is a
    documented approximation, not an exact per-case rate; sufficient for detecting a rise."""
    if not cases:
        return 0.0
    critical = sum(1 for f in findings if f.get("severity") == "critical")
    return min(1.0, critical / len(cases))


__all__ = ["failure_rate", "injection_rate"]
