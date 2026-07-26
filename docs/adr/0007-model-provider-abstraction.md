# 0007. Model-provider abstraction

## Status

Accepted

## Context

AuditLM is explicitly positioned as a **vendor-neutral** evaluation platform (blueprint §5.8,
product statement §1.4) that must be able to target and judge applications built on different
model providers (Anthropic, OpenAI-compatible APIs, and later others via LiteLLM). `CLAUDE.md` §6
and §9 already commit to this via an internal `ModelProvider` interface and the rule "core modules
must not depend directly on one model provider — go through the `ModelProvider` interface."

Provider SDKs (`anthropic`, `openai`, etc.) are explicitly excluded from Phase 0 dependencies
(task §6). If `auditlm-core` imported a provider SDK directly anywhere — even transitively — it
would violate vendor neutrality and make the core package impossible to install without choosing a
provider up front.

## Decision

`auditlm-core` depends on no model-provider SDK, directly or transitively, in Phase 0 or any later
phase. All model access — as a target under test (via `TargetAdapter`, blueprint §12.2) or as a
judge (via the judge service, §12.2) — goes through an internal `ModelProvider`-style interface
defined in the core/provider-abstraction layer. Concrete providers are separate installable
packages (`auditlm-provider-anthropic`, `auditlm-provider-openai-compatible`, per the repository
structure in `CLAUDE.md` §5 / blueprint §23) that implement the interface and are stubbed (README
only, no code) in Phase 0.

Phase 0 records this boundary but does not define the `ModelProvider` Protocol's method signatures
yet — that requires the target/judge execution model from Phase 1/2, which is out of scope here.
What Phase 0 *does* enforce is dependency hygiene: no `anthropic`, `openai`, or similar package
appears in `auditlm-core`'s or `auditlm-cli`'s dependencies.

## Consequences

- Evaluating an application built on Anthropic versus an OpenAI-compatible endpoint is a choice of
  which provider package is installed and configured, not a difference in core evaluation logic.
- New providers (LiteLLM, others) can be added later as new packages without touching
  `auditlm-core`.
- Judge calibration and cost tracking (Phase 2) can be compared across providers because they all
  flow through the same interface shape.
- The concrete `ModelProvider` Protocol is still undefined after Phase 0; Phase 2 (model-judge
  service) must define it before implementing the Anthropic provider, and should record any
  significant shape decision in a follow-up ADR if it deviates from what §12.2's `TargetAdapter`
  sketch implies.

## Alternatives considered

- **Depend on Anthropic's SDK directly in `auditlm-core` now, abstract later.** Rejected: "abstract
  later" reliably fails once call sites accrete against a concrete SDK; the cost of defining the
  seam now, while there is no implementation to migrate, is near zero.
- **Adopt LiteLLM as the abstraction layer immediately instead of an internal interface.**
  Rejected for Phase 0/near-term: `CLAUDE.md` §6 lists LiteLLM as "optional later," and taking on
  an external abstraction dependency before Phase 0 has even defined the internal interface it
  would need to satisfy is premature. An internal interface keeps the option to adopt LiteLLM
  underneath it open without committing now.
