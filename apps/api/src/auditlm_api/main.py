"""AuditLM service backend (Phase 6B/6C/6D/7/8, ADR 0012/0013/0014/0015/0016). Serves the frozen
``apps/web/lib/api/`` contract from PostgreSQL. Ingests already-produced reports
(``auditlm ingest``) and, as of Phase 6C, can also execute one server-side via the async worker
(``POST /runs``) — but this process itself never runs an evaluation; it only enqueues. As of Phase
6D, every route is guarded by per-principal API-key RBAC (``auth.require_permission``) rather than
a single shared token. As of Phase 8, it also ingests production OTLP traces, accepts feedback, and
serves the drift/health-signal read surface — see ``auditlm_api.routers.monitor``.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from auditlm_api.routers import (
    admin_keys,
    judges,
    me,
    monitor,
    policies,
    redteam,
    review_queue,
    run_requests,
    runs,
)
from auditlm_api.settings import get_settings

app = FastAPI(
    title="AuditLM API",
    description="Persistence, read API, and service-mode run triggering for AuditLM "
    "(Phase 6B/6C/6D).",
    version="0.1.0",
)

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(runs.router)
app.include_router(judges.router)
app.include_router(review_queue.router)
app.include_router(policies.router)
app.include_router(run_requests.router)
app.include_router(me.router)
app.include_router(admin_keys.router)
app.include_router(redteam.router)
app.include_router(monitor.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


__all__ = ["app"]
