"""``POST /redteam`` (trigger a service-mode red-team run) and ``GET /redteam-requests[/:id]``
(status polling) — Phase 7, ADR 0015. Mirrors ``run_requests.py``'s shape exactly: enqueues onto
the 6C worker, never executes anything in the request/response cycle. RBAC-gated to operator/admin
(``Permission.WRITE``) — a viewer can read status but never trigger an attack run.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from auditlm_api.auth import Permission, Principal, record_audit, require_permission
from auditlm_api.db import get_db
from auditlm_api.models import RedTeamRequestRow
from auditlm_api.schemas import RedTeamRequestStatus, RedTeamTriggerRequest
from auditlm_api.tasks import execute_redteam_task
from auditlm_core.schemas.enums import RunStatus
from auditlm_redteam.schemas import RedTeamReport
from auditlm_redteam.targets import UnknownTargetError, get_registered_target

router = APIRouter(tags=["redteam"])


def _to_status(row: RedTeamRequestRow) -> RedTeamRequestStatus:
    return RedTeamRequestStatus(
        request_id=row.id,
        status=row.status,  # type: ignore[arg-type]
        target_key=row.target_key,
        framework=row.framework,  # type: ignore[arg-type]
        report=RedTeamReport.model_validate(row.report) if row.report is not None else None,
        gate_decision=row.gate_decision,
        new_regression_cases=row.new_regression_cases,
        error=row.error,
        requested_by=row.requested_by,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.post("/redteam", response_model=RedTeamRequestStatus, status_code=status.HTTP_202_ACCEPTED)
def trigger_redteam(
    body: RedTeamTriggerRequest,
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[Principal, Depends(require_permission(Permission.WRITE))],
) -> RedTeamRequestStatus:
    # Idempotent enqueue: the same client_request_id returns the existing request rather than
    # enqueueing a duplicate (same convention as POST /runs).
    if body.client_request_id:
        existing = db.execute(
            select(RedTeamRequestRow).where(
                RedTeamRequestRow.client_request_id == body.client_request_id
            )
        ).scalar_one_or_none()
        if existing is not None:
            return _to_status(existing)

    try:
        get_registered_target(body.target_key)
    except UnknownTargetError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    now = datetime.now(UTC)
    request_id = f"reqredteam_{uuid4().hex[:12]}"
    row = RedTeamRequestRow(
        id=request_id,
        client_request_id=body.client_request_id,
        status=RunStatus.PENDING.value,
        target_key=body.target_key,
        framework=body.framework.value,
        provider=body.provider,
        model=body.model,
        requested_by=body.requested_by,
        report=None,
        gate_decision=None,
        new_regression_cases=None,
        error=None,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    record_audit(db, principal=principal, action="redteam_trigger", resource_id=request_id)
    # Commit before enqueueing — the worker reads this row from its own, independent session (see
    # run_requests.py::trigger_run for the identical rationale).
    db.commit()

    execute_redteam_task.delay(request_id)

    db.refresh(row)
    return _to_status(row)


@router.get(
    "/redteam-requests",
    response_model=list[RedTeamRequestStatus],
    dependencies=[Depends(require_permission(Permission.READ))],
)
def list_redteam_requests(
    db: Annotated[Session, Depends(get_db)],
) -> list[RedTeamRequestStatus]:
    rows = (
        db.execute(select(RedTeamRequestRow).order_by(RedTeamRequestRow.created_at.desc()))
        .scalars()
        .all()
    )
    return [_to_status(r) for r in rows]


@router.get(
    "/redteam-requests/{request_id}",
    response_model=RedTeamRequestStatus,
    dependencies=[Depends(require_permission(Permission.READ))],
)
def get_redteam_request(
    request_id: str, db: Annotated[Session, Depends(get_db)]
) -> RedTeamRequestStatus:
    row = db.get(RedTeamRequestRow, request_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Red-team request {request_id} not found"
        )
    return _to_status(row)


__all__ = ["router"]
