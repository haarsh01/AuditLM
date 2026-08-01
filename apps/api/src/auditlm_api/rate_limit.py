"""Postgres-backed per-principal rate limiting (Phase 8) — closes the ingestion rate-limit gap ADR
0013/0014 explicitly flagged and left open (``POST /runs``/``POST /redteam`` still have none; this
phase's own OTLP ingestion endpoint would repeat that gap without this module).

A fixed-window counter per ``(principal, action)``, incremented atomically via a single upsert
(``INSERT ... ON CONFLICT DO UPDATE ... count = count + 1 RETURNING count``) — correct across
multiple API process replicas (unlike an in-process counter), and needs no new dependency: this
process already talks to Postgres for everything else, so a second system (e.g. Redis, already a
dependency only as the Celery broker) is not needed just for this.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from auditlm_api.models import RateLimitCounterRow


class RateLimitExceededError(Exception):
    """Raised when a principal has exceeded their allotted request count for the current window."""


def check_and_increment(
    db: Session, *, principal_id: str, action: str, limit: int, window_seconds: int = 60
) -> None:
    """Increments the current fixed-window counter for ``(principal_id, action)`` and raises
    ``RateLimitExceededError`` if that increment pushed the count above ``limit``. Commits
    independently of the caller's own transaction (mirrors ``run_requests.py``'s "commit before
    enqueueing" rationale — the count must be durable immediately, not rolled back if the rest of
    the request later fails for an unrelated reason)."""
    now = datetime.now(UTC)
    bucket_start = datetime.fromtimestamp(
        (int(now.timestamp()) // window_seconds) * window_seconds, tz=UTC
    )
    key = f"{principal_id}:{action}:{bucket_start.isoformat()}"

    insert_stmt = pg_insert(RateLimitCounterRow).values(
        id=key,
        principal_id=principal_id,
        action=action,
        bucket_start=bucket_start,
        count=1,
    )
    upsert_stmt = insert_stmt.on_conflict_do_update(
        index_elements=[RateLimitCounterRow.id],
        set_={"count": RateLimitCounterRow.count + 1},
    ).returning(RateLimitCounterRow.count)
    count = db.execute(upsert_stmt).scalar_one()
    db.commit()

    if count > limit:
        raise RateLimitExceededError(
            f"principal {principal_id!r} exceeded {limit} {action!r} request(s) per "
            f"{window_seconds}s window"
        )


__all__ = ["RateLimitExceededError", "check_and_increment"]
