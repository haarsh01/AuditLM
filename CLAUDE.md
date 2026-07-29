# AuditLM — Project Base File & Claude Code Instructions

> **What this file is:** the operational entry point for the AuditLM repository.
> It is the first thing to read when opening the project in VS Code / Claude Code.
> Deep design rationale lives in `docs/AUDITLM_RESEARCH_AND_BUILD_BLUEPRINT.md` — this file
> stays short and points there.

**Working codename:** AuditLM (temporary — has naming collisions; do not invest in public branding yet)
**Category:** Evidence-first, vendor-neutral evaluation & release-gating platform for LLM, RAG, and agent applications
**Primary build assistant:** Claude Code

---

## 1. Mission

Build a platform that answers one question with evidence:

> *Is this version of an LLM / RAG / agent application correct, grounded, secure, reliable,
> efficient, and policy-compliant enough to deploy?*

Output is an explainable **PASS / WARN / BLOCK** release decision, with every score traceable to
the exact input, output, trace, prompt, model, tool result, evaluator version, policy version,
and dataset version that produced it.

---

## 2. Source of truth & reading order

Before doing significant work, read in this order:

1. **This file** — mission, rules, current phase.
2. `PROJECT_STATE.md` — what is done, in progress, and next.
3. `docs/AUDITLM_RESEARCH_AND_BUILD_BLUEPRINT.md` — full spec (only the relevant sections).
4. Relevant records in `docs/adr/` — decisions already made.

If this file conflicts with an ad-hoc suggestion, prefer this file and the blueprint unless a
signed-off ADR explicitly supersedes them.

---

## 3. Golden rule of building this project

**Do not build the whole platform in one pass.** Work one approved phase at a time:

```text
blueprint → ADRs → phase plan → bounded prompt → code + tests → evaluation → evidence → next phase
```

The website (FastAPI + Next.js) is **Phase 6**, not Phase 1. Phases 0–5 are a Python
library + CLI. Do not scaffold the web app before the evaluation core it displays exists,
unless a "thin vertical slice" strategy has been explicitly chosen and recorded in an ADR.

---

## 4. Quickstart (local, no infrastructure)

```bash
# Prerequisites: uv (Python), Node + pnpm, Docker Desktop
uv sync                                          # install Python deps
uv run auditlm --help                            # CLI entry point
uv run auditlm run examples/local_suite.json     # run the packaged demo suite locally
```

Full service mode (Postgres, Redis, worker, web, MinIO) arrives in Phase 6 via
`docker compose up`.

---

## 5. Repository map

```text
auditlm/
├── CLAUDE.md            ← this file
├── PROJECT_STATE.md     ← living status tracker (update after every task)
├── docs/
│   ├── AUDITLM_RESEARCH_AND_BUILD_BLUEPRINT.md   ← the full spec
│   ├── adr/             ← architecture decision records
│   └── architecture/ research/ runbooks/
├── packages/           ← the evaluation CORE (Python, Phases 0–5, 7)
│   ├── auditlm-core/                       # schemas, datasets, run engine
│   ├── auditlm-cli/                        # Typer CLI
│   ├── auditlm-evaluators/                 # deterministic / RAG / agent evaluators
│   ├── auditlm-policy/                     # PASS/WARN/BLOCK gate engine
│   ├── auditlm-reporting/                  # JSON / JUnit / HTML / audit pack
│   ├── auditlm-provider-anthropic/         # judge + target adapter
│   ├── auditlm-provider-openai-compatible/
│   ├── auditlm-redteam/                    # security suite (Phase 7)
│   └── auditlm-sdk-python/
├── apps/               ← the WEBSITE (Phase 6)
│   ├── api/            # FastAPI service
│   ├── worker/         # Celery worker
│   └── web/            # Next.js + TypeScript dashboard
├── integrations/       ← github-action / otel / mcp
├── examples/           ← runnable demo targets + suite configs (`auditlm run examples/...`)
├── schemas/ rubrics/ policies/
├── evals/{golden,regression,adversarial,calibration}/
├── scripts/
└── tests/{unit,integration,contract,security,e2e}/
```

---

## 6. Technology stack (decided — do not re-litigate without an ADR)

