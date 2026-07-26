# auditlm-reporting

JSON report (Phase 1, `report_schema_version`-stamped — the stable contract a future dashboard
will render directly) and terminal summary rendering. JUnit/HTML/Markdown/audit-bundle output
(blueprint §12.2 Report service, §22) are not yet implemented.

Per ADR 0006, reports never echo full case input/output payloads — only ids, tags, risk levels,
and evaluator verdicts with evidence references back to the case id.
