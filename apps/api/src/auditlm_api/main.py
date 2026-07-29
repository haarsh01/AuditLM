"""AuditLM service backend (Phase 6B, ADR 0012). Serves the frozen ``apps/web/lib/api/`` contract
from PostgreSQL. No evaluation logic here — this process only ingests and serves already-produced
reports; see ``auditlm ingest``.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from auditlm_api.routers import judges, policies, review_queue, runs
from auditlm_api.settings import get_settings

app = FastAPI(
    title="AuditLM API",
    description="Persistence and read API for AuditLM run reports (Phase 6B).",
    version="0.1.0",
)

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(runs.router)
app.include_router(judges.router)
app.include_router(review_queue.router)
app.include_router(policies.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


__all__ = ["app"]
