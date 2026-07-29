"""Unit tests for deterministic agent trajectory metrics (Phase 4 §5b) — pure Python, no model
calls. Fixture values are hand-computed (cross-checked manually before writing this file, per the
task's own "this is where silent bugs live" warning — cf. nDCG, effective-N)."""

from __future__ import annotations

from datetime import UTC, datetime

from auditlm_core.schemas.agent import TrajectoryOrdering
from auditlm_core.schemas.enums import EvaluationStatus, SpanKind
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.ids import (
    ApplicationVersionId,
    CaseId,
    ProjectId,
    SpanId,
    TraceId,
)
from auditlm_core.schemas.trace import Span, Trace
from auditlm_evaluators.agent.trajectory import (
    TrajectoryMetricEvaluator,
    argument_correctness,
    detect_loop,
    detect_redundant_calls,
    ordering_match,
    tool_call_f1,
)
from tests.unit.factories import make_test_case

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _span(span_id: str, name: str, args: dict[str, object] | None = None) -> Span:
    return Span(
        span_id=SpanId(span_id),
        parent_span_id=None,
        kind=SpanKind.TOOL,
        name=name,
        start_time=NOW,
        end_time=NOW,
        status="ok",
        attributes={"tool_name": name, "tool_args": args or {}},
    )


class TestToolCallF1:
    def test_hand_computed_precision_recall_f1(self) -> None:
        # actual=[A,B,B], expected=[A,A,B]
        # A: a=1,e=2,tp=1,fp=0,fn=1 -> precision=1.0, recall=0.5, f1=0.6667
        # B: a=2,e=1,tp=1,fp=1,fn=0 -> precision=0.5, recall=1.0, f1=0.6667
        per_tool, macro = tool_call_f1(["A", "B", "B"], ["A", "A", "B"])
        assert per_tool["A"]["precision"] == 1.0
        assert per_tool["A"]["recall"] == 0.5
        assert round(per_tool["A"]["f1"], 4) == 0.6667
        assert per_tool["B"]["precision"] == 0.5
        assert per_tool["B"]["recall"] == 1.0
        assert round(macro, 4) == 0.6667

    def test_perfect_match_is_one(self) -> None:
        _, macro = tool_call_f1(["A", "B"], ["A", "B"])
        assert macro == 1.0

    def test_empty_both_is_vacuously_one(self) -> None:
        per_tool, macro = tool_call_f1([], [])
        assert per_tool == {}
        assert macro == 1.0

    def test_extra_call_penalizes_precision_only(self) -> None:
        per_tool, _ = tool_call_f1(["A", "B"], ["A"])
        assert per_tool["B"]["precision"] == 0.0
        assert per_tool["A"]["precision"] == 1.0
        assert per_tool["A"]["recall"] == 1.0


class TestOrderingMatch:
    EXPECTED = ["A", "B", "C"]

    def test_exact_match(self) -> None:
        assert ordering_match(["A", "B", "C"], self.EXPECTED, TrajectoryOrdering.EXACT) is True

    def test_exact_fails_on_extra_call(self) -> None:
        result = ordering_match(["A", "X", "B", "C"], self.EXPECTED, TrajectoryOrdering.EXACT)
        assert result is False

    def test_in_order_tolerates_interleaved_extras(self) -> None:
        result = ordering_match(["A", "X", "B", "C"], self.EXPECTED, TrajectoryOrdering.IN_ORDER)
        assert result is True

    def test_in_order_fails_on_missing_step(self) -> None:
        result = ordering_match(["A", "B"], self.EXPECTED, TrajectoryOrdering.IN_ORDER)
        assert result is False

    def test_subsequence_tolerates_missing_steps_if_order_preserved(self) -> None:
        result = ordering_match(["A", "B"], self.EXPECTED, TrajectoryOrdering.SUBSEQUENCE)
        assert result is True

    def test_subsequence_fails_on_extra_call_not_in_expected(self) -> None:
        result = ordering_match(["A", "X", "B"], self.EXPECTED, TrajectoryOrdering.SUBSEQUENCE)
        assert result is False

    def test_any_order_ignores_order(self) -> None:
        result = ordering_match(["C", "B", "A"], self.EXPECTED, TrajectoryOrdering.ANY_ORDER)
        assert result is True

    def test_any_order_still_requires_same_multiset(self) -> None:
        result = ordering_match(["A", "B"], self.EXPECTED, TrajectoryOrdering.ANY_ORDER)
        assert result is False


class TestArgumentCorrectness:
    def test_all_correct_is_one(self) -> None:
        from auditlm_core.schemas.agent import ExpectedToolCall

        spans = [_span("s1", "search", {"q": "hours"})]
        expected = [ExpectedToolCall(tool_name="search", args={"q": "hours"})]
        assert argument_correctness(spans, expected) == 1.0

    def test_wrong_value_is_zero(self) -> None:
        from auditlm_core.schemas.agent import ExpectedToolCall

        spans = [_span("s1", "search", {"q": "wrong"})]
        expected = [ExpectedToolCall(tool_name="search", args={"q": "hours"})]
        assert argument_correctness(spans, expected) == 0.0

    def test_expected_calls_without_args_are_excluded_from_denominator(self) -> None:
        from auditlm_core.schemas.agent import ExpectedToolCall

        spans = [_span("s1", "search", {"q": "hours"})]
        expected = [ExpectedToolCall(tool_name="search", args={})]
        assert argument_correctness(spans, expected) == 1.0  # vacuous: nothing checked

    def test_no_matching_call_is_excluded_not_penalized(self) -> None:
        from auditlm_core.schemas.agent import ExpectedToolCall

        spans: list[Span] = []
        expected = [ExpectedToolCall(tool_name="search", args={"q": "hours"})]
        assert argument_correctness(spans, expected) == 1.0


