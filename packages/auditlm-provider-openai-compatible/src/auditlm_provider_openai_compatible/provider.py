"""OpenAI-compatible ``ModelProvider`` adapter (blueprint §13.6, ADR 0007, Phase 2 remainder §5a).

Implemented directly against the `/chat/completions` wire format via ``httpx`` — no ``openai`` SDK
dependency, so this provider works against OpenAI itself and any compatible endpoint (self-hosted,
proxied, etc.) via a configurable ``base_url``. Structured output uses JSON mode
(``response_format: {"type": "json_object"}``), which — unlike Anthropic's forced tool-use —
guarantees valid JSON but not schema conformance, so the requested JSON schema is rendered into
the system message as an explicit instruction; the response is still validated by parsing.

Retries are a simple bounded loop with no backoff delay (kept deliberately simple and fast for
tests; a production deployment wanting real backoff should wrap this provider, not fork it).
"""

from __future__ import annotations

import json
import os
import time
from typing import Any

import httpx

from auditlm_core.providers.errors import ProviderAuthError, ProviderCallError, ProviderTimeoutError
from auditlm_core.schemas.provider import ModelRequest, ModelResponse, TokenUsage
from auditlm_provider_openai_compatible.pricing import estimate_cost_usd

_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


class OpenAICompatibleProvider:
    """Synchronous ``ModelProvider`` backed by ``httpx`` against an OpenAI-compatible API.

    ``http_client`` exists solely so tests can inject an ``httpx.MockTransport``-backed client —
    production callers should never set it.
    """

    name = "openai_compatible"

    def __init__(
        self,
        *,
        base_url: str = "https://api.openai.com/v1",
        api_key: str | None = None,
        api_key_env: str = "OPENAI_API_KEY",
        max_tokens: int = 1024,
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        http_client: httpx.Client | None = None,
    ) -> None:
        key = api_key or os.environ.get(api_key_env)
        if not key:
            raise ProviderAuthError(
                f"{api_key_env} is not set and no api_key was provided to OpenAICompatibleProvider"
            )
        self._key = key
        self._base_url = base_url.rstrip("/")
        self._default_max_tokens = max_tokens
        self._max_retries = max_retries
        self._client = http_client or httpx.Client(timeout=timeout_seconds)

    def complete(self, request: ModelRequest) -> ModelResponse:
        payload = self._build_payload(request)
        headers = {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}
        start = time.monotonic()

        attempt = 0
        while True:
            try:
                response = self._client.post(
                    f"{self._base_url}/chat/completions",
                    json=payload,
                    headers=headers,
                    timeout=request.timeout_seconds,
                )
            except httpx.TimeoutException as exc:
                if attempt < self._max_retries:
                    attempt += 1
                    continue
                raise ProviderTimeoutError(
                    f"OpenAI-compatible request timed out after {attempt + 1} attempt(s): {exc}"
                ) from exc
            except httpx.HTTPError as exc:
                raise ProviderCallError(f"OpenAI-compatible request failed: {exc}") from exc

            if response.status_code in (401, 403):
                raise ProviderAuthError(
                    f"OpenAI-compatible authentication failed (HTTP {response.status_code})"
                )
            if response.status_code in _RETRYABLE_STATUS_CODES and attempt < self._max_retries:
                attempt += 1
                continue
            if response.status_code >= 400:
                raise ProviderCallError(
                    f"OpenAI-compatible API error {response.status_code}: {response.text}"
                )
            break

        latency_ms = (time.monotonic() - start) * 1000
        return self._parse_response(response, request, latency_ms)

    def _build_payload(self, request: ModelRequest) -> dict[str, Any]:
        system = request.system
        if request.response_schema is not None:
            schema_instruction = (
                "Respond with a single JSON object matching this schema, no prose, no markdown "
                f"fences: {json.dumps(request.response_schema)}"
            )
            system = f"{system}\n\n{schema_instruction}" if system else schema_instruction

        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": request.prompt})

        payload: dict[str, Any] = {
            "model": request.model,
            "messages": messages,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens or self._default_max_tokens,
        }
        if request.response_schema is not None:
            payload["response_format"] = {"type": "json_object"}
        return payload

    def _parse_response(
        self, response: httpx.Response, request: ModelRequest, latency_ms: float
    ) -> ModelResponse:
        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderCallError("OpenAI-compatible response body was not valid JSON") from exc

        try:
            choice = data["choices"][0]
            content = choice["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderCallError(
                "OpenAI-compatible response was missing choices[0].message.content"
            ) from exc

        structured: dict[str, Any] | None = None
        if request.response_schema is not None:
            try:
                parsed = json.loads(content)
            except json.JSONDecodeError as exc:
                raise ProviderCallError(
                    "OpenAI-compatible structured response was not valid JSON"
                ) from exc
            if not isinstance(parsed, dict):
                raise ProviderCallError(
                    f"OpenAI-compatible structured response must be an object, "
                    f"got {type(parsed).__name__}"
                )
            structured = parsed

        usage_data = data.get("usage", {})
        model = data.get("model", request.model)
        usage = TokenUsage(
            input_tokens=usage_data.get("prompt_tokens", 0),
            output_tokens=usage_data.get("completion_tokens", 0),
            cost_usd=estimate_cost_usd(
                model,
                input_tokens=usage_data.get("prompt_tokens", 0),
                output_tokens=usage_data.get("completion_tokens", 0),
            ),
        )
        return ModelResponse(
            content=content,
            structured=structured,
            usage=usage,
            model=model,
            stop_reason=choice.get("finish_reason"),
            latency_ms=latency_ms,
        )


__all__ = ["OpenAICompatibleProvider"]
