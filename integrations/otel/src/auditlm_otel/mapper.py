"""OTLP JSON (`gen_ai.*`, OpenTelemetry GenAI semantic conventions v1.37+) -> the canonical
`Trace`/`Span` model (ADR 0001). Tolerates OpenInference-instrumented spans — a different
attribute vocabulary over the *same* OTLP wire format — via a documented attribute-key fallback,
never a second internal trace model (ADR 0001's whole point).

This is a **mapper**, not a general OTLP/observability backend: it accepts the OTLP/HTTP **JSON**
export format (`ExportTraceServiceRequest`'s JSON mapping — `{"resourceSpans": [...]}`), the same
shape any JSON-emitting OTLP collector or exporter produces, and needs no protobuf library — pure
stdlib, zero new dependency, exactly per the task's "new dep confined to the OTLP layer" bound
(this layer, in the end, needed none at all).

`traceId`/`spanId` are treated as opaque strings throughout — grouping spans by trace and matching
`parentSpanId` to `spanId` only requires them to be *consistent* within one payload, never requires
decoding a specific (hex vs base64) byte encoding, so none is assumed or enforced here.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from auditlm_core.schemas.enums import SpanKind
from auditlm_core.schemas.ids import ApplicationVersionId, CaseId, ProjectId, SpanId, TraceId
from auditlm_core.schemas.trace import Span, Trace

DEFAULT_MAX_PAYLOAD_BYTES = 5 * 1024 * 1024
DEFAULT_MAX_SPANS_PER_TRACE = 2000

# gen_ai.operation.name (v1.37+) -> SpanKind (blueprint §15.2 / ADR 0001).
_GENAI_OPERATION_TO_KIND: dict[str, SpanKind] = {
    "chat": SpanKind.MODEL,
    "text_completion": SpanKind.MODEL,
    "generate_content": SpanKind.MODEL,
    "embeddings": SpanKind.MODEL,
    "execute_tool": SpanKind.TOOL,
    "invoke_agent": SpanKind.AGENT,
    "create_agent": SpanKind.AGENT,
}
# OpenInference's `openinference.span.kind` attribute values -> SpanKind — the tolerance path.
_OPENINFERENCE_KIND: dict[str, SpanKind] = {
    "LLM": SpanKind.MODEL,
    "EMBEDDING": SpanKind.MODEL,
    "RETRIEVER": SpanKind.RETRIEVAL,
    "RERANKER": SpanKind.RETRIEVAL,
    "TOOL": SpanKind.TOOL,
    "AGENT": SpanKind.AGENT,
    "CHAIN": SpanKind.CHAIN,
    "GUARDRAIL": SpanKind.CUSTOM,
    "EVALUATOR": SpanKind.CUSTOM,
}
_STATUS_CODE_TO_STRING: dict[int, str] = {0: "unset", 1: "ok", 2: "error"}


class OtlpMappingError(ValueError):
    """Raised when an OTLP/OpenInference payload cannot be safely parsed or mapped — fails
    closed, exactly like `auditlm_core.datasets.loader`'s treatment of untrusted input."""


def _attr_value(value: dict[str, Any]) -> Any:
    if "stringValue" in value:
        return value["stringValue"]
    if "intValue" in value:
        return int(value["intValue"])
    if "doubleValue" in value:
        return float(value["doubleValue"])
    if "boolValue" in value:
        return bool(value["boolValue"])
    if "arrayValue" in value:
        return [_attr_value(v) for v in value["arrayValue"].get("values", [])]
    if "kvlistValue" in value:
        return _attrs_to_dict(value["kvlistValue"].get("values", []))
    return None


