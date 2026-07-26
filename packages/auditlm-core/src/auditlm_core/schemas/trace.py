"""Canonical trace/span schema (blueprint §15.2, ADR 0001).

Field names match the blueprint verbatim. Inputs and outputs are referenced by URI
(``input_ref`` / ``output_ref``), never embedded inline.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field

from auditlm_core.schemas.base import AuditLMModel
from auditlm_core.schemas.enums import SpanKind
from auditlm_core.schemas.ids import ApplicationVersionId, CaseId, ProjectId, SpanId, TraceId


class Span(AuditLMModel):
    span_id: SpanId
    parent_span_id: SpanId | None = None
    kind: SpanKind
    name: str
    start_time: datetime
    end_time: datetime
    status: str
    input_ref: str | None = None
    output_ref: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class Trace(AuditLMModel):
    trace_id: TraceId
    parent_trace_id: TraceId | None = None
    project_id: ProjectId
    target_version_id: ApplicationVersionId
    case_id: CaseId
    start_time: datetime
    end_time: datetime
    status: str
    input_ref: str | None = None
    output_ref: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    spans: list[Span] = Field(default_factory=list)


__all__ = ["Span", "Trace"]
