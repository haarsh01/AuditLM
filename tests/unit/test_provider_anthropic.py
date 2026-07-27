"""Unit tests for AnthropicProvider (Phase 2 §5b). All calls go via httpx.MockTransport."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
import pytest

from auditlm_core.providers.errors import ProviderAuthError, ProviderCallError, ProviderTimeoutError
from auditlm_core.schemas.provider import ModelRequest
from auditlm_provider_anthropic import AnthropicProvider


def _client_with_handler(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def _tool_use_response(
    structured: dict[str, Any], *, input_tokens: int = 42, output_tokens: int = 17
) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": "claude-sonnet-5",
            "content": [
                {
                    "type": "tool_use",
                    "id": "toolu_1",
                    "name": "submit_verdict",
                    "input": structured,
                }
            ],
            "stop_reason": "tool_use",
            "stop_sequence": None,
            "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
        },
    )


class TestAnthropicProviderAuth:
    def test_missing_api_key_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        with pytest.raises(ProviderAuthError):
            AnthropicProvider()

    def test_explicit_api_key_used_over_missing_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        provider = AnthropicProvider(api_key="explicit-key")
        assert provider.name == "anthropic"


class TestAnthropicProviderComplete:
    def test_structured_tool_use_parsed(self) -> None:
        structured = {
            "criteria": [{"id": "accuracy", "verdict": "pass", "score": 0.9, "rationale": "ok"}],
            "overall_score": 0.9,
        }
        client = _client_with_handler(lambda request: _tool_use_response(structured))
        provider = AnthropicProvider(api_key="test-key", http_client=client)
        response = provider.complete(
            ModelRequest(
                model="claude-sonnet-5", prompt="grade this", response_schema={"type": "object"}
            )
        )
        assert response.structured == structured
        assert response.usage.input_tokens == 42
        assert response.usage.output_tokens == 17
        assert response.usage.cost_usd is not None
        assert response.stop_reason == "tool_use"
        assert response.model == "claude-sonnet-5"

    def test_free_text_response_without_schema(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "id": "msg_test",
                    "type": "message",
                    "role": "assistant",
                    "model": "claude-sonnet-5",
                    "content": [{"type": "text", "text": "hello there"}],
                    "stop_reason": "end_turn",
                    "stop_sequence": None,
                    "usage": {"input_tokens": 5, "output_tokens": 3},
                },
            )

        provider = AnthropicProvider(api_key="test-key", http_client=_client_with_handler(handler))
        response = provider.complete(ModelRequest(model="claude-sonnet-5", prompt="hi"))
        assert response.content == "hello there"
        assert response.structured is None

    def test_missing_tool_call_when_expected_raises(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "id": "msg_test",
                    "type": "message",
                    "role": "assistant",
                    "model": "claude-sonnet-5",
                    "content": [{"type": "text", "text": "I refuse to use the tool"}],
                    "stop_reason": "end_turn",
                    "stop_sequence": None,
                    "usage": {"input_tokens": 5, "output_tokens": 3},
                },
            )

        provider = AnthropicProvider(api_key="test-key", http_client=_client_with_handler(handler))
        with pytest.raises(ProviderCallError):
            provider.complete(
                ModelRequest(
                    model="claude-sonnet-5", prompt="grade", response_schema={"type": "object"}
                )
            )

    def test_timeout_raises_provider_timeout_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.TimeoutException("timed out")

        provider = AnthropicProvider(
            api_key="test-key", http_client=_client_with_handler(handler), max_retries=0
        )
        with pytest.raises(ProviderTimeoutError):
            provider.complete(ModelRequest(model="claude-sonnet-5", prompt="hi"))

    def test_authentication_error_raises_provider_auth_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                401,
                json={
                    "type": "error",
                    "error": {"type": "authentication_error", "message": "bad key"},
                },
            )

        provider = AnthropicProvider(
            api_key="test-key", http_client=_client_with_handler(handler), max_retries=0
        )
        with pytest.raises(ProviderAuthError):
            provider.complete(ModelRequest(model="claude-sonnet-5", prompt="hi"))

    def test_rate_limit_raises_provider_call_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                429,
                json={
                    "type": "error",
                    "error": {"type": "rate_limit_error", "message": "slow down"},
                },
            )

        provider = AnthropicProvider(
            api_key="test-key", http_client=_client_with_handler(handler), max_retries=0
        )
        with pytest.raises(ProviderCallError):
            provider.complete(ModelRequest(model="claude-sonnet-5", prompt="hi"))

    def test_unknown_model_cost_is_none(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "id": "msg_test",
                    "type": "message",
                    "role": "assistant",
                    "model": "some-future-model",
                    "content": [{"type": "text", "text": "hi"}],
                    "stop_reason": "end_turn",
                    "stop_sequence": None,
                    "usage": {"input_tokens": 5, "output_tokens": 3},
                },
            )

        provider = AnthropicProvider(api_key="test-key", http_client=_client_with_handler(handler))
        response = provider.complete(ModelRequest(model="some-future-model", prompt="hi"))
        assert response.usage.cost_usd is None