**Backend:** Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, httpx, Typer,
pytest + pytest-asyncio + Hypothesis, uv, Ruff, mypy/Pyright, orjson.
**Jobs:** Redis + Celery (with a narrow internal queue abstraction; local synchronous mode always available).
**Data:** PostgreSQL (pgvector only if needed), S3-compatible storage (MinIO locally), SQLite for demos only.
**Frontend:** Next.js + TypeScript, shadcn/ui, TanStack Query + Table, a light charting lib, OpenAPI-generated client, Playwright + Vitest.
**Observability:** OpenTelemetry / OTLP, GenAI semantic conventions.
**Model integration:** internal `ModelProvider` interface; Anthropic native + OpenAI-compatible adapters first; LiteLLM optional later.

---

## 7. Phase status tracker

> Update this table as phases complete. Detail lives in `PROJECT_STATE.md`.

| Phase | Deliverable | Produces a website? | Status |
|-------|-------------|:---:|--------|
| 0 | Repo skeleton, schemas, ADRs, minimal CLI, CI | No | ☑ Complete — see `PROJECT_STATE.md` |
| 1 | Local evaluation runner (first usable product) | No | ☑ Complete — see `PROJECT_STATE.md` |
| 2 | Model-judge service (Anthropic, structured output, calibration) | No | ☑ Complete — see `PROJECT_STATE.md` |
| 3 | RAG evaluation (retrieval, faithfulness, citations) | No | ☑ Complete — see `PROJECT_STATE.md` |
| 4 | Agent & tool evaluation (trajectories, tool auth) | No | ☑ Complete — see `PROJECT_STATE.md` |
| 5 | Comparison & scientific gating (baseline, bootstrap) | No | ☑ Complete — see `PROJECT_STATE.md` |
| **6** | **Service mode + dashboard (FastAPI + Postgres + Next.js)** | **YES** | ☐ |
| 7 | Security & red-team expansion (OWASP catalog) | No | ☐ |
| 8 | Production feedback loop (OTLP, drift, promotion) | No | ☐ |

**Current phase: Phase 6.**

---

## 8. Working method (for Claude Code)

- Work only on the approved phase and task.
- Inspect existing code before editing; prefer small, reviewable changes.
- Add or update tests with every behavioral change.
- Run targeted tests first, then the required full suite.
- Never suppress failures or weaken thresholds to make tests pass.
- Record an ADR before any irreversible decision.
- Update `PROJECT_STATE.md` and docs as part of the task, not after.

---

## 9. Engineering rules (non-negotiable)

- All Python is typed; use Pydantic schemas at every trust boundary.
- Core modules must **not** depend directly on one model provider — go through the `ModelProvider` interface.
- Keep evaluators (produce evidence + scores) and policies (decide acceptability) separate. No thresholds hard-coded in metrics.
- Every result must retain its evidence references.
- Never log prompt or output content unless content capture is explicitly enabled, scoped, and redacted.
- Never commit secrets.
- Validate all model- and user-generated structured data. Treat every LLM output as untrusted input.
- Bound retries, concurrency, tokens, steps, payload sizes, and timeouts everywhere.

---

## 10. Quality commands

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy .
uv run pytest
# frontend (Phase 6+): see apps/web/README.md
```

---

## 11. Definition of done (every task)

A task is complete only when: behavior implemented; unit tests exist; integration/contract tests
exist where relevant; types + lint pass; security implications considered; docs updated; public
schemas backward-compatible or versioned; an evidence artifact demonstrates the behavior; no
secrets added; `PROJECT_STATE.md` updated; and the phase's acceptance criteria are green.

**Never declare a phase complete based only on code generation.**

---

## 12. Completion report format

For each task, report: (1) files changed, (2) behavior implemented, (3) tests run + results,
(4) security considerations, (5) known limitations, (6) next recommended task.

---

## 13. Immediate next step

Generate a **Phase 0 plan only**: ADRs, exact package skeletons, typed domain schemas, minimal
Typer CLI, CI (lint/type/test), sample datasets, and `PROJECT_STATE.md`. Preserve the full
architecture but aggressively minimize the first implementation. Do not start coding beyond
Phase 0 until it is approved.
