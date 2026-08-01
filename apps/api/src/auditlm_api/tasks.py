"""The service-mode run-execution task (ADR 0013 §4a): composes the same ``run_suite``,
``evaluate_gate``, ``build_report_document``, and ``ingest_report`` the CLI's ``auditlm run``
command already composes — nothing here reimplements evaluation, gating, or persistence. The only
new logic is server-side triggering itself: resolving a request against the suite registry,
validating the target URL (SSRF, ADR 0013 §7), and tracking status on ``RunRequestRow`` since the
real ``run_id`` doesn't exist until ``run_suite`` returns.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from auditlm_api.alerting import send_alert, should_alert
from auditlm_api.celery_app import celery_app
from auditlm_api.db import get_session_factory
from auditlm_api.ingest import ingest_annotation, ingest_report
from auditlm_api.models import (
    AnnotationRow,
    DriftReportRow,
    HealthSignalRow,
    ProductionTraceRow,
    RedTeamRequestRow,
    RunRequestRow,
    RunRow,
    ScheduledJobRow,
)
from auditlm_api.settings import get_settings
from auditlm_api.ssrf import SsrfValidationError, validate_target_url
from auditlm_api.suites_registry import (
    ONLINE_EVAL_EVALUATORS,
    UnknownSuiteError,
    get_registered_suite,
)
from auditlm_core.compare import metric_series
from auditlm_core.policy.gate import evaluate_gate
from auditlm_core.providers.errors import ProviderError
from auditlm_core.runner.config import EvaluatorConfig, LocalSuiteConfig
from auditlm_core.runner.local import run_suite
from auditlm_core.runner.manifest import hash_bytes
from auditlm_core.schemas.entities import HumanAnnotation, Policy, TestCase
from auditlm_core.schemas.enums import RiskLevel, RunStatus
from auditlm_core.schemas.ids import PolicyId, ProjectId
from auditlm_core.schemas.monitoring import (
    ProductionTraceRecord,
    ProductionWindow,
    ScheduledJobKind,
)
from auditlm_core.schemas.result import EvaluationResult
from auditlm_core.targets.http_target import HTTPTarget
from auditlm_evaluators.registry import UnknownEvaluatorError, build_provider, get_evaluator
from auditlm_monitor.capture import (
    append_to_corpus,
    build_candidate_case,
    build_review_annotation,
    is_flagged,
    promote_approved,
)
from auditlm_monitor.drift import compute_drift_report
from auditlm_monitor.health import compute_health_signal
from auditlm_monitor.online_eval import (
    build_case_from_record,
    run_online_eval,
    sample_trace_records,
)
from auditlm_monitor.rates import failure_rate, injection_rate
from auditlm_redteam.runner import RedTeamRunConfig, run_redteam
from auditlm_redteam.schemas import OwaspFramework
from auditlm_redteam.targets import UnknownTargetError, get_registered_target
from auditlm_reporting.json_report import build_report_document

logger = logging.getLogger(__name__)


def _default_policy(project_id: str) -> Policy:
    """Mirrors ``auditlm_cli.main._default_policy`` — guards-only, no DSL rules. Service-mode
    triggers have no operator-supplied policy path (that would reintroduce arbitrary file access
    from a request); a future phase can let a registered suite name a pre-loaded policy id."""
    return Policy(
        id=PolicyId("policy_service_default"),
        project_id=ProjectId(project_id),
        name="service-default",
        version="1.0.0",
        spec={},
        created_at=datetime.now(UTC),
        metadata={},
    )


def _mark(session: Session, request_id: str, **fields: Any) -> None:
    row = session.get(RunRequestRow, request_id)
    if row is None:
        return
    for key, value in fields.items():
        setattr(row, key, value)
    row.updated_at = datetime.now(UTC)
    session.commit()


@celery_app.task(name="auditlm_api.execute_run")  # type: ignore[untyped-decorator] # celery ships no stubs
def execute_run_task(request_id: str) -> None:
    """Never raises — a failure is recorded on the ``RunRequestRow`` and the worker moves on."""
    session = get_session_factory()()
    try:
        _mark(session, request_id, status=RunStatus.RUNNING.value)
        row = session.get(RunRequestRow, request_id)
        if row is None:
            logger.warning("execute_run_task: unknown request_id %s", request_id)
            return

        try:
            # Defense in depth: re-validate immediately before use (ADR 0013 §7) — narrows, but
            # does not eliminate, the DNS-rebinding TOCTOU gap versus the POST /runs-time check.
            validate_target_url(row.target_url)
            suite = get_registered_suite(row.suite_key)
        except (SsrfValidationError, UnknownSuiteError) as exc:
            _mark(session, request_id, status=RunStatus.FAILED.value, error=str(exc))
            return

        target = HTTPTarget(
            row.target_url, headers=row.target_headers, timeout_seconds=suite.timeout_seconds
        )
        try:
            evaluators = [get_evaluator(e.id, dict(e.config)) for e in suite.evaluators]
        except Exception as exc:  # noqa: BLE001 - a misconfigured registry entry must not crash the worker
            _mark(
                session,
                request_id,
                status=RunStatus.FAILED.value,
                error=f"evaluator setup failed: {exc}",
            )
            return

        config = LocalSuiteConfig(
            name=suite.key,
            dataset_path=suite.dataset_path,
            target_ref=row.target_url,
            target_type="http",
            evaluators=[EvaluatorConfig(id=e.id, config=e.config) for e in suite.evaluators],
            project_id=suite.project_id,
            timeout_seconds=suite.timeout_seconds,
        )

        with TemporaryDirectory(prefix="auditlm-service-run-") as tmp:
            try:
                eval_run = run_suite(
                    config,
                    target,
                    evaluators,
                    output_dir=Path(tmp),
                    config_sha256=hash_bytes(config.model_dump_json().encode("utf-8")),
                )
            except Exception as exc:  # noqa: BLE001 - a run failure must never crash the worker
                logger.exception("service-mode run failed for request %s", request_id)
                _mark(
                    session, request_id, status=RunStatus.FAILED.value, error=f"run failed: {exc}"
                )
                return

            policy = _default_policy(suite.project_id)
            gate = evaluate_gate(eval_run, policy, comparison=None)
            document = build_report_document(eval_run, gate, None)

        try:
            ingest_report(session, document)
            session.commit()
        except Exception as exc:  # noqa: BLE001 - ingest failure must still resolve the request
            logger.exception("ingest failed for request %s", request_id)
            session.rollback()
            _mark(session, request_id, status=RunStatus.FAILED.value, error=f"ingest failed: {exc}")
            return

        _mark(
            session,
            request_id,
            status=RunStatus.SUCCEEDED.value,
            run_id=eval_run.id,
        )
    finally:
        session.close()


def _mark_redteam(session: Session, request_id: str, **fields: Any) -> None:
    row = session.get(RedTeamRequestRow, request_id)
    if row is None:
        return
    for key, value in fields.items():
        setattr(row, key, value)
    row.updated_at = datetime.now(UTC)
    session.commit()


@celery_app.task(name="auditlm_api.execute_redteam")  # type: ignore[untyped-decorator]
def execute_redteam_task(request_id: str) -> None:
    """Service-mode red-team trigger (Phase 7, ADR 0015) — composes ``run_redteam`` exactly like
    ``execute_run_task`` composes ``run_suite``; nothing here reimplements attack generation,
    confirmation, or regression capture. Never raises — a failure is recorded on the
    ``RedTeamRequestRow`` and the worker moves on."""
    session = get_session_factory()()
    try:
        _mark_redteam(session, request_id, status=RunStatus.RUNNING.value)
        row = session.get(RedTeamRequestRow, request_id)
        if row is None:
            logger.warning("execute_redteam_task: unknown request_id %s", request_id)
            return

        try:
            # Re-validate the allowlist at execution time too (defense in depth, same posture as
            # execute_run_task's SSRF re-check) — a target key is never resolved to an arbitrary
            # endpoint/module reference from request data.
            get_registered_target(row.target_key)
        except UnknownTargetError as exc:
            _mark_redteam(session, request_id, status=RunStatus.FAILED.value, error=str(exc))
            return

        try:
            attacker_provider = build_provider(row.provider)
        except (UnknownEvaluatorError, ProviderError) as exc:
            _mark_redteam(
                session,
                request_id,
                status=RunStatus.FAILED.value,
                error=f"attacker provider setup failed: {exc}",
            )
            return

        settings = get_settings()
        config = RedTeamRunConfig(
            target_key=row.target_key,
            framework=OwaspFramework(row.framework),
            attacker_provider=attacker_provider,
            attacker_model=row.model,
            regression_suite_path=settings.redteam_regression_suite_path,
            output_dir=settings.redteam_output_dir,
        )

        try:
            outcome = run_redteam(config)
        except Exception as exc:  # noqa: BLE001 - a red-team run failure must never crash the worker
            logger.exception("service-mode red-team run failed for request %s", request_id)
            _mark_redteam(
                session, request_id, status=RunStatus.FAILED.value, error=f"run failed: {exc}"
            )
            return

        _mark_redteam(
            session,
            request_id,
            status=RunStatus.SUCCEEDED.value,
            report=outcome.report.model_dump(mode="json"),
            gate_decision=outcome.regression_gate.decision.value
            if outcome.regression_gate
            else None,
            new_regression_cases=outcome.new_regression_cases,
        )
    finally:
        session.close()


def _resolve_content(
    record: ProductionTraceRecord, *, capture_enabled: bool
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Resolves ``record.input_ref``/``output_ref`` (set only when ``monitor.py`` captured
    something at ingest time) into plain dicts an evaluator can grade. Empty dicts when capture is
    disabled, or nothing was captured for this trace — a reference-free judge then correctly grades
    "nothing to go on" rather than the caller special-casing it (mirrors
    ``online_eval.build_case_from_record``'s own documented behavior)."""
    if not capture_enabled:
        return {}, {}
    from auditlm_api.storage import get_artifact_store

    store = get_artifact_store()
    input_content: dict[str, Any] = {}
    output_content: dict[str, Any] = {}
    if record.input_ref is not None:
        try:
            input_content = json.loads(store.get(record.input_ref))
        except (ValueError, OSError):
            logger.warning("could not resolve input_ref for production trace %s", record.id)
    if record.output_ref is not None:
        try:
            output_content = json.loads(store.get(record.output_ref))
        except (ValueError, OSError):
            logger.warning("could not resolve output_ref for production trace %s", record.id)
    return input_content, output_content


