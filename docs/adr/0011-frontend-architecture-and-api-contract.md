# 0011. Frontend architecture and the Phase 6A/6B API contract

## Status

Accepted

## Context

`CLAUDE.md` §7 schedules the dashboard (`apps/web`, Next.js + TypeScript) for Phase 6, but the
website is explicitly split from the service layer: Phase 6A builds the frontend against the
evaluation engine's *existing* JSON report/comparison/certificate output with no backend, no
database, and no auth server; Phase 6B later stands up FastAPI + PostgreSQL behind the same
contract. Two design questions had to be settled before writing any component:

1. What is the wire contract between the frontend and "the engine," given there is no HTTP API
   yet — and how does it stay honest (not hand-typed, not drifting from the real Pydantic models)?
2. How does the app stay swappable to a real backend in Phase 6B without touching every screen?

## Decision

### The engine's Pydantic models are the schema; nothing is hand-typed

`packages/auditlm-reporting/src/auditlm_reporting/schema.py` adds `ReportDocument` (plus
`ReportRun`/`ReportCase`/`ReportGate`/`ReportManifest`) as the first Pydantic-native description of
the `*.report.json` wire shape `build_report_document` already produced as a plain dict — additive
only, byte-identical output. `scripts/export_web_fixtures.py` calls `model_json_schema()` on
`ReportDocument`, `ComparisonResult`, `JudgeReliabilityCertificate`, `HumanAnnotation`, and
`PolicySpec` and writes the result to `schemas/generated/*.schema.json`. `apps/web/scripts/
generate-types.ts` (`json-schema-to-typescript`) turns those into `apps/web/lib/types/generated/
*.ts`. No frontend type is hand-authored against a guess at the shape; a schema change on the
Python side and a re-run of both scripts is the only way a frontend type changes.

### `lib/api/` is the only seam; Phase 6B changes one file

Every screen and hook calls typed functions on `apps/web/lib/api/client.ts`'s `api` object
(`getRuns`, `getRun`, `getCaseEvidence`, `getComparison`, `getCertificates`, `getReviewQueue`,
`submitAnnotation`, `getPolicies`, …) through `lib/api/hooks.ts`'s TanStack Query hooks — never a
direct `fetch` or fixture import. `lib/api/fixtures-data.ts` is the only module that imports JSON
from `fixtures/`; `client.ts`'s Phase 6A bodies read from it (plus an artificial `FIXTURE_LATENCY_MS`
delay so loading states are real and observable, not instant). Phase 6B's task is to replace each
function body with a real HTTP call of the same signature and return type — no component, hook, or
type changes required, and no component is allowed to bypass this seam to fetch on its own.

### Fixtures are real engine output, never fabricated numbers

`scripts/export_web_fixtures.py` produces every fixture by actually running the CLI (`auditlm run`,
`auditlm compare`) against the repo's demo suites/datasets/policies, or by calling the real
calibration/judge code paths directly (`export_judge_certificate_fixtures`), then validating the
result against the Pydantic schema before writing it to `apps/web/fixtures/`. This includes the two
fixtures Phase 6A's acceptance criteria call out by name: a BLOCK decision driven by a confirmed
prompt-injection `Finding` (`fixtures/runs/run-agent.json`, from `examples/agent_suite.json`'s
seeded injection case), and a top-level `INSUFFICIENT_EVIDENCE` decision
(`fixtures/runs/run-insufficient-evidence.json`) produced the same way
`tests/unit/test_cli_compare.py::test_underpowered_metric_maps_to_insufficient_evidence_warn_by_default`
does: two low-n, noisy-but-all-`True` reports paired with an aggressive `min_power` policy rule, run
through the real `auditlm compare` engine so the resulting `ComparisonResult`/`GateDecision` are
computed, not typed by hand. `regression-compare.json` (from the Phase 5 regression-differentiator
dataset) separately demonstrates per-metric underpowered comparisons inside a run whose overall
decision is BLOCK for an unrelated hard-regression reason — the dedicated fixture above is what
makes `INSUFFICIENT_EVIDENCE` visible as the run's own top-level verdict, not just a metric-level
panel.

