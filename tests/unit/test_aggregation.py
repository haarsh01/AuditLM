"""Unit tests for CorrelationAwareAggregator and correlation_effective_n (Phase 2 remainder §5b).

The "nine judges, two effective votes" problem: naive averaging over correlated judges can look
like a big panel while carrying little independent information. These tests pin down the fix.
"""

from __future__ import annotations

import statistics

import pytest

from auditlm_core.schemas.judge import JudgeCallResult, PanelMember, RubricCriterion, RubricSpec
from auditlm_core.schemas.provider import TokenUsage
from auditlm_evaluators.judge.aggregation import CorrelationAwareAggregator, correlation_effective_n

MEMBERS = [
    PanelMember(id="a", provider="fake", model="m1"),
    PanelMember(id="b", provider="fake", model="m2"),
    PanelMember(id="c", provider="fake", model="m3"),
]
RUBRIC = RubricSpec(
    id="r",
    version="1",
    name="r",
    pass_threshold=0.5,
    criteria=[RubricCriterion(id="q", description="q")],
)


def _call(score: float) -> JudgeCallResult:
    return JudgeCallResult(
        sample_index=0,
        order_seed="x",
        structured={"criteria": [{"id": "q", "score": score}], "overall_score": score},
        usage=TokenUsage(input_tokens=1, output_tokens=1),
        cache_hit=False,
        cache_key="k",
    )


class TestCorrelationEffectiveN:
    def test_independent_equals_count(self) -> None:
        assert correlation_effective_n(3, 0.0) == 3.0

    def test_fully_correlated_collapses_to_one(self) -> None:
        assert correlation_effective_n(3, 1.0) == 1.0

    def test_partial_correlation_between_bounds(self) -> None:
        n = correlation_effective_n(3, 0.5)
        assert 1.0 < n < 3.0

    def test_single_member_is_trivially_one(self) -> None:
        assert correlation_effective_n(1, 0.9) == 1.0

    def test_negative_correlation_does_not_exceed_count(self) -> None:
        assert correlation_effective_n(3, -0.9) <= 3.0


class TestCorrelationAwareAggregatorEffectiveN:
    def test_independent_members_full_effective_n(self) -> None:
        agg = CorrelationAwareAggregator(MEMBERS)
        outcome = agg.aggregate([_call(0.9), _call(0.85), _call(0.2)], RUBRIC)
        assert outcome.extra["effective_independent_judges"] == 3.0

    def test_fully_correlated_members_collapse_to_one(self) -> None:
        correlations = {("a", "b"): 1.0, ("a", "c"): 1.0, ("b", "c"): 1.0}
        agg = CorrelationAwareAggregator(MEMBERS, correlations=correlations)
        outcome = agg.aggregate([_call(0.9), _call(0.9), _call(0.9)], RUBRIC)
        assert outcome.extra["effective_independent_judges"] == 1.0

    def test_two_correlated_one_independent_is_between(self) -> None:
        correlations = {("a", "b"): 1.0, ("a", "c"): 0.0, ("b", "c"): 0.0}
        agg = CorrelationAwareAggregator(MEMBERS, correlations=correlations)
        outcome = agg.aggregate([_call(0.1), _call(0.1), _call(0.9)], RUBRIC)
        assert 1.0 < outcome.extra["effective_independent_judges"] < 3.0

    def test_correlation_summary_lists_all_pairs(self) -> None:
        agg = CorrelationAwareAggregator(MEMBERS)
        outcome = agg.aggregate([_call(0.9), _call(0.8), _call(0.7)], RUBRIC)
        pairs = outcome.extra["correlation_summary"]["pairs"]
        assert len(pairs) == 3  # 3 choose 2

    def test_per_member_detail_present(self) -> None:
        agg = CorrelationAwareAggregator(MEMBERS)
        outcome = agg.aggregate([_call(0.9), _call(0.8), _call(0.7)], RUBRIC)
        per_member = outcome.extra["per_member"]
        assert [m["member_id"] for m in per_member] == ["a", "b", "c"]
        assert all("effective_weight" in m for m in per_member)


class TestCorrelationAwareAggregatorScoring:
    def test_care_beats_naive_mean_when_bad_pair_is_correlated(self) -> None:
        # Two members are correlated and wrong (0.1); one is independent and right (0.9).
        correlations = {("a", "b"): 1.0, ("a", "c"): 0.0, ("b", "c"): 0.0}
        agg = CorrelationAwareAggregator(MEMBERS, correlations=correlations)
        outcome = agg.aggregate([_call(0.1), _call(0.1), _call(0.9)], RUBRIC)
        naive_mean = statistics.fmean([0.1, 0.1, 0.9])
        # CARE should discount the redundant correlated pair, pulling the aggregate score closer
        # to the independent (correct) member than a naive unweighted mean would.
        assert abs(outcome.normalized_score - 0.9) < abs(naive_mean - 0.9)

    def test_mismatched_sample_count_raises(self) -> None:
        agg = CorrelationAwareAggregator(MEMBERS)
        with pytest.raises(ValueError, match="panel member"):
            agg.aggregate([_call(0.9), _call(0.8)], RUBRIC)

    def test_reliability_weights_favor_higher_weighted_member(self) -> None:
        weights = {"a": 0.05, "b": 0.05, "c": 1.0}
        agg = CorrelationAwareAggregator(MEMBERS, weights=weights)
        outcome = agg.aggregate([_call(0.1), _call(0.1), _call(0.9)], RUBRIC)
        assert outcome.normalized_score > 0.7

    def test_empty_criteria_scores_yield_zero(self) -> None:
        agg = CorrelationAwareAggregator(MEMBERS)
        empty_call = JudgeCallResult(
            sample_index=0,
            order_seed="x",
            structured={"criteria": []},
            usage=TokenUsage(input_tokens=1, output_tokens=1),
            cache_hit=False,
            cache_key="k",
        )
        outcome = agg.aggregate([empty_call, empty_call, empty_call], RUBRIC)
        assert outcome.normalized_score == 0.0
        assert outcome.confidence == 0.0
