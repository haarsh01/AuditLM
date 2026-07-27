"""Provider-neutral model-call contracts (blueprint §13.6, ADR 0007).

``auditlm-core`` depends on no model-provider SDK (ADR 0007) — these types are the seam every
concrete provider package (``auditlm-provider-anthropic``, later an OpenAI-compatible package)
implements against. ``ModelProvider`` is a synchronous Protocol, matching the synchronous
``TargetAdapter``/``Evaluator`` Protocols in ``execution.py`` rather than the blueprint's async
sketch (same Phase 1 rationale: a thin synchronous engine for now).
"""

from __future__ import annotations

from typing import Any, Protocol

from pydantic import Field

from auditlm_core.schemas.base import AuditLMModel


class TokenUsage(AuditLMModel):
    input_tokens: int
    output_tokens: int
    cost_usd: float | None = None


class ModelRequest(AuditLMModel):
    """A single, stateless completion request.

    ``prompt`` is the full user-turn text; providers own how they map it onto their wire format.
    ``response_schema``, when set, asks the provider for structured output matching that JSON
    schema (e.g. via tool-use) rather than free text.
    """

    model: str
    prompt: str
    system: str | None = None
    response_schema: dict[str, Any] | None = None
    temperature: float = 0.0
    max_tokens: int = 1024
    timeout_seconds: float = 30.0
    metadata: dict[str, Any] = Field(default_factory=dict)


class ModelResponse(AuditLMModel):
    content: str
    structured: dict[str, Any] | None = None
    usage: TokenUsage
    model: str
    stop_reason: str | None = None
    latency_ms: float | None = None


class ModelProvider(Protocol):
    """Vendor-neutral synchronous model-call interface (ADR 0007)."""

    name: str

    def complete(self, request: ModelRequest) -> ModelResponse: ...


__all__ = ["TokenUsage", "ModelRequest", "ModelResponse", "ModelProvider"]
