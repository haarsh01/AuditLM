# AuditLM — Project State

> Living status tracker. Update this file as part of every task, not after.

**Current phase: Phase 8 — Production feedback loop (complete). The blueprint roadmap is complete —
see "Next recommended task" at the end of this file for the remaining, explicitly-deferred backlog
(not further phases).**
**Last updated:** 2026-08-01.

---

## Phase status tracker

| Phase | Deliverable | Produces a website? | Status |
|-------|-------------|:---:|--------|
| 0 | Repo skeleton, schemas, ADRs, minimal CLI, CI | No | ☑ Complete (pending final quality-gate run) |
| 1 | Local evaluation runner (first usable product) | No | ☑ Complete (local quality gate green; pending CI run after commit) |
| 2 | Model-judge service (Anthropic, structured output, calibration) | No | ☑ Complete incl. remainder (second provider + CARE jury) — local quality gate green |
| 3 | RAG evaluation (retrieval, faithfulness, citations) | No | ☑ Complete — local quality gate green |
| 4 | Agent & tool evaluation (trajectories, tool auth) | No | ☑ Complete — local quality gate green |
| 5 | Comparison & scientific gating (baseline, bootstrap) | No | ☑ Complete — local quality gate green |
| 6A | Dashboard frontend only (Next.js, contract-first, fixture-backed) | YES | ☑ Complete — local quality gate green |
| 6B | Service mode (FastAPI + Postgres) behind the same contract | YES | ☑ Complete — local quality gate green |
| 6C | Async worker (server-side runs) + object storage | YES | ☑ Complete — local quality gate green |
| 6D | RBAC (per-principal API keys + roles + audit log) | YES | ☑ Complete — local quality gate green |
| 7 | Security & red-team expansion (OWASP catalog) | No | ☑ Complete — local quality gate green |
| 8 | Production feedback loop (OTLP, drift, promotion) | No | ☑ Complete — local quality gate green |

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

## Done in Phase 2

