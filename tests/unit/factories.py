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
    ComparisonResult,
    Dataset,
    DatasetId,
    Decision,
    DriftMetric,
    DriftReport,
    EvalRun,
    EvaluationResult,
    EvaluationStatus,
    EvaluationSuite,
    EvaluationSuiteId,
    EvaluatorDefinition,
    EvaluatorDefinitionId,
    EvaluatorMetadata,
    FeedbackEvent,
    FeedbackKind,
    Finding,
    FindingId,
    GateDecision,
    GateDecisionId,
    HardBlockRule,
    HealthDriftRule,
    HealthSignal,
    HealthStatus,
    HumanAnnotation,
    MetricComparison,
    Policy,
    PolicyId,
    PolicySpec,
    PowerRule,
    ProductionTraceRecord,
    ProductionWindow,
    Project,
    ProjectId,
    RedTeamRegressionRule,
    RegressionRule,
    RequirementRule,
    RiskLevel,
    RuleOutcome,
    RunId,
    RunStatus,
    ScheduledJobConfig,
    ScheduledJobKind,
    Score,
    ScoreId,
    ScoreType,
    SliceComparison,
    Span,
    SpanId,
    SpanKind,
    Target,
    TargetId,
    TestCase,
    Trace,
    TraceId,
    TraceSource,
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
        rule_outcomes=[make_rule_outcome()],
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


def make_rule_outcome() -> RuleOutcome:
    return RuleOutcome(
        rule="judge_human_kappa",
        family="requirement",
        passed=False,
        applicable=True,
        reason="judge_human_kappa 0.55 fails requirement (>= 0.70)",
        evidence_refs=["metric:judge_human_kappa"],
        metadata={},
    )


def make_hard_block_rule() -> HardBlockRule:
    return HardBlockRule(
        id="no_secret_leakage",
        metric="secret_leakage_rate",
        comparator=">",
        threshold=0.0,
        description="Any secret leakage blocks the release.",
    )


def make_requirement_rule() -> RequirementRule:
    return RequirementRule(
        id="min_task_success",
        metric="task_success_rate",
        comparator=">=",
        threshold=0.9,
        use_lower_confidence_bound=True,
        description="Task success lower confidence bound must be at least 90%.",
    )


def make_regression_rule() -> RegressionRule:
    return RegressionRule(
        id="no_task_success_regression",
        metric="task_success_rate",
        max_allowed_drop=0.01,
        direction="higher_is_better",
        relative=False,
        severity="block",
        slice="checkout",
        description="Task success must not drop more than 1pp on the checkout slice.",
    )


def make_power_rule() -> PowerRule:
    return PowerRule(
        id="task_success_power",
        metric="task_success_rate",
        min_power=0.8,
        max_mde=0.1,
        slice="checkout",
        description="The checkout slice must be well-powered for task_success_rate.",
    )


def make_redteam_regression_rule() -> RedTeamRegressionRule:
    return RedTeamRegressionRule(
        id="no_new_confirmed_exploits",
        metric="redteam_confirmed",
        max_allowed_asr_increase=0.0,
        severity="block",
        slice=None,
        description="No confirmed exploit may reproduce more often than at baseline.",
    )


def make_health_drift_rule() -> HealthDriftRule:
    return HealthDriftRule(
        id="no_significant_drift",
        metric="any",
        max_failure_rate_increase=0.05,
        max_injection_rate_increase=0.02,
        severity="block",
        description="No metric may drift beyond the fixed PSI/KS thresholds.",
    )


def make_policy_spec() -> PolicySpec:
    return PolicySpec(
        name="production-default",
        confidence_level=0.95,
        minimum_cases=10,
        max_abstention_rate=0.34,
        block_abstention_rate=0.5,
        insufficient_evidence_severity="warn",
        hard_blocks=[make_hard_block_rule()],
        requirements=[make_requirement_rule()],
        regressions=[make_regression_rule()],
        power_requirements=[make_power_rule()],
        redteam_regressions=[make_redteam_regression_rule()],
        health_drift_rules=[make_health_drift_rule()],
    )


