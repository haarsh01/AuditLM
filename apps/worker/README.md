# AuditLM worker (Phase 6C, scheduling added Phase 8)

Not a separate Python package — the Celery consumer process for `auditlm_api`'s task queue (ADR
0013). Runs the exact same codebase as `apps/api` (see `Dockerfile`), just as
`celery worker` instead of `uvicorn`, so there is exactly one definition of the run-execution task
and no circular dependency between "the API that enqueues" and "the worker that executes."

Phase 8 (ADR 0016) adds Celery **beat** — a second process, `celery beat`, that fires
`auditlm_api.run_due_scheduled_jobs` on a short fixed cadence
(`AUDITLM_API_SCHEDULED_DISPATCH_INTERVAL_SECONDS`, default 60s). That task itself decides which
`ScheduledJobConfig`s (managed via `GET/POST/DELETE /scheduled-jobs`, admin-only) are due on their
own configured cadence and enqueues them onto the same worker — no second worker process needed,
only the beat scheduler.

## Local development

```bash
export AUDITLM_API_DATABASE_URL=postgresql+psycopg://localhost/auditlm
export AUDITLM_API_REDIS_URL=redis://localhost:6379/0
uv run celery -A auditlm_api.celery_app.celery_app worker --loglevel=INFO
# in a second terminal, for scheduled eval/red-team/monitor-cycle jobs:
uv run celery -A auditlm_api.celery_app.celery_app beat --loglevel=INFO
```

Requires a running Redis (broker + result backend) — see `docker-compose.yml`, or
`brew install redis && brew services start redis` for local dev outside Docker.
