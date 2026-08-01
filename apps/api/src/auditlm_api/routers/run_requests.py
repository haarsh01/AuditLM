"""``POST /runs`` (trigger a service-mode run) and ``GET /run-requests[/:id]`` (status polling) —
ADR 0013 §4a. Enqueues onto the worker; never executes anything in the request/response cycle.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from auditlm_api.auth import Permission, Principal, record_audit, require_permission
from auditlm_api.db import get_db
from auditlm_api.models import RunRequestRow
from auditlm_api.schemas import RunRequestStatus, RunTriggerRequest
from auditlm_api.settings import get_settings
from auditlm_api.ssrf import SsrfValidationError, validate_target_url
from auditlm_api.suites_registry import UnknownSuiteError, get_registered_suite
from auditlm_api.tasks import execute_run_task
from auditlm_core.schemas.enums import RunStatus

router = APIRouter(tags=["run-requests"])


def _to_status(row: RunRequestRow) -> RunRequestStatus:
    return RunRequestStatus(
        request_id=row.id,
        status=row.status,  # type: ignore[arg-type]
        suite_key=row.suite_key,
        run_id=row.run_id,
        error=row.error,
        requested_by=row.requested_by,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.post("/runs", response_model=RunRequestStatus, status_code=status.HTTP_202_ACCEPTED)
def trigger_run(
    body: RunTriggerRequest,
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[Principal, Depends(require_permission(Permission.WRITE))],
) -> RunRequestStatus:
    # Idempotent enqueue: the same client_request_id returns the existing request rather than
    # enqueueing a duplicate.
    if body.client_request_id:
        existing = db.execute(
            select(RunRequestRow).where(RunRequestRow.client_request_id == body.client_request_id)
        ).scalar_one_or_none()
        if existing is not None:
            return _to_status(existing)

    try:
        get_registered_suite(body.suite_key)
    except UnknownSuiteError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    try:
        validate_target_url(body.target_url)
    except SsrfValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    settings = get_settings()
    in_flight = (
        db.execute(
            select(RunRequestRow).where(
                RunRequestRow.status.in_([RunStatus.PENDING.value, RunStatus.RUNNING.value])
            )
        )
        .scalars()
        .all()
    )
    if len(in_flight) >= settings.max_queued_run_requests:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"queue is at capacity ({settings.max_queued_run_requests} in-flight requests)",
        )

    now = datetime.now(UTC)
    request_id = f"reqrun_{uuid4().hex[:12]}"
    row = RunRequestRow(
        id=request_id,
        client_request_id=body.client_request_id,
        status=RunStatus.PENDING.value,
        suite_key=body.suite_key,
        target_url=body.target_url,
        target_headers=body.target_headers,
        requested_by=body.requested_by,
        run_id=None,
        error=None,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    record_audit(db, principal=principal, action="run_trigger", resource_id=request_id)
    # Commit (not just flush) before enqueueing: the worker reads this row from its own,
    # independent DB session/transaction — in real deployments a genuinely separate process — so
    # it must never be able to observe this row as "not found" because our own transaction hadn't
    # committed yet. `get_db`'s trailing commit after this handler returns would be too late.
    db.commit()

    execute_run_task.delay(request_id)

    # In eager-test mode the task above already ran to completion and updated this row through a
    # separate DB session; `expire_on_commit=False` means our own in-memory `row` won't reflect
    # that without an explicit refresh. In real (non-eager) async mode this is a no-op — the row
    # is still exactly `pending`, which is the correct response for "just enqueued."
    db.refresh(row)

    return _to_status(row)


@router.get(
    "/run-requests",
    response_model=list[RunRequestStatus],
    dependencies=[Depends(require_permission(Permission.READ))],
)
def list_run_requests(
    db: Annotated[Session, Depends(get_db)],
    request_status: Annotated[
        str | None, Query(alias="status", description="Comma-separated RunStatus values")
    ] = None,
) -> list[RunRequestStatus]:
    stmt = select(RunRequestRow).order_by(RunRequestRow.created_at.desc())
    if request_status:
        wanted = {s.strip() for s in request_status.split(",") if s.strip()}
        stmt = stmt.where(RunRequestRow.status.in_(wanted))
    rows = db.execute(stmt).scalars().all()
    return [_to_status(r) for r in rows]


@router.get(
    "/run-requests/{request_id}",
    response_model=RunRequestStatus,
    dependencies=[Depends(require_permission(Permission.READ))],
)
def get_run_request(request_id: str, db: Annotated[Session, Depends(get_db)]) -> RunRequestStatus:
    row = db.get(RunRequestRow, request_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Run request {request_id} not found"
        )
    return _to_status(row)


__all__ = ["router"]
