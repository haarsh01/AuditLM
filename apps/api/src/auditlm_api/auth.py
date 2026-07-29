"""Bearer-token auth (ADR 0012): one shared secret, required on writes, configurable on reads.
Fails closed — a misconfigured (unset) token rejects every request the dependency guards, never
falls through to an unauthenticated allow."""

from __future__ import annotations

from fastapi import Header, HTTPException, status

from auditlm_api.settings import get_settings


def _check(authorization: str | None, expected_token: str) -> None:
    if (
        authorization is None
        or not authorization.startswith("Bearer ")
        or authorization.removeprefix("Bearer ").strip() != expected_token
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid or missing bearer token"
        )


def require_token(authorization: str | None = Header(default=None)) -> None:
    """Use on every mutating endpoint — always enforced, regardless of
    ``require_auth_for_reads``."""
    settings = get_settings()
    if settings.token is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AUDITLM_API_TOKEN is not configured",
        )
    _check(authorization, settings.token)


def require_token_for_reads(authorization: str | None = Header(default=None)) -> None:
    """Use on read endpoints — only enforced when ``AUDITLM_API_REQUIRE_AUTH_FOR_READS=true``."""
    settings = get_settings()
    if not settings.require_auth_for_reads:
        return
    if settings.token is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AUDITLM_API_TOKEN is not configured",
        )
    _check(authorization, settings.token)


__all__ = ["require_token", "require_token_for_reads"]
