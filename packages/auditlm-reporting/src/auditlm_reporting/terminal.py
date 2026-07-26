"""Terminal summary rendering (blueprint §12.2 Report service, "terminal summary").

Per-metric line, verdict, reason, and an evidence pointer — never a full input/output payload.
"""

from __future__ import annotations

from typing import Any

from auditlm_core.schemas.entities import EvalRun, GateDecision


def render_terminal_summary(run: EvalRun, gate: GateDecision) -> str:
    cases: list[dict[str, Any]] = run.metadata.get("cases", [])
    lines = [
        f"Run {run.id} ({run.status.value})",
        f"  cases: {len(cases)}",
        "",
    ]

    for case in cases:
        case_id = case.get("case_id")
        results: list[dict[str, Any]] = case.get("results", [])
        for result in results:
            verdict = "PASS" if result.get("value") else "FAIL"
            evaluator_id = result.get("evaluator_id")
            rationale = result.get("rationale")
            lines.append(f"  [{verdict}] {case_id} :: {evaluator_id} — {rationale}")

    lines.append("")
    lines.append(f"Verdict: {gate.decision.value}")
    for reason in gate.reasons:
        lines.append(f"  reason: {reason}")

    return "\n".join(lines)


__all__ = ["render_terminal_summary"]
