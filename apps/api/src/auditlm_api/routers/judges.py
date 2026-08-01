"""GET /judges/certificates, GET /judges/certificates/:id."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from auditlm_api.auth import Permission, require_permission
from auditlm_api.db import get_db
from auditlm_api.models import CertificateRow
from auditlm_api.schemas import CertificateSummary
from auditlm_core.schemas.judge import JudgeReliabilityCertificate

router = APIRouter(tags=["judges"], dependencies=[Depends(require_permission(Permission.READ))])


@router.get("/judges/certificates", response_model=list[CertificateSummary])
def list_certificates(db: Annotated[Session, Depends(get_db)]) -> list[CertificateSummary]:
    rows = db.execute(select(CertificateRow)).scalars().all()
    return [
        CertificateSummary(id=r.id, certificate=JudgeReliabilityCertificate.model_validate(r.data))
        for r in rows
    ]


@router.get("/judges/certificates/{certificate_id}", response_model=CertificateSummary)
def get_certificate(
    certificate_id: str, db: Annotated[Session, Depends(get_db)]
) -> CertificateSummary:
    row = db.get(CertificateRow, certificate_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Certificate {certificate_id} not found"
        )
    certificate = JudgeReliabilityCertificate.model_validate(row.data)
    return CertificateSummary(id=row.id, certificate=certificate)


__all__ = ["router"]
