"""OTLP JSON / OpenInference -> canonical Trace/Span mapping (Phase 8, ADR 0016) — §9 acceptance:
a sample `gen_ai.*` payload maps to a valid `Trace` with parent-child preserved; an OpenInference
variant maps too; oversized/invalid payloads are rejected.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from auditlm_core.schemas.enums import SpanKind
from auditlm_otel.mapper import OtlpMappingError, map_otlp_traces, map_span, validate_payload_size

_SAMPLE_PATH = Path(__file__).resolve().parents[2] / "examples" / "otlp" / "sample_traces.json"


def _load_sample() -> dict[str, object]:
    payload: dict[str, object] = json.loads(_SAMPLE_PATH.read_text())
    return payload


class TestMapSpan:
    def test_genai_attributes_map_to_model_kind(self) -> None:
        raw = {
            "spanId": "s1",
            "name": "chat",
            "startTimeUnixNano": "1767225600000000000",
            "endTimeUnixNano": "1767225601000000000",
            "status": {"code": 1},
            "attributes": [
                {"key": "gen_ai.operation.name", "value": {"stringValue": "chat"}},
                {"key": "gen_ai.usage.input_tokens", "value": {"intValue": "10"}},
            ],
        }
        span, source = map_span(raw, {})
        assert span.kind == SpanKind.MODEL
        assert span.status == "ok"
        assert span.attributes["gen_ai.usage.input_tokens"] == 10
        assert source == "otlp"

    def test_openinference_kind_attribute_takes_precedence(self) -> None:
        raw = {
            "spanId": "s1",
            "name": "retrieve",
            "startTimeUnixNano": "0",
            "endTimeUnixNano": "0",
            "attributes": [
                {"key": "openinference.span.kind", "value": {"stringValue": "RETRIEVER"}},
                {"key": "gen_ai.operation.name", "value": {"stringValue": "chat"}},
            ],
        }
        span, source = map_span(raw, {})
        assert span.kind == SpanKind.RETRIEVAL
        assert source == "openinference"

    def test_unknown_operation_defaults_to_custom(self) -> None:
        raw = {"spanId": "s1", "name": "mystery", "attributes": []}
        span, _ = map_span(raw, {})
        assert span.kind == SpanKind.CUSTOM

    def test_missing_span_id_rejected(self) -> None:
        with pytest.raises(OtlpMappingError):
            map_span({"name": "x"}, {})

    def test_error_status_code_maps_to_error(self) -> None:
        raw = {"spanId": "s1", "name": "x", "status": {"code": 2}, "attributes": []}
        span, _ = map_span(raw, {})
        assert span.status == "error"


class TestMapOtlpTraces:
    def test_sample_payload_maps_with_parent_child_preserved(self) -> None:
        traces = map_otlp_traces(_load_sample())
        assert len(traces) == 2
        by_id = {str(t.trace_id): (t, source) for t, source in traces}

        gen_ai_trace, gen_ai_source = by_id["trace0000000000000000000000000001"]
        assert gen_ai_source == "otlp"
        assert len(gen_ai_trace.spans) == 2
        root = next(s for s in gen_ai_trace.spans if s.parent_span_id is None)
        child = next(s for s in gen_ai_trace.spans if s.parent_span_id is not None)
        assert str(child.parent_span_id) == str(root.span_id)
        assert root.kind == SpanKind.MODEL
        assert child.kind == SpanKind.TOOL
        assert str(gen_ai_trace.target_version_id) == "claude-sonnet-5"
        assert gen_ai_trace.status == "ok"

    def test_openinference_variant_maps_too(self) -> None:
        traces = map_otlp_traces(_load_sample())
        by_id = {str(t.trace_id): (t, source) for t, source in traces}
        oi_trace, oi_source = by_id["trace0000000000000000000000000002"]
        assert oi_source == "openinference"
        assert len(oi_trace.spans) == 3
        kinds = {s.kind for s in oi_trace.spans}
        assert kinds == {SpanKind.CHAIN, SpanKind.RETRIEVAL, SpanKind.MODEL}

    def test_case_id_is_derived_and_stable(self) -> None:
        traces = map_otlp_traces(_load_sample())
        trace, _ = traces[0]
        assert str(trace.case_id).startswith("prod_")

    def test_missing_resource_spans_key_rejected(self) -> None:
        with pytest.raises(OtlpMappingError):
            map_otlp_traces({"not_resource_spans": []})

    def test_non_dict_payload_rejected(self) -> None:
        with pytest.raises(OtlpMappingError):
            map_otlp_traces([])  # type: ignore[arg-type]

    def test_span_missing_trace_id_rejected(self) -> None:
        payload = {
            "resourceSpans": [
                {
                    "resource": {},
                    "scopeSpans": [{"spans": [{"spanId": "s1", "name": "x", "attributes": []}]}],
                }
            ]
        }
        with pytest.raises(OtlpMappingError):
            map_otlp_traces(payload)

    def test_max_spans_per_trace_is_enforced(self) -> None:
        spans = [
            {
                "traceId": "t1",
                "spanId": f"s{i}",
                "name": "x",
                "startTimeUnixNano": "0",
                "endTimeUnixNano": "0",
                "attributes": [],
            }
            for i in range(5)
        ]
        payload = {"resourceSpans": [{"resource": {}, "scopeSpans": [{"spans": spans}]}]}
        with pytest.raises(OtlpMappingError):
            map_otlp_traces(payload, max_spans_per_trace=3)
        # under the bound, the same payload maps fine
        traces = map_otlp_traces(payload, max_spans_per_trace=10)
        assert len(traces[0][0].spans) == 5


class TestValidatePayloadSize:
    def test_within_bound_passes(self) -> None:
        validate_payload_size(b"x" * 100, max_bytes=1000)

    def test_oversized_payload_rejected(self) -> None:
        with pytest.raises(OtlpMappingError):
            validate_payload_size(b"x" * 1001, max_bytes=1000)
