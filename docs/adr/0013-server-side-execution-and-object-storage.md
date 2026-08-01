# 0013. Server-side execution and object storage

## Status

Accepted

## Context

Phase 6B's service ingests already-produced reports but never runs an evaluation itself, and case
evidence is always `null` because a `ReportCase` never carries raw content (ADR 0006). Phase 6C
lets the service run an evaluation on request — the queue/job abstraction ADR 0002 deliberately
kept narrow from Phase 0 onward, now getting its first additive, service-mode implementation — and
gives captured content somewhere real to live (ADR 0003's object-storage tier, promised in Phase 0,
built now). Four design questions had to be settled first:

1. Where does the Celery task's code live, given `apps/api` (producer, enqueues) and a worker
   (consumer, executes) both need it, and ADR 0002 already declares "apps depend on packages, not
   the other way around" load-bearing?
2. What, exactly, is allowed to run server-side, given a request now drives code execution and an
   outbound HTTP call to an operator-supplied URL?
3. How is a triggered run's status tracked before (and independent of) the `run_id` `run_suite`
   itself generates?
4. What does the object-storage tier actually store, given nothing in this repo captures raw case
   content yet?

## Decision

### One codebase, two entrypoints — no separate `apps/worker` package

`apps/worker/` is a deployment concept (`Dockerfile` + `README.md`), not a second Python package.
The Celery app, task, suite registry, SSRF validator, and storage module all live in
`auditlm_api` (`apps/api/src/`) alongside the FastAPI app; `apps/worker/Dockerfile` builds the
identical image as `apps/api/Dockerfile` and runs `celery -A auditlm_api.celery_app.celery_app
worker` instead of `uvicorn`. A real separate `auditlm-worker` package would need `apps/api`
(producer needs the task defined) and `apps/api` would need it back (consumer needs `ingest_report`/
`db`) — a circular workspace dependency. One package avoids the cycle and guarantees the producer
and consumer can never disagree about what a task's arguments or the suite registry mean, since
they're reading the same module.

### Only pre-registered suites; the target URL is the one request-controlled input, and it is hostile

`suites_registry.py`'s `SUITE_REGISTRY` is a static, operator/deploy-time dict (dataset path,
evaluator ids+config, project id, timeout) — `POST /runs` names a suite by key, never supplies a
dataset path, evaluator list, or (`CallableTarget`-style) Python reference. The one thing a request
does control, an HTTP target URL, is treated as attacker-controlled from the moment it arrives:
`ssrf.py::validate_target_url` resolves the hostname and rejects anything scheme-disallowed or
resolving to a private/loopback/link-local/multicast/reserved/unspecified address (covers
169.254.169.254 and the rest of cloud-metadata-adjacent ranges, 10/8, 172.16/12, 192.168/16, 127/8,
::1, fc00::/7, fe80::/10). Validated once at `POST /runs` time (fast feedback) and again
immediately before the worker issues the request (defense in depth against a race, not a complete
fix — see Consequences). `HTTPTarget` already never follows redirects (`httpx`'s default), so a
redirect to a blocked address is never actually fetched regardless.

### `RunRequestRow`, not a new `Decision`/`RunStatus` value

A trigger gets a `request_id` immediately (`reqrun_...`); the real `run_id` doesn't exist until
`run_suite` returns one, and a failed run may never produce one. `RunRequestRow` (its own table,
`GET /run-requests[/:id]`) tracks `status` through the request's life, reusing `RunStatus`'s
existing `pending`/`running`/`succeeded`/`failed` values verbatim — no parallel enum, matching the
task's explicit instruction and blueprint §15.1's `EvalRun.status` semantics. `GET /runs`/
`RunSummary` (the frozen 6B contract) are untouched; the frontend's "in progress" list is a
*second*, additive `GET /run-requests` fetch merged client-side (`app/runs/page.tsx`), not a change
to `RunSummary`'s shape.

### Object storage is real infrastructure; nothing wires content capture into it yet

`storage.py`'s `ArtifactStore` (content-addressed `put`/`get`, `LocalFilesystemStore` and `S3Store`
backends) is fully implemented, tested (round-trip, dedup-by-hash, tamper detection via
`ArtifactRef.sha256`, a 2MB payload) against both a local temp dir and `moto`-mocked S3.
`ReportCase` gains one additive field, `artifact_refs: dict[str, ArtifactRef] | None`
(report_schema_version 1.3.0), and `GET /runs/:id/cases/:caseId` resolves `artifact_refs["output"]`
through the configured store — but only when `AUDITLM_API_CONTENT_CAPTURE_ENABLED=true` (ADR 0006
default-off; a resolvable ref present on the case is still not enough on its own). Nothing in this
repo currently sets `artifact_refs` — `run_suite` is unchanged (still never captures raw content,
by design) and the Phase 6C worker task reuses it as-is, so a real service-mode-triggered run's
case evidence is `null`, exactly like a CLI-ingested one. This is deliberate: content capture is an
explicit, scoped opt-in (ADR 0006/0008), which belongs at the evaluator/target layer that would
actually produce the content, not bolted onto the worker unconditionally. The resolution mechanism
is proven by test (`test_evidence_resolution.py`) by ingesting a report with a ref already
attached — exactly the shape a future capture-opting producer would submit.