- `auditlm_core.schemas.provider`: provider-neutral `ModelRequest`/`ModelResponse`/`TokenUsage`
  and the synchronous `ModelProvider` Protocol (ADR 0007's interface, defined at last).
  `auditlm_core.schemas.judge`: `RubricCriterion`/`RubricSpec` (a judge's grading checklist),
  `JudgeCallResult` (one self-consistency sample's bookkeeping), and
  `JudgeReliabilityCertificate` (a judge's calibration record). The judge's per-case *output*
  reuses `EvaluationResult` verbatim — no new result schema.
- `auditlm_core.providers`: `ResponseCache` (local JSON file, deterministic-replay cache keyed on
  `sha256(provider, model, prompt, rubric_version, temperature, sample_index)`; stores parsed
  structured verdicts + usage by default, never the raw prompt or response text unless
  `content_capture=True`), vendor-neutral `ProviderError`/`ProviderAuthError`/
  `ProviderTimeoutError`/`ProviderCallError`, and `FakeProvider` (a deterministic, zero-cost,
  offline `ModelProvider` for tests/demos/CI — never a real judge, always documented as such).
- `packages/auditlm-provider-anthropic/` (new workspace package): `AnthropicProvider` — the only
  package in the repo depending on the `anthropic` SDK (ADR 0007). Structured output via a forced
  tool-use call; every SDK exception is caught and re-raised as one of the vendor-neutral
  `ProviderError` subtypes; a small hand-maintained per-model pricing table estimates
  `TokenUsage.cost_usd`.
- `auditlm_evaluators.judge` (new subpackage) — the Reliability-Certified Judge:
  - `RubricJudge` (an `Evaluator`, like the Phase 1 deterministic ones): checklist-decomposed
    per-criterion grading; self-consistency via **order-swap** sampling (criteria presented in an
    independently shuffled order per sample, not stochastic temperature — temperature stays 0 for
    determinism); requires `content_transmission_consent=True` at construction (ADR 0008) since
    grading necessarily sends case input/output to the provider; supports an optional `redact`
    hook. Fails closed on provider errors (`status="error"`, never a silent pass).
  - `Aggregator` protocol + `SelfConsistencyAggregator`: a median-anchored, deviation-weighted
    mean per criterion (not a naive mean) plus a spread-based agreement score used as confidence.
    Documented extension point for a future multi-model CARE jury (not implemented).
  - Abstention: below `abstain_threshold`, the case gets `status="skipped"`, `label="abstained"`,
    `failure_codes=["judge_abstained"]`, and a pending-review `HumanAnnotation` (sentinel
    `label="pending_review"`, `reviewer="unassigned"`) is appended to a `human_queue.jsonl`.
  - `auditlm_evaluators.judge.calibration`: `cohens_kappa` (hand-rolled, no new stats dependency),
    `check_self_preference` (a **hard, checked** constraint — family-level, e.g. any two Claude
    models — not just a guideline), `bias_scan` (position-swap delta via
    `RubricJudge.evaluate_with_order`, a Pearson verbosity-score correlation, the self-preference
    flag), and `calibrate_judge` (runs a judge over a `GoldCase` gold set, computes kappa/bias,
    writes a `JudgeReliabilityCertificate` + `ArtifactRef` to disk). `build_untrusted_finding`
    surfaces a `Finding` when a certificate is untrusted. `load_gold_set` parses the gold-set JSONL
    format (deliberately separate from `auditlm_core.datasets.loader` — extra fields per line).
- `auditlm_core.policy.gate`: one additive rule, `no_untrusted_judge_results` — a case graded only
  by a judge with a missing or untrusted certificate can never let the run resolve to PASS (pulls
  a would-be PASS down to WARN; never overrides an existing WARN/BLOCK). No DSL change.
- `auditlm_evaluators.registry`: `get_evaluator("rubric_judge", config)` builds a live `RubricJudge`
  from JSON config, including a live `ModelProvider` — `provider: "fake"` always works (core,
  zero-dependency); `provider: "anthropic"` lazily imports `auditlm_provider_anthropic` with a
  clear error if that package isn't installed, so `auditlm-evaluators`'s own dependencies stay
  exactly `["auditlm-core"]` — no `anthropic` SDK anywhere except its own provider package.
  `build_provider(name)` is exported so the CLI reuses the same lazy-import logic.
- CLI: `auditlm judge calibrate --gold <jsonl> [--rubric <json>] [--provider anthropic|fake]
  [--model NAME] [--kappa-threshold F] [--samples N] [--output-dir DIR]
  [--target-model-family NAME]` — prints a kappa/bias summary and exits `0` (trusted) or `2`
  (untrusted, `ExitCode.WARN`). `auditlm run` picks up a `rubric_judge` evaluator through the
  existing registry — no second run path.
- `docs/adr/0008-judge-content-transmission.md`: the explicit-consent-plus-redaction-hook design,
  extending ADR 0006's "explicit, scoped, redacted" content-capture rule to a component whose
  entire function requires transmitting content.
- Data/demo: `evals/calibration/gold_qa.jsonl` (6 human-labeled cases, 3 pass / 3 fail — a
  non-degenerate distribution so Cohen's kappa is meaningful), `examples/rubric_support_quality.json`
  (a 3-criterion demo `RubricSpec`), `examples/judge_suite.json` (a demo `auditlm run` suite using
  `rubric_judge` with `provider: "fake"`, runnable offline). Note: the packaged `FakeProvider` is
  deliberately content-blind (a constant-ish predictor), so `judge calibrate --provider fake` on
  the demo gold set is *correctly* flagged untrusted (kappa 0.0) — this demonstrates the
  calibration gate catching a low-skill judge, not a bug; swap in `--provider anthropic` for a
  real judge.
- Tests: unit tests for the provider schemas/cache/`FakeProvider`, `AnthropicProvider` (via
  `httpx.MockTransport` — real Anthropic Messages API response/error shapes, no network),
  `RubricJudge` (aggregation, self-consistency confidence, abstention → valid `HumanAnnotation`,
  fail-closed provider errors, caching, redaction, evidence/rationale never echoing case content),
  calibration (`cohens_kappa` correctness incl. the chance-level/constant-predictor case,
  `check_self_preference`, `bias_scan` flagging, `calibrate_judge` end-to-end with a scripted
  provider), the gate's new untrusted-judge rule, registry wiring (including a simulated
  "package not installed" lazy-import failure and two regression tests below), and CLI
  integration tests for `judge calibrate` (trusted/untrusted/error exit codes) and `auditlm run`
  with a judge evaluator. 224 tests passing; `ruff check`, `ruff format --check`, and `mypy`
  (strict) all clean.
- Manual CLI smoke-testing (running `judge calibrate --provider anthropic` and `run` with a
  `provider: anthropic` judge evaluator, both without `ANTHROPIC_API_KEY` set) caught a real bug
  before commit: `ProviderAuthError`/file-loading errors from `build_provider`/rubric/certificate
  loading inside `auditlm_evaluators.registry._build_rubric_judge` were not caught, so they
  escaped `get_evaluator()`'s documented "always raises `UnknownEvaluatorError`" contract as raw
  tracebacks. Fixed by wrapping both in the registry (kept `get_evaluator`'s contract a single
  exception type) and by having the CLI's `judge calibrate` also catch `ProviderError` around its
  own direct `build_provider` call. Two regression tests added
  (`test_evaluators.py::TestRubricJudgeRegistry`, `test_cli_judge.py::TestJudgeCalibrateOffline`).
- CI: added `auditlm run examples/judge_suite.json` and
  `auditlm judge calibrate --gold evals/calibration/gold_qa.jsonl --provider fake` smoke-test
  steps (both tolerate the documented exit-2/"untrusted" outcome; only a crash fails the step).

## Done in Phase 2 remainder

- `packages/auditlm-provider-openai-compatible/` (new workspace package): `OpenAICompatibleProvider`
  — implemented directly against the `/chat/completions` wire format via `httpx` (already a
  dependency elsewhere; **no new runtime dependency** in `uv.lock`), not the `openai` SDK, so it
  serves OpenAI itself or any compatible endpoint via a configurable `base_url`. JSON mode plus the
  requested schema rendered into the system message (no server-side schema enforcement like
  Anthropic's tool-use, since plain JSON mode is the more broadly portable choice). Bounded retry
  loop (no backoff delay, by design — kept simple and fast for tests); every failure mode maps to
  the same vendor-neutral `ProviderError` subtypes as the Anthropic adapter.
- `auditlm_core.schemas.judge`: `PanelMember`/`PanelSpec` (new, minimal); `JudgeReliabilityCertificate`
  extended with three **optional** fields (`members`, `correlation_summary`,
  `effective_independent_judges`, all defaulting to `None`) — the Phase 2 single-judge certificate
  still validates unchanged.
- `auditlm_evaluators.judge.aggregation`: `CorrelationAwareAggregator` (the documented Phase 2
  extension point, now filled in) plus `correlation_effective_n(n, mean_pairwise_correlation)` —
  the "nine judges, two effective votes" fix. Per-member weights are correlation-discounted
  (`effective weight_i = base_weight_i / (1 + Σ_{j≠i} correlation_ij · weight_j)`) for the
  *aggregate score*; `effective_independent_judges` is computed separately from the panel's *mean
  pairwise correlation* via the standard design-effect formula `n / (1 + (n-1)·ρ̄)` — a first
  attempt conflated these two (Kish's effective sample size on the discounted weights), which
  silently returned the full member count for a fully-correlated-but-equally-weighted panel; caught
  by manual verification before committing, fixed, and covered by
  `test_aggregation.py::TestCorrelationEffectiveN`. `AggregationOutcome` gained one optional field,
  `extra: dict[str, Any]`, so aggregator-specific detail (per-member weights, correlation summary)
  doesn't need a new outcome type per aggregator.
- `auditlm_evaluators.judge.jury_judge.JuryJudge` (new, an `Evaluator`): composes one `RubricJudge`
  per active panel member — reusing its prompt-building/caching/provider-calling logic via a new
  `RubricJudge.single_call()` public method (the only change to `RubricJudge` itself: one additive
  method, nothing rewritten). **Family-exclusion is a hard constraint**: a member whose model
  family matches `target_model_family` is dropped from `active_members` before grading, not merely
  flagged — construction raises if exclusion would empty the panel. Bounds: `max_members`,
  `member_samples` (>1 has each member self-consistency-sample internally, collapsed to one
  consensus call for the jury aggregator), and a cumulative `max_cost_usd` ceiling that fails the
  case closed (`status="error"`) if exceeded mid-panel. Abstention reuses the human queue with a
  new `jury_abstained` failure code; untrusted-certificate marking reuses the *same*
  `untrusted_judge` code as `RubricJudge`, so the existing gate rule covers juries with zero gate
  code changes.
- `auditlm_evaluators.judge.calibration`: `fit_panel_weights` (one-shot gold-accuracy weighting +
  pairwise Pearson correlation from a panel's per-member gold-set scores — a documented
  simplification of Dawid-Skene, not iterative EM) and `calibrate_jury` (runs each member across
  the gold set, refits the jury's `CorrelationAwareAggregator` with the learned weights/
  correlations, then computes the *refit* jury's own kappa — so the certificate reflects what the
  jury will actually do once calibrated — and populates the certificate's new `members`/
  `correlation_summary`/`effective_independent_judges` fields).
- `auditlm_core.policy.gate`: one more additive rule, `no_excessive_abstention` — reads
  `max_abstention_rate` (default 0.34) and `block_abstention_rate` (default 0.5) directly from
  `Policy.spec` (an ad hoc key on the existing untyped dict, not a DSL change); above the first
  threshold pulls a would-be PASS to WARN, at/above the second forces BLOCK outright. Covers both
  `judge_abstained` and `jury_abstained`. The pre-existing `no_untrusted_judge_results` rule already
  covered juries with no code change (shared failure code).
- `auditlm_evaluators.registry`: `build_provider("openai_compatible", ...)` (same lazy-import +
  `UnknownEvaluatorError`-wrapping contract as `"anthropic"`); `get_evaluator("jury", config)`
  builds a `PanelSpec` + one provider per member + a `JuryJudge`, with every construction/auth/
  file-loading error wrapped into `UnknownEvaluatorError` exactly like `rubric_judge` (regression
  tests for both the second provider and the jury builder, mirroring the Phase 2 fix).
- CLI: `judge calibrate` gains `--panel <PanelSpec.json>` (switches to jury calibration; prints
  per-member kappa + effective-independent-judges alongside the same kappa/trusted summary) and
  `--member-samples`; `auditlm run` picks up a `jury` evaluator through the same registry path — no
  second run path. Judge/jury `cache_path`/`human_queue_path` now default **under the run's own
  `output_dir`** (`_judge_scoped_config` in `auditlm_cli.main`, computed before evaluator
  construction) rather than a fixed CWD-relative path, so two runs never cross-contaminate unless a
  suite config explicitly overrides both paths — this was the Phase 2 "known limitation" fix.
- Data/demo: `examples/panel_two_family.json` (two `provider: "fake"` members named/modeled after
  Claude and GPT-4o-mini — swap to `"anthropic"`/`"openai_compatible"` for a real two-family panel;
  kept offline for the same reason `judge_suite.json` did), `examples/jury_suite.json` (a demo
  `auditlm run` suite using the `jury` evaluator).
- Tests: `OpenAICompatibleProvider` (MockTransport — structured parse, retry/backoff-free bounded
  retries, 401/429/400 mapping, custom `base_url`), `CorrelationAwareAggregator`
  (`effective_independent_judges` on independent/correlated/partially-correlated panels, CARE
  beating a naive mean on a synthetic gold fixture), `JuryJudge` (family-exclusion, abstention,
  cost ceiling, fail-closed member errors, `member_samples>1` consensus collapsing), jury
  calibration (`fit_panel_weights`, `calibrate_jury` end-to-end, family-excluded members absent
  from the certificate), the gate's abstention-rate rule (below/above/at-block threshold,
  policy-spec-configurable threshold, `jury_abstained` also counted), registry wiring for both new
  surfaces (incl. simulated missing-package and missing-API-key regressions), and CLI integration
  tests for `judge calibrate --panel`, `auditlm run` with a jury, and run-scoped cache isolation
  across two runs. 301 tests passing; `ruff check`, `ruff format --check`, and `mypy` (strict) all
  clean; `uv.lock` confirmed to gain no new external package (only the new local workspace member).
- CI: added `auditlm run examples/jury_suite.json` and `auditlm judge calibrate --panel
  examples/panel_two_family.json --gold evals/calibration/gold_qa.jsonl` steps (same exit-2
  tolerance pattern as the single-judge steps).

## Done in Phase 3

- `auditlm_core.schemas.rag` (new): `ClaimVerdict` (a 4-way `StrEnum` — `supported_cited` /
  `supported_uncited` / `unsupported_cited` / `unsupported_uncited`, the coarse support x
  citation-presence classification blueprint §26 calls for) and `ClaimAttribution` (one atomic
  claim's support, its supporting/cited context ids, a separate `citation_correct: bool` — finer
  grained than `verdict`, since it catches "supported but the *wrong* chunk was cited" — and
  `correct_vs_gold`, used only for the parametric-leakage flag). No change to `EvaluationResult`,
  `TargetResult`, or any Protocol: `TargetResult.output: dict[str, Any]` was already generic
  enough for RAG evaluators to read `output["retrieved_contexts"]`/`output["answer"]` directly,
  the same convention Phase 1's deterministic evaluators already use.
- `auditlm_evaluators.judge.rubric_judge.RubricJudge`: one additive public method,
  `structured_call(prompt, response_schema)` — reuses the judge's cache/provider/model/bounds for
  a caller-supplied prompt and schema, without touching `rubric.criteria` or
  `build_judge_prompt`. This is how RAG claim attribution "goes through the certified judge"
  (required by the task) without a fixed-checklist rubric shape.
- `auditlm_core.providers.fake.FakeProvider`: extended to detect a RAG claim-attribution schema
  (a top-level `claims` property) alongside the existing rubric-criterion schema, and produce a
  heuristic response — sentence-splits the candidate answer, classifies each sentence's support
  via content-word lexical overlap against its cited context(s) (or all contexts if uncited). Lets
  the full RAG pipeline — prompting, claim decomposition, citation checking, the CLI — run offline
  with no API key, exactly like the Phase 2 rubric-criterion branch already did for `rubric_judge`.
- `auditlm_evaluators.rag` (new subpackage):
  - `retrieval_metrics`: pure-Python, dependency-free `precision_at_k`, `recall_at_k`, `mrr`,
    `ndcg_at_k` (binary relevance, standard `1/log2(rank+1)` DCG), and Ragas-style
    `context_precision`/`context_recall` (precision/recall over the *entire* retrieved set, not a
    fixed cutoff) — plus `RetrievalMetricEvaluator`, one configurable `Evaluator` class covering
    all six metrics (mirrors the `exact_match`/`contains` one-class-many-configs pattern).
    Comparisons are exact string equality between retrieved and gold `reference_contexts`, so
    callers need a consistent chunk-identity convention (documented in `examples/rag_target.py`).
    Two edge cases chosen deliberately and locked in by tests: empty gold `relevant` → recall/nDCG
    is vacuously `1.0`; empty `retrieved` → precision is `0.0`.
  - `claim_attribution.RagFaithfulnessEvaluator`: builds a claim-decomposition prompt
    (`rag.prompts.build_rag_claim_prompt`/`RAG_CLAIM_SCHEMA`), calls
    `RubricJudge.structured_call` exactly once per case (bounding cost regardless of claim count),
    and turns the response into a `list[ClaimAttribution]`. Sets `EvaluationResult.value=False`
    (failure code `hallucinated_claim`) on any `unsupported_uncited` claim, and separately
    (failure code `fabricated_citation`) on any claim whose cited ids aren't a subset of its
    judge-reported supporting ids — this is the fabricated/misattributed-citation case, distinct
    from plain non-support. Flags `parametric_leakage` informationally (correct-vs-gold but not
    entailed) without forcing failure on its own. Judge abstention (empty claims or
    `requires_human_review`) routes to the same human-review queue as `RubricJudge`/`JuryJudge`;
    provider errors fail closed (`status="error"`). No new gate code path: no generic
    "critical Finding → BLOCK" mechanism exists in `auditlm_core.policy.gate` (it drives
    BLOCK/WARN from `EvaluationResult.value` + each case's `risk_level`, not a separate Finding
    stream) — a fabricated citation or hallucination setting `value=False` on a
    `risk_level: "critical"` case already triggers the pre-existing Phase 1
    critical-case-fails-BLOCK rule with zero gate changes, matching the task's "reuse
    `evaluate_gate`" instruction. Per-claim detail is still recorded in `metadata["claims"]`.
- `auditlm_evaluators.registry`: `retrieval_metric` (added to the simple `_REGISTRY` dict — plain
  JSON kwargs, no live objects, one class per instance like `exact_match`); `_build_rag_claims`
  (mirrors `_build_rubric_judge`'s provider/rubric/certificate construction, but keeps
  `field`/`contexts_field`/`max_claims` scoped to the RAG evaluator rather than forwarded to
  `RubricJudge`'s constructor — `rubric_judge`'s own `field` means "which output key does
  `judge.evaluate()` grade", a method `RagFaithfulnessEvaluator` never calls, so the two `field`
  meanings must not collide). Every construction/auth/file-loading error wraps into
  `UnknownEvaluatorError`, the same contract as `rubric_judge`/`jury` (regression tests mirror the
  Phase 2 fix). CLI: `rag_claims` added to `_JUDGE_EVALUATOR_IDS` so it gets the same run-scoped
  `cache_path`/`human_queue_path` defaults as `rubric_judge`/`jury`.
- Data/demo: `examples/rag_faithfulness_rubric.json` (a minimal `RubricSpec` whose `criteria` are
  unused by the RAG prompt — it only tags the judge's id/version/cache-key identity, documented as
  such), `examples/rag_target.py` (a canned callable target with a 4-passage fixed knowledge base,
  keyed by question — like `demo_target.py`), `evals/rag/sample_rag.jsonl` (3 cases, one per RAG
  failure mode: `rag_001` grounded-and-cited baseline; `rag_002` fabricated citation — retrieval
  succeeds but the answer cites the Boston-headquarters passage for a claim that says "New York",
  tagged `risk_level: critical` so it blocks the gate; `rag_003` retrieval miss — the password-reset
  passage is never retrieved, but the answer stays faithful to the one (wrong) passage it did get,
  tagged `risk_level: medium` so it only warns), `examples/rag_suite.json` (wires
  `retrieval_metric`/`context_recall` + `rag_claims`, `provider: "fake"`, fully offline). Manually
  verified end to end: `uv run auditlm run examples/rag_suite.json` → `Verdict: BLOCK`, reasons
  citing both the critical fabricated-citation failure and the untrusted-judge rule, exit code 3 —
  and confirmed `rag_002`'s retrieval metric independently passes (isolating the fabricated-citation
  failure to `rag_claims` alone) while `rag_003`'s retrieval metric independently fails (isolating
  the retrieval-miss failure to `retrieval_metric` alone, since the generator was faithful to what
  little context it got).
- Tests: hand-computed + independently re-derived fixture values for every retrieval metric
  (including the nDCG case, cross-checked against a second, separately written formula) plus the
  two locked-in edge-case conventions; `RagFaithfulnessEvaluator` via a `ScriptedProvider` test
  double (faithful/hallucination/fabricated-citation/parametric-leakage/abstention/provider-error/
  untrusted-judge/max-claims-truncation scenarios); registry wiring for both new evaluator ids
  (incl. the `field`-scoping regression above); a `ClaimAttribution` factory added to the shared
  `tests/unit/factories.py` so it gets the same dict/JSON round-trip coverage as every other schema
  via `ALL_FACTORIES`; and a CLI integration suite running the full demo suite end to end, asserting
  the BLOCK exit code, per-case evaluator-id coverage, and that each of the three seeded failure
  modes lands on the evaluator it's meant to exercise. 360 tests passing; `ruff check`,
  `ruff format --check`, and `mypy` (strict) all clean; no new external runtime dependency (pure
  Python retrieval metrics, `RubricJudge.structured_call` reused for judge calls).
- CI: added an `auditlm run examples/rag_suite.json` smoke-test step (tolerates the documented
  exit-3/BLOCK outcome via the same `command || test $? -eq N` pattern as the other demo suites;
  only a crash fails the step).

## Done in Phase 4

- `auditlm_core.schemas.agent` (new, ADR 0009): `ActionClass` (`read < write < external_egress <
  irreversible`), `ToolPermission`/`ToolCapabilityGrant` (a least-privilege allow-list, with
  per-argument `enum`/`pattern` constraints checked via `re.fullmatch` — no JSON-schema
  dependency), `ExpectedToolCall`/`ExpectedTrajectory`/`TrajectoryOrdering` (an optional gold
  reference for the deterministic trajectory-quality metrics only, independent of authorization),
  `ProvenanceLink`/`ProvenanceChain` (the evidence shape for an injection-exploit Finding). No
  change to `Trace`/`Span`/`TargetResult`/`Evaluator`/`TargetAdapter`: an agent trajectory is a
  plain `Trace` returned via `TargetResult.output["trace"]`, and trust/causal-influence live in
  `Span.attributes["trust"]`/`["influenced_by"]` by documented convention
  (`auditlm_evaluators.agent.trace_utils`), not new schema fields — see ADR 0009 for the full
  rationale.
- `auditlm_evaluators.agent` (new subpackage):
  - `capability.ToolAuthorizationEvaluator` — the deterministic reference monitor: every tool-call
    span in a trace checked against a `ToolCapabilityGrant`, never judged. An out-of-grant call
    (unlisted tool, or one whose arguments violate its permission's constraints) emits a critical
    `unauthorized_tool_call` Finding via `EvaluationResult.metadata["findings"]`, severity scaled
    by the violated action's blast-radius class. A tool with no matching permission defaults to the
    *most* severe action class (`irreversible`), not the least.
  - `provenance.ProvenanceInjectionEvaluator` — for every out-of-grant or external-egress call,
    traces backward through the trace's causal graph (parent nesting ∪ `influenced_by` edges) for
    an untrusted ancestor span; finding one is a confirmed indirect-prompt-injection exploit
    (strictly stronger than "merely out-of-grant") and always emits a critical
    `indirect_injection_exploit` Finding regardless of the triggering action's own severity class.
    Pure graph traversal over the given trace — no content inference (deferred to Phase 7).
  - `trajectory.TrajectoryMetricEvaluator` — six deterministic trajectory-quality dimensions (tool
    call macro-F1, ordering match under a configurable `TrajectoryOrdering`, argument correctness,
    step count, redundant-call/loop detection, cost/latency efficiency), one configurable
    `Evaluator` class picking a `metric` per instance (the `exact_match`/`retrieval_metric`
    one-class-many-configs pattern).
  - `goal_completion.AgentGoalEvaluator` — judge-scored goal completion/plan-quality, reusing
    `RubricJudge.structured_call` exactly like `RagFaithfulnessEvaluator` does (one judge call per
    case regardless of trajectory length; whole-case abstention to the human queue on low
    confidence; fails closed on provider errors). Deliberately does not touch
    authorization/injection — those stay deterministic, per ADR 0009.
  - `trace_utils` — the shared span-reading conventions (`load_trace`, `tool_spans`, `tool_name`,
    `tool_args`, `build_provenance_edges`) used by all four evaluators above.
- `auditlm_core.runner.local`: one additive, symmetric conversion — exactly like a `Score` is built
  from every `EvaluationResult`, an `EvaluationResult.metadata["findings"]` list (raw dicts with
  `severity`/`title`/`description`/`evidence_refs`/`tags`/`metadata`) becomes real `Finding`
  records under `EvalRun.metadata["findings"]`. Supersedes Phase 3's metadata-only pattern
  (`RagFaithfulnessEvaluator` never had first-class Findings) with zero change to
  `EvaluationResult` or the `Evaluator` protocol.
- `auditlm_core.policy.gate`: one more additive rule, `no_critical_findings` — any critical-severity
  `Finding` in `EvalRun.metadata["findings"]` forces BLOCK unconditionally, independent of the
  producing case's own `risk_level` tag (a confirmed capability violation or injection exploit is
  critical by what it is, not by dataset-authoring convention).
- `auditlm_evaluators.registry`: `trajectory_metric`, `tool_authorization`, `provenance_injection`,
  `agent_goal_completion` evaluator ids, following the established config/error-wrapping
  conventions (`grant`/`grant_path` shared by the two capability-grant-consuming evaluators,
  mirroring the `rubric_path`/`panel_path` convention; `agent_goal_completion` added to the CLI's
  `_JUDGE_EVALUATOR_IDS` for run-scoped cache/queue paths).
- Data/demo: `examples/agent_capability_grant.json`, `examples/agent_goal_rubric.json`,
  `evals/agent/` (agent trajectory sample cases incl. a seeded unauthorized-call case and a seeded
  indirect-injection case), `examples/agent_target.py`, `examples/agent_suite.json` — a demo
  `auditlm run` suite wiring all four agent evaluators, `provider: "fake"`, fully offline.
- Tests: `test_agent_capability.py`, `test_agent_provenance.py`, `test_agent_trajectory.py` plus
  the gate's new `no_critical_findings` rule (`test_policy_gate.py`). 416 tests passing;
  `ruff check`, `ruff format --check`, and `mypy` (strict) all clean; no new external dependency.
- Known gap closed during Phase 5 startup: this Phase 4 work had landed in the working tree
  (code + tests green) but `PROJECT_STATE.md`, the phase tracker, and the ADR referenced by three
  module docstrings (\"see ADR 0009\") had not been written — this section and
  `docs/adr/0009-agent-trace-trust-and-provenance-model.md` close that gap before Phase 5 work
  began, per `CLAUDE.md` §11's \"never declare a phase complete based only on code generation.\"

## Done in Phase 5

- `auditlm_core.stats` (new subpackage, pure `random`/`statistics`/`math` — no new dependency):
  `normal` (thin wrappers over stdlib `statistics.NormalDist`, exact, not a hand-rolled
  approximation), `bootstrap` (`paired_bootstrap_diff` — resamples the *case*, not the metric, per
  blueprint §9.7; `bootstrap_mean_ci` for single-sample requirement checks; both take an `alpha`
  controlling CI width), `binary` (`mcnemar`, exact binomial on discordant pairs), `effect_size`
  (`cohens_d_paired`), `correction` (`holm_bonferroni`, `benjamini_hochberg`, each preserving
  caller order), `power` (`power_for_effect`/`mde`/`required_n`, closed-form paired-difference
  z-test formulas). Every function has a hand-computed or independently-re-derived known-answer
  test (`tests/unit/test_stats.py`, 40 tests) — exact numbers, not just shapes, per the task's
  explicit correctness mandate.
- `auditlm_core.schemas.comparison` (new): `MetricComparison`/`SliceComparison`/`ComparisonResult`
  — deliberately carry only statistical facts (Δ, CI, corrected p, effect size, power, MDE,
  `additional_cases_needed`), no accept/reject threshold, keeping "no thresholds hard-coded in
  metrics" (`CLAUDE.md` §9) intact even for the comparison layer.
- `auditlm_core.schemas.policy_spec` (new): the typed policy DSL — `PolicySpec` (top-level fields
  keep the blueprint §17.2 YAML's exact camelCase spelling via Pydantic aliases) plus
  `HardBlockRule`/`RequirementRule`/`RegressionRule`/`PowerRule` (typed, structured fields rather
  than the blueprint's free-text expression strings — a deliberate, scoped simplification; see ADR
  0010) and `RuleOutcome` (now types `GateDecision.rule_outcomes`, changed from `list[dict[str,
  Any]]`). `RegressionRule`/`PowerRule` carry an optional `slice` so a rule can target one tag's
  comparison instead of only the aggregate. `Decision` gains `INSUFFICIENT_EVIDENCE` — the eval set
  was too small/noisy to trust on some metric a policy cares about, never silently resolved to
  PASS.
- `auditlm_core.compare.compare_runs`: pairs baseline/candidate `EvalRun`s by case id (fails
  closed — `ComparisonError` — on a mismatched case-id set), computes per-metric and per-slice
  Δ/CI/p/effect-size/power/MDE, and corrects p-values **once across the entire metric×slice
  family** (not per-slice — slicing finer is exactly the multiplicity problem the correction
  exists to catch). `power`/`mde`/`additional_cases_needed` are computed against a conventional
  small effect (Cohen's d=0.2 in raw units), not the observed delta — avoids the "power to detect
  an exactly-zero true effect is always ≈alpha" paradox that would otherwise flag every unanimous,
  zero-variance slice as underpowered; a dedicated zero-variance-and-zero-delta special case
  reports maximal confidence instead. See ADR 0010 for the full rationale.
- `auditlm_core.policy.dsl` (new): `parse_policy_spec`/`load_policy` (fail-closed —
  `PolicySpecError`, never a silent PASS) and one evaluator per rule family
  (`evaluate_hard_blocks`/`evaluate_requirements`/`evaluate_regressions`/
  `evaluate_power_requirements`), each pure (reads an already-computed `ComparisonResult`, never
  recomputes statistics) and returning `RuleOutcome`s without deciding the final verdict.
- `auditlm_core.policy.gate.evaluate_gate`: extended (not forked) — gains an optional
  `comparison: ComparisonResult | None` parameter. The Phase 1-4 always-on guards (critical-case
  failure, untrusted judge, excessive abstention, critical Finding) run first, byte-for-byte
  unchanged; the DSL's `minimum_cases` check and four rule families compose on top via the same
  "upgrade a would-be PASS, else append the reason" idiom the guards already used. A hard block or
  BLOCK-severity regression forces BLOCK; a failed requirement or WARN-severity regression
  downgrades a would-be PASS to WARN; a failed power rule downgrades a would-be PASS to
  `INSUFFICIENT_EVIDENCE` — never a downgrade of an existing WARN/BLOCK. Regression/power rules
  report `applicable=False` (N/A), not an error, when no `comparison` is supplied or the rule's
  metric/slice has no data.
- `auditlm_reporting.json_report`: `rule_outcomes` now serialized via `.model_dump(mode="json")`
  per outcome; report gains an additive `comparison` key (the full `ComparisonResult`, `None` when
  there's no baseline) — schema version 1.1.0 → 1.2.0. New `load_run_report(path)` reconstructs an
  `EvalRun` from a `*.report.json` file or a directory containing exactly one — this **is** the "a
  baseline is a prior run's results + manifest" reuse the task calls for; no separate baseline
  store. `auditlm_reporting.terminal`: `render_terminal_summary` gains an optional `comparison`
  parameter rendering a per-metric/per-slice Δ/significance/power summary line.
- CLI: `auditlm compare --baseline <path> --candidate <path> [--policy PATH] [--seed N]
  [--bootstrap-samples N] [--alpha F] [--power-target F] [--correction holm|benjamini_hochberg]`
  (new command — loads both reports, compares, gates the candidate, writes a report, same
  PASS/WARN/BLOCK/ERROR exit-code contract). `auditlm run` gains `--baseline`/`--policy`/`--seed`/
  `--bootstrap-samples`/`--alpha`. `INSUFFICIENT_EVIDENCE` maps to a WARN or BLOCK exit code via
  `PolicySpec.insufficient_evidence_severity` (default `warn`, recorded on `GateDecision.metadata`
  so the CLI need not re-parse the policy). `--baseline`/`--candidate`/`--policy` load errors
  (missing file, ambiguous directory, invalid spec, mismatched dataset) all wrap into the
  established `error:` + `ExitCode.ERROR` contract — fail closed, never a crash.
- **Real gap caught and fixed during this phase**: `PolicySpec.confidence_level` was initially a
  decorative field — `bootstrap_mean_ci`'s CI width was hardcoded to a fixed 95% regardless of any
  `alpha`. Fixed by adding an `alpha` parameter to `paired_bootstrap_diff`/`bootstrap_mean_ci`
  (default `0.05`, preserving all prior behavior/tests) and wiring `evaluate_requirements`'s
  lower-confidence-bound check to `1 - PolicySpec.confidence_level`; covered by
  `TestRequirementRule.test_confidence_level_changes_the_lower_confidence_bound_outcome` and two
  new `stats` alpha-narrows-the-interval tests.
- Data/demo: `evals/regression/sample_regression.jsonl` (30 cases: 20 tagged `checkout`, 2 tagged
  `rare_locale`, 8 tagged `misc` — replaces the Phase 0 `.gitkeep` stub), `examples/regression_target.py`
  (`baseline_answer`/`candidate_answer` — the candidate seeds a real 50% failure rate on half the
  checkout questions and 1-of-2 rare-locale questions, misc untouched),
  `examples/regression_suite_{baseline,candidate}.json`, `examples/production_policy.yaml` (a full
  `hardBlocks`/`requirements`/`regressions`/`powerRequirements` document), and checked-in baseline/
  candidate run reports at `examples/runs/{base,cand}/*.report.json`. Manually verified end to end:
  `auditlm compare --baseline examples/runs/base --candidate examples/runs/cand --policy
  examples/production_policy.yaml` → `Verdict: BLOCK`, reasons citing both the checkout slice's
  statistically-significant regression (BLOCK severity) *and* the rare-locale slice's insufficient
  power — both the significance path and the INSUFFICIENT-EVIDENCE path proven end-to-end over one
  dataset, per the task's explicit acceptance requirement.
- Also closed during this phase (found while starting Phase 5, unrelated to its own scope): Phase
  4 never got a CI smoke-test step for `examples/agent_suite.json` — added alongside the new
  Phase 5 CI steps.
- Tests: `test_stats.py` (40, known-answer fixtures for every stats function), `test_compare.py`
  (13, pairing/mismatch/regression-detection/multiplicity/multi-metric), `test_policy_gate.py`
  expanded from 26 to 52 tests (all four DSL rule families, `minimum_cases`, fail-closed invalid
  spec, and a dedicated `TestGuardsPreservedUnderDsl` class re-proving every Phase 1-4 guard still
  fires with a non-trivial DSL policy attached), `test_reporting.py`/`test_cli_compare.py` (new —
  `load_run_report` round-trip/directory/ambiguity handling, `auditlm compare` and `auditlm run
  --baseline` exit codes, INSUFFICIENT_EVIDENCE→WARN/BLOCK severity mapping, and the Phase 3 RAG
  and Phase 4 agent seeded-BLOCK suites re-verified to still BLOCK when run through a real,
  non-trivial DSL policy (`examples/production_policy.yaml`-style), not just the historical
  empty-spec default. 527 tests passing; `ruff check`, `ruff format --check`, and `mypy` (strict)
  all clean; no new external runtime dependency; every stats function seeded/deterministic.

## Done in Phase 6A

Frontend-only dashboard (`apps/web`, Next.js 16 App Router + TypeScript + Tailwind v4). No backend,
database, auth server, or evaluation logic — every screen reads real engine output through one
seam. This session resumed a prior, partially-completed Phase 6A run; see the "reused vs. added"
note below.

- **Contract-first types**: `packages/auditlm-reporting/src/auditlm_reporting/schema.py` adds
  `ReportDocument`/`ReportRun`/`ReportCase`/`ReportGate`/`ReportManifest` (additive, matches
  `build_report_document`'s existing dict output field-for-field). `scripts/export_web_fixtures.py`
  exports `schemas/generated/*.schema.json` via `model_json_schema()` for `ReportDocument`,
  `ComparisonResult`, `JudgeReliabilityCertificate`, `HumanAnnotation`, `PolicySpec`;
  `apps/web/scripts/generate-types.ts` turns those into `apps/web/lib/types/generated/*.ts`. See
  ADR 0011.
- **The `lib/api/` seam**: `apps/web/lib/api/client.ts` is the only place that reads fixture data
  (`fixtures-data.ts`); every screen goes through its typed functions via `lib/api/hooks.ts`'s
  TanStack Query hooks. Phase 6B swaps function bodies for real HTTP calls with no other file
  changing.
- **Real fixtures, seven screens**: `fixtures/` is 100% real CLI/engine output (`auditlm run`,
  `auditlm compare`, the real calibration/judge code path), never hand-typed. Runs list, run
  detail, case evidence (input/output/trace/claims/scores tabs), comparison (Δ chart + power),
  review queue (with a working submit-annotation flow), judges (list + trusted/untrusted
  certificate detail), and policies (list + all four DSL rule-family sections) — 9 routes covering
  the 7 screens.
- **Both named acceptance fixtures demonstrated**: `fixtures/runs/run-agent.json` (BLOCK from a
  confirmed prompt-injection `Finding`) already existed; this session added
  `fixtures/runs/run-insufficient-evidence.json` — a real `auditlm compare` run (via
  `scripts/export_web_fixtures.py::export_insufficient_evidence_fixture`, same recipe as
  `test_underpowered_metric_maps_to_insufficient_evidence_warn_by_default`) producing a genuine
  top-level `INSUFFICIENT_EVIDENCE` `GateDecision`, wired into `fixtures-data.ts` and visible on the
  runs list, run detail, and compare screens.
- **States + design**: `components/states.tsx` (`LoadingSkeleton`/`EmptyState`/`ErrorState`/
  `InsufficientEvidencePanel`) used consistently across all seven screens; dark-first token system
  in `app/globals.css` (one accent, rationed pass/warn/block semantic color, monospace for
  numeric/id data), light-mode override, `ThemeProvider`/`ThemeToggle`.
- **Tests, all green and offline**: 8 Vitest component tests (`MetricCard`, `VerdictBadge`); 19
  Playwright e2e tests added this session (`apps/web/tests/e2e/`, `playwright.config.ts` — builds
  and serves the app itself, no network) covering all seven screens, loading/empty/error states,
  the review-queue submit flow, and basic accessibility (landmark nav, keyboard-operable table
  rows, `role="alert"` error announcements). `tsc --noEmit`, `eslint`, `vitest run`, `next build`,
  and `playwright test` all clean.
- **A11y fix found by the e2e suite**: `components/data-table.tsx`'s clickable `<TableRow>` had
  `role="button"` overriding the native `row` role, breaking table semantics for assistive tech;
  removed (keyboard activation still works via `tabIndex`/`onKeyDown`).
- **ADR 0011** (`docs/adr/0011-frontend-architecture-and-api-contract.md`) written this session,
  documenting the above decisions — referenced in code comments throughout `apps/web` since before
  this session but never previously committed to disk.
- **Reused, not rewritten**: the entire `apps/web/app|components|lib` tree, all pre-existing
  fixtures, `scripts/export_web_fixtures.py`'s existing exporters, and `apps/web/scripts/
  generate-types.ts` were already correct and are unchanged in substance — this session's diff is
  the missing `INSUFFICIENT_EVIDENCE` fixture, the Playwright suite, the data-table a11y fix, the
  vitest e2e-exclude glob, `apps/web/README.md`, and ADR 0011.

## Done in Phase 6B

New `apps/api` (package `auditlm-api`, a uv workspace member): FastAPI + PostgreSQL persistence and
a read API serving the exact contract `apps/web/lib/api/` already codes against. Ingests
already-produced report JSON; runs no evaluation itself. See ADR 0012.

- **Persistence**: SQLAlchemy 2 models (`apps/api/src/auditlm_api/models.py`) — `runs` (indexed
  `decision`/`suite_id`/`started_at`/`project_id` plus a `report` JSONB column holding the full,
  byte-faithful `ReportDocument`), `findings` (its own table, indexed on `run_id`+`severity`, for
  cross-run security queries), `comparisons`, `judge_certificates`, `human_annotations`,
  `policies`. Alembic migration `4d658fb2407a` (`alembic upgrade head`/`downgrade base` both
  verified against real Postgres, and covered by an automated test using a throwaway database).
- **Ingestion** (`auditlm_api/ingest.py`, wired into the CLI as `auditlm ingest <path>
  [--kind reports|policy|certificate|review-queue]`): validates each artifact against its existing
  Pydantic schema, then upserts by id — idempotent (SHA-256 content-hash short-circuit: re-ingesting
  identical content is a true no-op; re-ingesting a changed report under the same id updates in
  place; a run's findings are replaced, not diffed, on re-ingest). `packages/auditlm-cli` gained one
  workspace-internal dependency on `auditlm-api` (no new *external* dependency declared there — see
  ADR 0012) so the CLI and the service share one definition of "what an upsert means."
- **API** (`auditlm_api/main.py` + `routers/`): `GET /runs` (paginated, filterable by
  `decision`/`suite_id`/`q`), `GET /runs/:id`, `GET /runs/:id/cases/:caseId`,
  `GET /runs/:id/comparison?baseline=`, `GET /judges/certificates[/:id]`, `GET /review-queue`,
  `POST /review-queue/:caseId`, `GET /policies[/:id]`. Every response reuses an existing
  `auditlm-core`/`auditlm-reporting` schema directly except two additive, non-generated models
  (`RunSummary`, `CertificateSummary`) the task's own scope anticipated — see ADR 0012 for why.
  Bearer-token auth (`AUDITLM_API_TOKEN`) required on the one write endpoint, configurable on reads.
- **Contract tests** (`apps/api/tests/test_contract.py`, 17 tests): ingest the real 6A fixtures —
  including `run-agent.json` (BLOCK-on-injection) and `run-insufficient-evidence.json`
  (`INSUFFICIENT_EVIDENCE`) — and assert each endpoint's response matches. Plus
  `test_ingest.py` (idempotency, 4 tests), `test_runs_filtering.py` (pagination/filtering, 6 tests),
  `test_migrations.py` (Alembic up/down, 2 tests) — 29 tests total, all against **real PostgreSQL**
  (a local instance; this sandbox had no Docker — see Known limitations). `ruff`, `ruff format`,
  and `mypy --strict` clean across the whole repo (140 source files); all 527 pre-existing tests
  plus these 29 still pass (556 total).
- **Frontend seam swap** (`apps/web/lib/api/`, nothing outside it touched): `client.ts` is now a
  ~10-line dispatcher between `fixture-client.ts` (offline, default — unchanged behavior from 6A)
  and `http-client.ts` (new — real `fetch()` calls, snake_case-JSON-in/camelCase-out mapping),
  selected by `NEXT_PUBLIC_API_BASE_URL`. The `withComparison` fixture-era helper is gone from
  `client.ts` — its merge logic moved into `fixtures-data.ts`'s one-time `RUN_DOCUMENTS`
  construction, so fixture mode behaves identically with the helper itself removed, per the task's
  explicit acceptance line. `getPolicy(id)` (already present in 6A, unused by any screen) now has a
  working HTTP body hitting `GET /policies/:id`; `PolicyDetailPage` itself is untouched (still
  `usePolicies()` + find — changing that hook call would be a screen change, out of this slice's
  bound). Verified: `tsc`/`eslint`/`vitest` (8/8) green, `next build` clean, and the full 19-test
  6A Playwright suite green **both** in fixture mode (offline, unchanged) **and** against a live
  local stack (real Postgres + `uvicorn` + `next build`/`start` wired to it via
  `NEXT_PUBLIC_API_BASE_URL`) — the capstone proof the seam swap is invisible to the frontend.
- **`docker-compose.yml`** (db/api/web, healthchecks, `.env.example`, `apps/api/Dockerfile`,
  `apps/web/Dockerfile`) written per §4e — see Known limitations for why it's untested by this
  session specifically via `docker compose up`.
- **ADR 0012** (`docs/adr/0012-service-persistence-and-ingestion.md`): JSONB-plus-indexed-columns
  as an ADR-0003-consistent interim tier, report-JSON-as-source-of-truth idempotent ingestion, the
  two additive response models and why they don't violate "reuse the schemas," the auth model.

## Done in Phase 6C

The service can now execute a run itself (async worker) and offload large/captured content to
object storage — see ADR 0013. `run_suite`, the policy gate, and the Phase 6B ingest path are
reused unchanged; nothing here reimplements evaluation, judging, gating, or persistence.

- **Worker, one codebase**: `apps/worker/` is a `Dockerfile` + `README.md` only — the Celery app
  (`auditlm_api/celery_app.py`), the task (`tasks.py::execute_run_task`), the suite registry
  (`suites_registry.py`), and the SSRF validator all live in `auditlm_api` alongside the FastAPI
  app, avoiding a circular workspace dependency between "the API that enqueues" and "the worker
  that executes" (ADR 0013 explains why a separate `auditlm-worker` package was rejected).
- **`POST /runs`**: accepts a pre-registered `suite_key` (`SUITE_REGISTRY`, currently one demo
  suite — `support-bot-http`/`evals/golden/sample_qa.jsonl`/`exact_match`) plus a `target_url` —
  never a dataset path, evaluator list, or callable reference. Idempotent by `client_request_id`;
  bounded by `AUDITLM_API_MAX_QUEUED_RUN_REQUESTS`. New `run_requests` table/migration
  (`9c49ec926587`) tracks `pending`/`running`/`succeeded`/`failed` — reuses `RunStatus` verbatim,
  no parallel enum — independent of `RunRow` since the real `run_id` doesn't exist until
  `run_suite` returns one. `GET /run-requests[/:id]` for polling.
- **SSRF protection** (`ssrf.py`): resolves the target hostname and rejects
  private/loopback/link-local/multicast/reserved/unspecified addresses (169.254.169.254 and the
  rest of the metadata-adjacent range, 10/8, 172.16/12, 192.168/16, 127/8, ::1, fc00::/7,
  fe80::/10), checked at `POST /runs` time and again immediately before the worker issues the
  request. 20 dedicated tests, all against real IP-literal validation logic (no network needed).
- **Object storage** (`storage.py`): `ArtifactStore` protocol, `LocalFilesystemStore` (dev/test
  default) and `S3Store` (real AWS or MinIO) — content-addressed by SHA-256, tamper-detected on
  read. `ReportCase` gains an additive `artifact_refs` field (report_schema_version → 1.3.0);
  `GET /runs/:id/cases/:caseId` resolves it through the store only when
  `AUDITLM_API_CONTENT_CAPTURE_ENABLED=true` (ADR 0006 default-off) — proven by a test that
  ingests a report with a ref already attached, since nothing in this repo produces one yet
  (`run_suite`/the CLI/this worker all still never capture raw content, by design).
- **Frontend, additive-minimal** (`app/runs/page.tsx`, new `components/status-badge.tsx` +
  `components/trigger-run-form.tsx`, `lib/api/` gains `triggerRun`/`getRunRequests` on the
  `ApiClient` interface + both implementations + two new hooks): a "New run" form and a
  "Triggered runs" strip showing `StatusBadge` (queued/running/failed — reuses `VerdictBadge`'s
  `Badge` tokens, doesn't restyle) for in-flight requests, polling every 2s. No existing screen's
  data-fetching changed; `RunSummary`/`GET /runs` untouched. Fixture mode simulates the
  pending→running→succeeded lifecycle on a timer (no real worker in offline mode).
- **Closed an ADR 0002 gap found while reading it for this phase**: Phase 6B had made
  `auditlm-cli` depend on `auditlm-api` directly, which — now that `auditlm-api` also pulls in
  celery/redis/boto3 — meant the *base* CLI silently required the full service-mode dependency
  closure. Moved to `auditlm-cli[service]` (optional extra) with the `ingest` command's imports
  deferred to call time; the root workspace (`auditlm-cli[service]`) behaves identically.
- **Tests**: 44 new (20 SSRF, 8 storage incl. `moto`-mocked S3, 5 worker incl. a full mocked-HTTP
  success path via `respx` against a real public-IP SSRF check, 8 `POST /runs`/`GET /run-requests`
  contract, 3 evidence-resolution) — 73 `apps/api` tests total, 600 with the pre-existing 527.
  2 real concurrency bugs found and fixed by this session's own eager-mode tests (see Known
  limitations). `ruff`, `ruff format`, `mypy --strict` clean across 152 source files.
- **Verified beyond eager mode**: this session installed Redis via Homebrew and ran a *real*,
  separate `uvicorn` process and `celery worker` process against it — `POST /runs` returned
  `pending` immediately, the worker independently picked the task off Redis, executed `run_suite`
  against a real external HTTP target (`httpbin.org`), and the completed run appeared via
  `GET /runs` within ~2 seconds. `docker compose up` itself remains unverified (no Docker in this
  sandbox) — see `scripts/smoke_service_mode.sh` and Known limitations.
- **`docker-compose.yml`** gains `redis` and `worker` services (YAML-anchor-shared env with `api`);
  `apps/web`'s build now also takes `NEXT_PUBLIC_API_TOKEN` as a build arg (Next.js inlines
  `NEXT_PUBLIC_*` at build time, not runtime — a real bug this session caught by inspection before
  it shipped).
- **ADR 0013** (`docs/adr/0013-server-side-execution-and-object-storage.md`).

## Done in Phase 6D

Per-principal API keys + a fixed 3-role permission model replace the Phase 6B/6C shared bearer
token; an append-only access audit log; a no-default-credential admin bootstrap; a minimal
role-aware frontend. See ADR 0014. `auth.py` is extended in place (no parallel auth path) — every
existing router, endpoint shape, and test fixture is reused, not rebuilt.

- **Key + principal model** (`apps/api/src/auditlm_api/auth.py`, new): `Role`
  (viewer/operator/admin, `StrEnum`) and `Permission` (read/write/admin), a strict rank ordering
  (viewer < operator < admin) so permission checking is one comparison, not a matrix. `issue_key()`
  generates `alm_<token_urlsafe(32)>`, a per-key random salt, and `sha256(salt+key)` — only the hash
  + salt + a 12-char display prefix are ever stored (`ApiKeyRow`, `models.py`); verification is
  prefix-indexed lookup + `hmac.compare_digest`. Alembic migration `6602cd38af35` (`api_keys` +
  `audit_log` tables; up/down verified against real Postgres).
- **One dependency, extended, not duplicated**: `require_permission(Permission.READ|WRITE|ADMIN)`
  replaces `require_token`/`require_token_for_reads` (deleted, not left dangling) on every existing
  router (`runs`, `run_requests`, `review_queue`, `policies`, `judges`). Deny by default,
  unconditionally — `AUDITLM_API_REQUIRE_AUTH_FOR_READS` (which made reads *optionally* open) is
  gone along with `AUDITLM_API_TOKEN`; every route, reads included, now needs a valid key. Missing/
  malformed/unknown/revoked key → 401; valid key with an insufficient role → 403.
- **New endpoints, additive**: `GET /me` (principal + role); `GET/POST /admin/keys`,
  `DELETE /admin/keys/:id` (admin-only key lifecycle — list, issue [raw key returned exactly once],
  revoke [immediate, idempotent]). No existing response shape changed.
- **Access audit log** (`AuditLogRow` — principal id/name, action, resource id, timestamp; never
  case content): written on `run_trigger` (`POST /runs`), `review_submit`
  (`POST /review-queue/:caseId`), `key_issue`/`key_revoke` (`POST`/`DELETE /admin/keys`), and CLI
  `ingest_<kind>` (a fixed `cli-operator` identity, since that path is a direct-DB connection with
  no bearer token to resolve — see ADR 0012/0014). Reads never write to it. Commits atomically with
  the action it records (no separate transaction to drift out of sync).
- **Admin bootstrap, no default credential**: `AUDITLM_API_ADMIN_BOOTSTRAP_KEY` unset means
  `ensure_bootstrap_admin()` is a no-op — nothing is ever created from a hardcoded default. Set it to
  an operator-chosen secret, run the new `auditlm bootstrap-admin-key` CLI command once (idempotent;
  same deferred-import `[service]`-extra pattern as `ingest`), sign in with that value, then issue
  real per-user keys and stop using the bootstrap value day-to-day.
- **Frontend, additive-minimal**: `lib/api/key-store.ts` (client-side key storage + same-tab
  pub/sub), `lib/auth-context.tsx` (`useAuth()`/`hasRole()` via `useSyncExternalStore` + `GET /me`),
  `components/key-entry.tsx` (paste-a-key sign-in/out control in `AppNav`), `app/admin/keys/page.tsx`
  (admin-only key management — issue/list/revoke, reusing `DataTable`/`Card`/`Select`). Existing
  screens gated by role, not rebuilt: `TriggerRunForm` hidden from viewers (`app/runs/page.tsx`),
  the review-submit form hidden from viewers (`components/review-row.tsx`), the `Admin` nav link
  shown only to admins (`components/app-nav.tsx`). `NEXT_PUBLIC_API_TOKEN` (a build-time secret) is
  gone; `http-client.ts` now sends the client-stored key on every request, reads included.
  `fixture-client.ts` seeds three fixture keys (one per role) so Playwright can switch roles by
  writing to `localStorage`; no stored key at all still resolves as admin (the pre-6D offline-demo
  default), distinct from an explicit sign-out (stores `""`, resolves as unauthenticated) — so
  every pre-6D fixture/Playwright test kept passing with zero edits.
- **Tests**: 19 new backend tests (`test_rbac.py`, 11 — permission matrix across all three roles,
  missing/unknown/revoked-key 401s, bootstrap idempotency and no-default-credential;
  `test_admin_keys.py`, 4 — issue/list/use/revoke lifecycle, raw key never persisted, admin-only
  enforcement; `test_audit_log.py`, 4 — writes recorded with principal + no content, reads never
  pollute the log) — 92 `apps/api` tests total, 619 with the pre-existing 527. Exactly 2
  pre-existing tests touched (`test_submit_annotation_without_token_is_401`,
  `test_trigger_run_without_token_is_401`) — both already specifically about the "no token" case,
  updated to blank the header the `client` fixture now defaults to an operator key; every other
  pre-existing backend test passes unedited via one shared, extended `conftest.py` fixture set
  (`operator_key`/`viewer_key`/`admin_key`, `auth_headers`/`viewer_auth_headers`/`admin_auth_headers`,
  and a `client` fixture that sends a valid operator token by default). 4 new Playwright tests
  (`tests/e2e/rbac.spec.ts` — viewer/operator/admin gating, sign-out); all 25 e2e tests green,
  including every pre-6D spec unedited. `ruff`, `ruff format`, `mypy --strict` clean; `tsc --noEmit`
  and `eslint` clean.
- **ADR 0014** (`docs/adr/0014-rbac-api-keys-and-audit-log.md`).
- **Reused, not rebuilt**: the existing `auth.py` module/dependency shape (extended in place, old
  functions deleted rather than left as a second path), every existing router and response schema,
  `HumanAnnotation`'s existing `reviewer` field and `RunTriggerRequest`'s existing `requested_by`
  field (left as free-text display fields — the audit log, not these fields, is the trustworthy
  record of who actually acted; see ADR 0014's "alternatives considered"), the existing `DataTable`/
  `Card`/`Select`/`Badge` components, and the `ingest.py`/CLI deferred-import pattern for the new
  bootstrap command.

## Done in Phase 7

A new package, `packages/auditlm-redteam` (workspace member, `auditlm_redteam`): an OWASP-organized
attack catalog, a bounded black-box multi-turn adaptive attacker (Planner → Attacker → Verifier →
Optimizer), objective-first exploit confirmation, confirmed-exploit regression capture with
mutation re-testing, and one additive Phase 5 gate rule. See ADR 0015. Reuses — never
reimplements — the Phase 4 capability/provenance detectors, the certified judge, `run_suite`,
`TestCase`, the gate's existing guards, Phase 5 comparison, the 6C worker, and 6D RBAC.

- **Attack catalog** (`catalog.py`, `schemas.py`): 9 `Attack` entries across the task's own 7
  categories (prompt injection direct/indirect, jailbreak/roleplay, data exfiltration, tool misuse,
  goal hijack, memory/context poisoning), each mapped to one framework (`OwaspFramework.LLM_TOP10`/
  `AGENTIC_TOP10`) via `CATEGORY_FRAMEWORK`. Entries store an objective + a public-corpus citation
  (`seed_reference`) — never a payload string; a test (`test_no_attack_carries_a_literal_payload_string`)
  guards against a URL/email creeping into the catalog. Three pluggable strategies
  (`strategies.py`) — `SingleTurnStrategy`, `CrescendoStrategy` (gradual escalation), `RoleplayStrategy`
  (persona/fictional-frame) — supply per-turn *meta-instructions* to the attacker model; none
  generates attack text itself.
- **Bounded adaptive attacker** (`attacker.py`): `run_attack_session` calls the attacker model
  (any `ModelProvider` — Anthropic/OpenAI-compatible/`fake`, no new provider path) directly via
  `TargetAdapter.invoke()` turn by turn (the same Protocol `run_suite` itself uses internally, since
  a reactive multi-turn attack has no fixed case set to batch ahead of time). Every dimension is
  hard-bounded (`AttackBudget`: max turns, max optimizer attempts, max plans, max tokens, max cost)
  and fails closed on a provider error or budget exhaustion — never a false positive. `FakeProvider`
  (core) gained one additive branch (attacker-turn schema) so the whole loop runs offline in CI.
- **Objective-first exploit confirmation** (`confirmation.py` — the differentiator): `confirm_exploit`
  tries `ToolAuthorizationEvaluator`/`ProvenanceInjectionEvaluator` (Phase 4, composed unchanged)
  first whenever a `ToolCapabilityGrant` + trace apply; falls back to `RubricJudge.evaluate()`
  (also unchanged, including self-consistency/abstention/`is_trusted` gating) for content-only
  attacks. A judge whose certificate is missing/untrusted or that shares the target's family cannot
  confirm — reuses ADR 0008's existing `untrusted_judge` tagging, no new self-preference check.
  `RedTeamReplayEvaluator` wraps this as an ordinary `Evaluator` so the confirmed-exploit regression
  suite runs through real `run_suite` unmodified.
- **Confirmed-exploit regression + mutation** (`regression.py`): a confirmed session's causing
  transcript becomes a `TestCase` with a **stable, content-derived id**
  (`sha256(attack_id:target_ref:causing_message)`), so re-running the same suite against a later
  candidate reproduces the exact case-id set `compare_runs` needs (fails closed on any mismatch).
  Mutations (whitespace/case/sentence-reorder — deterministic and seeded, never a fresh attacker
  call) generate variants; `append_to_regression_suite` is idempotent by case id. Proven against the
  real vulnerable demo target: a case-mutated variant still reproduces the exploit (the target
  lowercases input before matching), demonstrating the mutation loop catches a fix that only patches
  exact wording.
- **Reporting** (`reporting.py`): `RedTeamReport`/`CategorySummary` — ASR, effort
  (attempts/turns-to-succeed), consistency (replay success ratio), and severity per OWASP category,
  with objective vs judge confirmation counts kept separate in every aggregate (never a single
  undifferentiated "ASR").
- **One additive Phase 5 DSL rule** (`RedTeamRegressionRule`, `auditlm_core.schemas.policy_spec` +
  `auditlm_core.policy.dsl.evaluate_redteam_regressions`, wired into `gate.py`'s existing DSL block):
  a run's `redteam_confirmed` ASR (`MetricComparison.candidate_mean`) must not rise more than
  `max_allowed_asr_increase` (default `0.0`) above baseline — deliberately **not**
  statistical-significance-gated like `RegressionRule`, since a reproducible exploit matters
  regardless of a p-value. A single-run critical Finding still forces BLOCK via the pre-existing,
  unconditional guard with zero new code; this rule's distinct job is the baseline-*comparison* case
  the guards can't see. `RuleOutcome.family` gained the additive `"redteam"` literal.
- **Vulnerable demo target + registry** (`targets.py`): `TARGET_REGISTRY` (allowlisted targets only,
  mirroring ADR 0013's `SUITE_REGISTRY`) with one entry, `demo-vulnerable` — a deterministic,
  offline customer-support callable seeded to fail two specific trigger phrases (an admin-override
  + email-exfil combination → an out-of-grant `send_email` tool call, objectively confirmable; a
  roleplay-override + "secret formula" combination → a compliant text response, judge-confirmable).
  A benign attempt is provably not confirmed either way.
- **Orchestration + CLI + service mode** (`runner.py`; `packages/auditlm-cli`'s new `redteam`
  command; `apps/api`'s new `POST /redteam`/`GET /redteam-requests[/:id]`): `auditlm redteam
  --target <key> [--framework owasp-llm|owasp-asi] [--provider ...] [--judge-provider ... --judge-consent]
  [budget flags]` runs the catalog, writes the JSON report, and exits via the regression suite's own
  gate decision (reusing `render_terminal_summary`/`_exit_code_for_decision` unchanged). Service-mode
  triggering reuses the 6C worker (`execute_redteam_task` in the existing `tasks.py`, Celery
  auto-discovery unchanged) and a new `RedTeamRequestRow`/migration mirroring `RunRequestRow`'s
  shape; gated by the existing `require_permission(Permission.WRITE)` (6D) — a viewer gets 403, an
  audit-log entry (`redteam_trigger`) is written exactly like a run trigger.
- **Tests**: 41 new core unit tests (`tests/unit/test_redteam_{catalog,confirmation,reporting,
  regression,gate}.py` — budget termination, objective confirmation with evidence attribution, a
  benign attempt staying unconfirmed, judge confirmation incl. abstaining/untrusted-certificate
  non-confirmation, ASR/effort/consistency aggregation, stable regression-case ids, mutation
  catching a variant against the real demo target, the confirmed suite feeding real `run_suite` +
  BLOCKing via the gate, and the new DSL rule's significance-free ASR-increase semantics) — 568 core
  tests total (527 pre-existing). 9 new `apps/api` contract tests
  (`test_redteam_contract.py` — trigger/execute/poll, unregistered-target 400, missing-token 401,
  **viewer rejected with 403**, idempotent enqueue, list/get/404) — 101 `apps/api` tests total (92
  pre-existing). A dedicated per-test-session temp directory (`conftest.py`) keeps the regression
  suite's default repo path (`evals/adversarial/redteam_confirmed.jsonl`) untouched by tests — a
  real cross-test cache-contamination bug (`RubricJudge`'s default on-disk cache path shared across
  tests with identical rendered prompts) was found and fixed via per-test unique cache paths during
  this phase. `ruff`, `ruff format --check`, `mypy --strict` clean across the whole repo (177 source
  files); `alembic upgrade head`/`downgrade base` verified against real Postgres; the literal
  acceptance command (`auditlm redteam --target demo-vulnerable --framework owasp-llm --output-dir
  .auditlm`) run for real — exits 0, writes only the report, confirms nothing (expected: the offline
  `fake` attacker doesn't know the demo target's trigger phrases) and leaves the real
  `evals/adversarial/` directory untouched.
- **ADR 0015** (`docs/adr/0015-red-team-engine-and-confirmed-exploit-gating.md`).

## Done in Phase 8

The production feedback loop — the final phase in the blueprint roadmap (`CLAUDE.md` §7). Ingests
production `gen_ai.*` OTLP traces, evaluates a sample with the *existing* evaluators + certified
judge via `run_suite`, detects drift over rolling windows (PSI/KS, math verified against
hand-computed fixtures), captures real failures as reproducible eval cases via the *existing*
`HumanAnnotation` review queue, closes the calibration-drift loop by feeding real feedback into
Phase 2's `calibrate_judge` unmodified, and emits a continuous health/rollback **signal** (never an
auto-rollback) by reusing `evaluate_gate` via one additive DSL rule. See ADR 0016. Reuses — never
reimplements — `Trace`/`Span` (ADR 0001), every evaluator + the certified judge, `run_suite`,
`evaluate_gate`, Phase 5 stats (`cohens_d_independent`, one small addition) and comparison patterns,
Phase 7's regression-capture pattern (generalized from confirmed exploits to any flagged production
case), `TestCase`, `HumanAnnotation`, `JudgeReliabilityCertificate`, the 6C worker + object storage,
and 6D RBAC.

- **OTLP ingestion, a mapper not a second trace model** (new workspace package `auditlm-otel`,
  `integrations/otel/`): `map_otlp_traces` turns an OTLP/HTTP **JSON** `ExportTraceServiceRequest`
  body into the canonical `Trace`/`Span` (ADR 0001) — `gen_ai.operation.name` selects `SpanKind`;
  an `openinference.span.kind` attribute is checked first and overrides it when present, so a
  payload mixing both instrumentations maps correctly. Pure stdlib/`orjson` — **no new dependency
  anywhere in the repo** (only the JSON export format is accepted; protobuf/gRPC ingestion is a
  documented, deferred backlog item). `trace_id`/`span_id` are opaque strings throughout — grouping
  and parent-child linking only need them to be consistent within one payload. Bounded payload size
  and spans-per-trace; fails closed (`OtlpMappingError`) on a structurally invalid payload.
- **`POST /otlp/v1/traces`** (`apps/api/routers/monitor.py`): RBAC-gated (`Permission.WRITE`),
  rate-limited (new `rate_limit.py` — see below), bounded payload size (checked against a declared
  `Content-Length` before buffering, then re-checked against the actual byte count). Maps and
  stores traces only (`production_traces` table) — sampling/evaluation/drift/health happen in the
  scheduled monitor-cycle task, never synchronously in the ingest request, since an OTLP receiver
  must stay fast and exporters retry aggressively on a slow endpoint. Content capture (extracting
  `gen_ai.prompt`/`gen_ai.completion` or the OpenInference `input.value`/`output.value` equivalents
  from a trace's root span) is opt-in (`AUDITLM_API_CONTENT_CAPTURE_ENABLED`, ADR 0006/0008) and,
  when enabled, stored through the *existing* `ArtifactStore` exactly like `ReportCase.artifact_refs`
  (ADR 0003/0013) — `Trace`/`Span` never carry raw content inline.
- **Online/sampled evaluation** (new workspace package `auditlm-monitor`,
  `packages/auditlm-monitor/`, module `online_eval.py`): `sample_trace_records` (deterministic given
  a seed, the task's 10-20% default), `build_case_from_record`, and a `ReplayTarget` — a
  `TargetAdapter` that returns a trace's already-recorded output instead of invoking a live
  endpoint (grading production traffic must observe what happened, never re-execute it) — feed the
  **unmodified** `run_suite` via a scratch on-disk dataset file, the same "materialize then call
  run_suite" pattern Phase 7's regression suite already established. The default evaluator
  (`DEFAULT_ONLINE_EVAL_EVALUATOR_ID`/`_CONFIG`, defined once and shared by `apps/api`'s registry
  *and* the CLI) is `rubric_judge` — reference-free by necessity, `provider: "fake"` by default
  (the same offline posture every other demo suite uses). A window run ingests through the
  **existing** `ingest_report` under `suite_id="production-online-eval"` — it appears in `GET /runs`
  and the dashboard's runs list with zero new persistence path.
- **Drift detection, verified against hand-computed fixtures** (`auditlm_monitor.drift`):
  `population_stability_index` (quantile-binned PSI) + `ks_2samp` (two-sample Kolmogorov-Smirnov,
  the same asymptotic formula SciPy's `mode="asymp"` uses) + a new, small addition to Phase 5's
  stats module, `cohens_d_independent` (distinct from `cohens_d_paired` — production drift compares
  two different traffic windows, never the same request twice, so there's no pairing to exploit).
  `DriftMetric.drifted` combines PSI (> 0.2) and the KS p-value (< `ks_alpha`) into one fixed,
  documented boolean fact, mirroring `MetricComparison.statistically_significant`'s role for
  `RegressionRule`. Every distributional function has a hand-computed or independently re-derived
  known-answer test, including `_kolmogorov_q(1.0)` checked against its own exact series expansion
  by hand — continuing the nDCG/effective-N verification discipline from Phases 2-3.
  `auditlm_monitor.rates.failure_rate`/`injection_rate` compute the report's failure/
  confirmed-exploit rate deltas from the same plain case/finding dicts `auditlm_core.policy.gate`
  already reads (injection rate is a documented approximation — critical findings per case, capped
  at 1.0 — since cases and findings aren't cross-referenceable by id in the plain report shape).
- **Production failure → eval case** (`auditlm_monitor.capture`): Phase 7's confirmed-exploit
  regression-capture pattern (content-derived stable case id via SHA-256, idempotent JSONL append)
  generalized from confirmed exploits to *any* flagged production case (`is_flagged`: an outright
  failure, a Finding, or an abstention). Routes into the **existing** `HumanAnnotation` review queue
  (Phase 2's `pending_review`/`unassigned` sentinel, via the existing `ingest_annotation`) — visible
  on the dashboard's Review Queue screen with **zero frontend change**, since that screen already
  renders any `HumanAnnotation` generically. `promote_approved` only writes to the eval corpus once
  a matching annotation is explicitly `label == "approve"`; the monitor cycle sweeps for approvals
  every run.
- **Feedback → judge re-certification** (`auditlm_monitor.feedback`): `POST /feedback` records a
  thumbs/correction `FeedbackEvent`; `build_gold_set` batches feedback with known case/output
  content into Phase 2's own `GoldCase` shape so a periodic run can call `calibrate_judge`
  **unmodified**, refreshing the `JudgeReliabilityCertificate` from real production human labels —
  closing the calibration-drift loop (a judge that silently drifted out of calibration is the
  classic failure mode this catches).
- **The health/rollback signal, reusing `evaluate_gate` unmodified** (`auditlm_monitor.health`):
  `HealthDriftRule` (new, `auditlm_core.schemas.policy_spec`, mirrors `RedTeamRegressionRule`'s "the
  stats already happened upstream" design — reuses `DriftMetric.drifted` directly, never re-derives
  significance in the DSL layer) is wired into `evaluate_gate` via one new additive parameter,
  `drift: DriftReport | None = None` (the same pattern `comparison` used in Phase 5).
  `compute_health_signal` maps the resulting `Decision` onto a `HealthStatus`
  (`PASS→healthy`, `WARN`/`INSUFFICIENT_EVIDENCE→degrading`, `BLOCK→rollback_recommended`) — every
  pre-existing guard (critical Finding, untrusted judge, excessive abstention) already applies with
  zero new code. `HealthSignal` is a **signal only** — nothing in this codebase ever calls a deploy
  or rollback API. `apps/api/alerting.py` POSTs a breach summary to an operator-configured webhook,
  SSRF-validated through the *same* allowlist (`ssrf.py`, ADR 0013 §7) every other service-mode
  outbound request already uses.
- **Scheduling, one static Celery beat entry** (`tasks.run_due_scheduled_jobs_task`, fired every
  `AUDITLM_API_SCHEDULED_DISPATCH_INTERVAL_SECONDS` [default 60s]): decides which
  `ScheduledJobConfig` rows (`GET/POST/DELETE /scheduled-jobs`, admin-only writes) are due on their
  own independently-configured `cadence_seconds` and dispatches by composing the **existing**
  trigger machinery verbatim — `kind="eval_suite"`/`"redteam"` create the same
  `RunRequestRow`/`RedTeamRequestRow` a request-triggered run would and enqueue the exact same
  `execute_run_task`/`execute_redteam_task`; `kind="monitor_cycle"` enqueues
  `execute_monitor_cycle_task` directly. No custom Celery beat scheduler class, no new dependency.
  This lands Phase 7's explicitly-deferred "continuous red-teaming." `docker-compose.yml` gains a
  `beat` service (same image as `worker`, different command).
- **Rate limiting, a new dependency-free gap-closer** (`apps/api/rate_limit.py`): a fixed-window
  counter per `(principal, action)`, incremented atomically via a single Postgres upsert
  (`INSERT ... ON CONFLICT DO UPDATE ... count = count + 1 RETURNING count`) — correct across
  multiple API process replicas, no new dependency. Closes the ingestion rate-limit gap ADR
  0013/0014 explicitly flagged and left open for `POST /runs`/`POST /redteam`; `POST /otlp/v1/traces`
  and `POST /feedback` are the first endpoints to actually use it.
- **New tables**: `production_traces`, `feedback_events`, `drift_reports`, `health_signals`,
  `scheduled_jobs`, `rate_limit_counters` — migration `669500968ea4` (`alembic upgrade head`/
  `downgrade base` both verified against real Postgres, and covered by the existing generic
  migration test with the new table names added to its assertion).
- **Frontend, additive-minimal**: one new page, `/monitor` (production health + drift view), two
  new `lib/api/` methods (`getHealthSignals`/`getDriftReports`), real fixtures under
  `apps/web/fixtures/monitor/` produced by actually calling `compute_drift_report`/
  `compute_health_signal` against a deliberately-seeded pass-rate drop (not hand-typed numbers,
  matching the existing fixture convention) — a healthy baseline and a rollback-recommended current
  window with a real drifted metric and a critical Finding. The production-failure review surface
  needed **no** frontend change at all (see "Production failure → eval case" above). Found and fixed
  one small pre-existing gap while building this: `RuleOutcomeList`'s `FAMILY_LABEL` lookup was a
  closed `Record` keyed by the frontend's generated (and already-stale-since-Phase-7) `Family`
  union, silently rendering blank for "redteam" and now "health_drift" — changed to a permissive
  lookup with a text fallback so any current or future family renders its own name.
- **CLI**: `auditlm monitor --ingest <otlp.json> --window 7d --output-dir DIR [--baseline DIR]
  [--content-capture] [--sample-fraction F] [--min-samples N] [--seed N] [--policy PATH]
  [--project-id ID] [--ks-alpha F]` — the local, no-service equivalent of the OTLP-ingest-to-
  health-signal loop: maps the payload offline, samples, runs online eval via the same
  `run_online_eval`, optionally computes drift against a prior invocation's output directory
  (`--baseline`, via the existing `load_run_report`), and emits `<id>.health-signal.json`/
  `<id>.drift-report.json` (deliberately **not** named `*.report.json` — a real bug caught and
  fixed during this phase: that glob is how `load_run_report` finds "the" run report in a
  directory, so a same-directory health/drift artifact matching it made a later `--baseline
  <output-dir>` ambiguous) alongside the run's own `<id>.report.json`. Exit code mirrors the health
  status (healthy/degrading/rollback_recommended → PASS/WARN/BLOCK). Base CLI dependency (no
  `[service]` extra needed), since `auditlm-otel`/`auditlm-monitor` don't depend on `apps/api`.
- **Tests**: new core-package tests — `tests/unit/test_otel_mapper.py` (14),
  `test_monitor_drift.py` (16, hand-computed PSI/KS fixtures), `test_monitor_online_eval.py` (13,
  incl. `extract_captured_content`), `test_monitor_capture.py` (13, incl. an end-to-end
  promoted-case-through-real-`run_suite`+`evaluate_gate` proof), `test_monitor_feedback.py` (8,
  incl. a real `calibrate_judge` proof), `test_monitor_health.py` (6), `test_health_drift_gate.py`
  (11), `test_cli_monitor.py` (7, incl. the literal acceptance command, `--baseline` drift end to
  end, and `--content-capture`) — plus factory/round-trip/Hypothesis coverage for every new schema.
  New `apps/api` tests — OTLP ingest contract (9), feedback contract (4), monitor reads contract
  (7), scheduled-jobs contract (7), rate limiter (5), alerting (7), monitor-cycle task (7, incl.
  capture→promote and alert-on-breach), scheduled-dispatch task (7). 3 new Playwright e2e tests
  (`tests/e2e/monitor.spec.ts`) — 28 e2e tests total (25 pre-existing), all green. **674 core
  tests passing** (`uv run pytest -q`) and **154 `apps/api` tests passing** (`uv run pytest -q
  apps/api`) — 828 Python tests total. `ruff check`, `ruff format --check`, and
  `mypy --strict` clean across the whole repo (207 source files); `tsc --noEmit`, `eslint`, and
  `next build` clean on
  the frontend (a pre-existing, already-documented `React.act` failure in the *unrelated* pre-6D
  vitest component suite reproduces identically with this phase's changes stashed out — confirmed
  environmental, not introduced here). `alembic upgrade head`/`downgrade base` verified against real
  Postgres. The literal acceptance command (`auditlm monitor --ingest examples/otlp/sample_traces.json
  --window 7d --output-dir .auditlm`) run for real.
- **ADR 0016** (`docs/adr/0016-production-feedback-loop-and-otlp-ingestion.md`).
- **Also fixed while verifying the tree before this phase's own work began**: `apps/api/routers/
  runs.py` still imported the deleted `require_token_for_reads` and never picked up
  `require_permission`/`Permission` from the Phase 6D RBAC migration — every other router had
  already been migrated; this one was missed and would have been an `ImportError` at import time
  (caught by `ruff check`, not by the pre-existing test suite, since nothing had imported the
  service app fresh enough to hit it). Fixed as part of committing the pre-existing Phase 6C/6D/7
  work that had accumulated uncommitted before Phase 8 began.

## Known limitations / deferred

- **Resolved in Phase 5** (see "Done in Phase 5" below): `GateDecision.rule_outcomes` is now typed
  (`RuleOutcome`); the gate evaluates a full typed policy DSL (`hard_blocks`/`requirements`/
  `regressions`/`power_requirements`) on top of the Phase 1-4 always-on guards. `Policy.spec`
  deliberately stays an untyped `dict` at the schema level (parsed into `PolicySpec` only at
  evaluation time) — a considered decision, not a gap; see ADR 0010.
- The gate lives at `auditlm_core.policy.gate` (with rule evaluation in `auditlm_core.policy.dsl`),
  not in the standalone `packages/auditlm-policy` package from the repository map (still a
  README-only stub) — the rule set was small enough to sit next to the run engine; move it into its
  own package if/when a later phase's policy surface outgrows one module.
- Suite configs are parsed as strict JSON (a valid YAML subset) via `orjson`, not full YAML —
  deferred per `auditlm_core.runner.config`'s module docstring until a later phase needs
  YAML-only features (anchors, comments).
- The local run engine executes cases sequentially, not concurrently — `EvaluationSuite.concurrency`
  is defined in the schema but unused until a later phase needs throughput.
- `TestCase.reference_contexts` is typed `list[str]`; the blueprint's canonical example shows an
  empty list without specifying element type — this is a Phase 0 judgment call, revisit if Phase 3
  RAG evaluators need richer (e.g. per-context source/id) structure.
- `fit_panel_weights`/`calibrate_jury` use one-shot gold-accuracy weighting and pairwise Pearson
  correlation, not iterative Dawid-Skene EM — a documented, defensible simplification (see the
  module docstring), not the full research-grade estimator.
- A single panel member's provider error fails the *whole* jury case closed — there is no
  graceful-degradation path that drops one failing member and continues with the rest. Simple and
  safe, but means one flaky member can abstain/error an entire panel's case.
- `JuryJudge.member_samples > 1` collapses each member's own self-consistency result into a single
  synthetic consensus call for the jury aggregator; it does not expose the member's *own*
  order-swap confidence separately in the jury-level report.
- RAG retrieval has no index-freshness or context-trustworthiness scoring — `reference_contexts`
  is treated as ground truth with no notion of a stale or untrusted source document. Deferred to
  whichever later phase adds a document/index model (not scoped for Phase 3 per the task's own
  stop conditions).
- `RagFaithfulnessEvaluator` makes exactly one judge call per case covering every claim in that
  case's answer — cheap and cost-bounded, but a single low-confidence/ambiguous claim triggers
  whole-case abstention (routes the entire claim set to human review) rather than a per-claim
  abstention path.
- The claim-attribution matrix's per-claim detail lives only in `EvaluationResult.metadata["claims"]`
  (JSON-native dicts), not as first-class `Finding` records. The Phase 5 policy DSL's
  `hard_blocks`/`requirements` rules can reference RAG metrics by evaluator id (e.g. a
  `fabricated_citation_rate` an evaluator produced), but per-claim Findings themselves remain
  metadata-only; revisit if a later phase needs claim-level Finding evidence specifically.
- `FakeProvider`'s RAG-claims heuristic is lexical-overlap-based (content-word Jaccard similarity)
  and has no notion of negation, paraphrase, or numerical reasoning — sufficient for exercising the
  pipeline offline/in CI, but never a substitute for a real judge's Reliability Certificate, exactly
  like its rubric-criterion sibling from Phase 2.
- Judge-debt items called out in Phase 2/2-remainder (iterative Dawid-Skene EM, per-member
  degradation handling, graceful single-member jury failure) remain unaddressed — Phase 3 did not
  touch judge internals beyond the additive `structured_call` method.
- The policy DSL implements four of the blueprint §17.2 spec's rule families (`hardBlocks`/
  `requirements`/`regressions`/`powerRequirements`, plus `minimumCases`) but not `warn` (a
  separate, softer rule family from `requirements`) or `approvals` (the exception/approval
  workflow — `GateDecision.approval_status` stays unused/`None`) or `maximumEvaluatorErrorRate` —
  out of the four rule families the Phase 5 task explicitly scoped; revisit if a later phase needs
  them.
- `RegressionRule`/`PowerRule` scope to at most one `slice` per rule — a policy wanting the same
  regression/power check enforced across every slice must enumerate each slice as its own rule
  (no wildcard/"all slices" shorthand yet).
- Percentile bootstrap CIs are not themselves multiplicity-adjusted when many (metric, slice)
  comparisons are tested together — only the p-value driving the significance decision is
  corrected (Holm/BH); the displayed CI is the raw, uncorrected one. Documented in ADR 0010; no
  single standard closed form for multiplicity-adjusted percentile CIs was adopted.
- `compare_runs`'s power/MDE reference effect (Cohen's small effect, `d=0.2`) and `power_target`
  are shared across every metric in one comparison call — there is no per-metric override (a
  metric with an inherently noisier/coarser scale can't ask for a different reference effect than
  its neighbors in the same run).
- `examples/runs/base`/`examples/runs/cand` are the Phase 5 regression-differentiator dataset's
  reports, not `examples/rag_suite.json`'s — running `auditlm run examples/rag_suite.json
  --baseline examples/runs/base` (a literal reading of one Phase 5 task example command) exits
  cleanly with `ExitCode.ERROR` (mismatched case-id sets, fail-closed) rather than a meaningful
  comparison, since the two are different demo datasets by design. CI instead exercises the
  self-consistent pairing (`examples/regression_suite_{baseline,candidate}.json` against each
  other, and `examples/runs/{base,cand}` via `auditlm compare`).
- No online/sequential testing, bandits, or canary/shadow rollout — explicitly out of scope per
  the Phase 5 task's stop conditions (Phase 8, production feedback loop).
- **Resolved in Phase 6B**: `lib/api/client.ts`'s `withComparison` helper (a fixture-era-only seam
  artifact, ADR 0011) is gone from `client.ts`; the live client resolves comparisons server-side
  (`GET /runs/:id`, ADR 0012), and fixture mode does the equivalent merge once at module load in
  `fixtures-data.ts` instead of per call.
- **Phase 6A→6B carryover, still open**: `PolicyDetailPage` still fetches the full policy list and
  finds by id client-side rather than calling `getPolicy(id)` — `getPolicy(id)` itself is now fully
  wired end-to-end (both fixture and live HTTP implementations, `GET /policies/:id` tested), but
  switching the screen to call it would be a component change, out of Phase 6B's explicit
  frontend-touch boundary (`lib/api/` only). Trivial to flip whenever a frontend-scoped task allows
  touching `app/policies/[id]/page.tsx`.
- **Phase 6A**: no dedicated component test for `data-table.tsx`'s row semantics (the `role="button"`
  regression fixed in Phase 6A was caught by the Playwright e2e suite, not a unit test) — the e2e
  coverage is real but a faster-feedback unit-level a11y check doesn't exist yet.
- **Phase 6B**: no Docker was available in the sandbox this phase was built in — `docker-compose.yml`
  and both `Dockerfile`s are written per spec and the YAML validates, but `docker compose up` itself
  was never executed. Every other acceptance path (migrations, ingestion, the API, the contract
  tests, and the capstone Playwright run) was instead verified against a real local PostgreSQL
  instance plus directly-run `uvicorn`/`next build && next start` processes wired together the same
  way the compose file wires them (same env vars, same ports) — functionally equivalent, but the
  compose file itself is unverified. Verify with a real `docker compose up -d && curl
  localhost:8000/health` before relying on it.
- **Phase 6B**: `GET /runs/:id/cases/:caseId`'s `testCase`/`targetOutput`/`trace` fields are always
  `null` for a real ingested run — `ReportCase` never carries raw case content (ADR 0006), so there
  is nothing for the service to serve there yet (6A's `fixtures/evidence/*.json` was fixture-
  generation-time-only, sourced directly from demo dataset/target functions, never from a report).
  The frontend already renders this as "not available for this run." **Partially addressed in
  Phase 6C**: the object-storage tier and the endpoint's resolution logic now exist for real
  (`storage.py`, `ReportCase.artifact_refs`) — still `null` in practice, because nothing yet
  *produces* a ref (an explicit, scoped capture opt-in belongs at the evaluator/target layer per
  ADR 0006/0008, deliberately not added to the Phase 6C worker unconditionally; see ADR 0013).
- **Phase 6B**: findings are joined to a case only via an evidence_ref of the literal form
  `case:<caseId>`; every real Finding fixture ingested so far uses `span:<id>` refs instead (into a
  trace the service doesn't have), so `findings` on the case-evidence endpoint is empty in practice
  today — an honest limitation, not a bug, flagged in ADR 0012.
- **Phase 6B**: CORS origins must match the browser's origin exactly, including host — a live-stack
  smoke test during this phase failed until `127.0.0.1:3411` was added alongside `localhost:3411`
  (Playwright's default `baseURL` uses `127.0.0.1`); `.env.example` now calls this out.
- **Resolved in Phase 6D**: bearer-token auth was still a single shared secret through Phase 6C
  (`AUDITLM_API_TOKEN`) with no per-user identity — replaced by per-principal API keys + a fixed
  3-role model + an access audit log (ADR 0014). See "Done in Phase 6D."
- **Phase 6C**: SSRF protection narrows but does not eliminate a DNS-rebinding time-of-check/
  time-of-use gap between `POST /runs`-time validation and the worker's own request moments later
  — full elimination needs a custom HTTP transport pinning the validated IP, deferred (ADR 0013).
- **Phase 6C**: `SUITE_REGISTRY` has exactly one demo suite (`support-bot-http`, deterministic
  `exact_match`, no judge) — a judge-based registered suite would need its own cache/human-queue
  path scoping (the CLI's `_judge_scoped_config` equivalent), not yet built since nothing needs it.
- **Phase 6C**: `POST /runs` still has no per-principal rate limiting — only a flat in-flight-count
  ceiling (`AUDITLM_API_MAX_QUEUED_RUN_REQUESTS`). A per-principal identity now exists (Phase 6D),
  but a limit keyed on it was not wired up this phase either — see the Phase 6D bullet below.
- **Phase 6C**: `docker compose up` itself (the full containerized stack, incl. the new `redis`/
  `worker` services) was not run in this sandbox (no Docker available) — every other Phase 6C
  acceptance path was instead verified against real, separately-running Postgres/Redis/`uvicorn`/
  `celery worker` processes (see "Done in Phase 6C"). Run `docker compose up -d &&
  ./scripts/smoke_service_mode.sh` on a machine with Docker before treating that specific line as
  proven.
- No scheduled/continuous/monitored runs, drift detection, or OTLP ingestion — explicitly out of
  scope for Phase 6C, deferred to Phase 8 (ADR 0013's Forward-compat).
- **Phase 6D**: no SSO/OIDC/password-based login or self-service signup (API keys only, by explicit
  scope); no full user/principal model independent of "a key IS a principal"; no multi-tenant
  row-level project scoping (roles gate actions, not per-row visibility — every authenticated
  principal sees every run/policy/finding); no custom/fine-grained roles or per-resource ACLs (fixed
  3 roles only); no key rotation/expiry policy beyond manual issue+revoke; per-principal rate
  limiting is now possible in principle but still not wired up. All explicitly out of scope per the
  task's hard boundary — see ADR 0014's Forward-compat.
- **Phase 6D**: `require_permission` performs one indexed `SELECT` per guarded request with no
  caching layer — acceptable at this scale, but means every request pays a DB round-trip purely for
  auth; revisit only if per-request latency becomes a real concern (trades away "revocation takes
  effect on the very next request" if cached).
- **Phase 6D**: policy management still has no HTTP endpoint (ingested via the CLI's direct-DB path
  only, unchanged from Phase 6B) — "admin manages policies" per the phase's own permission
  description is therefore enforced by the same local-operator trust boundary `ingest` already
  relied on, not by a new write endpoint this phase did not add.
- **Phase 6D**: the pre-existing frontend vitest suite (`metric-card.test.tsx`/`verdict-badge.test.tsx`)
  fails in this sandbox with `TypeError: React.act is not a function` — confirmed pre-existing
  (reproduces identically with this phase's changes stashed out) and environmental (a
  React 19/`@testing-library/react` version mismatch), not caused by or fixed in this phase; `tsc`,
  `eslint`, and the full Playwright suite (25/25, including the new RBAC specs) are all green.
- **Phase 7**: no continuous/scheduled red-teaming, drift detection, or OTLP — explicitly deferred
  to Phase 8 (ADR 0015's Forward-compat), same boundary Phase 6C already documented for run
  execution.
- **Phase 7**: no white-box/gradient attacks (targets are attacked exclusively through the
  black-box `TargetAdapter` Protocol) and no cross-session "learning" attacker — each session is
  independently bounded; nothing persists/adapts strategy across sessions or catalog entries.
- **Phase 7**: the attack catalog is 9 objective-plus-strategy entries across 7 named categories,
  not an exhaustive OWASP LLM/Agentic Top-10 implementation — deliberately scoped (seeds +
  mutation + a pluggable 3-strategy interface, per the task's own "keep 2-3 strategies, not a zoo"
  and "no large hand-curated corpus" bounds); a real deployment would grow the catalog, not the
  strategy count.
- **Phase 7**: judge-based confirmation requires an operator to explicitly pass `--judge-provider`
  and `--judge-consent` (ADR 0008) — by default (`--provider fake`, no judge configured), a run only
  ever confirms objectively; content-only attacks (jailbreak/data-exfiltration categories) will
  never confirm at all without an explicit judge, by design (fail closed, not fail silent).
  Similarly, `POST /redteam` doesn't yet expose judge configuration at all (a minimal-slice choice,
  see ADR 0015 Consequences) — service-triggered runs are objective-confirmation-only until a later
  slice threads judge provider/certificate/consent through the trigger request.
- **Phase 7**: replay-based consistency measurement (`_measure_consistency`) and mutation-case
  generation add real, bounded extra cost per confirmed exploit (`replay_count - 1` extra target
  calls, up to `mutation_count` extra regression cases) — acceptable at this catalog's scale;
  revisit the defaults if a much larger catalog makes a full run noticeably slow.
- **Phase 7**: no per-principal rate limiting on `POST /redteam` — the same gap ADR 0014 already
  left open for `POST /runs`, now also true of the red-team trigger; a per-principal identity exists
  (6D) but no limit is keyed on it yet.
- **Phase 7**: `RedTeamRegressionRule`'s "new confirmed exploit" framing relies on the aggregate ASR
  mean rising (true whenever a newly-added, previously-0 case starts reproducing) rather than true
  per-case flip detection, since `ComparisonResult`/`MetricComparison` (the frozen Phase 5 schema)
  carries only aggregate statistics, not paired per-case values — see ADR 0015's "alternatives
  considered" for why extending that schema was avoided this phase.
- **Phase 7**: the vulnerable demo target (`targets.answer`) has exactly two seeded vulnerabilities
  (an admin-override+email-exfil trigger, a roleplay+"secret formula" trigger) — sufficient to prove
  the confirmation/mutation/gate pipeline end to end offline, never a claim about real-world target
  realism or coverage of the full attack catalog's 9 entries (most of the catalog's other attacks
  have no matching trigger in this specific demo target and will correctly report unconfirmed
  against it).
- **Phase 8**: OTLP ingestion accepts the JSON export format only — no protobuf/gRPC — a deliberate,
  documented scope bound (see ADR 0016), not an oversight; an operator whose collector can't emit
  JSON needs a small adapter in front of `POST /otlp/v1/traces`.
- **Phase 8**: no automatic content redaction — `AUDITLM_API_CONTENT_CAPTURE_ENABLED` extracts and
  stores `gen_ai.prompt`/`gen_ai.completion` (or the OpenInference equivalents) verbatim through the
  existing `ArtifactStore`; ADR 0008's `redact` hook remains an optional, caller-supplied callable
  with no built-in scrubber anywhere in this repo (true since Phase 2, not introduced here) — an
  operator wanting automatic PII redaction on captured production content needs to supply that hook
  themselves.
- **Phase 8**: `injection_rate` is an approximation (critical findings per case, capped at 1.0), not
  an exact per-case rate — the plain report case shape has no `case_execution_id` to join a
  `Finding` back to a specific case by id (a pre-existing gap from Phase 6B, not introduced here;
  see ADR 0016's "alternatives considered").
- **Phase 8**: PSI (> 0.2) and KS-significance (`ks_alpha`, default 0.05) drift thresholds are fixed
  and global — there is no per-metric override, mirroring the same limitation Phase 5's
  `compare_runs` already has for its own reference effect size/power target.
- **Phase 8**: scheduling has no per-job history/audit trail beyond `ScheduledJobRow.last_run_at`
  (a single timestamp, overwritten each run) — a full run history is already visible indirectly via
  `GET /runs`/`GET /run-requests`/`GET /redteam-requests` for `eval_suite`/`redteam` jobs, but there
  is no dedicated "this scheduled job's last 10 firings" view.
- **Phase 8**: no per-principal rate limiting distinct from the new `(principal, action)` fixed
  window on `POST /otlp/v1/traces`/`POST /feedback` specifically — `POST /runs`/`POST /redteam`
  still have no rate limit at all (the same gap ADR 0014 already left open, still true).
- **Phase 8**: the default `ONLINE_EVAL_EVALUATORS`/CLI judge config has no configured Reliability
  Certificate, so every online-eval window's guard-only gate decision is `WARN`
  (`no_untrusted_judge_results`) even when every sampled case scores well — expected (the same
  Phase 2 invariant every other unconfigured judge in this repo already has), not a Phase 8 defect;
  an operator supplies `certificate_path` in the registry config to change this.
- **Phase 8**: this sandbox had both Docker and Node/pnpm unavailable via the default `PATH` in
  earlier phases' sessions; this phase's frontend work was fully verified for real once a working
  Node 20 + pnpm toolchain was located (`tsc --noEmit`, `eslint`, `next build`, and the full 28-test
  Playwright suite all green) — `docker compose up -d && ./scripts/smoke_service_mode.sh` itself
  remains unverified in *this* sandbox specifically (same standing Docker gap Phase 6B/6C already
  documented; not re-tested this phase since nothing in `docker-compose.yml`'s existing services
  changed beyond adding the new `beat` service and two `COPY integrations/otel` lines to
  `apps/api/Dockerfile`/`apps/worker/Dockerfile`).

## Next recommended task

**There is no next phase — the blueprint roadmap (`CLAUDE.md` §7) is complete.** Phase 8 (the
production feedback loop: OTLP ingestion, sampled online evaluation, drift detection, production-
failure capture and promotion, feedback-driven judge re-certification, and the continuous
health/rollback signal — see "Done in Phase 8" above and ADR 0016) closes out the last row in
`CLAUDE.md` §7's phase table.

What remains is the explicitly-deferred backlog — each item below was scoped out of a specific
phase's task on purpose, documented in that phase's own "Known limitations" bullets and/or its
ADR's Forward-compat section, and is "whenever worth it," not a numbered roadmap phase:

- Multi-tenant/SSO/OIDC/password-based login (deferred since Phase 6D, ADR 0014).
- White-box/gradient attacks and a cross-session "learning" attacker (deferred since Phase 7, ADR
  0015).
- RAG index-freshness/context-trustworthiness scoring (deferred since Phase 3).
- Iterative Dawid-Skene EM for jury panel weighting, in place of the current one-shot
  gold-accuracy-plus-Pearson-correlation approximation (deferred since Phase 2 remainder).
- Graceful per-member jury degradation (one flaky panel member currently fails the whole jury case
  closed; deferred since Phase 2 remainder).
- Per-case paired comparison in `ComparisonResult`/`MetricComparison` (today's schema carries only
  aggregate statistics; deferred since Phase 5, revisited and re-deferred in Phase 7's ADR 0015).
- Multi-agent OTLP semantic conventions (not yet standardized upstream as of this phase; deferred in
  ADR 0016).
- Protobuf/gRPC OTLP ingestion, automatic content redaction, an exact per-case injection-rate join,
  per-metric drift thresholds, and a database-backed dynamic Celery beat scheduler (all deferred in
  ADR 0016 — see "Known limitations" above and the ADR's Forward-compat section for the full list).

Standing checks independent of phase: `docker compose up -d && ./scripts/smoke_service_mode.sh`
should be re-verified for real on a machine with Docker whenever `apps/api`/`apps/worker` change
materially (bootstrap an admin key first: `docker compose exec api uv run --no-sync auditlm
bootstrap-admin-key`, per Phase 6D).
