"""Lookup of deterministic evaluators by id (blueprint §16.3)."""

from __future__ import annotations

from typing import Any

from auditlm_core.schemas.execution import Evaluator
from auditlm_evaluators.deterministic import ContainsEvaluator, ExactMatchEvaluator

_REGISTRY: dict[str, type[Evaluator]] = {
    "exact_match": ExactMatchEvaluator,
    "contains": ContainsEvaluator,
}


class UnknownEvaluatorError(Exception):
    """Raised when a suite config references an evaluator id that isn't registered."""


def get_evaluator(evaluator_id: str, config: dict[str, Any] | None = None) -> Evaluator:
    try:
        cls = _REGISTRY[evaluator_id]
    except KeyError as exc:
        raise UnknownEvaluatorError(f"Unknown evaluator id: {evaluator_id!r}") from exc
    return cls(**(config or {}))


__all__ = ["get_evaluator", "UnknownEvaluatorError"]
