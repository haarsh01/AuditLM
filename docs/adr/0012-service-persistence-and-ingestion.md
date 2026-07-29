# 0012. Service persistence and ingestion

## Status

Accepted

## Context

Phase 6A (ADR 0011) built the dashboard against static fixture JSON through a single `lib/api/`
seam, on the explicit premise that Phase 6B would implement the same contract against a real
service with zero frontend-visible change. Phase 6B's task narrows the blueprint's full Phase 6
scope (§26: FastAPI + PostgreSQL + Redis/worker + object storage) to persistence and ingestion
only — no server-side run execution, no worker, no object storage. Three design questions had to
be settled before writing a model or a router:

1. Where does report content live — normalized relational rows, a JSON document column, or both
   (ADR 0003's tiering), given object storage is explicitly out of scope this phase?
2. What is "ingestion," given `auditlm-core` produces reports but has never had a database to write
   them into? What makes it idempotent?
3. `GET /runs` must return something shaped like `lib/api/types.ts`'s `RunSummary` — a type that
   was deliberately *not* one of 6A's generated types (ADR 0011: it's derived client-side from a
   full `ReportDocument`). Does moving that derivation server-side require a new response DTO, and
   if so, is that consistent with "reuse the schemas, don't invent new ones"?

## Decision

### JSONB now, object storage later — extending ADR 0003's tiering, not replacing it

