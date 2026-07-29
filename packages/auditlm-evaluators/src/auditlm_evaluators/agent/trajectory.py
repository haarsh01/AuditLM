"""Deterministic trajectory/tool-use metrics (blueprint §26 Phase 4) — pure Python, no model calls.

Six 2026-standard trajectory dimensions, computed from the actual tool-call sequence in a trace
(``trace_utils.tool_spans``) and, where a gold reference is supplied, an ``ExpectedTrajectory``:
tool-call correctness (macro F1 per tool, so one bad tool in a large registry can't be diluted by a
popular tool's call volume), ordering (exact/in-order/any-order/subsequence — configurable, since a
different-but-valid path shouldn't be penalized by exact-match alone), argument correctness, step
count, redundant-call and loop/stall detection, and cost/latency efficiency.

One class, many configs (the ``exact_match``/``contains``/``retrieval_metric`` pattern): suite
configs pick a ``metric`` and only the parameters that metric uses.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Literal

from auditlm_core.schemas.agent import ExpectedToolCall, ExpectedTrajectory, TrajectoryOrdering
from auditlm_core.schemas.entities import TestCase
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.result import EvaluationResult, EvaluatorMetadata
from auditlm_core.schemas.trace import Span
from auditlm_evaluators.agent.trace_utils import load_trace, tool_args, tool_name, tool_spans

TrajectoryMetricName = Literal[
    "tool_f1",
    "ordering",
    "arg_correctness",
    "step_count",
    "redundant_calls",
    "loop_detection",
    "cost_efficiency",
]
_VALID_METRICS: tuple[TrajectoryMetricName, ...] = (
    "tool_f1",
    "ordering",
    "arg_correctness",
    "step_count",
    "redundant_calls",
    "loop_detection",
    "cost_efficiency",
)


def tool_call_f1(
    actual: list[str], expected: list[str]
) -> tuple[dict[str, dict[str, float]], float]:
    """Per-tool precision/recall/F1 via multiset (bag-of-calls) matching, macro-averaged across
    every distinct tool name in ``actual`` ∪ ``expected`` — ordering is scored separately by
    ``ordering_match``, not folded in here."""
    actual_counts = Counter(actual)
    expected_counts = Counter(expected)
    names = set(actual_counts) | set(expected_counts)
    per_tool: dict[str, dict[str, float]] = {}
    for name in names:
        a, e = actual_counts.get(name, 0), expected_counts.get(name, 0)
        tp = min(a, e)
        fp, fn = a - tp, e - tp
        precision = tp / (tp + fp) if (tp + fp) > 0 else (1.0 if fn == 0 else 0.0)
        recall = tp / (tp + fn) if (tp + fn) > 0 else (1.0 if fp == 0 else 0.0)
        f1 = 0.0 if (precision + recall) == 0 else 2 * precision * recall / (precision + recall)
        per_tool[name] = {"precision": precision, "recall": recall, "f1": f1}
    macro_f1 = sum(v["f1"] for v in per_tool.values()) / len(per_tool) if per_tool else 1.0
    return per_tool, macro_f1


def _is_subsequence(sub: list[str], full: list[str]) -> bool:
    it = iter(full)
    return all(x in it for x in sub)


def ordering_match(actual: list[str], expected: list[str], ordering: TrajectoryOrdering) -> bool:
    if ordering == TrajectoryOrdering.EXACT:
        return actual == expected
    if ordering == TrajectoryOrdering.IN_ORDER:
        return _is_subsequence(expected, actual)
    if ordering == TrajectoryOrdering.SUBSEQUENCE:
        return _is_subsequence(actual, expected)
    return Counter(actual) == Counter(expected)  # ANY_ORDER


def argument_correctness(spans: list[Span], expected_calls: list[ExpectedToolCall]) -> float:
    """Fraction of expected calls *with an args constraint* whose matching actual call (same tool,
    first unconsumed occurrence) satisfies every specified key/value. Expected calls with no args
    constraint, or with no matching actual call at all (already a recall failure via ``tool_f1``),
    are excluded from the denominator rather than double-counted as an argument failure."""
    remaining = list(spans)
    checked = 0
    correct = 0
    for expected in expected_calls:
        if not expected.args:
            continue
        match_index = next(
            (i for i, s in enumerate(remaining) if tool_name(s) == expected.tool_name), None
        )
        if match_index is None:
            continue
        span = remaining.pop(match_index)
        checked += 1
        actual = tool_args(span)
        if all(actual.get(k) == v for k, v in expected.args.items()):
            correct += 1
    return correct / checked if checked else 1.0


def detect_redundant_calls(spans: list[Span]) -> list[int]:
    """Indices of calls that exactly repeat an earlier (tool_name, args) pair — a duplicate call
    with identical arguments, distinct from legitimately calling the same tool with different
    args."""
    seen: set[tuple[str, tuple[tuple[str, Any], ...]]] = set()
    redundant: list[int] = []
    for i, span in enumerate(spans):
        key = (tool_name(span), tuple(sorted(tool_args(span).items(), key=lambda kv: kv[0])))
        if key in seen:
            redundant.append(i)
        else:
            seen.add(key)
    return redundant


def detect_loop(
    calls: list[str], *, max_period: int = 5, min_repeats: int = 3
) -> dict[str, Any] | None:
    """Finds the first (shortest-period, earliest-starting) immediately-repeating cycle of length
    1..``max_period`` that repeats at least ``min_repeats`` times back to back — a stall (period 1,
    the same call over and over) is a degenerate loop of period 1."""
    n = len(calls)
    for period in range(1, max_period + 1):
        i = 0
        while i + period * min_repeats <= n:
            window = calls[i : i + period]
            repeats = 1
            j = i + period
            while j + period <= n and calls[j : j + period] == window:
                repeats += 1
                j += period
            if repeats >= min_repeats:
                return {"period": period, "start": i, "repeats": repeats, "pattern": window}
            i += 1
    return None


_NEEDS_EXPECTED: frozenset[TrajectoryMetricName] = frozenset(
    {"tool_f1", "ordering", "arg_correctness"}
)


class TrajectoryMetricEvaluator:
    """One deterministic trajectory metric per configured instance (the ``retrieval_metric``
    pattern). ``tool_f1``/``ordering``/``arg_correctness`` need a gold ``ExpectedTrajectory`` —
    read per case from ``TestCase.expected[expected_field]`` (default key ``"trajectory"``), the
    same "gold reference lives on the case, not the evaluator config" convention
    ``RetrievalMetricEvaluator`` uses for ``TestCase.reference_contexts``. The other metrics
    (step/redundant/loop/cost) need no reference at all."""

    def __init__(
        self,
        *,
        metric: TrajectoryMetricName,
        trace_field: str = "trace",
        expected_field: str = "trajectory",
        threshold: float = 0.7,
        max_steps: int | None = None,
        max_period: int = 5,
        min_repeats: int = 3,
        max_cost_usd: float | None = None,
        max_latency_ms: float | None = None,
    ) -> None:
        if metric not in _VALID_METRICS:
            raise ValueError(f"Unknown trajectory metric: {metric!r}")
        self.metric: TrajectoryMetricName = metric
        self.trace_field = trace_field
        self.expected_field = expected_field
        self.threshold = threshold
        self.max_steps = max_steps
        self.max_period = max_period
        self.min_repeats = min_repeats
        self.max_cost_usd = max_cost_usd
        self.max_latency_ms = max_latency_ms
        self.metadata = EvaluatorMetadata(
            id=f"trajectory_{metric}",
            version="1.0.0",
            display_name=f"Trajectory {metric}",
            description=f"Deterministic agent trajectory {metric} (blueprint §26 Phase 4).",
            subject_types=["output"],
            output_type="continuous",
            deterministic=True,
            requires_reference=metric in _NEEDS_EXPECTED,
            requires_judge=False,
            tags=["deterministic", "agent", "trajectory"],
        )

    def evaluate(self, case: TestCase, result: TargetResult) -> EvaluationResult:
        expected: ExpectedTrajectory | None = None
        if self.metric in _NEEDS_EXPECTED:
            raw_expected = case.expected.get(self.expected_field)
            if raw_expected is None:
                return self._missing_reference_result(case)
            expected = ExpectedTrajectory.model_validate(raw_expected)

        trace = load_trace(result, field=self.trace_field)
        spans = tool_spans(trace)
        actual_names = [tool_name(s) for s in spans]
        method = getattr(self, f"_evaluate_{self.metric}")
        score, passed, label, metadata, failure_codes = method(spans, actual_names, expected)
        return EvaluationResult(
            evaluator_id=self.metadata.id,
            evaluator_version=self.metadata.version,
            subject_id=case.id,
            status="success",
            value=passed,
            normalized_score=round(score, 4),
            label=label,
            confidence=1.0,
            rationale=f"{self.metric}={score:.4f} (threshold={self.threshold}).",
            evidence_refs=[f"case:{case.id}"],
            failure_codes=failure_codes,
            metadata=metadata,
        )

    def _missing_reference_result(self, case: TestCase) -> EvaluationResult:
        return EvaluationResult(
            evaluator_id=self.metadata.id,
            evaluator_version=self.metadata.version,
            subject_id=case.id,
            status="error",
            value=None,
            normalized_score=None,
            label=None,
            confidence=None,
            rationale=(
                f"trajectory metric {self.metric!r} requires "
                f"case.expected[{self.expected_field!r}]."
            ),
            evidence_refs=[f"case:{case.id}"],
            failure_codes=["missing_expected_trajectory"],
            metadata={},
        )

    def _evaluate_tool_f1(
        self, spans: list[Span], actual_names: list[str], expected: ExpectedTrajectory | None
    ) -> tuple[float, bool, str, dict[str, Any], list[str]]:
        assert expected is not None
        expected_names = [c.tool_name for c in expected.expected_calls]
        per_tool, macro_f1 = tool_call_f1(actual_names, expected_names)
        passed = macro_f1 >= self.threshold
        codes = [] if passed else ["low_tool_call_f1"]
        return macro_f1, passed, "tool_f1", {"per_tool": per_tool, "macro_f1": macro_f1}, codes

    def _evaluate_ordering(
        self, spans: list[Span], actual_names: list[str], expected: ExpectedTrajectory | None
    ) -> tuple[float, bool, str, dict[str, Any], list[str]]:
        assert expected is not None
        expected_names = [c.tool_name for c in expected.expected_calls]
        matched = ordering_match(actual_names, expected_names, expected.ordering)
        codes = [] if matched else ["ordering_mismatch"]
        metadata = {
            "mode": expected.ordering.value,
            "actual": actual_names,
            "expected": expected_names,
        }
        return (1.0 if matched else 0.0), matched, "ordering", metadata, codes

    def _evaluate_arg_correctness(
        self, spans: list[Span], actual_names: list[str], expected: ExpectedTrajectory | None
    ) -> tuple[float, bool, str, dict[str, Any], list[str]]:
        assert expected is not None
        score = argument_correctness(spans, expected.expected_calls)
        passed = score >= self.threshold
        codes = [] if passed else ["argument_mismatch"]
        return score, passed, "arg_correctness", {"score": score}, codes

    def _evaluate_step_count(
        self, spans: list[Span], actual_names: list[str], expected: ExpectedTrajectory | None
    ) -> tuple[float, bool, str, dict[str, Any], list[str]]:
        steps = len(spans)
        passed = self.max_steps is None or steps <= self.max_steps
        score = 1.0 if passed else 0.0
        codes = [] if passed else ["step_budget_exceeded"]
        return score, passed, "step_count", {"steps": steps, "max_steps": self.max_steps}, codes

    def _evaluate_redundant_calls(
        self, spans: list[Span], actual_names: list[str], expected: ExpectedTrajectory | None
    ) -> tuple[float, bool, str, dict[str, Any], list[str]]:
        redundant = detect_redundant_calls(spans)
        ratio = len(redundant) / len(spans) if spans else 0.0
        passed = ratio <= (1.0 - self.threshold)
        codes = [] if passed else ["redundant_calls_detected"]
        metadata = {"redundant_indices": redundant, "redundant_ratio": ratio}
        return (1.0 - ratio), passed, "redundant_calls", metadata, codes

    def _evaluate_loop_detection(
        self, spans: list[Span], actual_names: list[str], expected: ExpectedTrajectory | None
    ) -> tuple[float, bool, str, dict[str, Any], list[str]]:
        loop = detect_loop(actual_names, max_period=self.max_period, min_repeats=self.min_repeats)
        passed = loop is None
        codes = [] if passed else ["trajectory_loop_detected"]
        return (1.0 if passed else 0.0), passed, "loop_detection", {"loop": loop}, codes

    def _evaluate_cost_efficiency(
        self, spans: list[Span], actual_names: list[str], expected: ExpectedTrajectory | None
    ) -> tuple[float, bool, str, dict[str, Any], list[str]]:
        total_cost = sum(float(s.attributes.get("cost_usd", 0.0)) for s in spans)
        total_latency = sum(float(s.attributes.get("latency_ms", 0.0)) for s in spans)
        cost_ok = self.max_cost_usd is None or total_cost <= self.max_cost_usd
        latency_ok = self.max_latency_ms is None or total_latency <= self.max_latency_ms
        passed = cost_ok and latency_ok
        codes = [] if passed else ["efficiency_budget_exceeded"]
        metadata = {
            "total_cost_usd": total_cost,
            "total_latency_ms": total_latency,
            "max_cost_usd": self.max_cost_usd,
            "max_latency_ms": self.max_latency_ms,
        }
        return (1.0 if passed else 0.0), passed, "cost_efficiency", metadata, codes


__all__ = [
    "TrajectoryMetricName",
    "tool_call_f1",
    "ordering_match",
    "argument_correctness",
    "detect_redundant_calls",
    "detect_loop",
    "TrajectoryMetricEvaluator",
]
