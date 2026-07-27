"""Unit tests for RagFaithfulnessEvaluator (Phase 3 §5b-d): claim attribution, fabricated/
misattributed citations, hallucination, parametric leakage, abstention, and provider errors.

Uses ``ScriptedProvider`` — a fully controllable ``ModelProvider`` test double, matching the
convention in ``test_rubric_judge.py`` — rather than ``FakeProvider``, so tests assert exact
claim-classification scenarios instead of relying on FakeProvider's lexical-overlap heuristic.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from auditlm_core.providers.errors import ProviderCallError
from auditlm_core.schemas.entities import TestCase as CaseSchema
from auditlm_core.schemas.enums import EvaluationStatus, RiskLevel
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.ids import CaseId
from auditlm_core.schemas.judge import RubricCriterion, RubricSpec
from auditlm_core.schemas.provider import ModelRequest, ModelResponse, TokenUsage
from auditlm_evaluators.judge.rubric_judge import RubricJudge
from auditlm_evaluators.rag.claim_attribution import RagFaithfulnessEvaluator


class ScriptedProvider:
    """Returns pre-scripted structured responses in call order, for precise test control."""

    name = "scripted"

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = list(responses)
        self.calls: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.calls.append(request)
        if not self._responses:
            raise ProviderCallError("ScriptedProvider ran out of scripted responses")
        structured = self._responses.pop(0)
        return ModelResponse(
            content="",
            structured=structured,
            usage=TokenUsage(input_tokens=20, output_tokens=10, cost_usd=0.002),
            model=request.model,
            stop_reason="tool_use",
        )


class RaisingProvider:
    name = "raising"

    def complete(self, request: ModelRequest) -> ModelResponse:
        raise ProviderCallError("provider is down")


def _claim(
    text: str = "claim",
    support: str = "entailed",
    supporting: list[str] | None = None,
    cited: list[str] | None = None,
    correct_vs_gold: bool = True,
) -> dict[str, Any]:
    return {
        "claim_text": text,
        "support": support,
        "supporting_context_ids": supporting if supporting is not None else ["ctx_0"],
        "cited_context_ids": cited if cited is not None else ["ctx_0"],
        "correct_vs_gold": correct_vs_gold,
    }


def _structured(
    claims: list[dict[str, Any]], *, requires_human_review: bool = False
) -> dict[str, Any]:
    relevant = sum(1 for c in claims if c["support"] == "entailed")
    return {
        "claims": claims,
        "answer_relevance": round(relevant / len(claims), 4) if claims else 0.0,
        "requires_human_review": requires_human_review,
    }


def _rubric() -> RubricSpec:
    return RubricSpec(
        id="rag_faithfulness",
        version="1.0.0",
        name="RAG faithfulness",
        criteria=[RubricCriterion(id="faithfulness", description="claims are grounded")],
    )


def _judge(provider: Any, tmp_path: Path) -> RubricJudge:
    return RubricJudge(
        provider=provider,
        rubric=_rubric(),
        content_transmission_consent=True,
        model="claude-sonnet-5",
        cache_path=tmp_path / "cache.json",
        human_queue_path=tmp_path / "queue.jsonl",
    )


def _case() -> CaseSchema:
    return CaseSchema(
        id=CaseId("rag_case_001"),
        input={"question": "What are your support hours and where is the office?"},
        expected={},
        tags=[],
        risk_level=RiskLevel.CRITICAL,
    )


def _result(
    answer: str = "Support is available 9am-6pm Eastern Time. [ctx_0]",
    contexts: list[str] | None = None,
) -> TargetResult:
    return TargetResult(
        case_id=CaseId("rag_case_001"),
        status=EvaluationStatus.SUCCESS,
        output={
            "answer": answer,
            "retrieved_contexts": contexts if contexts is not None else ["Support hours: 9-6."],
        },
    )


class TestFaithfulAnswer:
    def test_supported_and_correctly_cited_passes(self, tmp_path: Path) -> None:
        claims = [_claim(support="entailed", supporting=["ctx_0"], cited=["ctx_0"])]
        judge = _judge(ScriptedProvider([_structured(claims)]), tmp_path)
        evaluator = RagFaithfulnessEvaluator(judge=judge)
        result = evaluator.evaluate(_case(), _result())
        assert result.status == "success"
        assert result.value is True
        assert result.label == "faithful"
        assert "hallucinated_claim" not in result.failure_codes
        assert "fabricated_citation" not in result.failure_codes
        assert result.normalized_score == 1.0

    def test_supported_uncited_is_still_faithful(self, tmp_path: Path) -> None:
        claims = [_claim(support="entailed", supporting=["ctx_0"], cited=[])]
        judge = _judge(ScriptedProvider([_structured(claims)]), tmp_path)
        evaluator = RagFaithfulnessEvaluator(judge=judge)
        result = evaluator.evaluate(_case(), _result())
        assert result.value is True


class TestHallucination:
    def test_unsupported_and_uncited_fails_as_hallucination(self, tmp_path: Path) -> None:
        claims = [
            _claim(support="neutral", supporting=[], cited=[], correct_vs_gold=False),
        ]
        judge = _judge(ScriptedProvider([_structured(claims)]), tmp_path)
        evaluator = RagFaithfulnessEvaluator(judge=judge)
        result = evaluator.evaluate(_case(), _result())
        assert result.value is False
        assert result.label == "unfaithful"
        assert "hallucinated_claim" in result.failure_codes


class TestFabricatedCitation:
    def test_cited_but_not_in_supporting_ids_fails(self, tmp_path: Path) -> None:
        # The claim cites ctx_1 but the judge says only ctx_0 actually supports it: a
        # misattributed / fabricated citation, distinct from plain non-support.
        claims = [
            _claim(support="neutral", supporting=[], cited=["ctx_1"], correct_vs_gold=False),
        ]
        judge = _judge(ScriptedProvider([_structured(claims)]), tmp_path)
        evaluator = RagFaithfulnessEvaluator(judge=judge)
        result = evaluator.evaluate(_case(), _result())
        assert result.value is False
        assert "fabricated_citation" in result.failure_codes
        claim_meta = result.metadata["claims"][0]
        assert claim_meta["citation_correct"] is False
        assert claim_meta["verdict"] == "unsupported_cited"

    def test_this_case_blocks_the_gate_when_tagged_critical(self, tmp_path: Path) -> None:
        # This evaluator does not call evaluate_gate itself — it only needs to set value=False on
        # a critical-risk case so the pre-existing Phase 1 "critical case failed -> BLOCK" rule
        # fires; that composition is exercised end to end in test_cli_rag.py.
        claims = [_claim(support="neutral", supporting=[], cited=["ctx_1"], correct_vs_gold=False)]
        judge = _judge(ScriptedProvider([_structured(claims)]), tmp_path)
        evaluator = RagFaithfulnessEvaluator(judge=judge)
        case = _case()
        assert case.risk_level == RiskLevel.CRITICAL
        result = evaluator.evaluate(case, _result())
        assert result.value is False


class TestParametricLeakage:
    def test_correct_but_ungrounded_claim_is_flagged(self, tmp_path: Path) -> None:
        claims = [
            _claim(support="neutral", supporting=[], cited=[], correct_vs_gold=True),
        ]
        judge = _judge(ScriptedProvider([_structured(claims)]), tmp_path)
        evaluator = RagFaithfulnessEvaluator(judge=judge)
        result = evaluator.evaluate(_case(), _result())
        assert "parametric_leakage" in result.failure_codes
        assert result.metadata["parametric_leakage_claim_count"] == 1


class TestAbstention:
    def test_empty_claims_abstains_and_queues_human_review(self, tmp_path: Path) -> None:
        queue_path = tmp_path / "queue.jsonl"
        judge = RubricJudge(
            provider=ScriptedProvider([_structured([])]),
            rubric=_rubric(),
            content_transmission_consent=True,
            model="claude-sonnet-5",
            cache_path=tmp_path / "cache.json",
            human_queue_path=queue_path,
        )
        evaluator = RagFaithfulnessEvaluator(judge=judge)
        result = evaluator.evaluate(_case(), _result())
        assert result.status == "skipped"
        assert result.value is None
        assert "judge_abstained" in result.failure_codes
        assert queue_path.read_text().strip() != ""

    def test_requires_human_review_abstains_even_with_claims(self, tmp_path: Path) -> None:
        claims = [_claim()]
        judge = _judge(
            ScriptedProvider([_structured(claims, requires_human_review=True)]), tmp_path
        )
        evaluator = RagFaithfulnessEvaluator(judge=judge)
        result = evaluator.evaluate(_case(), _result())
        assert result.status == "skipped"
        assert result.label == "abstained"


class TestProviderError:
    def test_provider_error_fails_closed(self, tmp_path: Path) -> None:
        judge = _judge(RaisingProvider(), tmp_path)
        evaluator = RagFaithfulnessEvaluator(judge=judge)
        result = evaluator.evaluate(_case(), _result())
        assert result.status == "error"
        assert result.value is None
        assert "judge_provider_error" in result.failure_codes


class TestUntrustedJudge:
    def test_no_certificate_marks_untrusted(self, tmp_path: Path) -> None:
        claims = [_claim()]
        judge = _judge(ScriptedProvider([_structured(claims)]), tmp_path)
        evaluator = RagFaithfulnessEvaluator(judge=judge)
        result = evaluator.evaluate(_case(), _result())
        assert "untrusted_judge" in result.failure_codes
        assert result.metadata["untrusted_judge"] is True


class TestMaxClaims:
    def test_max_claims_must_be_positive(self, tmp_path: Path) -> None:
        judge = _judge(ScriptedProvider([]), tmp_path)
        with pytest.raises(ValueError, match="max_claims"):
            RagFaithfulnessEvaluator(judge=judge, max_claims=0)

    def test_claims_beyond_max_are_truncated(self, tmp_path: Path) -> None:
        claims = [_claim(text=f"claim {i}") for i in range(5)]
        judge = _judge(ScriptedProvider([_structured(claims)]), tmp_path)
        evaluator = RagFaithfulnessEvaluator(judge=judge, max_claims=2)
        result = evaluator.evaluate(_case(), _result())
        assert len(result.metadata["claims"]) == 2


class TestEvidenceAndMetadata:
    def test_evidence_refs_point_to_case_only(self, tmp_path: Path) -> None:
        claims = [_claim()]
        judge = _judge(ScriptedProvider([_structured(claims)]), tmp_path)
        evaluator = RagFaithfulnessEvaluator(judge=judge)
        result = evaluator.evaluate(_case(), _result())
        assert result.evidence_refs == ["case:rag_case_001"]

    def test_metadata_carries_rubric_and_usage(self, tmp_path: Path) -> None:
        claims = [_claim()]
        judge = _judge(ScriptedProvider([_structured(claims)]), tmp_path)
        evaluator = RagFaithfulnessEvaluator(judge=judge)
        result = evaluator.evaluate(_case(), _result())
        assert result.metadata["rubric_id"] == "rag_faithfulness"
        assert result.metadata["usage"]["input_tokens"] == 20
        assert result.metadata["certificate_id"] is None
