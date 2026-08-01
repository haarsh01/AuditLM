"""AuditLM OTLP `gen_ai.*` ingestion mapper (Phase 8, ADR 0016)."""

from __future__ import annotations

from auditlm_otel.mapper import (
    DEFAULT_MAX_PAYLOAD_BYTES,
    DEFAULT_MAX_SPANS_PER_TRACE,
    OtlpMappingError,
    map_otlp_traces,
    map_span,
    validate_payload_size,
)

__all__ = [
    "DEFAULT_MAX_PAYLOAD_BYTES",
    "DEFAULT_MAX_SPANS_PER_TRACE",
    "OtlpMappingError",
    "map_otlp_traces",
    "map_span",
    "validate_payload_size",
]
