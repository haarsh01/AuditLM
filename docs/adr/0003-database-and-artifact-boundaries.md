# 0003. Database and artifact boundaries

## Status

Accepted

## Context

AuditLM's evidence model (blueprint §5.1, "Evidence before scores") requires every score to be
traceable back to the exact input, output, trace, and evaluator that produced it. Some of that
evidence is small and structured (scores, findings, gate decisions, run metadata); some of it is
large and/or sensitive (full prompts, model outputs, retrieved documents, tool call payloads).
Treating both the same way — e.g. storing everything in one relational table, or duplicating large
payloads across every row that references them — does not scale and conflicts with the
content-capture posture in [[0006-content-capture-defaults]].

Phase 0 has no database or object storage at all ([[0002-local-vs-service-execution]]); this ADR
fixes the *boundary* now so Phase 6 service-mode storage can be added later without redesigning
`auditlm-core` schemas.

## Decision

Two clearly separated tiers, per blueprint §15.3:

1. **Relational store** (PostgreSQL, arriving Phase 6): metadata, scores, findings, gate
   decisions, indexes, and foreign-key relationships between entities (`Project`, `Target`,
   `EvalRun`, `CaseExecution`, `Score`, `Finding`, `GateDecision`, etc.). Rows are small,
   queryable, and never contain large free-text payloads.
2. **Object storage** (S3-compatible / MinIO locally, arriving Phase 6): large or sensitive
   payloads — trace/span inputs and outputs, dataset files, reports — stored once and referenced
   everywhere via `ArtifactRef`. Every `ArtifactRef` carries `uri`, `content_type`, `sha256`,
   `size`, `encrypted`, `redacted`, `retention_class`, and `access_classification` (blueprint
   §15.3, task §7b). Nothing duplicates artifact bytes across rows or documents — everything holds
   a reference.

Phase 0 persists nothing beyond local files (the input JSONL dataset itself, and whatever the CLI
prints to stdout). `auditlm-core` defines the `ArtifactRef` schema now, as a pure data contract,
without implementing any backing store — no filesystem writer, no S3 client, no database session.

## Consequences

- `ArtifactRef` becomes a stable contract that Phase 1 (local file-backed artifacts) and Phase 6
  (object-storage-backed artifacts) both implement against, without changing its shape.
- SHA-256 on every artifact makes deduplication and tamper-evidence possible later ("artifacts are
  hash checked" is a Phase 6 acceptance criterion) without retrofitting the field.
- `retention_class` and `access_classification` exist on the schema from day one, so retention and
  access-control policy is never bolted on after sensitive content is already flowing through the
  system.
- Core schemas have zero SQLAlchemy/Alembic/boto3/S3 dependency, keeping `auditlm-core` importable
  with only `pydantic`, satisfying [[0002-local-vs-service-execution]] and the Phase 0 dependency
  allowlist.

## Alternatives considered

- **Inline all trace/output content in relational rows.** Rejected: large text blobs in Postgres
  rows hurt query performance, complicate redaction, and directly conflict with
  content-capture-off-by-default.
- **Skip the artifact/metadata split and treat everything as "just JSON files" through Phase 5.**
  Rejected: the schema needs to exist now (SHA-256, retention, access classification) so that
  Phase 1's local file-backed artifacts and Phase 6's object-storage-backed artifacts are
  interchangeable implementations of the same contract, not two different shapes.
