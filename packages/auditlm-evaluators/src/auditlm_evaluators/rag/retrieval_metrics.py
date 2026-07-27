"""Deterministic retrieval metrics (blueprint §26 Phase 3) — pure Python, no model calls.

Computed from a target's ranked retrieved chunk texts (``result.output["retrieved_contexts"]`` by
convention — the same generic, configurable-``field`` pattern Phase 1's deterministic evaluators
already use for ``result.output["answer"]``) against a case's gold ``TestCase.reference_contexts``.
Comparisons are exact string equality between retrieved and gold context text/ids — callers must
use a consistent identifier scheme (see ``examples/rag_target.py``).

Two edge-case conventions, chosen deliberately and locked in by tests (never silently changed):
empty gold ``relevant`` makes recall/nDCG trivially ``1.0`` ("nothing to find" is vacuously found,
not a failure); empty ``retrieved`` makes precision ``0.0`` (nothing retrieved cannot be precise).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any, Literal

from auditlm_core.schemas.entities import TestCase
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.result import EvaluationResult, EvaluatorMetadata

MetricName = Literal[
    "precision_at_k", "recall_at_k", "mrr", "ndcg_at_k", "context_precision", "context_recall"
]
_VALID_METRICS: tuple[MetricName, ...] = (
    "precision_at_k",
    "recall_at_k",
    "mrr",
    "ndcg_at_k",
    "context_precision",
    "context_recall",
)


def precision_at_k(retrieved: Sequence[str], relevant: Sequence[str], k: int) -> float:
    if k <= 0:
        return 0.0
    top_k = retrieved[:k]
    if not top_k:
        return 0.0
    relevant_set = set(relevant)
    hits = sum(1 for item in top_k if item in relevant_set)
    return hits / len(top_k)


def recall_at_k(retrieved: Sequence[str], relevant: Sequence[str], k: int) -> float:
    if not relevant:
        return 1.0
    top_k = retrieved[:k] if k > 0 else []
    relevant_set = set(relevant)
    hits = sum(1 for item in top_k if item in relevant_set)
    return hits / len(relevant_set)


def mrr(retrieved: Sequence[str], relevant: Sequence[str]) -> float:
    relevant_set = set(relevant)
    for rank, item in enumerate(retrieved, start=1):
        if item in relevant_set:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(retrieved: Sequence[str], relevant: Sequence[str], k: int) -> float:
    if k <= 0:
        return 0.0
    relevant_set = set(relevant)
    top_k = retrieved[:k]
    dcg = sum(
        (1.0 / math.log2(i + 1)) for i, item in enumerate(top_k, start=1) if item in relevant_set
    )
    ideal_hits = min(k, len(relevant_set))
    if ideal_hits == 0:
        return 1.0
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, ideal_hits + 1))
    return dcg / idcg if idcg > 0 else 0.0


def context_precision(retrieved: Sequence[str], relevant: Sequence[str]) -> float:
    """Precision over the *entire* retrieved set (not a fixed cutoff) — Ragas-style naming."""
    return precision_at_k(retrieved, relevant, len(retrieved))


def context_recall(retrieved: Sequence[str], relevant: Sequence[str]) -> float:
    """Recall over the *entire* retrieved set (not a fixed cutoff) — Ragas-style naming."""
    return recall_at_k(retrieved, relevant, len(retrieved))


def _compute_metric(
    metric: MetricName, retrieved: Sequence[str], relevant: Sequence[str], k: int
) -> float:
    if metric == "precision_at_k":
        return precision_at_k(retrieved, relevant, k)
    if metric == "recall_at_k":
        return recall_at_k(retrieved, relevant, k)
    if metric == "mrr":
        return mrr(retrieved, relevant)
    if metric == "ndcg_at_k":
        return ndcg_at_k(retrieved, relevant, k)
    if metric == "context_precision":
        return context_precision(retrieved, relevant)
    return context_recall(retrieved, relevant)


class RetrievalMetricEvaluator:
    """One deterministic retrieval metric per configured instance (reuses the exact_match
    pattern: one flexible class, distinct suite-config entries per metric — see
    ``auditlm_evaluators.deterministic``)."""

    def __init__(
        self,
        *,
        metric: MetricName,
        k: int = 5,
        contexts_field: str = "retrieved_contexts",
        threshold: float = 0.5,
    ) -> None:
        if metric not in _VALID_METRICS:
            raise ValueError(f"Unknown retrieval metric: {metric!r}")
        self.metric: MetricName = metric
        self.k = k
        self.contexts_field = contexts_field
        self.threshold = threshold
        self.metadata = EvaluatorMetadata(
            id=f"retrieval_{metric}",
            version="1.0.0",
            display_name=f"Retrieval {metric}",
            description=(
                f"Deterministic {metric} vs gold reference_contexts (blueprint §26 Phase 3)."
            ),
            subject_types=["output"],
            output_type="continuous",
            deterministic=True,
            requires_reference=True,
            requires_judge=False,
            tags=["deterministic", "rag", "retrieval"],
        )

    def evaluate(self, case: TestCase, result: TargetResult) -> EvaluationResult:
        retrieved: list[str] = list(result.output.get(self.contexts_field) or [])
        relevant: list[str] = list(case.reference_contexts)
        score = round(_compute_metric(self.metric, retrieved, relevant, self.k), 4)
        passed = score >= self.threshold
        rationale = f"{self.metric}={score:.4f} (k={self.k}, threshold={self.threshold})."
        metadata: dict[str, Any] = {
            "metric": self.metric,
            "k": self.k,
            "retrieved_count": len(retrieved),
            "relevant_count": len(relevant),
        }
        return EvaluationResult(
            evaluator_id=self.metadata.id,
            evaluator_version=self.metadata.version,
            subject_id=case.id,
            status="success",
            value=passed,
            normalized_score=score,
            label=self.metric,
            confidence=1.0,
            rationale=rationale,
            evidence_refs=[f"case:{case.id}"],
            failure_codes=[] if passed else ["low_retrieval_score"],
            metadata=metadata,
        )


__all__ = [
    "MetricName",
    "precision_at_k",
    "recall_at_k",
    "mrr",
    "ndcg_at_k",
    "context_precision",
    "context_recall",
    "RetrievalMetricEvaluator",
]
