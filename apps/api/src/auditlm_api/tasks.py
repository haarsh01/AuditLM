"""The service-mode run-execution task (ADR 0013 §4a): composes the same ``run_suite``,
``evaluate_gate``, ``build_report_document``, and ``ingest_report`` the CLI's ``auditlm run``
command already composes — nothing here reimplements evaluation, gating, or persistence. The only
new logic is server-side triggering itself: resolving a request against the suite registry,
validating the target URL (SSRF, ADR 0013 §7), and tracking status on ``RunRequestRow`` since the
real ``run_id`` doesn't exist until ``run_suite`` returns.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from sqlalchemy.orm import Session

from auditlm_api.celery_app import celery_app
from auditlm_api.db import get_session_factory
from auditlm_api.ingest import ingest_report
from auditlm_api.models import RedTeamRequestRow, RunRequestRow
from auditlm_api.settings import get_settings
from auditlm_api.ssrf import SsrfValidationError, validate_target_url
from auditlm_api.suites_registry import UnknownSuiteError, get_registered_suite
from auditlm_core.policy.gate import evaluate_gate
from auditlm_core.providers.errors import ProviderError
from auditlm_core.runner.config import EvaluatorConfig, LocalSuiteConfig
from auditlm_core.runner.local import run_suite
from auditlm_core.runner.manifest import hash_bytes
from auditlm_core.schemas.entities import Policy
from auditlm_core.schemas.enums import RunStatus
from auditlm_core.schemas.ids import PolicyId, ProjectId
from auditlm_core.targets.http_target import HTTPTarget
from auditlm_evaluators.registry import UnknownEvaluatorError, build_provider, get_evaluator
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


__all__ = ["execute_run_task", "execute_redteam_task"]
