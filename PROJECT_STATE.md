# AuditLM — Project State

> Living status tracker. Update this file as part of every task, not after.

**Current phase: Phase 1 — Local evaluation runner.**
**Last updated:** 2026-07-26.

---

## Phase status tracker

| Phase | Deliverable | Produces a website? | Status |
|-------|-------------|:---:|--------|
| 0 | Repo skeleton, schemas, ADRs, minimal CLI, CI | No | ☑ Complete (pending final quality-gate run) |
| 1 | Local evaluation runner (first usable product) | No | ☑ Complete (local quality gate green; pending CI run after commit) |
| 2 | Model-judge service (Anthropic, structured output, calibration) | No | ☐ |
| 3 | RAG evaluation (retrieval, faithfulness, citations) | No | ☐ |
| 4 | Agent & tool evaluation (trajectories, tool auth) | No | ☐ |
| 5 | Comparison & scientific gating (baseline, bootstrap) | No | ☐ |
| 6 | Service mode + dashboard (FastAPI + Postgres + Next.js) | YES | ☐ |
| 7 | Security & red-team expansion (OWASP catalog) | No | ☐ |
| 8 | Production feedback loop (OTLP, drift, promotion) | No | ☐ |

---

## Done in Phase 0

- [x] Moved the research/build blueprint into `docs/AUDITLM_RESEARCH_AND_BUILD_BLUEPRINT.md` (the
      source-of-truth location `CLAUDE.md` expects).
- [x] Seven ADRs written and Accepted in `docs/adr/` (`0001`-`0007`), covering: canonical trace
      model, local-vs-service execution, database/artifact boundaries, evaluator plugin
      interface, policy language, content-capture defaults, model-provider abstraction.
- [x] `auditlm-core` package: typed identifier aliases, six required enums, all fifteen
      blueprint §15.1 entities plus `ArtifactRef`, `EvaluatorMetadata`, and `EvaluationResult` —
      all as Pydantic v2 models on a shared strict-ish base (`extra="forbid"`).
- [x] Canonical `Trace`/`Span` schema matching blueprint §15.2 field names verbatim.
- [x] JSONL dataset loader/validator (`auditlm_core.datasets.loader`): bounded file size and line
      length, per-line error collection with line numbers, path-traversal and non-regular-file
      rejection, no `eval`/`exec`/`pickle`/dynamic import.
- [x] `auditlm-cli` package: Typer app with `--version`, `doctor`, `dataset validate`; full
      §19.1 exit-code enum defined (`PASS`/`ERROR`/`WARN`/`BLOCK`/`PARTIAL`), only 0/1 used so far.
- [x] Stub packages (README-only, no code): `auditlm-evaluators`, `auditlm-policy`,
      `auditlm-reporting`, `auditlm-provider-anthropic`, `auditlm-provider-openai-compatible`,
      `auditlm-redteam`, `auditlm-sdk-python`.
- [x] Stub apps/integrations/schemas/rubrics/policies directories per the repository map.
- [x] Sample datasets: `evals/golden/sample_qa.jsonl` (6 cases), `evals/adversarial/sample_injection.jsonl`
      (4 prompt-injection cases, `risk_level: critical`).
- [x] `.github/workflows/ci.yml`: ruff check, ruff format check, mypy, pytest, CLI smoke — no
      infrastructure, no secrets.
- [x] Unit tests: schema round-trip (dict and JSON) for all 20 models, Hypothesis property tests
      for `TestCase`/`Trace`/`Span`/`Score`, enum coverage, dataset loader behavior, CLI smoke.
- [x] Security tests: path-traversal rejection, non-regular-file rejection, oversized
      file/line rejection, embedded "code-like" content proven inert, loader source scanned for
      forbidden primitives.
- [x] Root tooling: `pyproject.toml` (uv workspace, ruff/mypy/pytest config), `Makefile`,
      `.gitignore`, `.env.example` (placeholders only), `README.md`, `CONTRIBUTING.md`,
      `SECURITY.md`, `LICENSE` (Apache-2.0).

## Done in Phase 1

- `auditlm_core.schemas.execution`: `RunContext`, `TargetResult`, and the synchronous
  `TargetAdapter`/`Evaluator` Protocols (Phase 1 deliberately stays synchronous rather than the
  blueprint's async Protocol sketch, per the Phase 1 task's explicit allowance).
- `auditlm_core.targets`: `CallableTarget` (wraps a plain `fn(input: dict) -> dict`, no eval/exec)
  and `HTTPTarget` (POSTs `{"input": case.input}` as JSON, bounded timeout, bounded response size,
  never logs headers/payload content) — both blueprint §12.2 target adapters.
