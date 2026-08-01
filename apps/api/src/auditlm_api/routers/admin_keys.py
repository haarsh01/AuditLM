"""``GET/POST /admin/keys``, ``DELETE /admin/keys/:id`` (Phase 6D, ADR 0014) — admin-only API-key
lifecycle management. The raw key is returned exactly once, at issue time; every other response
(list, and the row itself at rest) carries only ``key_prefix``, never the key or its hash."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from auditlm_api.auth import Permission, Principal, issue_key, record_audit, require_permission
from auditlm_api.db import get_db
from auditlm_api.models import ApiKeyRow
from auditlm_api.schemas import ApiKeyCreated, ApiKeyCreateRequest, ApiKeySummary

router = APIRouter(
    prefix="/admin/keys",
    tags=["admin"],
    dependencies=[Depends(require_permission(Permission.ADMIN))],
)


def _to_summary(row: ApiKeyRow) -> ApiKeySummary:
    return ApiKeySummary(
        id=row.id,
        name=row.name,
        role=row.role,  # type: ignore[arg-type]
        key_prefix=row.key_prefix,
        created_at=row.created_at,
        revoked_at=row.revoked_at,
    )


@router.get("", response_model=list[ApiKeySummary])
def list_keys(db: Annotated[Session, Depends(get_db)]) -> list[ApiKeySummary]:
    rows = db.execute(select(ApiKeyRow).order_by(ApiKeyRow.created_at)).scalars().all()
    return [_to_summary(r) for r in rows]


@router.post("", response_model=ApiKeyCreated, status_code=status.HTTP_201_CREATED)
def create_key(
    body: ApiKeyCreateRequest,
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[Principal, Depends(require_permission(Permission.ADMIN))],
) -> ApiKeyCreated:
    issued = issue_key()
    row = ApiKeyRow(
        id=issued.id,
        name=body.name,
        role=body.role.value,
        key_hash=issued.key_hash,
        key_salt=issued.salt,
        key_prefix=issued.prefix,
        created_at=datetime.now(UTC),
        revoked_at=None,
    )
    db.add(row)
    record_audit(db, principal=principal, action="key_issue", resource_id=row.id)
    db.flush()
    return ApiKeyCreated(
        id=row.id,
        name=row.name,
        role=body.role,
        key_prefix=row.key_prefix,
        created_at=row.created_at,
        api_key=issued.raw_key,
    )


@router.delete("/{key_id}", response_model=ApiKeySummary)
def revoke_key(
    key_id: str,
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[Principal, Depends(require_permission(Permission.ADMIN))],
) -> ApiKeySummary:
    row = db.get(ApiKeyRow, key_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Key {key_id} not found")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        record_audit(db, principal=principal, action="key_revoke", resource_id=key_id)
        db.flush()
    return _to_summary(row)


__all__ = ["router"]