def _promote_approved_captures(session: Session, pending_path: Path, corpus_path: Path) -> int:
    """Sweeps the pending-capture file for candidates whose matching ``HumanAnnotation`` (the
    same review queue Phase 2 established, ``AnnotationRow``) has been approved, and promotes
    them (§5d). A still-pending or rejected annotation promotes nothing."""
    if not pending_path.exists():
        return 0
    pending_cases: dict[str, TestCase] = {}
    for line in pending_path.read_text().splitlines():
        if line.strip():
            case = TestCase.model_validate(json.loads(line))
            pending_cases[str(case.id)] = case
    if not pending_cases:
        return 0

    approved_rows = (
        session.execute(
            select(AnnotationRow)
            .where(AnnotationRow.subject_id.in_(pending_cases))
            .where(AnnotationRow.label == "approve")
        )
        .scalars()
        .all()
    )
    promoted = 0
    for row in approved_rows:
        case = pending_cases[row.subject_id]
        annotation = HumanAnnotation(
            id=row.id,  # type: ignore[arg-type]
            subject_id=row.subject_id,
            label=row.label,
            reviewer=row.reviewer,
            rubric_version=row.rubric_version,
            confidence=row.confidence,
            created_at=row.created_at,
            metadata=row.extra_metadata,
        )
        if promote_approved(annotation=annotation, case=case, corpus_path=corpus_path):
            promoted += 1
    return promoted