def _attrs_to_dict(attributes: list[dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for attr in attributes:
        key = attr.get("key")
        if key is None:
            continue
        result[key] = _attr_value(attr.get("value", {}))
    return result


def _nanos_to_datetime(value: Any) -> datetime:
    """`startTimeUnixNano`/`endTimeUnixNano` are `fixed64` proto fields — the OTLP JSON mapping
    represents them as decimal strings (full uint64 range doesn't fit a JS/JSON number safely),
    but a plain int/None is tolerated too."""
    nanos = int(value) if value not in (None, "") else 0
    return datetime.fromtimestamp(nanos / 1_000_000_000, tz=UTC)


def _span_kind(attrs: dict[str, Any]) -> SpanKind:
    oi_kind = attrs.get("openinference.span.kind")
    if isinstance(oi_kind, str) and oi_kind.upper() in _OPENINFERENCE_KIND:
        return _OPENINFERENCE_KIND[oi_kind.upper()]
    operation = attrs.get("gen_ai.operation.name")
    if isinstance(operation, str) and operation in _GENAI_OPERATION_TO_KIND:
        return _GENAI_OPERATION_TO_KIND[operation]
    return SpanKind.CUSTOM


def _status(raw: dict[str, Any] | None) -> str:
    if not raw:
        return "unset"
    code = raw.get("code", 0)
    return _STATUS_CODE_TO_STRING.get(int(code), "unset")


def _source_for(attrs: dict[str, Any]) -> str:
    return "openinference" if "openinference.span.kind" in attrs else "otlp"


def map_span(raw_span: dict[str, Any], resource_attrs: dict[str, Any]) -> tuple[Span, str]:
    """Maps one OTLP JSON span object to a canonical `Span`. Returns `(Span, source)` — `source`
    is `"openinference"` when this specific span carries the OpenInference kind marker, else
    `"otlp"` (a payload may legitimately mix both within one trace)."""
    if not isinstance(raw_span, dict):
        raise OtlpMappingError("span must be a JSON object")
    span_id = raw_span.get("spanId") or raw_span.get("span_id")
    if not span_id:
        raise OtlpMappingError("span is missing spanId")

    attrs = _attrs_to_dict(raw_span.get("attributes", []))
    parent_id = raw_span.get("parentSpanId") or raw_span.get("parent_span_id") or None
    span = Span(
        span_id=SpanId(str(span_id)),
        parent_span_id=SpanId(str(parent_id)) if parent_id else None,
        kind=_span_kind(attrs),
        name=str(raw_span.get("name", "")),
        start_time=_nanos_to_datetime(raw_span.get("startTimeUnixNano")),
        end_time=_nanos_to_datetime(raw_span.get("endTimeUnixNano")),
        status=_status(raw_span.get("status")),
        attributes={**resource_attrs, **attrs},
    )
    return span, _source_for(attrs)


def validate_payload_size(raw_bytes: bytes, *, max_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES) -> None:
    """Bounds ingestion payload size (§5a/§8) — checked before any parsing is attempted."""
    if len(raw_bytes) > max_bytes:
        raise OtlpMappingError(
            f"OTLP payload of {len(raw_bytes)} byte(s) exceeds max_bytes={max_bytes}"
        )


def map_otlp_traces(
    payload: dict[str, Any],
    *,
    project_id: str = "production",
    max_spans_per_trace: int = DEFAULT_MAX_SPANS_PER_TRACE,
) -> list[tuple[Trace, str]]:
    """Maps an OTLP JSON `ExportTraceServiceRequest` body into canonical `Trace` objects — one per
    distinct `traceId`, parent-child span nesting preserved via `parent_span_id`. A payload's
    spans may mix `gen_ai.*` and OpenInference instrumentation freely; each resulting `Trace` is
    tagged `"openinference"` if *any* of its spans carried the OpenInference marker, else
    `"otlp"`.

    Fails closed (`OtlpMappingError`) on a structurally invalid payload (not the documented shape,
    or a span missing `traceId`/`spanId`) and bounds spans-per-trace so one malformed/hostile trace
    cannot exhaust memory. Never executes or imports anything from the payload — every value is
    read as inert JSON data.
    """
    if not isinstance(payload, dict):
        raise OtlpMappingError("OTLP payload must be a JSON object")
    resource_spans = payload.get("resourceSpans")
    if not isinstance(resource_spans, list):
        raise OtlpMappingError("payload must have a 'resourceSpans' array")

    spans_by_trace: dict[str, list[Span]] = {}
    sources_by_trace: dict[str, set[str]] = {}

    for resource_span in resource_spans:
        if not isinstance(resource_span, dict):
            raise OtlpMappingError("each resourceSpans entry must be a JSON object")
        resource_attrs = _attrs_to_dict(resource_span.get("resource", {}).get("attributes", []))
        for scope_span in resource_span.get("scopeSpans", []):
            for raw_span in scope_span.get("spans", []):
                trace_id = raw_span.get("traceId") or raw_span.get("trace_id")
                if not trace_id:
                    raise OtlpMappingError("span is missing traceId")
                trace_id = str(trace_id)
                span, source = map_span(raw_span, resource_attrs)
                bucket = spans_by_trace.setdefault(trace_id, [])
                bucket.append(span)
                if len(bucket) > max_spans_per_trace:
                    raise OtlpMappingError(
                        f"trace {trace_id!r} exceeds max_spans_per_trace={max_spans_per_trace}"
                    )
                sources_by_trace.setdefault(trace_id, set()).add(source)

    traces: list[tuple[Trace, str]] = []
    for trace_id, spans in spans_by_trace.items():
        spans_sorted = sorted(spans, key=lambda s: s.start_time)
        root = next((s for s in spans_sorted if s.parent_span_id is None), spans_sorted[0])
        model = root.attributes.get("gen_ai.response.model") or root.attributes.get(
            "llm.model_name"
        )
        trace = Trace(
            trace_id=TraceId(trace_id),
            project_id=ProjectId(project_id),
            target_version_id=ApplicationVersionId(str(model) if model else "unknown"),
            case_id=CaseId(f"prod_{trace_id[:16]}"),
            start_time=min(s.start_time for s in spans_sorted),
            end_time=max(s.end_time for s in spans_sorted),
            status="error" if any(s.status == "error" for s in spans_sorted) else "ok",
            spans=spans_sorted,
        )
        source = "openinference" if "openinference" in sources_by_trace[trace_id] else "otlp"
        traces.append((trace, source))
    return traces


__all__ = [
    "DEFAULT_MAX_PAYLOAD_BYTES",
    "DEFAULT_MAX_SPANS_PER_TRACE",
    "OtlpMappingError",
    "map_span",
    "map_otlp_traces",
    "validate_payload_size",
]
