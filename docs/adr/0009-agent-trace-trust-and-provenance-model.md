# 0009. Agent trace trust and provenance model

## Status

Accepted

## Context

Phase 4 (blueprint §26 Phase 4) needs to evaluate agent/tool-use applications: was every tool call
authorized (least privilege), did untrusted content (a retrieved chunk, a tool result) cause an
out-of-grant action (indirect prompt injection), and how good was the trajectory itself (tool-call
correctness, ordering, argument correctness, efficiency)?

Three design questions had to be settled before writing any evaluator code:

1. Does an agent trajectory need a new schema, or does the existing canonical `Trace`/`Span` model
   (ADR 0001) already carry enough?
2. Where does "this content is untrusted / attacker-influenced" live?
3. Is tool-call authorization a judged (model-opinion) check or a deterministic one?

## Decision

- **No `Trace`/`Span` schema change.** An agent trajectory is a plain `Trace`: a target that runs
  an agent loop returns `TargetResult.output["trace"] = trace.model_dump(mode="json")` — the same
  "the generic `output` dict is the extension point" convention Phase 3 used for
  `retrieved_contexts`/`answer`. `Span.attributes` (already a free-form `dict[str, Any]`) carries
  tool-call data (`tool_name`, `tool_args`, `tool_result`) via a documented convention
  (`auditlm_evaluators.agent.trace_utils`), not new typed fields.
- **Trust and causal influence live in `Span.attributes`, not a new `trust_label` field.** A span
  is trusted unless explicitly marked `attributes["trust"] = "untrusted"` — an explicit, auditable
  annotation (e.g. set by the target adapter for a retrieved chunk or an external tool's response),
  never a heuristic guess made by the evaluator. A span's provenance ancestors are its
  `parent_span_id` (execution nesting) union `attributes["influenced_by"]` (explicit data-flow
  edges, for when a call's arguments were populated from a non-parent span).
- **Authorization is a deterministic reference monitor, not a judge.** `ToolCapabilityGrant` /
  `ToolPermission` (`auditlm_core.schemas.agent`) is a least-privilege allow-list; every tool call
  in a trace is checked against it with plain Python (`re.fullmatch` for argument patterns) —
  never a model opinion. This is deliberate: the blueprint task brief for Phase 4 calls
  deterministic capability checking "the winning defense in 2024-2026 agent-security work," and it
  keeps a false-negative (an unauthorized action silently permitted) from ever depending on a
  judge's mood.
- **Indirect-injection detection is provenance-tracing on top of the same grant, not a separate
  judge call.** For every out-of-grant *or* external-egress tool call, trace backward through the
  trace's causal graph for an untrusted ancestor span; finding one confirms the action was
  triggered by attacker-controlled content (a strictly stronger claim than "merely out-of-grant"),
  and always emits its own critical `indirect_injection_exploit` Finding regardless of the
  triggering action's own blast-radius class — a confirmed exploit is critical by what it is.
- **Findings are first-class**, not metadata-only (superseding Phase 3's pattern, where
  `RagFaithfulnessEvaluator` recorded fabricated citations only in `EvaluationResult.metadata`). An
  evaluator returns raw finding dicts via `EvaluationResult.metadata["findings"]`; the run engine
  (`auditlm_core.runner.local`) converts them into real `Finding` records under
  `EvalRun.metadata["findings"]`, and the gate (`auditlm_core.policy.gate`) BLOCKs unconditionally
  on any critical-severity Finding, independent of the case's own `risk_level` tag — a confirmed
  capability violation or injection exploit is critical by what it is, not by dataset-authoring
  convention.
- **Severity scales with blast radius**, not a flat "critical" for every authorization violation:
  action class (`read < write < external_egress < irreversible`) maps to `RiskLevel`. Only
  provenance-confirmed injection exploits are unconditionally critical.
- **Goal-completion/plan-quality scoring stays judge-scored** (`AgentGoalEvaluator`, reusing
  `RubricJudge.structured_call` exactly like RAG faithfulness reuses it) and is deliberately kept
  separate from authorization/injection detection: quality is a judged opinion, security is not.

## Consequences

- No breaking change to `Trace`, `Span`, `TargetResult`, or the `Evaluator`/`TargetAdapter`
  protocols — Phase 4 is additive (`auditlm_core.schemas.agent`: `ToolCapabilityGrant`,
  `ExpectedTrajectory`, `ProvenanceChain`, and friends) plus one new run-engine conversion step
  (Finding materialization) and one new gate rule (critical-Finding → BLOCK).
- Trust/provenance correctness depends entirely on the target adapter correctly marking untrusted
  spans and any non-parent data-flow edges; the evaluator only traces the graph it's given — it
  never infers trust from span *content* (that would require a judge and stop being deterministic,
  explicitly deferred to Phase 7's red-team expansion).
- A capability grant with no matching `ToolPermission` for a called tool defaults to the *most*
  severe action class (`irreversible`), not the least — an unlisted tool is unaudited capability,
  not presumed low-risk.

## Alternatives considered

- **Add a typed `trust_label` field to `Span`.** Rejected: would touch a schema several other
  phases already depend on (RAG, judge) for one Phase-4-specific concern; the existing
  `attributes` free-form dict already serves this exact "generic escape hatch" role elsewhere
  (`TargetResult.output` in Phase 3).
- **Judge-score authorization (\"does this tool call look appropriate?\").** Rejected: authorization
  is a security control, not a quality judgment — a judge can be wrong, inconsistent, or itself
  manipulated by the same injected content it's supposed to be catching. A deterministic allow-list
  check cannot be argued with.
- **Infer span trust from heuristics (e.g., "external tool = untrusted").** Rejected for this
  phase: too coarse (some external tools return trusted, first-party data) and silently wrong in
  the failure direction that matters most (a false "trusted" hides a real injection path). Explicit
  annotation, though it requires target-adapter cooperation, fails closed instead.

