"""Per-principal API-key RBAC (Phase 6D, ADR 0014) — replaces the Phase 6B/6C shared bearer token.

Extends the same "one FastAPI dependency guards every route" shape the shared-token model already
used: every endpoint now depends on ``require_permission(<permission>)``, which resolves the bearer
token to a stored ``ApiKeyRow`` (principal + role), then checks the role against the endpoint's
required permission. Deny by default: a missing, malformed, unknown, or revoked key is a 401; a
known, valid key whose role doesn't cover the required permission is a 403. There is no other way
into a guarded route.

Keys are high-entropy (``secrets.token_urlsafe``), stored only as a salted ``hashlib`` hash plus a
short display prefix, and compared with ``hmac.compare_digest``. No bcrypt/argon2/SSO/new
dependency — the entropy of a 256-bit random token, not a slow KDF, is what makes this safe (unlike
a human-chosen password, brute-forcing the hash requires guessing the token itself).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from auditlm_api.db import get_db
from auditlm_api.models import ApiKeyRow, AuditLogRow
from auditlm_api.settings import get_settings

_KEY_PREFIX_TAG = "alm_"
# "alm_" (4) + 8 characters of the random token — enough to make prefix lookups selective without
# meaningfully narrowing the token's remaining entropy.
_KEY_PREFIX_LEN = 12
_BOOTSTRAP_ADMIN_NAME = "bootstrap-admin"


class Role(StrEnum):
    VIEWER = "viewer"
    OPERATOR = "operator"
    ADMIN = "admin"


class Permission(StrEnum):
    READ = "read"
    WRITE = "write"
    ADMIN = "admin"


# Each role is a strict superset of the one below it (viewer < operator < admin), so a rank
# comparison is sufficient — no need for a per-endpoint permission matrix beyond this ordering.
_ROLE_RANK: dict[Role, int] = {Role.VIEWER: 0, Role.OPERATOR: 1, Role.ADMIN: 2}
_PERMISSION_MIN_RANK: dict[Permission, int] = {
    Permission.READ: _ROLE_RANK[Role.VIEWER],
    Permission.WRITE: _ROLE_RANK[Role.OPERATOR],
    Permission.ADMIN: _ROLE_RANK[Role.ADMIN],
}


@dataclass(frozen=True)
class Principal:
    id: str
    name: str
    role: Role


@dataclass(frozen=True)
class IssuedKey:
    id: str
    raw_key: str
    prefix: str
    salt: str
    key_hash: str


def _hash_key(raw_key: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}{raw_key}".encode()).hexdigest()


def issue_key() -> IssuedKey:
    """Generate fresh key material for a new principal. The raw key is returned exactly once —
    callers must show it to the operator and persist only ``salt``/``key_hash``/``prefix``."""
    raw_key = f"{_KEY_PREFIX_TAG}{secrets.token_urlsafe(32)}"
    salt = secrets.token_hex(16)
    return IssuedKey(
        id=f"key_{uuid4().hex[:12]}",
        raw_key=raw_key,
        prefix=raw_key[:_KEY_PREFIX_LEN],
        salt=salt,
        key_hash=_hash_key(raw_key, salt),
    )


def resolve_principal(authorization: str | None, db: Session) -> Principal:
    """Fail closed: missing header, malformed header, unknown key, or revoked key are all a 401 —
    never a fallthrough to an unauthenticated allow."""
    if authorization is None or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="missing or invalid bearer token"
        )
    raw_key = authorization.removeprefix("Bearer ").strip()
    if len(raw_key) < _KEY_PREFIX_LEN:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid or revoked API key"
        )
    prefix = raw_key[:_KEY_PREFIX_LEN]
    candidates = db.execute(select(ApiKeyRow).where(ApiKeyRow.key_prefix == prefix)).scalars().all()
    for row in candidates:
        if row.revoked_at is not None:
            continue
        if hmac.compare_digest(_hash_key(raw_key, row.key_salt), row.key_hash):
            return Principal(id=row.id, name=row.name, role=Role(row.role))
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid or revoked API key"
    )


def require_permission(permission: Permission) -> Callable[..., Principal]:
    """The single dependency every route (existing and new) is guarded by. Resolves the bearer
    token to a ``Principal`` and 403s if that principal's role doesn't cover ``permission``."""

    def _dependency(
        db: Annotated[Session, Depends(get_db)],
        authorization: str | None = Header(default=None),
    ) -> Principal:
        principal = resolve_principal(authorization, db)
        if _ROLE_RANK[principal.role] < _PERMISSION_MIN_RANK[permission]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"role '{principal.role.value}' lacks '{permission.value}' permission",
            )
        return principal

    return _dependency


def ensure_bootstrap_admin(db: Session) -> ApiKeyRow | None:
    """Idempotent first-admin bootstrap (ADR 0014 §4d). Creates exactly one ``bootstrap-admin`` key
    hashed from ``AUDITLM_API_ADMIN_BOOTSTRAP_KEY`` the first time it's called against a database
    that has none yet; a no-op when the env var is unset (no default admin credential ever exists)
    or once a bootstrap-admin row already exists (changing the env var afterward has no effect —
    rotate by revoking that row and re-running with a new value)."""
    bootstrap_key = get_settings().admin_bootstrap_key
    if not bootstrap_key:
        return None
    existing = db.execute(
        select(ApiKeyRow).where(ApiKeyRow.name == _BOOTSTRAP_ADMIN_NAME)
    ).scalar_one_or_none()
    if existing is not None:
        return None
    salt = secrets.token_hex(16)
    row = ApiKeyRow(
        id=f"key_{uuid4().hex[:12]}",
        name=_BOOTSTRAP_ADMIN_NAME,
        role=Role.ADMIN.value,
        key_hash=_hash_key(bootstrap_key, salt),
        key_salt=salt,
        key_prefix=bootstrap_key[:_KEY_PREFIX_LEN],
        created_at=datetime.now(UTC),
        revoked_at=None,
    )
    db.add(row)
    db.commit()
    return row


def record_audit(
    db: Session, *, principal: Principal, action: str, resource_id: str | None
) -> None:
    """Append an access-audit entry. Never called with case/prompt/output content — ``action`` and
    ``resource_id`` are identifiers only (ADR 0006). Does not commit; relies on the caller's own
    request-scoped (or CLI-scoped) transaction, so an audit entry and the action it records commit
    or roll back together."""
    db.add(
        AuditLogRow(
            id=f"audit_{uuid4().hex[:16]}",
            principal_id=principal.id,
            principal_name=principal.name,
            action=action,
            resource_id=resource_id,
            created_at=datetime.now(UTC),
        )
    )


__all__ = [
    "Role",
    "Permission",
    "Principal",
    "IssuedKey",
    "issue_key",
    "resolve_principal",
    "require_permission",
    "ensure_bootstrap_admin",
    "record_audit",
]