Every ingested artifact (report, comparison, certificate) is stored as one `JSONB` column holding
the full Pydantic `model_dump(mode="json")` output, **plus** a small set of indexed relational
columns for the fields listing/filtering/joining actually need (`runs.decision`, `runs.suite_id`,
`runs.started_at`, `findings.severity`, `findings.run_id`, `comparisons.baseline_run_id`/
`candidate_run_id`, …). This is ADR 0003's split (relational metadata vs. large payload) applied
with JSONB standing in for the object-storage tier the blueprint eventually wants — the task
explicitly scopes object-storage offload out ("Large payloads/traces stay in the report JSONB for
now"). Every table also keeps the raw ingested document byte-identical to what `auditlm run`/
`auditlm compare` produced: nothing is reshaped or lossy on the way in, so a future migration to
object storage is "move this JSONB column's contents to S3 and leave an `ArtifactRef` behind," not
a redesign.

### Report JSON is the only source of truth; ingestion is idempotent upsert-by-id

`auditlm ingest <path> [--kind reports|policy|certificate|review-queue]` (default `reports`) reads
already-produced artifacts from disk and validates each against its existing Pydantic schema
(`ReportDocument`, `Policy` via `load_policy`, `JudgeReliabilityCertificate`, `HumanAnnotation`)
before writing — never runs an evaluation, never mutates the artifact, and the CLI has no
"un-ingest" or edit command. Idempotency is `INSERT ... ON CONFLICT (id) DO UPDATE`, keyed on each
entity's own natural id (`RunId`, `PolicyId`, `AnnotationId`, an operator-supplied
`--id` for certificates, which have no natural unique id in the domain model — see
`JudgeReliabilityCertificate`'s schema). Re-ingesting byte-identical content is a true no-op
(compared via a `content_hash` = SHA-256 of the canonical JSON, stored alongside each row and
checked before writing); re-ingesting the same id with *changed* content updates the row in place
rather than erroring or duplicating — a run report can be re-ingested after a fix without operator
cleanup. `findings` rows for a run are replaced (delete-then-reinsert inside the same transaction
as the run upsert) rather than diffed, since a report's finding set has no independent identity
outside its parent run.

A run's embedded `comparison` (when produced via `auditlm run --baseline`) is additionally upserted
into its own `comparisons` table at ingest time, keyed by `(baseline_run_id, candidate_run_id)` —
the same row a standalone `auditlm compare` ingestion would produce. `GET /runs/:id` resolves "does
this run have a comparison" by checking both the report's own embedded field and this table,
server-side, once — which is exactly what 6A's `lib/api/client.ts::withComparison` did client-side
as a fixture-era workaround (ADR 0011 flagged this as removable once a real backend existed). It is
removed in this phase.

### `RunSummary` gets one additive, non-generated Pydantic model — everything else reuses schemas verbatim

`GET /runs`, `GET /runs/:id`, `GET /runs/:id/comparison`, `GET /review-queue`, `POST /review-queue/
:caseId`, `GET /policies`, and `GET /policies/:id` all return the existing `auditlm-core`/
`auditlm-reporting` schemas directly (`ReportDocument`, `ComparisonResult`, `HumanAnnotation`,
`Policy`) — no new type for any of them. Two narrow exceptions, both additive and neither touching
a 6A *generated* type (`lib/types/generated/` — the JSON-Schema-sourced contract ADR 0011 froze):

- `apps.auditlm_api.schemas.RunSummary` (list-only, `GET /runs`) mirrors the fields
  `lib/api/types.ts::summarizeRun()` already derives from a `ReportDocument` client-side — same
  computation (case-verdict classification, critical-finding count, comparison/untrusted-judge
  flags), just performed once at read time instead of once per page load. This is exactly the
  carve-out the task's own §5 anticipated: a summary shape 6A's (non-generated) `RunSummary`
  interface already expects, reused by construction rather than re-derived independently.
- `apps.auditlm_api.schemas.CertificateSummary` (`{id, certificate}`, `GET /judges/certificates[/:id]`)
  exists only because `JudgeReliabilityCertificate` has no unique id field in the domain model — 6A
  invented one per fixture file (`certificate-trusted`/`certificate-untrusted`); the service invents
  one per ingested row the same way, via an operator-supplied `--id` at ingest time.

`lib/api/client.ts`'s HTTP implementation maps each snake_case JSON response onto the exact same
camelCase TypeScript shape the fixture implementation already returns — a pure key-rename in the
one file ADR 0011 designated as the seam, invisible to every hook, screen, and generated type.

### Auth: a single bearer token, required on writes, configurable on reads

One shared secret (`AUDITLM_API_TOKEN`, env-only, never committed) checked via a FastAPI
dependency. Every mutating endpoint (`POST /review-queue/:caseId`, and the ingestion path when it
runs against a live service rather than a direct DB connection) requires
`Authorization: Bearer <token>`; missing or wrong token is a 401, never a fallthrough to
unauthenticated behavior. Read endpoints honor the same dependency only when
`AUDITLM_API_REQUIRE_AUTH_FOR_READS=true` (default `false`, matching a single-organization/local-
dev posture) — this is deliberately not full identity/RBAC (out of scope, blueprint's later
"user authentication suitable for single organization" Phase 6 acceptance item, not this slice's).
No request body, path param, or log line ever includes case/prompt/output content beyond what the
already-redacted report itself carries (ADR 0006/0008 apply unchanged — the service is a
pass-through, not a new place content gets captured).

## Consequences

- `auditlm-core` gains zero new dependencies and zero new imports; every SQLAlchemy/Alembic/
  FastAPI/psycopg dependency declaration lives in `apps/api`'s own `pyproject.toml`, per the task's
  explicit boundary.
- `packages/auditlm-cli` gains exactly one new **workspace-internal** dependency edge (on
  `apps/api`'s `auditlm-api` package, so `auditlm ingest` and the FastAPI service share one
  definition of the schema and upsert logic, never two that could drift) — it declares no new
  *external* dependency itself; those stay confined to `apps/api`.
- A report ingested today with `content_transmission_consent`/redaction applied upstream (or not
  applied — Phase 1-4 evaluators never send content anywhere by default) is stored and served
  exactly as-is; the service performs no additional redaction and no additional capture. Case
  evidence (`GET /runs/:id/cases/:caseId`'s `testCase`/`targetOutput`/`trace`) is honestly `null`
  for every ingested run, because `ReportCase` (ADR 0006) never carries that content — 6A's
  `fixtures/evidence/*.json` was a fixture-generation-time convenience sourced directly from demo
  dataset/target functions, not from a report, and has no real-backend equivalent yet. The frontend
  already renders this as "not available for this run"; nothing new needed there.
- `findings` being its own table (rather than staying nested inside `runs.report`) is what makes
  "cross-run security queries by type/severity" (the task's own stated reason for it) a normal
  indexed SQL query instead of a JSONB path scan across every row.

## Alternatives considered

- **Fully normalize every entity (`EvalRun`, `CaseExecution`, `Score`, …) per blueprint §15.1.**
  Rejected for this slice: the blueprint's full entity-relationship model is Phase 6's eventual
  target, but this task ingests already-finished reports, not live per-case events — normalizing
  `Score`/`CaseExecution` rows now would mean either fabricating ids/timestamps the report doesn't
  carry per case-execution, or blocking on a schema decision the task didn't ask for. JSONB-plus-
  indexed-columns is the documented interim step (see Decision), not a final architecture.
- **Store `RunSummary` fields only (drop the full report from the row).** Rejected: `GET /runs/:id`
  must return a byte-faithful `ReportDocument`, and re-deriving the full case/finding detail from
  fragments would violate "report JSON is the only source of truth."
- **Give `GET /runs` the full `ReportDocument` list instead of a summary.** Rejected: every run's
  full case/finding payload for a list view is real payload-size waste a production list endpoint
  shouldn't carry, and the task's own carve-out already anticipates and pre-approves the summary
  model this ADR adds instead.
- **JWT/session-based auth.** Rejected as over-scoped: the task asks for a bearer token/API key
  only; a single shared secret is the documented interim control until Phase 6's real
  identity/RBAC slice.