### `packages/auditlm-cli` gets an optional extra, closing an ADR 0002 gap from Phase 6B

Phase 6B made `auditlm-cli` depend on `auditlm-api` directly (for `auditlm ingest`), which — now
that `auditlm-api` also pulls in celery/redis/boto3 — meant the *base* CLI install silently required
the full service-mode dependency closure, contradicting ADR 0002's "local synchronous execution...
no external services required, ever." Fixed this phase: `auditlm-api` moved to
`auditlm-cli`'s `[project.optional-dependencies].service`, and the `ingest` command's imports moved
from module level into the function body with a clear error if the extra isn't installed. The root
workspace project depends on `auditlm-cli[service]` (unchanged behavior for anyone doing `uv sync`
at the repo root); a standalone `pip install auditlm-cli` now installs celery-free, matching ADR
0002's actual intent.

## Consequences

- Verified against a *real* separate Postgres + Redis + `uvicorn` API process + `celery worker`
  process (not just Celery's eager/synchronous test mode) during this phase: `POST /runs` returned
  `pending` immediately, the worker picked the task up off Redis independently, executed
  `run_suite` against a real external HTTP target, and the run appeared via `GET /runs` — see
  PROJECT_STATE.md for the exact trace. `docker compose up` itself remains unverified in this
  sandbox (no Docker available) — see Known Limitations and `scripts/smoke_service_mode.sh`.
- SSRF protection narrows but does not eliminate a DNS-rebinding time-of-check/time-of-use gap: a
  hostname could resolve to a public IP at `POST /runs` validation time and a private one when the
  worker's own `HTTPTarget` actually connects moments later. Full elimination needs a custom HTTP
  transport that pins the validated IP for the connection itself — documented as deferred hardening,
  not built this phase.
- `POST /runs`'s only queue-size control is a flat in-flight-count ceiling
  (`AUDITLM_API_MAX_QUEUED_RUN_REQUESTS`) checked at enqueue time — no per-principal rate limiting
  (there is no per-principal identity yet; see Forward-compat).
- Adding a second registered suite, or a judge-based one, needs its own cache/human-queue path
  scoping (the CLI's `_judge_scoped_config` equivalent) — `SUITE_REGISTRY` today only has the one
  deterministic (`exact_match`) demo suite, so this wasn't needed yet.

## Alternatives considered

- **A separate `auditlm-worker` workspace package.** Rejected: creates the circular dependency
  described above, or forces duplicating the task/ingest/registry logic across two packages — a
  drift risk worse than the mild unconventionality of "the worker" being a Dockerfile pointed at
  `apps/api`'s own codebase.
- **Let a request specify an arbitrary dataset path or evaluator list.** Rejected outright by the
  task's own hard boundary — this is exactly the "no arbitrary server-side code execution" line;
  a request gets a suite *key*, never suite *contents*.
- **Validate the target URL once, at `POST /runs` time only.** Rejected: doesn't defend against a
  request that sits in the queue for any length of time before a worker picks it up, during which
  DNS could be repointed. Re-validating immediately before use is cheap and closes most of that
  window (see Consequences for the residual gap).
- **Give `RunSummary` a nullable `decision` and merge in-flight requests server-side into `GET
  /runs`.** Rejected: would touch the one contract Phase 6B explicitly froze; a second, additive
  `GET /run-requests` fetch merged client-side achieves the same visible result (§4c) without
  touching it.
- **Wire content capture into the Phase 6C worker unconditionally.** Rejected: capture must stay an
  explicit, scoped opt-in per ADR 0006/0008; making the *worker* decide to capture, rather than the
  evaluator/target that actually produces the content, would be exactly the kind of implicit
  default-on behavior those ADRs exist to prevent.
