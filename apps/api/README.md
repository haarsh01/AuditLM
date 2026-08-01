# AuditLM API (Phase 6B/6C/6D)

FastAPI + PostgreSQL service persisting AuditLM run reports and serving the frozen
`apps/web/lib/api/` contract (ADR 0012). As of Phase 6C, also accepts `POST /runs` to execute a
run server-side via an async Celery worker (`apps/worker/`, same codebase — see
`docs/adr/0013-server-side-execution-and-object-storage.md`), and offloads large/captured content
to object storage (`storage.py`). As of Phase 6D, every route is guarded by per-principal API-key
RBAC (`auth.py`, three fixed roles — viewer/operator/admin — ADR 0014) rather than a single shared
token.

This process itself never runs an evaluation — it only ingests already-produced report JSON
(`auditlm ingest`) or enqueues a run for the worker to execute.

## Local development

```bash
export AUDITLM_API_DATABASE_URL=postgresql+psycopg://localhost/auditlm
export AUDITLM_API_ADMIN_BOOTSTRAP_KEY=$(openssl rand -base64 32)   # your own secret — never a default
uv run alembic -c apps/api/alembic.ini upgrade head
uv run auditlm bootstrap-admin-key   # creates the first admin key, once (ADR 0014, no-op if already done)
uv run auditlm ingest examples/runs/
uv run uvicorn auditlm_api.main:app --app-dir apps/api/src --reload
```

Sign in on the dashboard (or call the API directly) with
`Authorization: Bearer $AUDITLM_API_ADMIN_BOOTSTRAP_KEY`, then issue real per-user keys via
`POST /admin/keys` (or the dashboard's Admin > API keys screen) and retire the bootstrap key for
day-to-day use. Migrating from a Phase 6B/6C deployment: the old shared `AUDITLM_API_TOKEN`/
`AUDITLM_API_REQUIRE_AUTH_FOR_READS`/`NEXT_PUBLIC_API_TOKEN` env vars are gone — set
`AUDITLM_API_ADMIN_BOOTSTRAP_KEY` and follow the same steps above.

To also exercise `POST /runs` locally, run a worker against a real Redis (`brew install redis &&
brew services start redis`, or use `docker-compose.yml`):

```bash
export AUDITLM_API_REDIS_URL=redis://localhost:6379/0
uv run celery -A auditlm_api.celery_app.celery_app worker --loglevel=INFO
```

## Tests

```bash
uv run pytest -q apps/api
```

Runs against a real PostgreSQL database (`AUDITLM_API_TEST_DATABASE_URL`, defaults to a local
`auditlm_api_test` database) — JSONB behavior is not faked on SQLite. Celery runs in
eager/synchronous mode (`conftest.celery_eager`) — no real Redis needed for tests. The S3 storage
backend is exercised via `moto` (a fake AWS), never a real bucket.