Case-level evidence (raw test-case input/expected/reference-contexts and target output/trace) is a
partial exception: ADR 0006 means the *production* report deliberately omits raw case content, so
there is nothing to export from a real report for it. `export_case_evidence_fixtures` instead
re-derives it directly from the same demo dataset/target functions the CLI itself runs
(`fixtures/evidence/*.json`), documented in `lib/api/types.ts`'s `CaseEvidence` docstring as the
join a Phase 6B backend will perform against its artifact store — still real code paths and real
data, just assembled outside the report boundary ADR 0006 drew.

### Design tokens: dark-first, one accent, rationed semantic color

`app/globals.css` defines one token block (`--surface`/`--border`/`--foreground` neutrals, one
`--accent`, and `--pass`/`--warn`/`--block` verdict colors with `-foreground`/`-muted` variants)
consumed via Tailwind v4's `@theme inline`, with a light-mode override block. Semantic color is
reserved for verdicts and finding severity (`VerdictBadge`, `MetricCard`, `FindingCard`,
`InsufficientEvidencePanel`) — everything else (nav, tables, cards) stays neutral. Numeric/id data
(`MonoId`, metric values, timestamps, case ids) renders in `.font-data` (monospace, tabular nums);
prose stays in the sans font. `ThemeProvider`/`ThemeToggle` stamp `data-theme` on `<html>`, honoring
`prefers-color-scheme` by default.

### States are components, not ad hoc JSX per screen

`components/states.tsx` centralizes `LoadingSkeleton` (`role="status"`), `EmptyState`, `ErrorState`
(`role="alert"`, optional retry), and `InsufficientEvidencePanel` (amber, not red — informative,
not a failure). Every screen composes these from its query's `isLoading`/`isError`/empty-data
branches rather than reimplementing them.

## Consequences

- A schema change on the Python side that isn't backward-compatible breaks the frontend build loudly
  (a failed `generate-types.ts` run or a `tsc` error) rather than silently producing wrong-shaped
  data — the intended failure mode for a contract-first boundary.
- Interactive `<TableRow>`s (`components/data-table.tsx`) keep their native `row` role; click/keyboard
  activation is layered on via `tabIndex`/`onKeyDown`, not by overriding `role` to `"button"` (the
  latter was tried and reverted — it silently broke the table's row/cell semantics for assistive
  tech and was caught by the Playwright e2e suite's table-role assertions, not by `tsc`/eslint).
- Phase 6B's scope is now precisely bounded by this file: implement the same function signatures in
  `lib/api/client.ts` against real HTTP endpoints, add auth, and nothing in `app/`, `components/`,
  or `lib/types/` should need to change as a result.
- `lib/api/client.ts`'s `withComparison` helper (merging a separately-produced `ComparisonResult`
  fixture into a run document that didn't itself embed one) is a Phase 6A-only seam artifact — a
  real backend resolves "does this run have a comparison" the same way regardless of which CLI path
  produced it, so Phase 6B can drop that helper once comparisons are always resolved server-side.

## Alternatives considered

- **Hand-author frontend `interface`s against the JSON report shape.** Rejected: exactly the kind of
  drift a contract-first architecture exists to prevent; a Python-side field rename or type change
  would silently desync from the frontend instead of failing the type-generation step.
- **Let components call `fetch()` directly against fixture JSON under `public/`.** Rejected: would
  make the Phase 6B swap touch every screen instead of one file, and would make it possible for a
  component to assume fixture-only shapes (e.g. synchronous availability) that a real network call
  can't guarantee.
- **Fabricate a `INSUFFICIENT_EVIDENCE`/prompt-injection report by hand-editing a copy of an existing
  fixture.** Rejected: violates the "fixtures are real engine output" rule this ADR itself sets;
  both were instead produced by driving the real CLI with the same recipe an existing unit test
  already uses to exercise that code path.
