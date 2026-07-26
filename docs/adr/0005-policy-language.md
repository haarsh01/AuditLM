# 0005. Policy language

## Status

Accepted

## Context

AuditLM's core product principle (blueprint §5.3, "Separate quality from policy") is that
evaluators answer "what happened?" while a separate policy layer answers "is this acceptable for
this release?" (§17.1). If thresholds were hard-coded inside evaluators, every organization
wanting a different bar (e.g. a stricter `task_success_rate` floor, or an extra hard-block rule)
would need to fork or reconfigure evaluator code instead of authoring a policy document, and the
same evaluation run could not be judged against two different release policies for comparison.

`CLAUDE.md` §9 already states "no thresholds hard-coded in metrics" as a non-negotiable rule; this
ADR fixes *how* policy is expressed so that rule has a concrete implementation target.

## Decision

Release policy is declarative YAML, matching the blueprint §17.2 shape: `apiVersion`,
`kind: ReleasePolicy`, `metadata`, and a `spec` containing `confidenceLevel`, `minimumCases`,
`maximumEvaluatorErrorRate`, `hardBlocks`, `requirements`, `regressions`, `warn`, and `approvals`.
The decision algorithm (§17.3) — validate completeness, evaluate hard blocks, evaluate absolute
requirements, evaluate baseline regressions, evaluate slice constraints, evaluate calibration
requirements, then determine PASS/WARN/BLOCK and persist every rule outcome, not just the final
decision — is adopted as the intended Phase 5 algorithm.

Evaluators never read or embed policy thresholds; they only ever produce `EvaluationResult`s
([[0004-evaluator-plugin-interface]]). The policy engine is the only component that compares a
metric against a threshold and renders a `GateDecision`. Phase 0 records this decision and the
target shape but implements no policy engine code (`auditlm-policy` is a stub in Phase 0, per
`CLAUDE.md` §5's package list; the engine ships in Phase 5).

## Consequences

- A given evaluation run can be re-graded against a different policy version without re-running
  evaluators, since policy evaluation is a pure function of stored `EvaluationResult`s/`Score`s.
- Policy documents are version-controlled, diffable, and reviewable like code, satisfying the
  "release rules are declarative" requirement without inventing a bespoke DSL.
- `GateDecision` must persist per-rule outcomes (not just PASS/WARN/BLOCK), which the `GateDecision`
  schema needs to accommodate now even though nothing produces one until Phase 5.
- Exceptions to a policy result (§17.4) are a separate, append-only record (approver, expiry,
  scope, compensating control) and must never mutate historical `GateDecision`s — this constrains
  how exception handling can be implemented later.

## Alternatives considered

- **Embed thresholds as evaluator configuration (e.g. a `min_score` field on each evaluator
  definition).** Rejected: collapses the quality/policy separation the whole product is built on,
  and makes "what changed, the evaluator or the policy" unanswerable during an audit.
- **Use a general-purpose rules engine or embedded scripting language (e.g. Rego/OPA, or Python
  expressions) instead of a fixed YAML shape.** Rejected for now: adds a new runtime dependency
  and learning curve before any policy engine exists to consume it; the fixed YAML shape in §17.2
  is expressive enough for the MVP's hard-block/requirement/regression/warn categories. Revisit in
  a future ADR if Phase 5 policy needs outgrow declarative YAML.
