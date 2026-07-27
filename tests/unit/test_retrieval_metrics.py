"""Unit tests for deterministic retrieval metrics (Phase 3 §5a) — pure Python, no model calls.

Fixture values are hand-computed and cross-checked against an independently written formula (see
the ``ndcg_at_k`` test) rather than trusted from the implementation itself.
"""

from __future__ import annotations

import pytest

from auditlm_core.schemas.enums import EvaluationStatus
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.ids import CaseId
from auditlm_evaluators.rag.retrieval_metrics import (
    RetrievalMetricEvaluator,
    context_precision,
    context_recall,
    mrr,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
)
from tests.unit.factories import make_test_case

RETRIEVED = ["A", "B", "C", "D"]
RELEVANT = ["B", "D"]


class TestPrecisionAtK:
    def test_precision_at_1_no_hit(self) -> None:
        assert precision_at_k(RETRIEVED, RELEVANT, 1) == 0.0

    def test_precision_at_2_one_hit(self) -> None:
        assert precision_at_k(RETRIEVED, RELEVANT, 2) == 0.5

    def test_precision_at_4_two_hits(self) -> None:
        assert precision_at_k(RETRIEVED, RELEVANT, 4) == 0.5

    def test_empty_retrieved_is_zero(self) -> None:
        assert precision_at_k([], RELEVANT, 5) == 0.0

    def test_zero_or_negative_k_is_zero(self) -> None:
        assert precision_at_k(RETRIEVED, RELEVANT, 0) == 0.0
        assert precision_at_k(RETRIEVED, RELEVANT, -1) == 0.0


class TestRecallAtK:
    def test_recall_at_1_no_hit(self) -> None:
        assert recall_at_k(RETRIEVED, RELEVANT, 1) == 0.0

    def test_recall_at_2_one_hit(self) -> None:
        assert recall_at_k(RETRIEVED, RELEVANT, 2) == 0.5

    def test_recall_at_4_all_hits(self) -> None:
        assert recall_at_k(RETRIEVED, RELEVANT, 4) == 1.0

    def test_empty_gold_relevant_is_vacuously_one(self) -> None:
        assert recall_at_k(RETRIEVED, [], 4) == 1.0

    def test_empty_retrieved_with_nonempty_relevant_is_zero(self) -> None:
        assert recall_at_k([], RELEVANT, 4) == 0.0


class TestMRR:
    def test_first_hit_at_rank_2(self) -> None:
        assert mrr(RETRIEVED, RELEVANT) == 0.5

    def test_no_hit_is_zero(self) -> None:
        assert mrr(RETRIEVED, ["Z"]) == 0.0

    def test_hit_at_rank_1(self) -> None:
        assert mrr(["B", "A"], RELEVANT) == 1.0


class TestNDCGAtK:
    def test_ndcg_at_4_matches_hand_computed_value(self) -> None:
        # Independently re-derived: hits at ranks 2 (B) and 4 (D).
        # dcg   = 1/log2(3) + 1/log2(5)
        # idcg  = 1/log2(2) + 1/log2(3)  (best case: 2 relevant items ranked first)
        import math

        dcg = 1 / math.log2(3) + 1 / math.log2(5)
        idcg = 1 / math.log2(2) + 1 / math.log2(3)
        expected = dcg / idcg
        assert ndcg_at_k(RETRIEVED, RELEVANT, 4) == pytest.approx(expected)
        assert ndcg_at_k(RETRIEVED, RELEVANT, 4) == pytest.approx(0.6509209298071326)

    def test_empty_relevant_is_vacuously_one(self) -> None:
        assert ndcg_at_k(RETRIEVED, [], 4) == 1.0

    def test_zero_k_is_zero(self) -> None:
        assert ndcg_at_k(RETRIEVED, RELEVANT, 0) == 0.0

    def test_perfect_ranking_is_one(self) -> None:
        assert ndcg_at_k(["B", "D", "A", "C"], RELEVANT, 4) == pytest.approx(1.0)


class TestContextPrecisionRecall:
    def test_context_precision_uses_full_retrieved_set(self) -> None:
        assert context_precision(RETRIEVED, RELEVANT) == 0.5

    def test_context_recall_uses_full_retrieved_set(self) -> None:
        assert context_recall(RETRIEVED, RELEVANT) == 1.0

    def test_context_recall_empty_relevant_is_one(self) -> None:
        assert context_recall(RETRIEVED, []) == 1.0

    def test_context_precision_empty_retrieved_is_zero(self) -> None:
        assert context_precision([], RELEVANT) == 0.0


def _result(contexts: list[str]) -> TargetResult:
    return TargetResult(
        case_id=CaseId("case_001"),
        status=EvaluationStatus.SUCCESS,
        output={"retrieved_contexts": contexts},
    )


class TestRetrievalMetricEvaluator:
    def test_unknown_metric_raises(self) -> None:
        with pytest.raises(ValueError, match="Unknown retrieval metric"):
            RetrievalMetricEvaluator(metric="bogus")  # type: ignore[arg-type]

    def test_evaluator_id_is_metric_scoped(self) -> None:
        evaluator = RetrievalMetricEvaluator(metric="mrr")
        assert evaluator.metadata.id == "retrieval_mrr"

    def test_passing_score_above_threshold(self) -> None:
        evaluator = RetrievalMetricEvaluator(metric="context_recall", threshold=0.5)
        case = make_test_case()
        case = case.model_copy(
            update={"reference_contexts": ["Returns are accepted within 30 days."]}
        )
        result = evaluator.evaluate(case, _result(["Returns are accepted within 30 days."]))
        assert result.value is True
        assert result.normalized_score == 1.0
        assert result.failure_codes == []

    def test_failing_score_below_threshold(self) -> None:
        evaluator = RetrievalMetricEvaluator(metric="context_recall", threshold=0.5)
        case = make_test_case()
        case = case.model_copy(
            update={"reference_contexts": ["Returns are accepted within 30 days."]}
        )
        result = evaluator.evaluate(case, _result(["Something unrelated."]))
        assert result.value is False
        assert result.normalized_score == 0.0
        assert result.failure_codes == ["low_retrieval_score"]

    def test_custom_contexts_field(self) -> None:
        evaluator = RetrievalMetricEvaluator(
            metric="context_recall", contexts_field="my_contexts", threshold=0.5
        )
        case = make_test_case()
        case = case.model_copy(update={"reference_contexts": ["x"]})
        result = TargetResult(
            case_id=CaseId("case_001"),
            status=EvaluationStatus.SUCCESS,
            output={"my_contexts": ["x"]},
        )
        outcome = evaluator.evaluate(case, result)
        assert outcome.value is True

    def test_evidence_refs_point_to_case_only(self) -> None:
        evaluator = RetrievalMetricEvaluator(metric="precision_at_k", k=2)
        case = make_test_case()
        result = evaluator.evaluate(case, _result(["a", "b"]))
        assert result.evidence_refs == [f"case:{case.id}"]
