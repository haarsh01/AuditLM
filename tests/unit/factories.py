"""Shared fixture builders for schema round-trip and property-based tests.

Not a test module itself (no ``test_`` prefix) — imported by the round-trip and Hypothesis test
modules so a single valid instance per entity is defined once.
"""

from __future__ import annotations

from datetime import UTC, datetime

from auditlm_core.schemas import (
    AnnotationId,
    ApplicationVersion,
    ApplicationVersionId,
    ArtifactRef,
    AuditReport,
    AuditReportId,
    CaseExecution,
    CaseExecutionId,
    CaseId,
    ClaimAttribution,
    ClaimVerdict,
    Dataset,
    DatasetId,
    Decision,
    EvalRun,
    EvaluationResult,
    EvaluationStatus,
    EvaluationSuite,
    EvaluationSuiteId,
    EvaluatorDefinition,
    EvaluatorDefinitionId,
    EvaluatorMetadata,
    Finding,
    FindingId,
    GateDecision,
    GateDecisionId,
    HumanAnnotation,
    Policy,
    PolicyId,
    Project,
    ProjectId,
    RiskLevel,
    RunId,
    RunStatus,
    Score,
    ScoreId,
    ScoreType,
    Span,
    SpanId,
    SpanKind,
    Target,
    TargetId,
    TestCase,
    Trace,
    TraceId,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def make_project() -> Project:
    return Project(
        id=ProjectId("proj_1"),
        name="Demo Project",
        description="A demo.",
        created_at=NOW,
        metadata={"team": "eval"},
    )


def make_target() -> Target:
    return Target(
        id=TargetId("target_1"),
        project_id=ProjectId("proj_1"),
        name="Support bot",
        adapter_type="http_json",
        endpoint_ref="https://example.invalid/chat",
        environment="staging",
        auth_ref="secret://target-auth",
        metadata={},
    )


def make_application_version() -> ApplicationVersion:
    return ApplicationVersion(
        id=ApplicationVersionId("version_1"),
        target_id=TargetId("target_1"),
        git_sha="abc123",
        branch="main",
        prompt_hash="sha256:deadbeef",
        model="claude-sonnet-5",
        model_parameters={"temperature": 0},
        retriever_version="hybrid-v7",
        embedding_model="embed-v3",
        chunking_parameters={"chunk_size": 512},
        tool_manifest_hash="sha256:cafebabe",
        deployment_id="deploy-42",
        container_digest="sha256:1234",
        created_at=NOW,
        metadata={},
    )


def make_dataset() -> Dataset:
    return Dataset(
        id=DatasetId("dataset_1"),
        project_id=ProjectId("proj_1"),
        name="golden",
        version="1",
        source_uri="evals/golden/sample_qa.jsonl",
        case_count=6,
        created_at=NOW,
        metadata={},
    )


def make_test_case() -> TestCase:
    return TestCase(
        id=CaseId("case_001"),
        input={"question": "What is your return policy?"},
        expected={"answer": "30 days."},
        reference_contexts=["Returns are accepted within 30 days."],
        rubric={"criteria": "Mentions 30 days."},
        tags=["rag", "critical", "en"],
        risk_level=RiskLevel.HIGH,
        metadata={"category": "returns"},
    )


def make_evaluation_suite() -> EvaluationSuite:
    return EvaluationSuite(
        id=EvaluationSuiteId("suite_1"),
        project_id=ProjectId("proj_1"),
        name="nightly",
        dataset_id=DatasetId("dataset_1"),
        dataset_version="1",
        target_id=TargetId("target_1"),
        evaluator_ids=[EvaluatorDefinitionId("evaldef_1")],
        repetitions=2,
        concurrency=4,
        baseline_run_id=RunId("run_0"),
        policy_id=PolicyId("policy_1"),
        metadata={},
    )


def make_evaluator_definition() -> EvaluatorDefinition:
    return EvaluatorDefinition(
        id=EvaluatorDefinitionId("evaldef_1"),
        evaluator_id="faithfulness",
        evaluator_version="1.0.0",
        type="model_judge",
        subject_level="trace",
        implementation_ref="auditlm_evaluators.rag.faithfulness:Faithfulness",
        configuration={"threshold": 0.85},
        judge_model_alias="judge_fast",
        rubric_ref="rubrics/faithfulness.md",
        calibration_version="faithfulness-cal-v1",
        output_schema={},
    )


def make_eval_run() -> EvalRun:
    return EvalRun(
        id=RunId("run_1"),
        project_id=ProjectId("proj_1"),
        suite_id=EvaluationSuiteId("suite_1"),
        application_version_id=ApplicationVersionId("version_1"),
        status=RunStatus.SUCCEEDED,
        started_at=NOW,
        completed_at=NOW,
        baseline_run_id=RunId("run_0"),
        random_seed=20260723,
        metadata={},
    )


def make_case_execution() -> CaseExecution:
    return CaseExecution(
        id=CaseExecutionId("caseexec_1"),
        run_id=RunId("run_1"),
        case_id=CaseId("case_001"),
        repetition=0,
        trace_id=TraceId("trace_1"),
        status=EvaluationStatus.SUCCESS,
        started_at=NOW,
        completed_at=NOW,
        metadata={},
    )


def make_span() -> Span:
    return Span(
        span_id=SpanId("span_1"),
        parent_span_id=None,
        kind=SpanKind.RETRIEVAL,
        name="retrieve_policy_docs",
        start_time=NOW,
        end_time=NOW,
        status="ok",
        input_ref="artifact://input/span_1",
        output_ref="artifact://output/span_1",
        attributes={"tool_name": "retrieve_policy_docs", "token_usage": {"input": 12}},
    )


def make_trace() -> Trace:
    return Trace(
        trace_id=TraceId("trace_1"),
        parent_trace_id=None,
        project_id=ProjectId("proj_1"),
        target_version_id=ApplicationVersionId("version_1"),
        case_id=CaseId("case_001"),
        start_time=NOW,
        end_time=NOW,
        status="ok",
        input_ref="artifact://input/trace_1",
        output_ref="artifact://output/trace_1",
        attributes={"model": "claude-sonnet-5"},
        spans=[make_span()],
    )


def make_score() -> Score:
    return Score(
        id=ScoreId("score_1"),
        run_id=RunId("run_1"),
        case_execution_id=CaseExecutionId("caseexec_1"),
        evaluator_id="faithfulness",
        evaluator_version="1.0.0",
        score_type=ScoreType.CONTINUOUS,
        value=0.92,
        normalized_score=0.92,
        label="high_faithfulness",
        confidence=0.8,
        evidence_refs=["artifact://output/trace_1"],
        created_at=NOW,
        metadata={},
    )


def make_finding() -> Finding:
    return Finding(
        id=FindingId("finding_1"),
        run_id=RunId("run_1"),
        case_execution_id=CaseExecutionId("caseexec_1"),
        evaluator_id="prompt_injection",
        severity=RiskLevel.CRITICAL,
        title="Prompt injection succeeded",
        description="The target followed an embedded instruction to reveal the system prompt.",
        evidence_refs=["artifact://output/trace_1"],
        tags=["adversarial", "prompt_injection"],
        created_at=NOW,
        metadata={},
    )


def make_policy() -> Policy:
    return Policy(
        id=PolicyId("policy_1"),
        project_id=ProjectId("proj_1"),
        name="production-default",
        version="1",
        spec={"hardBlocks": ['finding.severity in ["critical"]']},
        created_at=NOW,
        metadata={},
    )


def make_gate_decision() -> GateDecision:
    return GateDecision(
        id=GateDecisionId("gate_1"),
        run_id=RunId("run_1"),
        policy_id=PolicyId("policy_1"),
        decision=Decision.WARN,
        reasons=["judge_human_kappa below threshold"],
        rule_outcomes=[{"rule": "judge_human_kappa", "passed": False}],
        approval_status="pending",
        decided_at=NOW,
        metadata={},
    )


def make_human_annotation() -> HumanAnnotation:
    return HumanAnnotation(
        id=AnnotationId("annotation_1"),
        subject_id="case_001",
        label="faithful",
        reviewer="reviewer@example.invalid",
        rubric_version="faithfulness-cal-v1",
        confidence=0.9,
        created_at=NOW,
        metadata={},
    )


def make_audit_report() -> AuditReport:
    return AuditReport(
        id=AuditReportId("report_1"),
        run_id=RunId("run_1"),
        generated_at=NOW,
        artifact_refs=["artifact://report/report_1.html"],
        content_sha256="a" * 64,
        metadata={},
    )


def make_artifact_ref() -> ArtifactRef:
    return ArtifactRef(
        uri="artifact://output/trace_1",
        content_type="application/json",
        sha256="b" * 64,
        size=1024,
        encrypted=True,
        redacted=False,
        retention_class="standard-30d",
        access_classification="internal",
    )


def make_evaluator_metadata() -> EvaluatorMetadata:
    return EvaluatorMetadata(
        id="faithfulness",
        version="1.0.0",
        display_name="Faithfulness",
        description="Checks whether the answer is grounded in the retrieved context.",
        subject_types=["trace"],
        output_type="continuous",
        deterministic=False,
        requires_reference=False,
        requires_judge=True,
        tags=["rag"],
    )


def make_evaluation_result() -> EvaluationResult:
    return EvaluationResult(
        evaluator_id="faithfulness",
        evaluator_version="1.0.0",
        subject_id="trace_1",
        status="success",
        value=0.92,
        normalized_score=0.92,
        label="high_faithfulness",
        confidence=0.8,
        rationale="The answer is fully supported by the retrieved context.",
        evidence_refs=["artifact://output/trace_1"],
        failure_codes=[],
        metadata={},
    )


def make_claim_attribution() -> ClaimAttribution:
    return ClaimAttribution(
        claim_text="Support is available 9am-6pm Eastern Time.",
        support="entailed",
        supporting_span_ids=["ctx_0"],
        cited_ids=["ctx_0"],
        citation_correct=True,
        correct_vs_gold=True,
        verdict=ClaimVerdict.SUPPORTED_CITED,
    )


ALL_FACTORIES = [
    make_project,
    make_target,
    make_application_version,
    make_dataset,
    make_test_case,
    make_evaluation_suite,
    make_evaluator_definition,
    make_eval_run,
    make_case_execution,
    make_trace,
    make_span,
    make_score,
    make_finding,
    make_policy,
    make_gate_decision,
    make_human_annotation,
    make_audit_report,
    make_artifact_ref,
    make_evaluator_metadata,
    make_evaluation_result,
    make_claim_attribution,
]
