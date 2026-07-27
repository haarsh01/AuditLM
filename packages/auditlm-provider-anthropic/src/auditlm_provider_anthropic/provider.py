"""Anthropic ``ModelProvider`` adapter (blueprint §13.6, ADR 0007, Phase 2 §5b).

Structured output uses tool-use with a single forced tool (blueprint §9.6 judge output schema) —
the Messages API has no bare "JSON mode", so a forced tool call is the standard way to get
schema-conforming structured output. Every SDK exception this adapter can raise is caught and
re-raised as one of ``auditlm_core.providers.errors``' vendor-neutral types, so callers (the judge,
in ``auditlm-evaluators``) never import or catch ``anthropic.*`` exception types directly.
"""

from __future__ import annotations

import os
import time
from typing import Any

import anthropic
import httpx

from auditlm_core.providers.errors import ProviderAuthError, ProviderCallError, ProviderTimeoutError
from auditlm_core.schemas.provider import ModelRequest, ModelResponse, TokenUsage
from auditlm_provider_anthropic.pricing import estimate_cost_usd

_TOOL_NAME = "submit_verdict"


class AnthropicProvider:
    """Synchronous ``ModelProvider`` backed by the official ``anthropic`` SDK.

    ``http_client`` exists solely so tests can inject an ``httpx.MockTransport``-backed client —
    production callers should never set it.
    """

    name = "anthropic"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        max_tokens: int = 1024,
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        http_client: httpx.Client | None = None,
    ) -> None:
        key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise ProviderAuthError(
                "ANTHROPIC_API_KEY is not set and no api_key was provided to AnthropicProvider"
            )
        self._default_max_tokens = max_tokens
        self._client = anthropic.Anthropic(
            api_key=key,
            timeout=timeout_seconds,
            max_retries=max_retries,
            http_client=http_client,
        )

    def complete(self, request: ModelRequest) -> ModelResponse:
        start = time.monotonic()
        kwargs: dict[str, Any] = {
            "model": request.model,
            "max_tokens": request.max_tokens or self._default_max_tokens,
            "temperature": request.temperature,
            "messages": [{"role": "user", "content": request.prompt}],
            "timeout": request.timeout_seconds,
        }
        if request.system:
            kwargs["system"] = request.system
        if request.response_schema is not None:
            kwargs["tools"] = [
                {
                    "name": _TOOL_NAME,
                    "description": "Submit the structured judge verdict.",
                    "input_schema": request.response_schema,
                }
            ]
            kwargs["tool_choice"] = {"type": "tool", "name": _TOOL_NAME}

        try:
            message = self._client.messages.create(**kwargs)
        except anthropic.APITimeoutError as exc:
            raise ProviderTimeoutError(f"Anthropic request timed out: {exc}") from exc
        except anthropic.AuthenticationError as exc:
            raise ProviderAuthError(f"Anthropic authentication failed: {exc}") from exc
        except anthropic.APIError as exc:
            raise ProviderCallError(f"Anthropic API call failed: {exc}") from exc

        latency_ms = (time.monotonic() - start) * 1000
        structured, content = _extract_content(
            message, expect_tool=request.response_schema is not None
        )
        usage = TokenUsage(
            input_tokens=message.usage.input_tokens,
            output_tokens=message.usage.output_tokens,
            cost_usd=estimate_cost_usd(
                message.model,
                input_tokens=message.usage.input_tokens,
                output_tokens=message.usage.output_tokens,
            ),
        )
        return ModelResponse(
            content=content,
            structured=structured,
            usage=usage,
            model=message.model,
            stop_reason=message.stop_reason,
            latency_ms=latency_ms,
        )


def _extract_content(message: Any, *, expect_tool: bool) -> tuple[dict[str, Any] | None, str]:
    structured: dict[str, Any] | None = None
    text_parts: list[str] = []
    for block in message.content:
        if block.type == "tool_use" and block.name == _TOOL_NAME:
            structured = dict(block.input)
        elif block.type == "text":
            text_parts.append(block.text)
    if expect_tool and structured is None:
        raise ProviderCallError(
            "Anthropic response did not include the requested structured tool call"
        )
    return structured, "\n".join(text_parts)


__all__ = ["AnthropicProvider"]
