# 0016. Production feedback loop and OTLP ingestion

## Status

Accepted

## Context

Phases 0-7 built and served a complete offline-plus-service evaluation platform — evaluators, the
certified judge, scientific gating, the FastAPI/Postgres service, the worker, object storage, RBAC,
and the red-team engine — but AuditLM had no way to observe what actually happens after a version
ships. A model that passed every pre-prod gate can still degrade silently in production: a prompt
template shift, a retrieval index going stale, a provider checkpoint change, or a slow drift in the
kind of questions users actually ask. Phase 8 closes that loop: ingest production `gen_ai.*` OTLP
traces, evaluate a sample of them with the *existing* evaluators, detect drift against a rolling
baseline window, turn real failures into permanent eval cases, and emit a health/rollback signal —
without becoming a second observability product or a deploy controller. Six design questions had to
be settled first:

1. What does AuditLM accept over OTLP, and how does it map onto the canonical `Trace`/`Span` (ADR
   0001) without becoming a general-purpose observability backend?
2. What actually gets evaluated, at what cost, and does it need real judge content — and if so,
   under what consent?
3. What, precisely, counts as "drift," and how is the math verified rather than merely plausible?
4. How does a real production failure become a permanent regression case without duplicating Phase
   7's confirmed-exploit-capture machinery?
5. What is a "health signal," and how far is AuditLM allowed to act on one?
6. How does this all get scheduled, rate-limited, and kept from becoming a new SSRF/DoS surface?

## Decision

### OTLP is accepted as JSON, mapped by a pure-Python package, never a second trace model

`integrations/otel` (workspace member `auditlm-otel`) is a **mapper**: `map_otlp_traces` turns an
OTLP/HTTP JSON `ExportTraceServiceRequest` body into the canonical `Trace`/`Span` (ADR 0001) —
`gen_ai.operation.name` (chat/execute_tool/invoke_agent/…) selects `SpanKind`; an
`openinference.span.kind` attribute is checked first and overrides it when present, so a payload
mixing both instrumentations (or migrating from one to the other) maps correctly either way. This
needed **zero new dependencies**: the OTLP JSON export format is plain nested JSON, not protobuf,
so `orjson` (already a dependency everywhere) is sufficient — a real gap in the deferred backlog
(protobuf/gRPC ingestion) is left for whenever an operator's collector can't emit JSON. `trace_id`/
`span_id` are treated as opaque strings throughout (grouping and parent-child linking only need
them to be *consistent* within one payload, never a specific byte encoding decoded). This is
consumption for assurance, not a tracing backend: AuditLM ingests `gen_ai.*` and evaluates a
sample of it; a real deployment still wants Langfuse/OpenObserve/Datadog/etc. for full observability
alongside it.

### Content capture stays opt-in, resolved through the existing object-storage tier, never inlined

`ProductionTraceRecord` (new, `auditlm_core.schemas.monitoring`) wraps a `Trace` plus optional
`input_ref`/`output_ref: ArtifactRef | None` — the exact same shape and off-by-default posture
`ReportCase.artifact_refs` established in Phase 6C (ADR 0003/0013), not a new convention.
`apps/api/routers/monitor.py::extract_captured_content` (shared with the CLI via
`auditlm_monitor.online_eval`, see below) reads only two documented attribute-key pairs
(`gen_ai.prompt`/`gen_ai.completion`, or the OpenInference equivalents `input.value`/
`output.value`) from a trace's root span — never inferred beyond them — and only when
`AUDITLM_API_CONTENT_CAPTURE_ENABLED=true` (ADR 0006). When enabled, the extracted content is
written through the existing `ArtifactStore` (`get_artifact_store().put(...)`), exactly like any
other captured artifact; `Trace`/`Span` themselves never carry raw content inline, preserving ADR
0001's referenced-not-inlined rule.

### Online evaluation reuses `run_suite` verbatim via a `ReplayTarget`, never re-executes production traffic

