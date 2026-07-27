"""RAG evaluation: deterministic retrieval metrics + judge-scored claim attribution."""

from __future__ import annotations

from auditlm_evaluators.rag.claim_attribution import RagFaithfulnessEvaluator
from auditlm_evaluators.rag.retrieval_metrics import (
    RetrievalMetricEvaluator,
    context_precision,
    context_recall,
    mrr,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
)

__all__ = [
    "RagFaithfulnessEvaluator",
    "RetrievalMetricEvaluator",
    "precision_at_k",
    "recall_at_k",
    "mrr",
    "ndcg_at_k",
    "context_precision",
    "context_recall",
]