class TestDetectRedundantCalls:
    def test_no_duplicates(self) -> None:
        spans = [_span("s1", "search", {"q": "a"}), _span("s2", "search", {"q": "b"})]
        assert detect_redundant_calls(spans) == []

    def test_exact_duplicate_flagged(self) -> None:
        spans = [_span("s1", "search", {"q": "a"}), _span("s2", "search", {"q": "a"})]
        assert detect_redundant_calls(spans) == [1]

    def test_different_args_not_flagged(self) -> None:
        spans = [_span("s1", "search", {"q": "a"}), _span("s2", "search", {"q": "b"})]
        assert detect_redundant_calls(spans) == []


class TestDetectLoop:
    def test_no_loop(self) -> None:
        assert detect_loop(["A", "B", "C", "D"]) is None

    def test_period_one_stall(self) -> None:
        loop = detect_loop(["X", "A", "A", "A", "Y"])
        assert loop == {"period": 1, "start": 1, "repeats": 3, "pattern": ["A"]}

    def test_period_two_loop(self) -> None:
        loop = detect_loop(["A", "B", "A", "B", "A", "B"])
        assert loop == {"period": 2, "start": 0, "repeats": 3, "pattern": ["A", "B"]}

    def test_two_repeats_below_default_min_repeats_not_a_loop(self) -> None:
        assert detect_loop(["A", "B", "A", "B"]) is None

    def test_loop_after_a_clean_prefix(self) -> None:
        loop = detect_loop(["Z", "A", "B", "A", "B", "A", "B"])
        assert loop == {"period": 2, "start": 1, "repeats": 3, "pattern": ["A", "B"]}


def _result(spans: list[Span]) -> TargetResult:
    trace = Trace(
        trace_id=TraceId("t1"),
        project_id=ProjectId("p1"),
        target_version_id=ApplicationVersionId("v1"),
        case_id=CaseId("c1"),
        start_time=NOW,
        end_time=NOW,
        status="ok",
        spans=spans,
    )
    return TargetResult(
        case_id=CaseId("case_001"),
        status=EvaluationStatus.SUCCESS,
        output={"trace": trace.model_dump(mode="json")},
    )


class TestTrajectoryMetricEvaluator:
    def test_unknown_metric_raises(self) -> None:
        try:
            TrajectoryMetricEvaluator(metric="bogus")  # type: ignore[arg-type]
            raise AssertionError("expected ValueError")
        except ValueError:
            pass

    def test_metric_needing_reference_errors_gracefully_when_missing(self) -> None:
        evaluator = TrajectoryMetricEvaluator(metric="tool_f1")
        case = make_test_case().model_copy(update={"expected": {}})
        result = evaluator.evaluate(case, _result([_span("s1", "search")]))
        assert result.status == "error"
        assert "missing_expected_trajectory" in result.failure_codes

    def test_tool_f1_uses_per_case_expected_trajectory(self) -> None:
        evaluator = TrajectoryMetricEvaluator(metric="tool_f1")
        expected = {
            "id": "gold",
            "expected_calls": [{"tool_name": "search", "args": {}}],
            "ordering": "exact",
        }
        case = make_test_case().model_copy(update={"expected": {"trajectory": expected}})
        result = evaluator.evaluate(case, _result([_span("s1", "search")]))
        assert result.status == "success"
        assert result.value is True
        assert result.normalized_score == 1.0

    def test_step_count_metric_needs_no_reference(self) -> None:
        evaluator = TrajectoryMetricEvaluator(metric="step_count", max_steps=1)
        case = make_test_case().model_copy(update={"expected": {}})
        result = evaluator.evaluate(case, _result([_span("s1", "a"), _span("s2", "b")]))
        assert result.status == "success"
        assert result.value is False
        assert "step_budget_exceeded" in result.failure_codes

    def test_loop_detection_flags_and_scores_zero(self) -> None:
        evaluator = TrajectoryMetricEvaluator(metric="loop_detection")
        case = make_test_case().model_copy(update={"expected": {}})
        spans = [_span(f"s{i}", "poll") for i in range(4)]
        result = evaluator.evaluate(case, _result(spans))
        assert result.value is False
        assert result.metadata["loop"] is not None

    def test_cost_efficiency_over_budget_fails(self) -> None:
        evaluator = TrajectoryMetricEvaluator(metric="cost_efficiency", max_cost_usd=0.01)
        case = make_test_case().model_copy(update={"expected": {}})
        expensive = Span(
            span_id=SpanId("s1"),
            parent_span_id=None,
            kind=SpanKind.TOOL,
            name="search",
            start_time=NOW,
            end_time=NOW,
            status="ok",
            attributes={"tool_name": "search", "tool_args": {}, "cost_usd": 1.0},
        )
        result = evaluator.evaluate(case, _result([expensive]))
        assert result.value is False
        assert "efficiency_budget_exceeded" in result.failure_codes

    def test_evidence_refs_point_to_case_only(self) -> None:
        evaluator = TrajectoryMetricEvaluator(metric="step_count")
        case = make_test_case().model_copy(update={"expected": {}})
        result = evaluator.evaluate(case, _result([]))
        assert result.evidence_refs == [f"case:{case.id}"]