- `auditlm_core.runner`: `LocalSuiteConfig` (JSON-syntax suite config with a `target_type`
  discriminator for `callable` vs `http`), `run_suite` (the synchronous local run engine — loads a
  dataset, invokes the target under a hard timeout, runs configured evaluators, assembles an
  `EvalRun`), and `RunManifest`/`build_manifest` for reproducibility (dataset/config content
  hashes; `reproducibility_fields()` excludes timestamps so reruns of a deterministic target are
  comparable).
- `auditlm_evaluators`: `ExactMatchEvaluator` and `ContainsEvaluator` (blueprint §16.3
  deterministic evaluators) plus an id → evaluator registry (`get_evaluator`).
- `auditlm_core.policy.gate`: minimal `evaluate_gate` — BLOCK if any critical-risk case failed,
  WARN if any non-critical case failed, else PASS (the full §17.2 policy DSL stays Phase 5 scope
  per ADR 0005; `Policy.spec` is still unused here).
- `auditlm_reporting`: a versioned JSON report writer (`write_json_report`,
  `REPORT_SCHEMA_VERSION`) and a terminal summary renderer — both surface only ids, tags, risk
  levels, and evaluator verdicts, never raw case input/output (ADR 0006).
- CLI: `auditlm run <suite.json> [--local/--service] [--output-dir DIR] [--report PATH]` wires all
  of the above together and exits with the documented PASS/WARN/BLOCK/ERROR code
  (`auditlm_cli.exit_codes.ExitCode`); `--service` is accepted but rejected until Phase 6.
- `examples/demo_target.py` + `examples/local_suite.json`: a canned callable target answering
  `evals/golden/sample_qa.jsonl` verbatim — the Phase 1 "demo target evaluated end to end"
  acceptance-criterion evidence artifact. Run it with:
  `uv run auditlm run examples/local_suite.json`.
- Tests: unit tests for both target adapters (including an `httpx.MockTransport`-based HTTP
  target suite — no real network calls), the run engine (success, target exceptions, timeouts,
  evidence linkage, reproducibility of manifest and results across two runs), suite config
  loading/target-ref resolution, both evaluators, the policy gate, the JSON/terminal reporters,
  and a CLI integration suite covering PASS/WARN/BLOCK/ERROR exit codes and the end-to-end demo
  target acceptance criterion. 147 tests passing; `ruff check`, `ruff format --check`, and `mypy`
  all clean.
- CI: added an `auditlm run examples/local_suite.json` step to the existing smoke-test job.

## Known limitations / deferred

- `Policy.spec` and `GateDecision.rule_outcomes` are untyped `dict`/`list[dict]` — the full
  §17.2 policy schema (hardBlocks/requirements/regressions/warn expressions) is Phase 5 scope (see
  ADR 0005). The Phase 1 gate hard-codes exactly one rule (critical failure → BLOCK).
- The Phase 1 gate lives at `auditlm_core.policy.gate`, not in the standalone `packages/auditlm-policy`
  package from the repository map (still a README-only stub) — the minimal rule set was small
  enough to sit next to the run engine; move it into its own package when the Phase 5 DSL lands.
- `ModelProvider` interface method signatures are not yet defined (Phase 2, ADR 0007) — Phase 1
  has no model-judge evaluators, only the two deterministic ones.
- Suite configs are parsed as strict JSON (a valid YAML subset) via `orjson`, not full YAML —
  deferred per `auditlm_core.runner.config`'s module docstring until a later phase needs
  YAML-only features (anchors, comments).
- The local run engine executes cases sequentially, not concurrently — `EvaluationSuite.concurrency`
  is defined in the schema but unused until a later phase needs throughput.
- `TestCase.reference_contexts` is typed `list[str]`; the blueprint's canonical example shows an
  empty list without specifying element type — this is a Phase 0 judgment call, revisit if Phase 3
  RAG evaluators need richer (e.g. per-context source/id) structure.

## Next recommended task

**Phase 2 — Model-judge service.** Per `CLAUDE.md` §7 / blueprint: an Anthropic provider behind
the `ModelProvider` interface (ADR 0007), strict structured judge output that always validates
against schema, rubric versioning, prompt caching, retries/rate-limit handling, judge cost
tracking, calibration dataset support, and an agreement report. Acceptance criteria: model-judge
output always validates against schema; a judge error never silently becomes a failed target case;
calibration metrics are reported; critical policy can require minimum calibration.
