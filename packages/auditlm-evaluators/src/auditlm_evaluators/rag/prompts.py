"""RAG claim-attribution prompt + structured-output schema (blueprint §26 Phase 3).

Retrieved contexts are labeled ``ctx_0``, ``ctx_1``, ... by position; the candidate answer is
expected to cite them inline as ``[ctx_N]`` markers (parsed by ``extract_cited_ids`` for a cheap,
deterministic cross-check independent of what the judge itself reports per claim).
"""

from __future__ import annotations

import re
from typing import Any

_CITATION_MARKER_PATTERN = re.compile(r"\[(ctx_\d+)\]")

RAG_CLAIM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "claim_text": {"type": "string"},
                    "support": {"type": "string", "enum": ["entailed", "neutral", "contradicted"]},
                    "supporting_context_ids": {"type": "array", "items": {"type": "string"}},
                    "cited_context_ids": {"type": "array", "items": {"type": "string"}},
                    "correct_vs_gold": {"type": "boolean"},
                },
                "required": [
                    "claim_text",
                    "support",
                    "supporting_context_ids",
                    "cited_context_ids",
                    "correct_vs_gold",
                ],
            },
        },
        "answer_relevance": {"type": "number", "minimum": 0, "maximum": 1},
        "requires_human_review": {"type": "boolean"},
    },
    "required": ["claims", "answer_relevance"],
}


def extract_cited_ids(text: str) -> list[str]:
    return _CITATION_MARKER_PATTERN.findall(text)


def build_rag_claim_prompt(
    *,
    question: str,
    answer_text: str,
    retrieved_contexts: list[str],
    gold_answer: str | None,
    max_claims: int,
) -> str:
    context_lines = (
        "\n".join(f"- id=ctx_{i}: {text}" for i, text in enumerate(retrieved_contexts))
        or "(no contexts retrieved)"
    )
    gold_block = (
        f"\n\nReference (gold) answer, for correctness comparison only:\n{gold_answer}"
        if gold_answer
        else ""
    )
    return (
        "You are auditing a retrieval-augmented-generation (RAG) answer for faithfulness. "
        f"Decompose the candidate answer into at most {max_claims} atomic factual claims. For "
        "each claim: classify its support against the retrieved contexts as exactly one of "
        "'entailed' (the contexts state or directly imply the claim), 'neutral' (the contexts "
        "neither support nor contradict it), or 'contradicted'; list the retrieved context ids "
        "that support the claim (supporting_context_ids); list any context ids the answer text "
        "cites for that claim via its [ctx_N] markers (cited_context_ids); and state whether the "
        "claim is correct against the reference answer, if one is given (correct_vs_gold). Do not "
        "invent facts not present in the contexts or the candidate answer. Also rate overall "
        "answer_relevance (0.0-1.0): does the answer address the question at all.\n\n"
        f"Question:\n{question}\n\n"
        f"Candidate answer:\n{answer_text}\n\n"
        f"Retrieved contexts:\n{context_lines}"
        f"{gold_block}"
    )


__all__ = ["RAG_CLAIM_SCHEMA", "extract_cited_ids", "build_rag_claim_prompt"]
