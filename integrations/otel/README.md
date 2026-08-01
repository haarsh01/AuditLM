# `integrations/otel` — OTLP `gen_ai.*` ingestion (Phase 8)

The Python package here (`auditlm-otel`, workspace member) is a **mapper**, not a general
observability backend: `auditlm_otel.mapper.map_otlp_traces` turns an OTLP/HTTP JSON
`ExportTraceServiceRequest` body (`{"resourceSpans": [...]}`) — the wire format any OTLP
collector or exporter emits over `POST .../v1/traces` with `Content-Type: application/json` — into
AuditLM's canonical `Trace`/`Span` model (ADR 0001). It reads `gen_ai.*` attributes
(OpenTelemetry GenAI semantic conventions v1.37+) and tolerates OpenInference-instrumented spans
(a different attribute vocabulary over the same OTLP wire format) via a documented fallback — see
`auditlm_otel/mapper.py`'s module docstring.

Pure stdlib (`json`, `datetime`) — no protobuf dependency, since only the JSON export format is
accepted (see ADR 0016). If you need to send AuditLM raw protobuf OTLP, put an OTLP collector with
a JSON-emitting exporter (or the `file`/`otlphttp` exporter with `json` encoding) in front of it.

**Point your OTLP exporter at:** the service's `POST /otlp/v1/traces` endpoint (`apps/api`,
`auditlm_api.routers.monitor`), which calls this package's mapper, then routes the mapped traces
through sampling → online evaluation → drift → the health signal (see
`docs/adr/0016-production-feedback-loop-and-otlp-ingestion.md`). This directory holds the mapping
code only, the same "one codebase, deployment concept vs. Python package" split ADR 0013 already
established for `apps/worker/`.

AuditLM consumes OTLP for **assurance** — sampled evaluation, drift, and a release health signal —
it is not a general tracing/APM backend. For full observability, point your OTLP exporter at
Langfuse/OpenObserve/Datadog/etc. *in addition to* AuditLM.
