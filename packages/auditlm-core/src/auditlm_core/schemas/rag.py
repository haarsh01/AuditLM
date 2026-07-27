"""RAG claim-attribution contracts (blueprint §26 Phase 3).

A claim-level attribution matrix, not an averaged faithfulness score: each atomic claim in a RAG
answer is classified on two axes — is it *supported* by the retrieved context, and is it
*correctly cited*? Averaging these into one number hides exactly the failures that matter (a
fabricated citation, one hallucinated claim among many correct ones), so
``auditlm_evaluators.rag.claim_attribution.RagFaithfulnessEvaluator`` reports the full matrix in
``EvaluationResult.metadata["claims"]`` and only a summary in ``value``/``normalized_score``.

``claim_text`` here is necessarily derived from the target's answer content — unlike deterministic
evaluators' rationale strings (which deliberately never echo compared values), a claim-attribution
matrix without the claim text would be useless for a reviewer deciding whether a flagged claim is
really wrong. This is the same trust boundary `Finding.description` already carries (blueprint
§15.1), not a new exception to ADR 0006 — content capture of the full case/trace remains off by
default; this is evaluator-produced evidence, not raw logging.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from auditlm_core.schemas.base import AuditLMModel


class ClaimVerdict(StrEnum):
    """Coarse support x citation-presence classification for one claim."""

    SUPPORTED_CITED = "supported_cited"
    SUPPORTED_UNCITED = "supported_uncited"
    UNSUPPORTED_CITED = "unsupported_cited"
    UNSUPPORTED_UNCITED = "unsupported_uncited"


class ClaimAttribution(AuditLMModel):
    """One atomic claim's support and citation-correctness classification.

    ``citation_correct`` is a finer-grained signal than ``verdict`` alone can carry: a claim can be
    ``supported_cited`` yet still cite the *wrong* retrieved chunk (``citation_correct=False``) —
    blueprint §2's "supported claim citing the wrong chunk" fabrication case, distinct from
    ``unsupported_cited`` (a citation attached to an unsupported claim).
    """

    claim_text: str
    support: str
    supporting_span_ids: list[str] = Field(default_factory=list)
    cited_ids: list[str] = Field(default_factory=list)
    citation_correct: bool
    correct_vs_gold: bool
    verdict: ClaimVerdict


__all__ = ["ClaimVerdict", "ClaimAttribution"]
