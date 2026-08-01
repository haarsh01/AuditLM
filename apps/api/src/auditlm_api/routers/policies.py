"""GET /policies, GET /policies/:id — reuses the ``Policy`` entity schema verbatim."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from auditlm_api.auth import Permission, require_permission
from auditlm_api.db import get_db
from auditlm_api.models import PolicyRow
from auditlm_core.schemas.entities import Policy

router = APIRouter(tags=["policies"], dependencies=[Depends(require_permission(Permission.READ))])


def _to_policy(row: PolicyRow) -> Policy:
    return Policy(
        id=row.id,  # type: ignore[arg-type]
        project_id=row.project_id,  # type: ignore[arg-type]
        name=row.name,
        version=row.version,
        spec=row.spec,
        created_at=row.created_at,
        metadata=row.extra_metadata,
    )


@router.get("/policies", response_model=list[Policy])
def list_policies(db: Annotated[Session, Depends(get_db)]) -> list[Policy]:
    rows = db.execute(select(PolicyRow)).scalars().all()
    return [_to_policy(r) for r in rows]


@router.get("/policies/{policy_id}", response_model=Policy)
def get_policy(policy_id: str, db: Annotated[Session, Depends(get_db)]) -> Policy:
    row = db.get(PolicyRow, policy_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Policy {policy_id} not found"
        )
    return _to_policy(row)


__all__ = ["router"]
