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

from auditlm_api.auth import Role
from auditlm_core.schemas.base import AuditLMModel
from auditlm_core.schemas.entities import Finding
from auditlm_core.schemas.enums import Decision, RiskLevel, RunStatus
from auditlm_core.schemas.judge import JudgeReliabilityCertificate
from auditlm_core.schemas.result import EvaluationResult
from auditlm_redteam.schemas import OwaspFramework, RedTeamReport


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


class RunTriggerRequest(AuditLMModel):
    """``POST /runs`` (ADR 0013 §4a). ``suite_key`` must name a pre-registered, allowlisted suite
    (``suites_registry.py``) — never an arbitrary dataset/evaluator combination. ``target_url`` is
    the only request-controlled input that reaches the network, and is hostile input by default
    (SSRF-validated, §7) — it is never a ``module:attribute`` callable reference."""

    suite_key: str
    target_url: str
    target_headers: dict[str, str] = Field(default_factory=dict)
    requested_by: str = "unknown"
    client_request_id: str | None = None


class RunRequestStatus(AuditLMModel):
    request_id: str
    status: RunStatus
    suite_key: str
    run_id: str | None
    error: str | None
    requested_by: str
    created_at: datetime
    updated_at: datetime


class RedTeamTriggerRequest(AuditLMModel):
    """``POST /redteam`` (Phase 7, ADR 0015). ``target_key`` must name a pre-registered,
    allowlisted red-team target (``auditlm_redteam.targets.TARGET_REGISTRY``) — never an arbitrary
    endpoint or module reference. ``provider`` defaults to the offline/zero-cost ``"fake"`` —
    triggering a real (billed, network-calling) attacker model is an explicit operator choice."""

    target_key: str
    framework: OwaspFramework = OwaspFramework.LLM_TOP10
    provider: str = "fake"
    model: str = "claude-sonnet-5"
    requested_by: str = "unknown"
    client_request_id: str | None = None


class RedTeamRequestStatus(AuditLMModel):
    request_id: str
    status: RunStatus
    target_key: str
    framework: OwaspFramework
    report: RedTeamReport | None
    gate_decision: str | None
    new_regression_cases: int | None
    error: str | None
    requested_by: str
    created_at: datetime
    updated_at: datetime


class PrincipalView(AuditLMModel):
    """``GET /me`` (ADR 0014) — the authenticated principal's own identity/role."""

    id: str
    name: str
    role: Role


class ApiKeySummary(AuditLMModel):
    """An API key row, minus every secret — ``key_hash``/``key_salt`` never leave the service."""

    id: str
    name: str
    role: Role
    key_prefix: str
    created_at: datetime
    revoked_at: datetime | None


class ApiKeyCreateRequest(AuditLMModel):
    name: str
    role: Role


class ApiKeyCreated(AuditLMModel):
    """``POST /admin/keys`` response — the only time the raw key is ever returned. Callers must
    save it; it cannot be recovered afterward (only the hash is stored)."""

    id: str
    name: str
    role: Role
    key_prefix: str
    created_at: datetime
    api_key: str


__all__ = [
    "RunSummary",
    "PaginatedRuns",
    "CertificateSummary",
    "TestCaseEvidence",
    "TraceEvidence",
    "CaseEvidence",
    "ReviewAnnotationRequest",
    "RunTriggerRequest",
    "RunRequestStatus",
    "PrincipalView",
    "ApiKeySummary",
    "ApiKeyCreateRequest",
    "ApiKeyCreated",
    "RedTeamTriggerRequest",
    "RedTeamRequestStatus",
]
