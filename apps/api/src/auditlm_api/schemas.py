"""Additive, non-generated response models (ADR 0012). Every other endpoint returns an existing
``auditlm-core``/``auditlm-reporting`` schema verbatim — these three exist only because 6A's own
(non-generated) ``lib/api/types.ts`` shapes have no schema-level equivalent to reuse:

- ``RunSummary`` mirrors ``lib/api/types.ts::summarizeRun()``'s derived fields.
- ``CertificateSummary`` mirrors the ``{id, certificate}`` wrapper 6A invented per fixture file,
  since ``JudgeReliabilityCertificate`` itself has no unique id.
- ``CaseEvidence`` mirrors ``lib/api/types.ts::CaseEvidence`` — always-null content fields, since a
  ``ReportCase`` never carries raw case content (ADR 0006).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field

from auditlm_core.schemas.base import AuditLMModel
from auditlm_core.schemas.entities import Finding
from auditlm_core.schemas.enums import Decision, RiskLevel, RunStatus
from auditlm_core.schemas.judge import JudgeReliabilityCertificate
from auditlm_core.schemas.result import EvaluationResult


class RunSummary(AuditLMModel):
    id: str
    suite_id: str
    status: RunStatus
    decision: Decision
    started_at: datetime
    completed_at: datetime | None
    case_count: int
    pass_count: int
    fail_count: int
    abstained_count: int
    critical_finding_count: int
    has_comparison: bool
    has_untrusted_judge: bool


class PaginatedRuns(AuditLMModel):
    items: list[RunSummary]
    total: int
    page: int
    page_size: int


class CertificateSummary(AuditLMModel):
    id: str
    certificate: JudgeReliabilityCertificate


class TestCaseEvidence(AuditLMModel):
    input: dict[str, Any]
    expected: dict[str, Any]
    reference_contexts: list[str]
    tags: list[str]
    risk_level: RiskLevel


class TraceEvidence(AuditLMModel):
    spans: list[dict[str, Any]]


class CaseEvidence(AuditLMModel):
    case_id: str
    run_id: str
    test_case: TestCaseEvidence | None = None
    target_output: dict[str, Any] | None = None
    trace: TraceEvidence | None = None
    results: list[EvaluationResult] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)


class ReviewAnnotationRequest(AuditLMModel):
    label: str
    reviewer: str
    confidence: float | None = None


__all__ = [
    "RunSummary",
    "PaginatedRuns",
    "CertificateSummary",
    "TestCaseEvidence",
    "TraceEvidence",
    "CaseEvidence",
    "ReviewAnnotationRequest",
]
