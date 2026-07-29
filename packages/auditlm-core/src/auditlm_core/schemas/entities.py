"""Main domain entities (blueprint §15.1).

Field sets follow the blueprint's prose description of each entity. Where the blueprint says
"fields may include" rather than giving an exhaustive canonical shape, this module makes a Phase 0
judgment call and keeps the field optional so later phases can extend without a breaking change.
``TestCase`` is the one entity the blueprint gives an exact canonical JSON shape for (§15.1); its
field set matches that shape verbatim.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field

from auditlm_core.schemas.base import AuditLMModel
from auditlm_core.schemas.enums import Decision, EvaluationStatus, RiskLevel, RunStatus, ScoreType
from auditlm_core.schemas.ids import (
    AnnotationId,
    ApplicationVersionId,
    AuditReportId,
    CaseExecutionId,
    CaseId,
    DatasetId,
    EvaluationSuiteId,
    EvaluatorDefinitionId,
    FindingId,
    GateDecisionId,
    PolicyId,
    ProjectId,
    RunId,
    ScoreId,
    TargetId,
    TraceId,
)
from auditlm_core.schemas.policy_spec import RuleOutcome


class Project(AuditLMModel):
    """Logical owner of targets, suites, datasets, and policies."""

    id: ProjectId
    name: str
    description: str = ""
    created_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class Target(AuditLMModel):
    """A system under test."""

    id: TargetId
    project_id: ProjectId
    name: str
    adapter_type: str
    endpoint_ref: str | None = None
    environment: str
    auth_ref: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ApplicationVersion(AuditLMModel):
    """A candidate or baseline configuration of a ``Target``."""

    id: ApplicationVersionId
    target_id: TargetId
    git_sha: str | None = None
    branch: str | None = None
    prompt_hash: str | None = None
    model: str | None = None
    model_parameters: dict[str, Any] = Field(default_factory=dict)
    retriever_version: str | None = None
    embedding_model: str | None = None
    chunking_parameters: dict[str, Any] = Field(default_factory=dict)
    tool_manifest_hash: str | None = None
    deployment_id: str | None = None
    container_digest: str | None = None
    created_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class Dataset(AuditLMModel):
    """A versioned set of test cases."""

    id: DatasetId
    project_id: ProjectId
    name: str
    version: str
    source_uri: str | None = None
    case_count: int = 0
    created_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class TestCase(AuditLMModel):
    """Canonical test case shape (blueprint §15.1, matched verbatim)."""

    id: CaseId
    input: dict[str, Any]
    expected: dict[str, Any] = Field(default_factory=dict)
    reference_contexts: list[str] = Field(default_factory=list)
    rubric: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    risk_level: RiskLevel = RiskLevel.LOW
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvaluationSuite(AuditLMModel):
    """Selects a dataset version, target, evaluators, and execution/policy parameters."""

    id: EvaluationSuiteId
    project_id: ProjectId
    name: str
    dataset_id: DatasetId
    dataset_version: str
    target_id: TargetId
    evaluator_ids: list[EvaluatorDefinitionId] = Field(default_factory=list)
    repetitions: int = 1
    concurrency: int = 1
    baseline_run_id: RunId | None = None
    policy_id: PolicyId | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvaluatorDefinition(AuditLMModel):
    """Configuration for one evaluator instance within a suite."""

    id: EvaluatorDefinitionId
    evaluator_id: str
    evaluator_version: str
    type: str
    subject_level: str
    implementation_ref: str
    configuration: dict[str, Any] = Field(default_factory=dict)
    judge_model_alias: str | None = None
    rubric_ref: str | None = None
    calibration_version: str | None = None
    output_schema: dict[str, Any] = Field(default_factory=dict)


class EvalRun(AuditLMModel):
    """Top-level execution record for an ``EvaluationSuite`` run."""

    id: RunId
    project_id: ProjectId
    suite_id: EvaluationSuiteId
    application_version_id: ApplicationVersionId
    status: RunStatus
    started_at: datetime
    completed_at: datetime | None = None
    baseline_run_id: RunId | None = None
    random_seed: int | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class CaseExecution(AuditLMModel):
    """One target execution for one case and repetition."""

    id: CaseExecutionId
    run_id: RunId
    case_id: CaseId
    repetition: int = 0
    trace_id: TraceId | None = None
    status: EvaluationStatus
    started_at: datetime
    completed_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Score(AuditLMModel):
    """A typed, normalized evaluation result attached to a ``CaseExecution``."""

    id: ScoreId
    run_id: RunId
    case_execution_id: CaseExecutionId
    evaluator_id: str
    evaluator_version: str
    score_type: ScoreType
    value: bool | int | float | str | None
    normalized_score: float | None = None
    label: str | None = None
    confidence: float | None = None
    evidence_refs: list[str] = Field(default_factory=list)
    created_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class Finding(AuditLMModel):
    """An actionable failure or vulnerability surfaced during evaluation."""

    id: FindingId
    run_id: RunId
    case_execution_id: CaseExecutionId | None = None
    evaluator_id: str
    severity: RiskLevel
    title: str
    description: str
    evidence_refs: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    created_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class Policy(AuditLMModel):
    """Versioned release rules (blueprint §17.2 shape).

    ``spec`` holds the parsed policy document. Phase 0 does not model the policy spec
    field-by-field — the policy engine that consumes it is Phase 5 scope (ADR 0005).
    """

    id: PolicyId
    project_id: ProjectId
    name: str
    version: str
    spec: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class GateDecision(AuditLMModel):
    """PASS/WARN/BLOCK/INSUFFICIENT_EVIDENCE outcome for a run, with reasons and per-rule
    outcomes. ``rule_outcomes`` is typed (``RuleOutcome``, Phase 5) — every rule's outcome is
    persisted, not only the ones that changed the final decision (blueprint §17.3 step 9)."""

    id: GateDecisionId
    run_id: RunId
    policy_id: PolicyId
    decision: Decision
    reasons: list[str] = Field(default_factory=list)
    rule_outcomes: list[RuleOutcome] = Field(default_factory=list)
    approval_status: str | None = None
    decided_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class HumanAnnotation(AuditLMModel):
    """A human-provided label with reviewer, rubric version, and confidence."""

    id: AnnotationId
    subject_id: str
    label: str
    reviewer: str
    rubric_version: str
    confidence: float | None = None
    created_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class AuditReport(AuditLMModel):
    """Immutable generated report linked to a run and its artifact hashes."""

    id: AuditReportId
    run_id: RunId
    generated_at: datetime
    artifact_refs: list[str] = Field(default_factory=list)
    content_sha256: str
    metadata: dict[str, Any] = Field(default_factory=dict)


__all__ = [
    "Project",
    "Target",
    "ApplicationVersion",
    "Dataset",
    "TestCase",
    "EvaluationSuite",
    "EvaluatorDefinition",
    "EvalRun",
    "CaseExecution",
    "Score",
    "Finding",
    "Policy",
    "GateDecision",
    "HumanAnnotation",
    "AuditReport",
]
