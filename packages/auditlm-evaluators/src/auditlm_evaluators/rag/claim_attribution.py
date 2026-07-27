"""Judge-scored RAG faithfulness: a claim-level attribution matrix, answer relevance, and a
parametric-leakage flag (blueprint §26 Phase 3).

Reuses ``RubricJudge`` as the sole scoring engine, via ``RubricJudge.structured_call`` — never
calls a provider directly, so RAG faithfulness inherits the judge's cache, cost accounting,
content-transmission consent (ADR 0008), and Reliability Certificate exactly like ``RubricJudge``/
``JuryJudge`` do. One judge call per case (not per claim) bounds cost regardless of how many claims
the answer decomposes into.

Findings are not threaded through a new gate code path (no such generic "critical Finding -> BLOCK"
mechanism exists yet in ``auditlm_core.policy.gate`` — it drives BLOCK/WARN from
``EvaluationResult.value`` plus each case's ``risk_level``, not from a separate Finding stream).
Instead: a fabricated/misattributed citation or a hallucinated claim sets ``value=False`` on this
evaluator's result, so the *existing* Phase 1 rule (any critical-risk case failing -> BLOCK)
already fires for a suite that tags the offending case ``risk_level: "critical"`` — zero gate code
changes, matching this task's "reuse evaluate_gate" instruction. Per-claim detail (including a
JSON-native ``findings``-shaped list) still lives in ``metadata`` for the report.
"""

from __future__ import annotations

from typing import Any

from auditlm_core.providers.errors import ProviderError
from auditlm_core.schemas.entities import TestCase
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.rag import ClaimAttribution, ClaimVerdict
from auditlm_core.schemas.result import EvaluationResult, EvaluatorMetadata
from auditlm_evaluators.judge.human_queue import append_to_queue, build_pending_annotation
from auditlm_evaluators.judge.rubric_judge import RubricJudge
from auditlm_evaluators.rag.prompts import RAG_CLAIM_SCHEMA, build_rag_claim_prompt


def _derive_verdict(support: str, cited_ids: list[str]) -> ClaimVerdict:
    supported = support == "entailed"
    if supported and cited_ids:
        return ClaimVerdict.SUPPORTED_CITED
    if supported:
        return ClaimVerdict.SUPPORTED_UNCITED
    if cited_ids:
        return ClaimVerdict.UNSUPPORTED_CITED
    return ClaimVerdict.UNSUPPORTED_UNCITED


def _build_claim(raw: dict[str, Any]) -> ClaimAttribution:
    support = str(raw.get("support", "neutral"))
    supporting_ids = [str(x) for x in (raw.get("supporting_context_ids") or [])]
    cited_ids = [str(x) for x in (raw.get("cited_context_ids") or [])]
    citation_correct = all(cid in supporting_ids for cid in cited_ids) if cited_ids else True
    return ClaimAttribution(
        claim_text=str(raw.get("claim_text", "")),
        support=support,
        supporting_span_ids=supporting_ids,
        cited_ids=cited_ids,
        citation_correct=citation_correct,
        correct_vs_gold=bool(raw.get("correct_vs_gold", False)),
        verdict=_derive_verdict(support, cited_ids),
    )


