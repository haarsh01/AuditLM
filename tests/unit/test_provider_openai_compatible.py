"""Unit tests for OpenAICompatibleProvider (Phase 2 remainder §5a); all calls via MockTransport."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from auditlm_core.providers.errors import ProviderAuthError, ProviderCallError, ProviderTimeoutError
from auditlm_core.schemas.provider import ModelRequest
from auditlm_provider_openai_compatible import OpenAICompatibleProvider


def _client_with_handler(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def _chat_completion(
    content: str,
    *,
    model: str = "gpt-4o-mini",
    prompt_tokens: int = 30,
    completion_tokens: int = 12,
) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "chatcmpl-1",
            "object": "chat.completion",
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens},
        },
    )


class TestOpenAICompatibleProviderAuth:
    def test_missing_api_key_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        with pytest.raises(ProviderAuthError):
            OpenAICompatibleProvider()

    def test_explicit_api_key_used(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        provider = OpenAICompatibleProvider(api_key="explicit-key")
        assert provider.name == "openai_compatible"

    def test_custom_api_key_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("MY_CUSTOM_KEY", "value")
        provider = OpenAICompatibleProvider(api_key_env="MY_CUSTOM_KEY")
        assert provider.name == "openai_compatible"


class TestOpenAICompatibleProviderComplete:
    def test_structured_json_mode_parsed(self) -> None:
        structured = {"criteria": [{"id": "accuracy", "score": 0.9}], "overall_score": 0.9}
        client = _client_with_handler(lambda request: _chat_completion(json.dumps(structured)))
        provider = OpenAICompatibleProvider(api_key="test-key", http_client=client)
        response = provider.complete(
            ModelRequest(
                model="gpt-4o-mini", prompt="grade this", response_schema={"type": "object"}
            )
        )
        assert response.structured == structured
        assert response.usage.input_tokens == 30
        assert response.usage.output_tokens == 12
        assert response.usage.cost_usd is not None
        assert response.stop_reason == "stop"
        assert response.model == "gpt-4o-mini"

    def test_free_text_response_without_schema(self) -> None:
        client = _client_with_handler(lambda request: _chat_completion("hello there"))
        provider = OpenAICompatibleProvider(api_key="test-key", http_client=client)
        response = provider.complete(ModelRequest(model="gpt-4o-mini", prompt="hi"))
        assert response.content == "hello there"
        assert response.structured is None

    def test_schema_instruction_embedded_in_system_message(self) -> None:
        captured: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["body"] = json.loads(request.content)
            return _chat_completion(json.dumps({"criteria": [], "overall_score": 0.5}))

        provider = OpenAICompatibleProvider(
            api_key="test-key", http_client=_client_with_handler(handler)
        )
        provider.complete(
            ModelRequest(model="gpt-4o-mini", prompt="grade", response_schema={"type": "object"})
        )
        messages = captured["body"]["messages"]
        assert messages[0]["role"] == "system"
        assert "schema" in messages[0]["content"].lower()
        assert captured["body"]["response_format"] == {"type": "json_object"}

    def test_invalid_structured_json_raises(self) -> None:
        client = _client_with_handler(lambda request: _chat_completion("not json"))
        provider = OpenAICompatibleProvider(api_key="test-key", http_client=client)
        with pytest.raises(ProviderCallError):
            provider.complete(
                ModelRequest(
                    model="gpt-4o-mini", prompt="grade", response_schema={"type": "object"}
                )
            )

    def test_non_object_structured_json_raises(self) -> None:
        client = _client_with_handler(lambda request: _chat_completion(json.dumps(["a", "b"])))
        provider = OpenAICompatibleProvider(api_key="test-key", http_client=client)
        with pytest.raises(ProviderCallError):
            provider.complete(
                ModelRequest(
                    model="gpt-4o-mini", prompt="grade", response_schema={"type": "object"}
                )
            )

    def test_timeout_raises_provider_timeout_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.TimeoutException("timed out")

        provider = OpenAICompatibleProvider(
            api_key="test-key", http_client=_client_with_handler(handler), max_retries=0
        )
        with pytest.raises(ProviderTimeoutError):
            provider.complete(ModelRequest(model="gpt-4o-mini", prompt="hi"))

    def test_401_raises_provider_auth_error(self) -> None:
        client = _client_with_handler(
            lambda request: httpx.Response(401, json={"error": "bad key"})
        )
        provider = OpenAICompatibleProvider(api_key="test-key", http_client=client, max_retries=0)
        with pytest.raises(ProviderAuthError):
            provider.complete(ModelRequest(model="gpt-4o-mini", prompt="hi"))

    def test_429_retries_then_raises_provider_call_error(self) -> None:
        calls = {"count": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls["count"] += 1
            return httpx.Response(429, json={"error": "rate limited"})

        provider = OpenAICompatibleProvider(
            api_key="test-key", http_client=_client_with_handler(handler), max_retries=2
        )
        with pytest.raises(ProviderCallError):
            provider.complete(ModelRequest(model="gpt-4o-mini", prompt="hi"))
        assert calls["count"] == 3

    def test_429_then_success_recovers(self) -> None:
        calls = {"count": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls["count"] += 1
            if calls["count"] == 1:
                return httpx.Response(429, json={"error": "rate limited"})
            return _chat_completion("recovered")

        provider = OpenAICompatibleProvider(
            api_key="test-key", http_client=_client_with_handler(handler), max_retries=2
        )
        response = provider.complete(ModelRequest(model="gpt-4o-mini", prompt="hi"))
        assert response.content == "recovered"
        assert calls["count"] == 2

    def test_400_does_not_retry(self) -> None:
        calls = {"count": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls["count"] += 1
            return httpx.Response(400, json={"error": "bad request"})

        provider = OpenAICompatibleProvider(
            api_key="test-key", http_client=_client_with_handler(handler), max_retries=2
        )
        with pytest.raises(ProviderCallError):
            provider.complete(ModelRequest(model="gpt-4o-mini", prompt="hi"))
        assert calls["count"] == 1

    def test_unknown_model_cost_is_none(self) -> None:
        client = _client_with_handler(
            lambda request: _chat_completion("hi", model="some-future-model")
        )
        provider = OpenAICompatibleProvider(api_key="test-key", http_client=client)
        response = provider.complete(ModelRequest(model="some-future-model", prompt="hi"))
        assert response.usage.cost_usd is None

    def test_custom_base_url_used(self) -> None:
        captured: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            return _chat_completion("hi")

        provider = OpenAICompatibleProvider(
            base_url="https://my-endpoint.example/v1",
            api_key="test-key",
            http_client=_client_with_handler(handler),
        )
        provider.complete(ModelRequest(model="local-model", prompt="hi"))
        assert captured["url"] == "https://my-endpoint.example/v1/chat/completions"
