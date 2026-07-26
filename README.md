# AuditLM

**Working codename** — has naming collisions; do not invest in public branding yet.

Evidence-first, vendor-neutral evaluation and release-gating platform for LLM, RAG, and agent
applications. AuditLM answers, with evidence: *is this version of an LLM / RAG / agent
application correct, grounded, secure, reliable, efficient, and policy-compliant enough to
deploy?*

Start with [`CLAUDE.md`](./CLAUDE.md) — it is the operational entry point for this repository and
points to the full design in
[`docs/AUDITLM_RESEARCH_AND_BUILD_BLUEPRINT.md`](./docs/AUDITLM_RESEARCH_AND_BUILD_BLUEPRINT.md).

## Status

Phase 0 (repo skeleton, ADRs, domain schemas, minimal CLI, CI). See
[`PROJECT_STATE.md`](./PROJECT_STATE.md) for current status and what's next.

## Quickstart (local, no infrastructure)

Prerequisites: [`uv`](https://docs.astral.sh/uv/), Python 3.12+.

```bash
uv sync                     # install Python dependencies
uv run auditlm --help       # CLI entry point
uv run auditlm doctor       # check environment health
uv run auditlm dataset validate evals/golden/sample_qa.jsonl
```

Full service mode (Postgres, Redis, worker, web, MinIO) arrives in Phase 6 and is not required for
any command above.

## Quality gates

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy .
uv run pytest
```

Or simply `make check`.

## Repository layout

See `CLAUDE.md` §5 for the full repository map. In short: `packages/` holds the evaluation core
(Python, Phases 0-5, 7), `apps/` holds the web service (Phase 6), `evals/` holds sample and
regression datasets, and `docs/adr/` records irreversible architecture decisions.

## License

Apache-2.0 — see [`LICENSE`](./LICENSE).