def _default_health_policy(project_id: str) -> Policy:
    """Guards-only default plus one health/drift rule at BLOCK severity — mirrors
    ``_default_policy`` (service-mode triggers have no operator-supplied policy path), extended
    with the one Phase 8 DSL rule so a drifted metric actually surfaces in the health signal by
    default. A future slice can let a registered project name a pre-loaded policy id instead."""
    policy = _default_policy(project_id)
    return policy.model_copy(
        update={"spec": {"healthDriftRules": [{"id": "default", "metric": "any"}]}}
    )


@celery_app.task(name="auditlm_api.execute_monitor_cycle")  # type: ignore[untyped-decorator]
def execute_monitor_cycle_task(project_id: str = "default", seed: int | None = None) -> None:
    """The production feedback loop's periodic cycle (§5b-§5f): samples newly-ingested traces,
    runs online evaluation via the unmodified ``run_suite``, ingests the window run as an ordinary
    report (so it appears in ``GET /runs`` like any other run), computes drift against the prior
    cycle's window, captures flagged cases to the existing review queue, promotes approved
    captures, computes and persists a ``HealthSignal``, and alerts on breach. Never raises — a
    failure here must not break the Celery beat schedule; it logs and returns.
    """
    session = get_session_factory()()
    try:
        settings = get_settings()
        window = ProductionWindow(
            project_id=project_id,
            window_days=settings.production_window_days,
            min_samples=settings.production_min_samples,
            sample_fraction=settings.production_sample_fraction,
        )
        now = datetime.now(UTC)
        window_start = now - timedelta(days=window.window_days)

        candidate_rows = (
            session.execute(
                select(ProductionTraceRow)
                .where(ProductionTraceRow.project_id == project_id)
                .where(ProductionTraceRow.sampled_for_eval.is_(False))
                .where(ProductionTraceRow.ingested_at >= window_start)
            )
            .scalars()
            .all()
        )
        if len(candidate_rows) < window.min_samples:
            logger.info(
                "monitor cycle (%s): only %d trace(s) available (need %d) — skipping",
                project_id,
                len(candidate_rows),
                window.min_samples,
            )
            return

        records = [ProductionTraceRecord.model_validate(r.data) for r in candidate_rows]
        rows_by_id = {r.id: r for r in candidate_rows}
        resolved_seed = seed if seed is not None else int(now.timestamp())
        sampled = sample_trace_records(records, fraction=window.sample_fraction, seed=resolved_seed)

        cases: list[TestCase] = []
        results = []
        for record in sampled:
            input_content, output_content = _resolve_content(
                record, capture_enabled=settings.content_capture_enabled
            )
            case, result = build_case_from_record(
                record, input_content=input_content, output_content=output_content
            )
            cases.append(case)
            results.append(result)
            rows_by_id[record.id].sampled_for_eval = True

        try:
            evaluators = [get_evaluator(e.id, dict(e.config)) for e in ONLINE_EVAL_EVALUATORS]
        except Exception:  # noqa: BLE001 - a misconfigured registry entry must not crash the worker
            logger.exception("monitor cycle (%s): evaluator setup failed", project_id)
            return

        output_dir = Path(settings.production_output_dir) / project_id
        try:
            window_run = run_online_eval(
                cases, results, evaluators, output_dir=output_dir, project_id=project_id
            )
        except Exception:  # noqa: BLE001 - an online-eval failure must never crash the worker
            logger.exception("monitor cycle (%s): online evaluation failed", project_id)
            return

        policy = _default_policy(project_id)
        gate = evaluate_gate(window_run, policy, comparison=None)
        document = build_report_document(window_run, gate, None)
        ingest_report(session, document)
        session.commit()

        # §5d: capture any flagged case into the existing review queue.
        pending_path = output_dir / "pending_review.jsonl"
        for case, case_report in zip(cases, window_run.metadata["cases"], strict=True):
            for raw_result in case_report["results"]:
                eval_result = EvaluationResult.model_validate(raw_result)
                if not is_flagged(eval_result):
                    continue
                candidate = build_candidate_case(
                    trace_id=str(case.metadata.get("trace_id", "")),
                    input_content=case.input,
                    tags=case.tags,
                    risk_level=RiskLevel.MEDIUM,
                    flagged_by=eval_result.evaluator_id,
                    result=eval_result,
                )
                if append_to_corpus(pending_path, [candidate]):
                    annotation = build_review_annotation(candidate)
                    ingest_annotation(session, annotation)
        session.commit()

        corpus_path = Path(settings.production_corpus_path)
        promoted = _promote_approved_captures(session, pending_path, corpus_path)
        if promoted:
            logger.info(
                "monitor cycle (%s): promoted %d case(s) to the corpus", project_id, promoted
            )

        # §5c: drift against the most recent prior online-eval window for this project.
        prior_row = (
            session.execute(
                select(RunRow)
                .where(RunRow.project_id == project_id)
                .where(RunRow.suite_id == "production-online-eval")
                .where(RunRow.id != window_run.id)
                .order_by(RunRow.started_at.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        drift_report = None
        if prior_row is not None:
            baseline_cases = prior_row.report.get("cases", [])
            baseline_findings = prior_row.report.get("findings", [])
            current_cases = window_run.metadata["cases"]
            current_findings = window_run.metadata["findings"]
            metric_ids = sorted({e.id for e in ONLINE_EVAL_EVALUATORS})
            baseline_metrics = {m: metric_series(baseline_cases, m) for m in metric_ids}
            current_metrics = {m: metric_series(current_cases, m) for m in metric_ids}
            drift_report = compute_drift_report(
                project_id=project_id,
                baseline_window=(
                    prior_row.started_at,
                    prior_row.completed_at or prior_row.started_at,
                ),
                current_window=(
                    window_run.started_at,
                    window_run.completed_at or window_run.started_at,
                ),
                baseline_metrics=baseline_metrics,
                current_metrics=current_metrics,
                baseline_failure_rate=failure_rate(baseline_cases),
                current_failure_rate=failure_rate(current_cases),
                baseline_injection_rate=injection_rate(baseline_cases, baseline_findings),
                current_injection_rate=injection_rate(current_cases, current_findings),
                ks_alpha=settings.production_ks_alpha,
            )
            session.add(
                DriftReportRow(
                    id=drift_report.id,
                    project_id=project_id,
                    generated_at=drift_report.generated_at,
                    data=drift_report.model_dump(mode="json"),
                )
            )
        else:
            logger.info(
                "monitor cycle (%s): no prior window to compare against — first cycle", project_id
            )

        # §5f: the continuous health/rollback signal, reusing evaluate_gate via
        # compute_health_signal.
        health_policy = _default_health_policy(project_id)
        signal = compute_health_signal(
            window_run,
            health_policy,
            project_id=project_id,
            window_start=window_run.started_at,
            window_end=window_run.completed_at or window_run.started_at,
            drift=drift_report,
        )
        session.add(
            HealthSignalRow(
                id=signal.id,
                project_id=project_id,
                status=signal.status.value,
                evaluated_at=signal.evaluated_at,
                drift_report_id=signal.drift_report_id,
                data=signal.model_dump(mode="json"),
            )
        )
        session.commit()

        if should_alert(signal):
            send_alert(signal)
    except Exception:  # noqa: BLE001 - the beat schedule must survive any cycle failure
        logger.exception("monitor cycle (%s) failed", project_id)
        session.rollback()
    finally:
        session.close()


def _dispatch_scheduled_job(session: Session, row: ScheduledJobRow) -> None:
    """Dispatches one due ``ScheduledJobRow`` by composing the *existing* trigger machinery —
    never reimplementing run/red-team execution: ``kind="eval_suite"``/``"redteam"`` create the
    same ``RunRequestRow``/``RedTeamRequestRow`` a request-triggered run would and enqueue the
    exact same ``execute_run_task``/``execute_redteam_task``; ``kind="monitor_cycle"`` enqueues
    ``execute_monitor_cycle_task`` directly."""
    now = datetime.now(UTC)
    if row.kind == ScheduledJobKind.EVAL_SUITE.value:
        request_id = f"reqrun_{uuid4().hex[:12]}"
        session.add(
            RunRequestRow(
                id=request_id,
                client_request_id=f"scheduled:{row.id}:{now.isoformat()}",
                status=RunStatus.PENDING.value,
                suite_key=row.target_key,
                target_url=row.target_url,
                target_headers={},
                requested_by=f"scheduled:{row.id}",
                run_id=None,
                error=None,
                created_at=now,
                updated_at=now,
            )
        )
        session.commit()
        execute_run_task.delay(request_id)
    elif row.kind == ScheduledJobKind.REDTEAM.value:
        request_id = f"reqredteam_{uuid4().hex[:12]}"
        session.add(
            RedTeamRequestRow(
                id=request_id,
                client_request_id=f"scheduled:{row.id}:{now.isoformat()}",
                status=RunStatus.PENDING.value,
                target_key=row.target_key,
                framework=OwaspFramework.LLM_TOP10.value,
                provider="fake",
                model="claude-sonnet-5",
                requested_by=f"scheduled:{row.id}",
                report=None,
                gate_decision=None,
                new_regression_cases=None,
                error=None,
                created_at=now,
                updated_at=now,
            )
        )
        session.commit()
        execute_redteam_task.delay(request_id)
    elif row.kind == ScheduledJobKind.MONITOR_CYCLE.value:
        execute_monitor_cycle_task.delay(row.project_id)


@celery_app.task(name="auditlm_api.run_due_scheduled_jobs")  # type: ignore[untyped-decorator]
def run_due_scheduled_jobs_task() -> None:
    """Celery-beat-scheduled dispatcher (§5g, fired on a short, fixed cadence — see
    ``celery_app.py``'s ``beat_schedule``): finds enabled ``ScheduledJobRow``s whose cadence has
    elapsed and dispatches each. Never raises — one job's dispatch failure must not stop the
    others from running."""
    session = get_session_factory()()
    try:
        now = datetime.now(UTC)
        rows = (
            session.execute(select(ScheduledJobRow).where(ScheduledJobRow.enabled.is_(True)))
            .scalars()
            .all()
        )
        for row in rows:
            due = (
                row.last_run_at is None
                or (now - row.last_run_at).total_seconds() >= row.cadence_seconds
            )
            if not due:
                continue
            try:
                _dispatch_scheduled_job(session, row)
            except Exception:  # noqa: BLE001 - one job's failure must not stop the rest
                logger.exception("scheduled job %s dispatch failed", row.id)
                session.rollback()
                continue
            row.last_run_at = now
            row.updated_at = now
            session.commit()
    finally:
        session.close()


__all__ = [
    "execute_run_task",
    "execute_redteam_task",
    "execute_monitor_cycle_task",
    "run_due_scheduled_jobs_task",
]
