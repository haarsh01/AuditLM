# AuditLM worker (Phase 6C)

Not a separate Python package — the Celery consumer process for `auditlm_api`'s task queue (ADR
0013). Runs the exact same codebase as `apps/api` (see `Dockerfile`), just as
`celery worker` instead of `uvicorn`, so there is exactly one definition of the run-execution task
and no circular dependency between "the API that enqueues" and "the worker that executes."

## Local development

```bash
export AUDITLM_API_DATABASE_URL=postgresql+psycopg://localhost/auditlm
export AUDITLM_API_REDIS_URL=redis://localhost:6379/0
uv run celery -A auditlm_api.celery_app.celery_app worker --loglevel=INFO
```

Requires a running Redis (broker + result backend) — see `docker-compose.yml`, or
`brew install redis && brew services start redis` for local dev outside Docker.
