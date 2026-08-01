"""Typed shape of the JSON report document ``build_report_document`` already writes to disk.

Phase 6A needs a single Pydantic source of truth to generate frontend TypeScript types from
(``model_json_schema``) — this module adds that typing without changing ``json_report.py``'s
actual output byte-for-byte. Every field here is either a real domain model reused verbatim
(``Finding``, ``EvaluationResult``, ``RuleOutcome``, ``ComparisonResult``) or a thin structural
wrapper matching ``build_report_document``'s existing dict shape field-for-field. See
``docs/adr/0011-frontend-architecture-and-api-contract.md``.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from auditlm_core.schemas.artifact import ArtifactRef
from auditlm_core.schemas.base import AuditLMModel
from auditlm_core.schemas.comparison import ComparisonResult
from auditlm_core.schemas.entities import Finding
from auditlm_core.schemas.enums import Decision, EvaluationStatus, RiskLevel, RunStatus
from auditlm_core.schemas.ids import EvaluationSuiteId, GateDecisionId, PolicyId, ProjectId, RunId
from auditlm_core.schemas.policy_spec import RuleOutcome
from auditlm_core.schemas.result import EvaluationResult


class ReportManifest(AuditLMModel):
    """Mirrors ``auditlm_core.runner.manifest.RunManifest`` (a plain ``dataclass``, not a Pydantic
    model) field-for-field, since ``build_report_document`` writes it via ``dataclasses.asdict``."""

    dataset_sha256: str
    config_sha256: str
    evaluator_ids: list[str] = Field(default_factory=list)
    target_ref: str
    case_count: int
    started_at: str
    completed_at: str


class ReportCase(AuditLMModel):
    """One entry of the report's ``cases`` array — matches the dict built in
    ``auditlm_core.runner.local.run_suite`` field-for-field, plus the Phase 6C additive
    ``artifact_refs`` key (report_schema_version 1.3.0)."""

    case_id: str
    risk_level: RiskLevel
    tags: list[str] = Field(default_factory=list)
    target_status: EvaluationStatus
    target_error: str | None = None
    results: list[EvaluationResult] = Field(default_factory=list)
    artifact_refs: dict[str, ArtifactRef] | None = None


class ReportRun(AuditLMModel):
    """The report's ``run`` key — a stable subset of ``EvalRun``, not the full entity."""

    id: RunId
    project_id: ProjectId
    suite_id: EvaluationSuiteId
    status: RunStatus
    started_at: datetime
    completed_at: datetime | None = None


class ReportGate(AuditLMModel):
    """The report's ``gate`` key — a stable subset of ``GateDecision``, not the full entity."""

    id: GateDecisionId
    run_id: RunId
    policy_id: PolicyId
    decision: Decision
    reasons: list[str] = Field(default_factory=list)
    rule_outcomes: list[RuleOutcome] = Field(default_factory=list)
    decided_at: datetime


class ReportDocument(AuditLMModel):
    """The full ``*.report.json`` wire shape ``write_json_report`` produces (schema version
    ``auditlm_reporting.json_report.REPORT_SCHEMA_VERSION``)."""

    report_schema_version: str
    run: ReportRun
    manifest: ReportManifest | None = None
    cases: list[ReportCase] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    comparison: ComparisonResult | None = None
    gate: ReportGate


__all__ = ["ReportManifest", "ReportCase", "ReportRun", "ReportGate", "ReportDocument"]
