"""Enumerations shared across AuditLM domain schemas.

See ``docs/AUDITLM_RESEARCH_AND_BUILD_BLUEPRINT.md`` §15 and the Phase 0 task spec §7b for the
required members of each enum.
"""

from __future__ import annotations

from enum import StrEnum


class SpanKind(StrEnum):
    """The kind of operation a ``Span`` represents (blueprint §15.2)."""

    MODEL = "model"
    RETRIEVAL = "retrieval"
    TOOL = "tool"
    AGENT = "agent"
    CHAIN = "chain"
    CUSTOM = "custom"


class RunStatus(StrEnum):
    """Lifecycle status of an ``EvalRun``."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    PARTIAL = "partial"


class Decision(StrEnum):
    """The release-gate decision emitted by the policy engine (blueprint §17)."""

    PASS_ = "PASS"
    WARN = "WARN"
    BLOCK = "BLOCK"


class ScoreType(StrEnum):
    """Recommended score types (blueprint §15.1, "Score")."""

    BOOLEAN = "boolean"
    INTEGER = "integer"
    CONTINUOUS = "continuous"
    CATEGORICAL = "categorical"
    ORDINAL = "ordinal"


class RiskLevel(StrEnum):
    """Risk classification for a ``TestCase`` or ``Finding``."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class EvaluationStatus(StrEnum):
    """Outcome status of a single evaluator invocation (matches ``EvaluationResult.status``)."""

    SUCCESS = "success"
    ERROR = "error"
    SKIPPED = "skipped"


__all__ = [
    "SpanKind",
    "RunStatus",
    "Decision",
    "ScoreType",
    "RiskLevel",
    "EvaluationStatus",
]
