# The worker is a deployment concept, not a separate Python package (ADR 0013) — it runs the exact
# same `auditlm-api` codebase as apps/api/Dockerfile (same image build), just as a Celery consumer
# instead of a uvicorn server. This avoids a circular workspace dependency between "the API, which
# enqueues tasks" and "the worker, which defines them" — one package owns both. Build context: the
# repo root, same as apps/api/Dockerfile.
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

COPY pyproject.toml uv.lock ./
COPY packages ./packages
COPY integrations/otel ./integrations/otel
COPY apps/api ./apps/api

RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:${PATH}"

CMD ["celery", "-A", "auditlm_api.celery_app.celery_app", "worker", "--loglevel=INFO", "--concurrency=4"]
