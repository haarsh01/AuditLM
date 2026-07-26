"""Evaluator plugin interface contracts (blueprint §16.1-§16.2, ADR 0004).

These are stable data contracts only — no ``Evaluator`` implementation exists yet. Field names
and types match the Phase 0 task specification verbatim.
"""

from __future__ import annotations

from typing import Any, Literal

from auditlm_core.schemas.base import AuditLMModel


class EvaluatorMetadata(AuditLMModel):
    id: str
    version: str
    display_name: str
    description: str
    subject_types: list[str]
    output_type: str
    deterministic: bool
    requires_reference: bool
    requires_judge: bool
    tags: list[str]


class EvaluationResult(AuditLMModel):
    evaluator_id: str
    evaluator_version: str
    subject_id: str
    status: Literal["success", "error", "skipped"]
    value: bool | int | float | str | None
    normalized_score: float | None
    label: str | None
    confidence: float | None
    rationale: str | None
    evidence_refs: list[str]
    failure_codes: list[str]
    metadata: dict[str, Any]


__all__ = ["EvaluatorMetadata", "EvaluationResult"]
