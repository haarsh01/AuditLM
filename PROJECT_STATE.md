# AuditLM — Project State

> Living status tracker. Update this file as part of every task, not after.

**Current phase: Phase 3 — RAG evaluation (complete).**
**Last updated:** 2026-07-27.

---

## Phase status tracker

| Phase | Deliverable | Produces a website? | Status |
|-------|-------------|:---:|--------|
| 0 | Repo skeleton, schemas, ADRs, minimal CLI, CI | No | ☑ Complete (pending final quality-gate run) |
| 1 | Local evaluation runner (first usable product) | No | ☑ Complete (local quality gate green; pending CI run after commit) |
| 2 | Model-judge service (Anthropic, structured output, calibration) | No | ☑ Complete incl. remainder (second provider + CARE jury) — local quality gate green |
| 3 | RAG evaluation (retrieval, faithfulness, citations) | No | ☑ Complete — local quality gate green |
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

## Known limitations / deferred

- `Policy.spec` and `GateDecision.rule_outcomes` are untyped `dict`/`list[dict]` — the full
  §17.2 policy schema (hardBlocks/requirements/regressions/warn expressions) is Phase 5 scope (see
  ADR 0005). The gate hard-codes a small, additive rule set (critical failure → BLOCK, non-critical
  failure → WARN, untrusted judge → cannot PASS, excessive abstention → WARN/BLOCK).
- The gate lives at `auditlm_core.policy.gate`, not in the standalone `packages/auditlm-policy`
  package from the repository map (still a README-only stub) — the minimal rule set was small
  enough to sit next to the run engine; move it into its own package when the Phase 5 DSL lands.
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
  (JSON-native dicts), not as first-class `Finding` records — because no generic
  Finding-driven gate path exists yet (see "Done in Phase 3" above). Revisit if/when Phase 5's
  policy DSL or Phase 7's red-team work adds one.
- `FakeProvider`'s RAG-claims heuristic is lexical-overlap-based (content-word Jaccard similarity)
  and has no notion of negation, paraphrase, or numerical reasoning — sufficient for exercising the
  pipeline offline/in CI, but never a substitute for a real judge's Reliability Certificate, exactly
  like its rubric-criterion sibling from Phase 2.
- Judge-debt items called out in Phase 2/2-remainder (iterative Dawid-Skene EM, per-member
  degradation handling, graceful single-member jury failure) remain unaddressed — Phase 3 did not
  touch judge internals beyond the additive `structured_call` method.

## Next recommended task

**Phase 4 — Agent & tool evaluation** (blueprint: trajectory evaluation, tool-call authorization
and argument correctness, task completion scoring, step-efficiency metrics — the agent-application
analogue of Phase 3's RAG evaluation). Read `CLAUDE.md` §7 / the blueprint's agent-evaluation
section first and scope a single bounded task.