`auditlm_monitor.online_eval.run_online_eval` samples a configurable fraction of newly-ingested,
not-yet-sampled traces (`sample_trace_records`, deterministic given a seed — the task's own
10-20% cost-vs-coverage default), builds a `TestCase`/`TargetResult` pair per trace
(`build_case_from_record`), writes them to a scratch JSONL dataset file, and runs them through the
**unmodified** `run_suite` via a `ReplayTarget` — a `TargetAdapter` that returns the trace's
already-recorded output instead of invoking a live endpoint. This is deliberate: grading production
traffic must observe what already happened, never re-execute it (a second live call would be a
different request, possibly with side effects, and would not be evaluating the actual production
interaction). The default evaluator (`DEFAULT_ONLINE_EVAL_EVALUATOR_ID`/`_CONFIG`, defined once in
`auditlm_monitor.online_eval` and shared by both `apps/api`'s registry and the CLI, ADR 0002) is
`rubric_judge` — reference-free by necessity, since production traffic has no gold `expected`
value, unlike `exact_match`. `content_transmission_consent=True` there is an explicit,
operator-authored deploy-time config value (ADR 0008), not a request-supplied default; the packaged
config uses `provider: "fake"` (the same offline, zero-cost default every other demo/CI suite in
this repo uses) until an operator swaps in a real, calibrated judge.

A window run's resulting `EvalRun` is ingested through the **existing** `ingest_report` pipeline
under `suite_id="production-online-eval"` — it shows up in `GET /runs` and the dashboard's runs list
like any other run, with zero new persistence path.

### Drift is PSI + KS + a Phase-5-style effect size, verified against hand-computed fixtures

`auditlm_monitor.drift` computes, per metric: the population stability index (`population_stability_index`,
quantile-binned against the baseline distribution, the standard credit-risk-modeling convention
carried into ML monitoring) and a two-sample Kolmogorov-Smirnov test (`ks_2samp`, the same
asymptotic formula SciPy's `mode="asymp"` uses) plus `cohens_d_independent` — a new, small addition
to Phase 5's `auditlm_core.stats.effect_size` module (distinct from `cohens_d_paired`: production
drift compares two different traffic windows, never the same request observed twice, so there is no
pairing to exploit). `DriftMetric.drifted` combines PSI (> 0.2, "significant shift") and the KS
p-value (< `ks_alpha`) into one documented, fixed-threshold boolean fact — the same role
`MetricComparison.statistically_significant` plays for `RegressionRule` in Phase 5: a *statistical*
fact, not a policy-authored acceptability threshold. Every distributional function has a
hand-computed or independently re-derived known-answer test
(`tests/unit/test_monitor_drift.py`) — including `_kolmogorov_q(1.0)` checked against its own
exact series expansion by hand — continuing the nDCG/effective-N verification discipline from
Phases 2-3.

Failure rate is the existing `_case_failed` predicate (mirrored as `auditlm_monitor.rates.failure_rate`,
reading the same plain case-dict shape `auditlm_core.policy.gate` already does); injection/exploit
rate is approximated as critical findings per case (documented as an approximation in the module
docstring — findings and cases aren't cross-referenceable by id in the plain report shape).

### A production failure becomes a `TestCase` via the *same* stable-id-plus-review-queue pattern Phase 7 established, generalized

`auditlm_monitor.capture` is Phase 7's `auditlm_redteam.regression` pattern (content-derived stable
case id via SHA-256, idempotent JSONL append) generalized from confirmed exploits specifically to
*any* flagged production case (`is_flagged`: an outright evaluator failure, a Finding, or an
abstention). A flagged case is captured as a `TestCase` and routed into the **existing**
`HumanAnnotation` review queue (the same `pending_review`/`unassigned` sentinel Phase 2's judge
abstention already uses, inserted via the existing `ingest_annotation`) — it shows up on the
dashboard's Review Queue screen with **zero frontend changes**, since that screen already renders
any `HumanAnnotation` generically. Promotion (`promote_approved`) only writes to the eval corpus
once a matching annotation's `label == "approve"`; the monitor cycle task sweeps for approvals on
every run.

### Feedback closes the calibration-drift loop by feeding Phase 2's own `calibrate_judge`, unmodified

`FeedbackEvent` (thumbs/correction, attached to a trace/case) is stored via `POST /feedback`.
`auditlm_monitor.feedback.build_gold_set` batches feedback events with known case/output content
into `GoldCase` records — Phase 2's own gold-set shape — so a periodic re-certification run can call
`calibrate_judge` **unmodified**, refreshing the judge's `JudgeReliabilityCertificate` from real
production human labels instead of only a static, hand-curated gold file. A judge that silently
drifted out of calibration is exactly the failure mode this closes.

### The health signal reuses `evaluate_gate` unmodified, via one additive DSL rule; it is never executed

`HealthDriftRule` (new, `auditlm_core.schemas.policy_spec`, mirroring `RedTeamRegressionRule`'s
"the stats already happened upstream" design) reuses `DriftMetric.drifted` directly rather than
re-deriving significance in the DSL layer; `evaluate_redteam_regressions`'s sibling,
`evaluate_health_drift_rules`, is wired into `evaluate_gate` via one new optional parameter,
`drift: DriftReport | None = None` — the same additive-parameter pattern `comparison` used in
Phase 5. `auditlm_monitor.health.compute_health_signal` calls `evaluate_gate` over the current
window's `EvalRun` plus its `DriftReport` and maps the resulting `Decision` onto a `HealthStatus`
(`PASS→healthy`, `WARN`/`INSUFFICIENT_EVIDENCE→degrading`, `BLOCK→rollback_recommended`) — every
pre-existing guard (a critical Finding, an untrusted judge, excessive abstention) already applies
with zero new code, exactly as "run the gate continuously" requires. `HealthSignal` is a **signal**:
nothing in this codebase ever calls a deploy or rollback API. On a breach
(`degrading`/`rollback_recommended`), `apps/api/alerting.py` POSTs a summary to an
operator-configured webhook — validated through the *same* SSRF allowlist (`ssrf.py`, ADR 0013 §7)
every other service-mode-controlled outbound request already goes through, since an alert-sink URL
is still an operator-supplied endpoint the service makes an outbound request to.

### Scheduling is one static Celery beat entry, not one per job

`tasks.run_due_scheduled_jobs_task` fires on a short, fixed cadence
(`AUDITLM_API_SCHEDULED_DISPATCH_INTERVAL_SECONDS`, default 60s) and itself decides which
`ScheduledJobConfig` rows (`GET/POST/DELETE /scheduled-jobs`, admin-only) are due on their own
independently-configured `cadence_seconds`. Dispatch composes the **existing** trigger machinery
verbatim: `kind="eval_suite"`/`"redteam"` create the same `RunRequestRow`/`RedTeamRequestRow` a
request-triggered run would and enqueue the exact same `execute_run_task`/`execute_redteam_task`;
`kind="monitor_cycle"` enqueues `execute_monitor_cycle_task` directly. This needs no custom Celery
beat scheduler class (e.g. a database-backed one) and no new dependency — just Celery's own static
`beat_schedule`, and it is what lands Phase 7's explicitly-deferred "continuous red-teaming."

### Ingestion and feedback are rate-limited by a new, dependency-free Postgres-backed counter

`apps/api/rate_limit.py::check_and_increment` is a fixed-window counter per `(principal, action)`,
incremented atomically via a single upsert (`INSERT ... ON CONFLICT DO UPDATE ... count = count + 1
RETURNING count`) — correct across multiple API process replicas (unlike an in-process counter),
and needs no new dependency (Redis exists only as the Celery broker; this process already talks to
Postgres for everything else). This closes the ingestion rate-limit gap ADR 0013/0014 explicitly
flagged and left open for `POST /runs`/`POST /redteam` — `POST /otlp/v1/traces` and `POST /feedback`
are the first endpoints to actually use it.

## Consequences

- `auditlm-core` gained one additive schemas module (`schemas/monitoring.py`), one additive DSL rule
  family (`HealthDriftRule`), one additive `evaluate_gate` parameter (`drift`), and one small
  addition to the existing stats module (`cohens_d_independent`) — no other core schema or
  evaluator/detector changed.
- Two new workspace packages (`auditlm-otel`, `auditlm-monitor`) own the OTLP mapping and the
  production feedback loop's logic respectively; neither depends on `apps/api`, so both are usable
  from the base CLI (`auditlm monitor`) with no `[service]` extra.
- `apps/api` gained six tables (`production_traces`, `feedback_events`, `drift_reports`,
  `health_signals`, `scheduled_jobs`, `rate_limit_counters`), one router (`monitor.py`), two new
  Celery tasks, and one new module (`alerting.py`) — every read/write endpoint is RBAC-gated
  (ingestion/feedback: `Permission.WRITE`; scheduled-job writes: `Permission.ADMIN`) and the two
  request-body endpoints are rate-limited.
- The frontend gained one additive page (`/monitor`) and two new `lib/api/` methods
  (`getHealthSignals`/`getDriftReports`) — no existing screen changed. The production-failure review
  surface needed **no** frontend change at all: captured cases route into the existing Review Queue
  screen via the existing `HumanAnnotation` shape.
- Online evaluation's default judge has no configured Reliability Certificate out of the box, so
  every online-eval window's own guard-only gate decision is `WARN` (`untrusted_judge`) even when
  every case scores well — expected, not a defect (the same Phase 2 invariant that already applies
  to every other unconfigured judge in this repo); an operator supplies a real certificate via the
  registry's existing `certificate_path` config key to change this.
- This completes the blueprint's roadmap (`CLAUDE.md` §7) — see PROJECT_STATE.md for the remaining,
  explicitly-deferred backlog (multi-tenant/SSO, white-box attacks, index-freshness scoring,
  Dawid-Skene EM, per-member jury degradation, per-case paired comparison, multi-agent OTLP
  conventions, protobuf/gRPC OTLP ingestion).

## Alternatives considered

- **Accept raw OTLP protobuf/gRPC.** Rejected for this bounded phase: would require a new
  dependency (`opentelemetry-proto` or hand-rolled protobuf parsing) in the ingestion layer alone,
  and every OTLP collector can be configured to emit JSON. Left as an explicit, documented backlog
  item rather than adding a dependency this phase's scope doesn't require.
- **Re-invoke the target to grade production traffic.** Rejected: a fresh call is a different
  request (possibly with side effects, definitely not the interaction that actually happened);
  `ReplayTarget` grades the recorded output instead, matching what a human reviewer would actually
  look at.
- **A new content-redaction pipeline for captured production text.** Rejected as out of scope: no
  redaction implementation exists anywhere in this repo yet (ADR 0008's `redact` hook is an
  optional, caller-supplied callable, never an automatic scrubber); building one is a real,
  separate piece of work this phase does not invent a false sense of coverage for. Documented as a
  known limitation — captured content is opt-in and scoped, not (yet) automatically redacted.
- **A separate content-inlining convention for production traces (bypassing `ArtifactRef`).**
  Rejected: would duplicate what `ReportCase.artifact_refs` already established in Phase 6C for the
  identical problem (large/sensitive content needs somewhere real to live, referenced not inlined).
- **A database-backed custom Celery beat scheduler (one entry per `ScheduledJobConfig`).** Rejected:
  needs a new dependency and more moving parts than the task's own scope calls for; one static beat
  entry that itself queries due jobs achieves the same operator-facing outcome (add/remove/edit a
  job without redeploying) with zero new dependencies.
- **Auto-rollback or deploy orchestration from a `rollback_recommended` signal.** Rejected outright
  by the task's own hard boundary — AuditLM emits a signal and an alert; the operator's own CD
  pipeline decides what, if anything, to do with it.
- **Injection/exploit rate as an exact per-case join against findings.** Rejected: the plain report
  case shape has no `case_execution_id` to join a `Finding` back to a specific case by id (a
  pre-existing gap, not introduced here); documented as an approximation (critical findings per
  case, capped at 1.0) rather than adding a non-additive schema change to fix it this phase.

## Forward-compat

Deferred, documented, not built: protobuf/gRPC OTLP ingestion; automatic content redaction (beyond
the existing optional, caller-supplied `redact` hook); a true per-case injection-rate join; a
database-backed dynamic Celery beat scheduler; per-metric drift thresholds (today's PSI/KS
thresholds are fixed and global, not configurable per metric); multi-tenant/SSO; white-box and
learning attackers; index-freshness scoring; Dawid-Skene EM; per-member jury degradation; per-case
paired comparison; multi-agent OTLP conventions. This is the last phase in `CLAUDE.md` §7's phase
table — no further phases are planned; the items above are "whenever worth it," not a roadmap.
