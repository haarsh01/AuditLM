# 0001. Canonical trace model

## Status

Accepted

## Context

AuditLM must evaluate outputs, retrieval, tool use, and multi-step agent behavior, all of which
require inspecting *how* an application produced a result, not just the final output. The
blueprint (`docs/AUDITLM_RESEARCH_AND_BUILD_BLUEPRINT.md` §15.2) defines a minimum trace/span
schema. Different target frameworks (LangGraph, LlamaIndex, OpenTelemetry/OTLP, prerecorded
replay) will eventually need to map into whatever internal shape we pick, so that shape has to be
adopted before any evaluator, adapter, or storage code depends on trace fields.

Traces and spans can carry arbitrarily large or sensitive payloads (full prompts, retrieved
documents, tool arguments). Storing those payloads inline on every trace/span row would make
traces expensive to move, duplicate sensitive content across the system, and complicate the
content-capture-off-by-default posture (see [[0006-content-capture-defaults]]).

## Decision

Adopt the blueprint §15.2 trace/span schema verbatim as the canonical internal representation:

- `Trace`: `trace_id`, `parent_trace_id`, `project_id`, `target_version_id`, `case_id`,
  `start_time`, `end_time`, `status`, `input_ref`, `output_ref`, `attributes`, `spans`.
- `Span`: `span_id`, `parent_span_id`, `kind` (`model|retrieval|tool|agent|chain|custom`), `name`,
  `start_time`, `end_time`, `status`, `input_ref`, `output_ref`, `attributes`.

Inputs and outputs are always referenced via `ArtifactRef`-style URIs (`input_ref`, `output_ref`),
never embedded inline. Any importer (native traces, OTLP, framework-specific traces, or a target's
own structured trajectory) must normalize into this shape before anything downstream — evaluators,
policy, reporting — touches it. This is the single point of translation; evaluators are written
once against the canonical shape regardless of trace origin.

## Consequences

- All future trace producers/importers (Phases 1-4, 8) have one normalization target, keeping
  evaluator code decoupled from any specific tracing framework.
- Because payloads are referenced, not inlined, trace objects stay small and content-capture
  policy can be enforced at the artifact layer independent of trace structure.
- Any field the blueprint does not yet specify (e.g. richer span attributes for cost/tokens) must
  go into the open `attributes: dict[str, Any]` bag rather than growing the typed schema ad hoc,
  preserving schema stability across phases.
- Framework-specific fidelity that doesn't map cleanly to `model|retrieval|tool|agent|chain|custom`
  will be lossy at import time; this is an accepted tradeoff for a stable evaluator contract.

## Alternatives considered

- **Adopt OpenTelemetry GenAI semantic conventions as the sole internal model.** Rejected for
  Phase 0: OTel spans are more general-purpose and would require redefining `kind` semantics and
  artifact referencing on top of them anyway; still planned as an *import/export* format
  (Phase 8), not the internal source of truth.
- **Store full payloads inline on Trace/Span.** Rejected: conflicts with the artifact-boundary
  decision ([[0003-database-and-artifact-boundaries]]) and the content-capture-off-by-default
  decision ([[0006-content-capture-defaults]]).
