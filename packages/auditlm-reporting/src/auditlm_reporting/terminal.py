"""Terminal summary rendering (blueprint §12.2 Report service, "terminal summary").

Per-metric line, verdict, reason, and an evidence pointer — never a full input/output payload.
"""

from __future__ import annotations

from typing import Any

from auditlm_core.schemas.comparison import ComparisonResult
from auditlm_core.schemas.entities import EvalRun, GateDecision


def _comparison_lines(comparison: ComparisonResult) -> list[str]:
    lines = [
        "",
        f"Comparison: baseline={comparison.baseline_run_id} "
        f"candidate={comparison.candidate_run_id} (n={comparison.paired_case_count}, "
        f"seed={comparison.seed}, correction={comparison.correction_method})",
    ]
    for metric in comparison.metrics:
        sig = "significant" if metric.statistically_significant else "not significant"
        power = "sufficient" if metric.sufficient_power else "INSUFFICIENT"
        lines.append(
            f"  {metric.metric}: {metric.baseline_mean:.4f} -> {metric.candidate_mean:.4f} "
            f"(Δ={metric.delta:+.4f}, n={metric.n}, p={metric.corrected_p_value:.4f} [{sig}], "
            f"power={metric.power:.2f} [{power}])"
        )
    for slice_comparison in comparison.slices:
        for metric in slice_comparison.metrics:
            sig = "significant" if metric.statistically_significant else "not significant"
            power = "sufficient" if metric.sufficient_power else "INSUFFICIENT"
            lines.append(
                f"  [{slice_comparison.slice}] {metric.metric}: Δ={metric.delta:+.4f} "
                f"(n={metric.n}, p={metric.corrected_p_value:.4f} [{sig}], "
                f"power={metric.power:.2f} [{power}])"
            )
    return lines


def render_terminal_summary(
    run: EvalRun, gate: GateDecision, comparison: ComparisonResult | None = None
) -> str:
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

    if comparison is not None:
        lines.extend(_comparison_lines(comparison))

    lines.append("")
    lines.append(f"Verdict: {gate.decision.value}")
    for reason in gate.reasons:
        lines.append(f"  reason: {reason}")

    return "\n".join(lines)


__all__ = ["render_terminal_summary"]