class RagFaithfulnessEvaluator:
    def __init__(
        self,
        *,
        judge: RubricJudge,
        field: str = "answer",
        contexts_field: str = "retrieved_contexts",
        max_claims: int = 20,
    ) -> None:
        if max_claims < 1:
            raise ValueError("max_claims must be >= 1")
        self.judge = judge
        self.field = field
        self.contexts_field = contexts_field
        self.max_claims = max_claims
        self.metadata = EvaluatorMetadata(
            id="rag_claims",
            version="1.0.0",
            display_name="RAG Claim Attribution",
            description=(
                "Decomposes a RAG answer into atomic claims, classifies each against the "
                "retrieved context and its citations, scores answer relevance, and flags "
                "correct-but-ungrounded (parametric leakage) claims — via the certified judge."
            ),
            subject_types=["output"],
            output_type="continuous",
            deterministic=False,
            requires_reference=False,
            requires_judge=True,
            tags=["judge", "rag"],
        )

    def evaluate(self, case: TestCase, result: TargetResult) -> EvaluationResult:
        answer_text = str(result.output.get(self.field, "") or "")
        retrieved_contexts = [str(c) for c in (result.output.get(self.contexts_field) or [])]
        question = str(case.input.get("question", case.input))
        gold_answer = case.expected.get(self.field) if case.expected else None

        prompt = build_rag_claim_prompt(
            question=question,
            answer_text=answer_text,
            retrieved_contexts=retrieved_contexts,
            gold_answer=str(gold_answer) if gold_answer else None,
            max_claims=self.max_claims,
        )
        try:
            call = self.judge.structured_call(prompt=prompt, response_schema=RAG_CLAIM_SCHEMA)
        except ProviderError as exc:
            return self._error_result(case, exc)

        structured = call.structured
        raw_claims = list(structured.get("claims", []))[: self.max_claims]
        claims = [_build_claim(raw) for raw in raw_claims]
        answer_relevance = structured.get("answer_relevance")
        untrusted = not self.judge.is_trusted

        if not claims or structured.get("requires_human_review"):
            return self._abstain_result(case, claims, answer_relevance, untrusted)
        return self._finalize(case, claims, answer_relevance, untrusted, call)

    def _finalize(
        self,
        case: TestCase,
        claims: list[ClaimAttribution],
        answer_relevance: Any,
        untrusted: bool,
        call: Any,
    ) -> EvaluationResult:
        has_hallucination = any(c.verdict == ClaimVerdict.UNSUPPORTED_UNCITED for c in claims)
        has_bad_citation = any(c.cited_ids and not c.citation_correct for c in claims)
        leakage_claims = [c for c in claims if c.correct_vs_gold and c.support != "entailed"]

        failure_codes: list[str] = []
        if has_hallucination:
            failure_codes.append("hallucinated_claim")
        if has_bad_citation:
            failure_codes.append("fabricated_citation")
        if leakage_claims:
            failure_codes.append("parametric_leakage")
        if untrusted:
            failure_codes.append("untrusted_judge")

        value = not (has_hallucination or has_bad_citation)
        supported_count = sum(1 for c in claims if c.support == "entailed")
        normalized_score = round(supported_count / len(claims), 4) if claims else 0.0
        label = "faithful" if value else "unfaithful"
        rationale = (
            f"{supported_count}/{len(claims)} claim(s) grounded in retrieved context; "
            f"{'no citation issues' if not has_bad_citation else 'a citation issue was'} found."
        )

        return EvaluationResult(
            evaluator_id=self.metadata.id,
            evaluator_version=self.metadata.version,
            subject_id=case.id,
            status="success",
            value=value,
            normalized_score=normalized_score,
            label=label,
            confidence=1.0,
            rationale=rationale,
            evidence_refs=[f"case:{case.id}"],
            failure_codes=failure_codes,
            metadata=self._metadata(case, claims, answer_relevance, untrusted, call),
        )

    def _abstain_result(
        self,
        case: TestCase,
        claims: list[ClaimAttribution],
        answer_relevance: Any,
        untrusted: bool,
    ) -> EvaluationResult:
        annotation = build_pending_annotation(
            subject_id=str(case.id),
            rubric_version=self.judge.rubric.version,
            judge_confidence=0.0,
            judge_normalized_score=None,
            per_criterion=[c.model_dump(mode="json") for c in claims],
        )
        append_to_queue(self.judge.human_queue_path, annotation)
        failure_codes = ["judge_abstained"]
        if untrusted:
            failure_codes.append("untrusted_judge")
        return EvaluationResult(
            evaluator_id=self.metadata.id,
            evaluator_version=self.metadata.version,
            subject_id=case.id,
            status="skipped",
            value=None,
            normalized_score=None,
            label="abstained",
            confidence=0.0,
            rationale=(
                "Judge could not confidently decompose/classify claims; routed to human review."
            ),
            evidence_refs=[f"case:{case.id}"],
            failure_codes=failure_codes,
            metadata=self._metadata(case, claims, answer_relevance, untrusted, None),
        )

    def _error_result(self, case: TestCase, exc: ProviderError) -> EvaluationResult:
        return EvaluationResult(
            evaluator_id=self.metadata.id,
            evaluator_version=self.metadata.version,
            subject_id=case.id,
            status="error",
            value=None,
            normalized_score=None,
            label=None,
            confidence=None,
            rationale=f"RAG judge call failed: {exc}",
            evidence_refs=[f"case:{case.id}"],
            failure_codes=["judge_provider_error"],
            metadata={},
        )

    def _metadata(
        self,
        case: TestCase,
        claims: list[ClaimAttribution],
        answer_relevance: Any,
        untrusted: bool,
        call: Any,
    ) -> dict[str, Any]:
        usage = (
            {
                "input_tokens": call.usage.input_tokens,
                "output_tokens": call.usage.output_tokens,
                "cost_usd": call.usage.cost_usd,
                "cache_hit": call.cache_hit,
            }
            if call is not None
            else {}
        )
        leakage_claims = [c for c in claims if c.correct_vs_gold and c.support != "entailed"]
        return {
            "claims": [c.model_dump(mode="json") for c in claims],
            "answer_relevance": answer_relevance,
            "parametric_leakage_claim_count": len(leakage_claims),
            "usage": usage,
            "untrusted_judge": untrusted,
            "certificate_id": self.judge.certificate.judge_id if self.judge.certificate else None,
            "rubric_id": self.judge.rubric.id,
            "rubric_version": self.judge.rubric.version,
        }


__all__ = ["RagFaithfulnessEvaluator"]
