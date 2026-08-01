# Build context: the repo root (this image needs the whole uv workspace — auditlm-api depends on
# auditlm-core/auditlm-reporting via `[tool.uv.sources]`). See docker-compose.yml.
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

COPY pyproject.toml uv.lock ./
COPY packages ./packages
COPY integrations/otel ./integrations/otel
COPY apps/api ./apps/api

RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:${PATH}"

EXPOSE 8000

# Migrations run on every container start (idempotent — Alembic no-ops once at head), per §4e.
CMD ["sh", "-c", "alembic -c apps/api/alembic.ini upgrade head && uvicorn auditlm_api.main:app --app-dir apps/api/src --host 0.0.0.0 --port 8000"]