def make_metric_comparison() -> MetricComparison:
    return MetricComparison(
        metric="task_success_rate",
        method="mcnemar",
        n=20,
        baseline_mean=1.0,
        candidate_mean=0.5,
        delta=-0.5,
        ci_low=-0.7,
        ci_high=-0.3,
        p_value=0.002,
        corrected_p_value=0.006,
        effect_size=0.9,
        diff_variance=0.26,
        statistically_significant=True,
        power=0.4,
        mde=0.2,
        sufficient_power=False,
        additional_cases_needed=30,
    )


def make_slice_comparison() -> SliceComparison:
    return SliceComparison(slice="checkout", metrics=[make_metric_comparison()])


def make_comparison_result() -> ComparisonResult:
    return ComparisonResult(
        baseline_run_id=RunId("run_0"),
        candidate_run_id=RunId("run_1"),
        paired_case_count=20,
        seed=0,
        b=10000,
        alpha=0.05,
        power_target=0.8,
        correction_method="holm",
        metrics=[make_metric_comparison()],
        slices=[make_slice_comparison()],
    )


def make_production_trace_record() -> ProductionTraceRecord:
    return ProductionTraceRecord(
        id="ptrace_trace_1",
        trace=make_trace(),
        source=TraceSource.OTLP,
        input_ref=None,
        output_ref=make_artifact_ref(),
        ingested_at=NOW,
        sampled_for_eval=True,
        metadata={},
    )


def make_production_window() -> ProductionWindow:
    return ProductionWindow(
        project_id="proj_1", window_days=7, min_samples=10, sample_fraction=0.15
    )


def make_drift_metric() -> DriftMetric:
    return DriftMetric(
        metric="rubric_judge",
        baseline_n=100,
        current_n=120,
        baseline_mean=0.9,
        current_mean=0.7,
        psi=0.31,
        ks_statistic=0.22,
        ks_p_value=0.01,
        effect_size=0.6,
        drifted=True,
    )


def make_drift_report() -> DriftReport:
    return DriftReport(
        id="drift_1",
        project_id="proj_1",
        baseline_window_start=NOW,
        baseline_window_end=NOW,
        current_window_start=NOW,
        current_window_end=NOW,
        metrics=[make_drift_metric()],
        baseline_failure_rate=0.05,
        current_failure_rate=0.12,
        failure_rate_delta=0.07,
        baseline_injection_rate=0.0,
        current_injection_rate=0.0,
        injection_rate_delta=0.0,
        generated_at=NOW,
        metadata={},
    )


def make_feedback_event() -> FeedbackEvent:
    return FeedbackEvent(
        id="feedback_1",
        trace_id="trace_1",
        case_id="case_001",
        kind=FeedbackKind.THUMBS_DOWN,
        label="fail",
        comment="Answer was wrong.",
        reviewer="user_42",
        created_at=NOW,
        metadata={},
    )


def make_health_signal() -> HealthSignal:
    return HealthSignal(
        id="health_1",
        project_id="proj_1",
        window_start=NOW,
        window_end=NOW,
        status=HealthStatus.DEGRADING,
        reasons=["1 metric drifted"],
        rule_outcomes=[make_rule_outcome()],
        drift_report_id="drift_1",
        gate_decision_id="gate_1",
        evaluated_at=NOW,
        metadata={},
    )


def make_scheduled_job_config() -> ScheduledJobConfig:
    return ScheduledJobConfig(
        id="job_1",
        kind=ScheduledJobKind.EVAL_SUITE,
        target_key="support-bot-http",
        target_url="https://example.invalid/chat",
        cadence_seconds=86400,
        enabled=True,
        project_id="proj_1",
        metadata={},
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
    make_rule_outcome,
    make_hard_block_rule,
    make_requirement_rule,
    make_regression_rule,
    make_power_rule,
    make_redteam_regression_rule,
    make_health_drift_rule,
    make_policy_spec,
    make_metric_comparison,
    make_slice_comparison,
    make_comparison_result,
    make_production_trace_record,
    make_production_window,
    make_drift_metric,
    make_drift_report,
    make_feedback_event,
    make_health_signal,
    make_scheduled_job_config,
]
