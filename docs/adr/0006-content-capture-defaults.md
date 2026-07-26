# 0006. Content-capture defaults

## Status

Accepted

## Context

AuditLM evaluates real LLM/RAG/agent applications, which means traces, spans, and datasets can
contain sensitive material: end-user PII, proprietary prompts, retrieved confidential documents,
tool call arguments and results. The blueprint's security principle (§5.7, "secure by default")
and threat model (§10) treat captured content as a first-class asset requiring protection, and
`CLAUDE.md` §9 states "never log prompt or output content unless content capture is explicitly
enabled, scoped, and redacted" as a non-negotiable engineering rule.

If content capture defaulted to *on*, every new integration, adapter, or CLI command would
silently start persisting or printing sensitive payloads unless someone remembered to opt out —
the wrong failure mode for a security- and evidence-focused product.

## Decision

Prompt and output content capture is **off by default** everywhere in the system. Capture must be:

- **explicit** — a deliberate configuration choice (e.g. the `artifacts.contentCapture` setting
  shown in blueprint §20), never an implicit side effect of running an evaluation or a CLI command;
- **scoped** — limited to the artifacts/fields the operator actually intends to capture, not a
  blanket "capture everything" switch;
- **redacted** — subject to redaction rules before storage when enabled, not stored raw by
  default (`ArtifactRef.redacted`, [[0003-database-and-artifact-boundaries]]);
- **retention-governed** — every captured artifact carries a `retention_class`
  ([[0003-database-and-artifact-boundaries]]) so capture is never indefinite by accident.

Concretely for Phase 0: the CLI never prints full dataset payloads by default — only counts, IDs,
and error locations (task §9); the dataset loader and validator do not log parsed record content;
no logging of prompt/output content is added anywhere in `auditlm-core` or `auditlm-cli`.

## Consequences

- Every future adapter, judge, or reporting component that wants to persist raw content must
  actively opt in and route through the artifact layer's redaction/retention machinery, rather
  than writing ad hoc logs.
- Debugging a Phase 0 CLI run relies on structured error locations (line numbers, case IDs, field
  names) rather than dumped payloads — this is intentional and should not be "fixed" by adding
  verbose content logging later without revisiting this ADR.
- Any future feature request for "just print the full record for debugging" needs an explicit,
  scoped opt-in flag, not a default-on behavior.

## Alternatives considered

- **Capture everything by default, redact at read time.** Rejected: raw sensitive content would
  already be at rest (and potentially logged) before any redaction occurs, and a bug in the
  read-time redaction path would be a data exposure rather than a missing convenience.
- **Make capture configurable per-environment (on in dev, off in prod).** Rejected as the default
  posture: dev/staging datasets frequently contain copies of production-like sensitive data, and
  an environment-based default reintroduces the "forgot to configure it" failure mode this ADR
  exists to prevent. Environment-specific overrides remain possible, but the baseline is off.
