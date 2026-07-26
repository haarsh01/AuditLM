"""Typed identifier aliases for AuditLM domain entities.

Each alias is a distinct ``NewType`` over ``str`` so mypy can catch an ``EvalRun`` id being passed
where a ``CaseId`` is expected, while runtime validation (via Pydantic) treats them as plain
strings.
"""

from __future__ import annotations

from typing import NewType

ProjectId = NewType("ProjectId", str)
TargetId = NewType("TargetId", str)
ApplicationVersionId = NewType("ApplicationVersionId", str)
DatasetId = NewType("DatasetId", str)
CaseId = NewType("CaseId", str)
EvaluationSuiteId = NewType("EvaluationSuiteId", str)
EvaluatorDefinitionId = NewType("EvaluatorDefinitionId", str)
RunId = NewType("RunId", str)
CaseExecutionId = NewType("CaseExecutionId", str)
TraceId = NewType("TraceId", str)
SpanId = NewType("SpanId", str)
ScoreId = NewType("ScoreId", str)
FindingId = NewType("FindingId", str)
PolicyId = NewType("PolicyId", str)
GateDecisionId = NewType("GateDecisionId", str)
AnnotationId = NewType("AnnotationId", str)
AuditReportId = NewType("AuditReportId", str)

__all__ = [
    "ProjectId",
    "TargetId",
    "ApplicationVersionId",
    "DatasetId",
    "CaseId",
    "EvaluationSuiteId",
    "EvaluatorDefinitionId",
    "RunId",
    "CaseExecutionId",
    "TraceId",
    "SpanId",
    "ScoreId",
    "FindingId",
    "PolicyId",
    "GateDecisionId",
    "AnnotationId",
    "AuditReportId",
]
