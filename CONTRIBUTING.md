# Contributing to AuditLM

AuditLM is built one approved phase at a time — see `CLAUDE.md` §3 and §7 for the phase plan and
current phase. Please read `CLAUDE.md` and the relevant sections of
`docs/AUDITLM_RESEARCH_AND_BUILD_BLUEPRINT.md` before starting work.

## Workflow

1. Confirm the change belongs to the current approved phase (`PROJECT_STATE.md`).
2. Inspect existing code before editing; prefer small, reviewable changes.
3. Record an ADR (`docs/adr/`) before any irreversible or architecture-level decision.
4. Add or update tests with every behavioral change.
5. Run the quality gates locally before opening a PR:

   ```bash
   uv run ruff check .
   uv run ruff format --check .
   uv run mypy .
   uv run pytest
   ```

6. Update `PROJECT_STATE.md` and any affected docs as part of the change, not after.

## Engineering rules

See `CLAUDE.md` §9. Notably: all Python is typed, Pydantic schemas guard every trust boundary,
core modules never depend on a single model provider directly, evaluators and policies stay
separate, every result retains its evidence references, and prompt/output content is never logged
unless content capture is explicitly enabled and scoped (`docs/adr/0006-content-capture-defaults.md`).

## Commit and PR expectations

- Never commit secrets or populated `.env` files.
- Never weaken lint, type, or test configuration to force a pass — if something can't pass
  honestly, say so instead.
- A task is not done based on code generation alone; see `CLAUDE.md` §11 for the full definition
  of done.
