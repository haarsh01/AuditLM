"""Execution-time contracts for the Phase 1 local run engine (blueprint §12.2).

``RunContext`` and ``TargetResult`` are the data models the callable-target path needs and that
Phase 0 did not define. ``TargetAdapter``/``Evaluator`` are **synchronous** counterparts to the
blueprint's async Protocol sketches — Phase 1 stays with a thin synchronous engine rather than a
full async execution stack, per the Phase 1 task's explicit allowance for this.
"""

from __future__ import annotations

from typing import Any, Protocol

from pydantic import Field

from auditlm_core.schemas.base import AuditLMModel
from auditlm_core.schemas.entities import TestCase
from auditlm_core.schemas.enums import EvaluationStatus
from auditlm_core.schemas.ids import CaseId, EvaluationSuiteId, RunId
from auditlm_core.schemas.result import EvaluationResult, EvaluatorMetadata


class RunContext(AuditLMModel):
    run_id: RunId
    suite_id: EvaluationSuiteId
    case_id: CaseId
    repetition: int = 0
    timeout_seconds: float = 30.0
    metadata: dict[str, Any] = Field(default_factory=dict)


class TargetResult(AuditLMModel):
    case_id: CaseId
    status: EvaluationStatus
    output: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    latency_ms: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class TargetAdapter(Protocol):
    def invoke(self, case: TestCase, context: RunContext) -> TargetResult: ...


class Evaluator(Protocol):
    metadata: EvaluatorMetadata

    def evaluate(self, case: TestCase, result: TargetResult) -> EvaluationResult: ...


__all__ = ["RunContext", "TargetResult", "TargetAdapter", "Evaluator"]
