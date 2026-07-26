# Security Policy

AuditLM is a security- and evidence-focused evaluation platform; we take reports about the
platform's own security seriously.

## Reporting a vulnerability

Please report suspected vulnerabilities privately rather than opening a public issue. Include:

- a description of the vulnerability and its potential impact;
- steps to reproduce, or a proof of concept if available;
- the affected version/commit.

We will acknowledge reports and work with you on a fix and coordinated disclosure timeline.

## Scope and posture (current phase)

Phase 0 ships a local-only Python library and CLI with no network I/O, no database, and no model
provider calls (see `docs/adr/0002-local-vs-service-execution.md`). Relevant controls already in
place at this phase:

- The dataset loader treats all input files as untrusted: bounded file size and per-line length,
  no `eval`/`exec`/`pickle`/dynamic import, and path handling that rejects traversal and
  non-regular files.
- Prompt/output content capture is off by default and must be explicit, scoped, and redacted when
  enabled (`docs/adr/0006-content-capture-defaults.md`).
- No secrets are committed; `.env.example` only ships placeholder values.

As later phases add network I/O, model-provider calls, a database, and a web service, this policy
will be extended with the relevant threat model details from
`docs/AUDITLM_RESEARCH_AND_BUILD_BLUEPRINT.md` §10.
