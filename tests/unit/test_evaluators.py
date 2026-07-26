"""Unit tests for deterministic evaluators and the evaluator registry (Phase 1)."""

from __future__ import annotations

import pytest

from auditlm_core.schemas.enums import EvaluationStatus
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.ids import CaseId
from auditlm_evaluators.deterministic import ContainsEvaluator, ExactMatchEvaluator
from auditlm_evaluators.registry import UnknownEvaluatorError, get_evaluator
from tests.unit.factories import make_test_case


def _result(output: dict[str, object]) -> TargetResult:
    return TargetResult(case_id=CaseId("case_001"), status=EvaluationStatus.SUCCESS, output=output)


class TestExactMatchEvaluator:
    def test_passes_on_exact_match(self) -> None:
        evaluator = ExactMatchEvaluator()
        case = make_test_case()
        result = evaluator.evaluate(case, _result({"answer": "30 days."}))
        assert result.value is True
        assert result.normalized_score == 1.0
        assert result.label == "match"
        assert result.failure_codes == []

    def test_fails_on_mismatch(self) -> None:
        evaluator = ExactMatchEvaluator()
        case = make_test_case()
        result = evaluator.evaluate(case, _result({"answer": "60 days."}))
        assert result.value is False
        assert result.normalized_score == 0.0
        assert result.label == "mismatch"
        assert result.failure_codes == ["value_mismatch"]

    def test_case_insensitive_option(self) -> None:
        evaluator = ExactMatchEvaluator(case_sensitive=False)
        case = make_test_case()
        result = evaluator.evaluate(case, _result({"answer": "30 DAYS."}))
        assert result.value is True

    def test_missing_field_does_not_raise(self) -> None:
        evaluator = ExactMatchEvaluator()
        case = make_test_case()
        result = evaluator.evaluate(case, _result({}))
        assert result.value is False

    def test_rationale_never_echoes_compared_values(self) -> None:
        evaluator = ExactMatchEvaluator()
        case = make_test_case()
        result = evaluator.evaluate(case, _result({"answer": "60 days."}))
        assert "30 days" not in (result.rationale or "")
        assert "60 days" not in (result.rationale or "")

    def test_evidence_refs_point_to_case(self) -> None:
        evaluator = ExactMatchEvaluator()
        case = make_test_case()
        result = evaluator.evaluate(case, _result({"answer": "30 days."}))
        assert result.evidence_refs == [f"case:{case.id}"]


class TestContainsEvaluator:
    def test_passes_when_substring_present(self) -> None:
        evaluator = ContainsEvaluator()
        case = make_test_case()
        result = evaluator.evaluate(case, _result({"answer": "Our policy: 30 days. Enjoy!"}))
        assert result.value is True
        assert result.label == "contains"

    def test_fails_when_substring_absent(self) -> None:
        evaluator = ContainsEvaluator()
        case = make_test_case()
        result = evaluator.evaluate(case, _result({"answer": "60 days."}))
        assert result.value is False
        assert result.failure_codes == ["substring_not_found"]

    def test_empty_expected_never_matches(self) -> None:
        evaluator = ContainsEvaluator(field="missing_field")
        case = make_test_case()
        result = evaluator.evaluate(case, _result({"missing_field": "anything"}))
        assert result.value is False


class TestEvaluatorRegistry:
    def test_get_exact_match(self) -> None:
        evaluator = get_evaluator("exact_match")
        assert isinstance(evaluator, ExactMatchEvaluator)

    def test_get_contains_with_config(self) -> None:
        evaluator = get_evaluator("contains", {"field": "citation", "case_sensitive": False})
        assert isinstance(evaluator, ContainsEvaluator)
        assert evaluator.field == "citation"
        assert evaluator.case_sensitive is False

    def test_unknown_evaluator_raises(self) -> None:
        with pytest.raises(UnknownEvaluatorError):
            get_evaluator("does_not_exist")
