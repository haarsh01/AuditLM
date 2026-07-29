"""Synchronous local run engine (blueprint §12.2 Run orchestrator; Phase 1 core slice).

Executes every case in a suite against a target, runs each configured evaluator, and assembles an
``EvalRun``. ``EvalRun`` has no dedicated case-list field yet (that is Phase 6 registry scope), so
per-case evidence (target status + evaluator results) is recorded under
``EvalRun.metadata["cases"]`` and the run manifest under ``EvalRun.metadata["manifest"]`` — this
is the Phase 1 convention the reporting layer (``auditlm_reporting``) reads.

Per ADR 0006, case entries never carry raw case input/output content — only ids, tags, risk
level, target status, and evaluator verdicts (whose ``rationale``/``value`` fields are themselves
generic, never echoing compared values).

Phase 4 adds one more, symmetric conversion: exactly like a ``Score`` is built here from every
``EvaluationResult`` (evaluators can't know their own ``run_id``/``case_execution_id``/``id`` at
``evaluate()`` time), an ``EvaluationResult.metadata["findings"]`` list — raw dicts with
``severity``/``title``/``description``/``evidence_refs``/``tags``/``metadata`` keys, the shape
``auditlm_evaluators.agent`` emits for authorization and provenance violations — becomes real
``Finding`` records here and is recorded under ``EvalRun.metadata["findings"]``. This replaces
Phase 3's metadata-only pattern (``RagFaithfulnessEvaluator`` never had first-class Findings) with
first-class records, without changing ``EvaluationResult`` or the ``Evaluator`` protocol.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from auditlm_core.datasets.loader import load_testcases
from auditlm_core.runner.config import LocalSuiteConfig
from auditlm_core.runner.manifest import build_manifest
from auditlm_core.schemas.entities import CaseExecution, EvalRun, Finding, Score, TestCase
from auditlm_core.schemas.enums import EvaluationStatus, RiskLevel, RunStatus, ScoreType
from auditlm_core.schemas.execution import Evaluator, RunContext, TargetAdapter, TargetResult
from auditlm_core.schemas.ids import (
    ApplicationVersionId,
    CaseExecutionId,
    EvaluationSuiteId,
    FindingId,
    ProjectId,
    RunId,
    ScoreId,
)
from auditlm_core.schemas.result import EvaluationResult


@dataclass
class _CaseOutcome:
    case_execution: CaseExecution
    target_result: TargetResult
    results: list[EvaluationResult]
    scores: list[Score]
    findings: list[Finding]


def _findings_from_result(
    result: EvaluationResult,
    *,
    run_id: RunId,
    case_execution_id: CaseExecutionId,
    created_at: datetime,
) -> list[Finding]:
    findings: list[Finding] = []
    for raw in result.metadata.get("findings", []):
        findings.append(
            Finding(
                id=FindingId(f"finding_{uuid4().hex[:12]}"),
                run_id=run_id,
                case_execution_id=case_execution_id,
                evaluator_id=result.evaluator_id,
                severity=RiskLevel(raw["severity"]),
                title=raw["title"],
                description=raw["description"],
                evidence_refs=raw.get("evidence_refs", []),
                tags=raw.get("tags", []),
                created_at=created_at,
                metadata=raw.get("metadata", {}),
            )
        )
    return findings


def _score_type_for_value(value: bool | int | float | str | None) -> ScoreType:
    if isinstance(value, bool):
        return ScoreType.BOOLEAN
    if isinstance(value, float):
        return ScoreType.CONTINUOUS
    if isinstance(value, int):
        return ScoreType.INTEGER
    return ScoreType.CATEGORICAL


def _invoke_with_timeout(
    target: TargetAdapter, case: TestCase, context: RunContext, timeout_seconds: float
) -> TargetResult:
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(target.invoke, case, context)
        try:
            return future.result(timeout=timeout_seconds)
        except FutureTimeoutError:
            return TargetResult(
                case_id=case.id,
                status=EvaluationStatus.ERROR,
                output={},
                error_message=f"Target invocation exceeded {timeout_seconds}s timeout",
                latency_ms=(time.monotonic() - start) * 1000,
            )
        except Exception as exc:  # noqa: BLE001 - target adapters wrap arbitrary user code
            return TargetResult(
                case_id=case.id,
                status=EvaluationStatus.ERROR,
                output={},
                error_message=str(exc),
                latency_ms=(time.monotonic() - start) * 1000,
            )


def _run_one_case(
    *,
    case: TestCase,
    run_id: RunId,
    suite_id: EvaluationSuiteId,
    target: TargetAdapter,
    evaluators: Sequence[Evaluator],
    timeout_seconds: float,
) -> _CaseOutcome:
    started_at = datetime.now(UTC)
    context = RunContext(
        run_id=run_id, suite_id=suite_id, case_id=case.id, timeout_seconds=timeout_seconds
    )
    target_result = _invoke_with_timeout(target, case, context, timeout_seconds)
    completed_at = datetime.now(UTC)

    case_execution = CaseExecution(
        id=CaseExecutionId(f"caseexec_{uuid4().hex[:12]}"),
        run_id=run_id,
        case_id=case.id,
        repetition=0,
        trace_id=None,
        status=target_result.status,
        started_at=started_at,
        completed_at=completed_at,
        metadata={},
    )

    results: list[EvaluationResult] = []
    scores: list[Score] = []
    findings: list[Finding] = []
    if target_result.status == EvaluationStatus.SUCCESS:
        for evaluator in evaluators:
            result = evaluator.evaluate(case, target_result)
            results.append(result)
            scores.append(
                Score(
                    id=ScoreId(f"score_{uuid4().hex[:12]}"),
                    run_id=run_id,
                    case_execution_id=case_execution.id,
                    evaluator_id=result.evaluator_id,
                    evaluator_version=result.evaluator_version,
                    score_type=_score_type_for_value(result.value),
                    value=result.value,
                    normalized_score=result.normalized_score,
                    label=result.label,
                    confidence=result.confidence,
                    evidence_refs=result.evidence_refs,
                    created_at=completed_at,
                    metadata=result.metadata,
                )
            )
            findings.extend(
                _findings_from_result(
                    result,
                    run_id=run_id,
                    case_execution_id=case_execution.id,
                    created_at=completed_at,
                )
            )

    return _CaseOutcome(
        case_execution=case_execution,
        target_result=target_result,
        results=results,
        scores=scores,
        findings=findings,
    )


def _overall_status(statuses: Sequence[EvaluationStatus]) -> RunStatus:
    if not statuses:
        return RunStatus.SUCCEEDED
    if all(s == EvaluationStatus.SUCCESS for s in statuses):
        return RunStatus.SUCCEEDED
    if any(s == EvaluationStatus.SUCCESS for s in statuses):
        return RunStatus.PARTIAL
    return RunStatus.FAILED


def run_suite(
    suite: LocalSuiteConfig,
    target: TargetAdapter,
    evaluators: Sequence[Evaluator],
    *,
    output_dir: str | Path,
    config_sha256: str,
) -> EvalRun:
    """Execute every case in ``suite`` against ``target``, grade with ``evaluators``.

    ``status`` on the returned ``EvalRun`` reflects run *health* (did every case's target
    invocation complete without error/timeout), not evaluation *verdict* — a case whose evaluators
    all report failure still counts as a successfully executed case. Verdict is the policy gate's
    job (``auditlm_core.policy.gate.evaluate_gate``).
    """
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    cases = load_testcases(suite.dataset_path)

    run_id = RunId(f"run_{uuid4().hex[:12]}")
    suite_id = EvaluationSuiteId(suite.name)

    started_at = datetime.now(UTC)
    outcomes = [
        _run_one_case(
            case=case,
            run_id=run_id,
            suite_id=suite_id,
            target=target,
            evaluators=evaluators,
            timeout_seconds=suite.timeout_seconds,
        )
        for case in cases
    ]
    completed_at = datetime.now(UTC)

    overall_status = _overall_status([o.case_execution.status for o in outcomes])

    manifest = build_manifest(
        dataset_path=suite.dataset_path,
        config_sha256=config_sha256,
        evaluator_ids=[f"{e.metadata.id}@{e.metadata.version}" for e in evaluators],
        target_ref=suite.target_ref,
        case_count=len(cases),
        started_at=started_at.isoformat(),
        completed_at=completed_at.isoformat(),
    )

    cases_report: list[dict[str, Any]] = [
        {
            "case_id": str(case.id),
            "risk_level": case.risk_level.value,
            "tags": case.tags,
            "target_status": outcome.target_result.status.value,
            "target_error": outcome.target_result.error_message,
            "results": [r.model_dump(mode="json") for r in outcome.results],
        }
        for case, outcome in zip(cases, outcomes, strict=True)
    ]
    findings_report: list[dict[str, Any]] = [
        finding.model_dump(mode="json") for outcome in outcomes for finding in outcome.findings
    ]

    return EvalRun(
        id=run_id,
        project_id=ProjectId(suite.project_id),
        suite_id=suite_id,
        application_version_id=ApplicationVersionId("local-callable"),
        status=overall_status,
        started_at=started_at,
        completed_at=completed_at,
        metadata={
            "suite_name": suite.name,
            "dataset_path": suite.dataset_path,
            "case_count": len(cases),
            "manifest": asdict(manifest),
            "cases": cases_report,
            "findings": findings_report,
        },
    )


__all__ = ["run_suite"]
