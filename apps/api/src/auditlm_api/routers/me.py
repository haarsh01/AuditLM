"""``GET /me`` (Phase 6D, ADR 0014) — resolves the caller's own bearer token to its principal
identity and role, so the frontend can gate actions without duplicating role logic client-side."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from auditlm_api.auth import Permission, Principal, require_permission
from auditlm_api.schemas import PrincipalView

router = APIRouter(tags=["me"])


@router.get("/me", response_model=PrincipalView)
def get_me(
    principal: Annotated[Principal, Depends(require_permission(Permission.READ))],
) -> PrincipalView:
    return PrincipalView(id=principal.id, name=principal.name, role=principal.role)


__all__ = ["router"]
