"""GET /review-queue, POST /review-queue/:caseId — the only write endpoint in this slice."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from auditlm_api.auth import Permission, Principal, record_audit, require_permission
from auditlm_api.db import get_db
from auditlm_api.models import AnnotationRow
from auditlm_api.schemas import ReviewAnnotationRequest
from auditlm_core.schemas.entities import HumanAnnotation

router = APIRouter(tags=["review-queue"])


def _to_annotation(row: AnnotationRow) -> HumanAnnotation:
    return HumanAnnotation(
        id=row.id,  # type: ignore[arg-type]
        subject_id=row.subject_id,
        label=row.label,
        reviewer=row.reviewer,
        rubric_version=row.rubric_version,
        confidence=row.confidence,
        created_at=row.created_at,
        metadata=row.extra_metadata,
    )


@router.get(
    "/review-queue",
    response_model=list[HumanAnnotation],
    dependencies=[Depends(require_permission(Permission.READ))],
)
def list_review_queue(db: Annotated[Session, Depends(get_db)]) -> list[HumanAnnotation]:
    rows = db.execute(select(AnnotationRow).order_by(AnnotationRow.created_at)).scalars().all()
    return [_to_annotation(r) for r in rows]


@router.post("/review-queue/{case_id}", response_model=HumanAnnotation)
def submit_annotation(
    case_id: str,
    body: ReviewAnnotationRequest,
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[Principal, Depends(require_permission(Permission.WRITE))],
) -> HumanAnnotation:
    row = db.execute(
        select(AnnotationRow)
        .where(AnnotationRow.subject_id == case_id)
        .order_by(AnnotationRow.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Pending review for case {case_id} not found",
        )
    row.label = body.label
    row.reviewer = body.reviewer
    row.confidence = body.confidence
    row.created_at = datetime.now(UTC)
    db.flush()
    record_audit(db, principal=principal, action="review_submit", resource_id=case_id)
    return _to_annotation(row)


__all__ = ["router"]
