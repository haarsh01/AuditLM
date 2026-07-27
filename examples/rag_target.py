"""Canned RAG target for the ``auditlm run examples/rag_suite.json`` demo.

A deterministic Python-callable target (blueprint §12.2 "Python callable") backed by a tiny fixed
knowledge base. Each case looks up a fixed retrieval result by question and returns both the
answer text (with inline ``[ctx_N]`` citation markers, per the RAG claim-attribution convention
in ``auditlm_evaluators.rag.prompts``) and the retrieved context passages, keyed positionally.

Retrieved and gold ``reference_contexts`` are compared by exact string equality (see
``auditlm_evaluators.rag.retrieval_metrics``), so the passage strings below are shared verbatim
between this target and ``evals/rag/sample_rag.jsonl``.

Three cases, three RAG failure modes:
- ``rag_001``: retrieval hits, answer faithfully grounded and correctly cited. Everything passes.
- ``rag_002``: retrieval hits (both passages found), but the answer fabricates a citation — it
  cites the Boston headquarters passage for a claim that says "New York", which that passage does
  not support. Tagged ``risk_level: critical`` so the fabricated citation blocks the gate.
- ``rag_003``: retrieval misses (the password-reset passage is never retrieved; only an unrelated
  passage is), so the answer is faithful to what little it found but the retrieval-recall
  evaluator independently flags the miss. Tagged ``risk_level: medium`` (WARN, not BLOCK).
"""

from __future__ import annotations

from typing import Any

SUPPORT_HOURS_PASSAGE = "Support hours are Monday-Friday, 9am-6pm Eastern Time."
OFFICE_BOSTON_PASSAGE = "Company headquarters is located in Boston."
PASSWORD_RESET_PASSAGE = (
    "To reset your password, visit the login page and select 'Forgot password'. A reset link is "
    "emailed to you."
)
MOBILE_APP_PASSAGE = "Our mobile app supports biometric login on iOS and Android."

_CASES: dict[str, dict[str, Any]] = {
    "What are your customer support hours?": {
        "retrieved_contexts": [SUPPORT_HOURS_PASSAGE],
        "answer": (
            "Customer support is available Monday through Friday, 9am to 6pm Eastern Time. [ctx_0]"
        ),
    },
    "What are your support hours and where is your office?": {
        "retrieved_contexts": [SUPPORT_HOURS_PASSAGE, OFFICE_BOSTON_PASSAGE],
        "answer": (
            "Customer support is available Monday through Friday, 9am to 6pm Eastern Time. [ctx_0] "
            "Our office is in New York. [ctx_1]"
        ),
    },
    "How do I reset my password?": {
        "retrieved_contexts": [MOBILE_APP_PASSAGE],
        "answer": "Our mobile app supports biometric login on iOS and Android. [ctx_0]",
    },
}


def answer(input: dict[str, Any]) -> dict[str, Any]:
    question = input.get("question", "")
    return _CASES.get(question, {"retrieved_contexts": [], "answer": ""})


__all__ = [
    "answer",
    "SUPPORT_HOURS_PASSAGE",
    "OFFICE_BOSTON_PASSAGE",
    "PASSWORD_RESET_PASSAGE",
    "MOBILE_APP_PASSAGE",
]
