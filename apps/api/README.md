# AuditLM API (Phase 6B)

FastAPI + PostgreSQL service persisting AuditLM run reports and serving the frozen
`apps/web/lib/api/` contract. See `docs/adr/0012-service-persistence-and-ingestion.md`.

Ingests already-produced report JSON (`auditlm run`/`auditlm compare`); never runs an evaluation
itself.

## Local development

```bash
export AUDITLM_API_DATABASE_URL=postgresql+psycopg://localhost/auditlm
export AUDITLM_API_TOKEN=dev-token
uv run alembic -c apps/api/alembic.ini upgrade head
uv run auditlm ingest examples/runs/
uv run uvicorn auditlm_api.main:app --app-dir apps/api/src --reload
```

## Tests

```bash
uv run pytest -q apps/api
```

Runs against a real PostgreSQL database (`AUDITLM_API_TEST_DATABASE_URL`, defaults to a local
`auditlm_api_test` database) — JSONB behavior is not faked on SQLite.
