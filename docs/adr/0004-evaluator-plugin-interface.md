# 0004. Evaluator plugin interface

## Status

Accepted

## Context

AuditLM will eventually ship many evaluator kinds — deterministic checks, RAG metrics, agent
trajectory checks, model-judge graders, and composites of these (blueprint §16.3-§16.6) — built
and versioned independently, in separate packages (`auditlm-evaluators`, and eventually
provider-specific judge packages). For the evaluator engine, policy engine, and reporting layer to
work uniformly across all of them, every evaluator needs to expose the same metadata shape and
return the same result shape, regardless of what it measures or how.

Phase 0 does not implement any evaluator logic (out of scope, `CLAUDE.md` §9/task §6). But
downstream phases (1-5, 7) implement evaluators against this contract, so the contract itself must
be fixed now as a stable data model, or every evaluator added later risks a incompatible shape.

## Decision

Adopt the blueprint §16.1-§16.2 contracts as stable Pydantic v2 models in `auditlm_core.schemas`,
matching task §8 verbatim:

- `EvaluatorMetadata`: `id`, `version`, `display_name`, `description`, `subject_types`,
  `output_type`, `deterministic`, `requires_reference`, `requires_judge`, `tags`.
- `EvaluationResult`: `evaluator_id`, `evaluator_version`, `subject_id`, `status`
  (`success|error|skipped`), `value`, `normalized_score`, `label`, `confidence`, `rationale`,
  `evidence_refs`, `failure_codes`, `metadata`.

Phase 0 defines these as **models only** — no `Evaluator` or `TargetAdapter` Protocol
implementation, no evaluator registry, no execution engine. The blueprint's `Evaluator` /
`TargetAdapter` Protocols (§12.2) are documented here as the intended shape for Phase 1+ but are
not code in this phase, since implementing them now would require subject/context types and an
execution model that are explicitly out of scope for Phase 0.

## Consequences

- Every evaluator written from Phase 1 onward — deterministic, RAG, agent, judge-based, or
  composite — returns the same `EvaluationResult` shape, so policy and reporting code can be
  written once against that shape rather than per evaluator family.
- `evidence_refs` (a list of artifact references) is mandatory on every result, enforcing the
  "every result must retain evidence references" engineering rule (`CLAUDE.md` §9) at the type
  level from day one.
- Composite evaluators (§16.6) can be represented later without a schema change: they still
  produce one `EvaluationResult`, with `metadata` or `evidence_refs` pointing at the underlying
  component results.
- Because `Evaluator`/`TargetAdapter` are not implemented yet, Phase 1 has schema-compatibility
  work already done but still needs to design the registry/execution plumbing around them.

## Alternatives considered

- **Define a per-evaluator-family result type (e.g. `RagEvaluationResult`,
  `AgentEvaluationResult`).** Rejected: fragments policy and reporting logic across N result
  types, and the blueprint's chosen shape (`value` as a tagged union, `normalized_score` for
  cross-evaluator comparison) already generalizes across families.
- **Implement the `Evaluator` Protocol now, even without concrete evaluators.** Rejected: an
  unused Protocol with no implementation and no subject/context types defined would be dead code
  in Phase 0, and the task explicitly scopes evaluators out until Phase 1+.
