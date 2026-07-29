# AuditLM web (Phase 6A)

A read-only dashboard over the evaluation engine's JSON report output. Phase 6A is
frontend-only: no backend, no database, no auth server, no evaluation logic lives here. See
`docs/adr/0011-frontend-architecture-and-api-contract.md` for the architecture this app follows.

## Architecture

- **Types** (`lib/types/generated/`) are generated from the engine's Pydantic models via
  `pnpm generate:types`, which reads `schemas/generated/*.schema.json` (produced by
  `uv run python scripts/export_web_fixtures.py` at the repo root).
- **`lib/api/`** is the only data-access seam. Every screen calls `lib/api/client.ts`'s typed
  functions — never `fetch` or a fixture import directly. `lib/api/fixtures-data.ts` is the only
  file that knows fixtures live on disk under `fixtures/`. Phase 6B swaps `client.ts`'s function
  bodies for real HTTP calls against the same signatures; nothing else should need to change.
- **Fixtures** (`fixtures/`) are real engine output — produced by actually running the demo
  suites and calibration commands (`scripts/export_web_fixtures.py`), never hand-authored numbers.

## Getting started

```bash
pnpm install
pnpm dev            # http://localhost:3000
```

## Quality commands

```bash
pnpm typecheck
pnpm lint
pnpm test           # Vitest component tests
pnpm e2e             # Playwright end-to-end tests (builds and serves the app itself)
```

## Regenerating types and fixtures

From the repo root, with the Python environment set up:

```bash
uv run python scripts/export_web_fixtures.py
```

This rewrites `schemas/generated/*.schema.json` and everything under `apps/web/fixtures/`. Follow
with `pnpm generate:types` in this directory to refresh `lib/types/generated/`.
