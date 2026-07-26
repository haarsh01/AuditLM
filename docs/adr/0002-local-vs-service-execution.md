# 0002. Local versus service execution

## Status

Accepted

## Context

The blueprint's phased roadmap (§26) builds a Python evaluation library and CLI first
(Phases 0-5, 7) and only introduces a FastAPI + PostgreSQL + Redis/Celery + Next.js service
(Phase 6) once there is a working evaluation core to expose. `CLAUDE.md` §3 states this explicitly
as the "golden rule" of building this project: the website is Phase 6, not Phase 1, unless a
thin-vertical-slice strategy is recorded in an ADR — which it is not.

If core evaluation logic were written to assume a database, queue, or running API server, Phase
0-5 work could not be developed, tested, or run in CI without standing up infrastructure, and
every later migration toward the service (Phase 6) would require reworking the core rather than
wrapping it.

## Decision

Local synchronous execution is the default and is always available, in every phase, with no
external services required: no PostgreSQL, no Redis, no object storage, no running API. The
`auditlm` CLI operates directly against the `auditlm-core` library and the local filesystem.

Service mode (FastAPI, Postgres, Redis/Celery, MinIO, Next.js) is strictly additive, introduced in
Phase 6. It wraps the same core library and job abstractions rather than replacing them — the
internal queue/orchestration abstraction mentioned in `CLAUDE.md` §6 ("Jobs") is deliberately
narrow so a synchronous local implementation and a Celery-backed implementation can satisfy the
same interface. Service mode is never a prerequisite for running an evaluation.

## Consequences

- CI for Phases 0-5 and 7 needs no infrastructure containers, keeping `ci.yml` simple and fast.
- Core packages (`auditlm-core`, `auditlm-cli`, evaluators, policy, reporting) must not import
  FastAPI, SQLAlchemy, Celery, Redis clients, or any service-mode dependency — Phase 0 enforces
  this by simply not installing those packages (`CLAUDE.md` §6, out-of-scope list).
- The eventual `apps/api` and `apps/worker` (Phase 6) will depend on `packages/*`, not the other
  way around; this ordering is now load-bearing and should be checked in review once Phase 6
  starts.
- A future contributor cannot silently make service mode mandatory (e.g. by having the run engine
  require a database session) without violating this ADR; doing so would need a superseding ADR.

## Alternatives considered

- **Build the FastAPI service first as a thin vertical slice.** Rejected for this project: the
  blueprint and `CLAUDE.md` both explicitly call this out as requiring its own ADR before being
  chosen, and no such ADR has been requested. Local-first was chosen instead so the evaluation
  core can be validated on its own merits before a UI/API is built around it.
- **Require Redis/Celery from Phase 0 onward "to avoid rework later."** Rejected: adds
  infrastructure burden to every phase for a benefit (avoiding a later adapter) that the narrow
  job-queue abstraction already provides more cheaply.
