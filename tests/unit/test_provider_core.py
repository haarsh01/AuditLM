"""Unit tests for provider-neutral schemas, the response cache, and FakeProvider (Phase 2 §5a)."""

from __future__ import annotations

from pathlib import Path

from auditlm_core.providers.cache import ResponseCache
from auditlm_core.providers.fake import FakeProvider
from auditlm_core.schemas.provider import ModelRequest, ModelResponse, TokenUsage


class TestModelSchemas:
    def test_model_request_defaults(self) -> None:
        req = ModelRequest(model="claude-sonnet-5", prompt="hello")
        assert req.temperature == 0.0
        assert req.response_schema is None
        assert req.system is None

    def test_model_response_roundtrip(self) -> None:
        resp = ModelResponse(
            content="ok",
            structured={"criteria": []},
            usage=TokenUsage(input_tokens=10, output_tokens=5, cost_usd=0.001),
            model="claude-sonnet-5",
            stop_reason="end_turn",
            latency_ms=12.5,
        )
        restored = ModelResponse.model_validate(resp.model_dump(mode="json"))
        assert restored == resp


class TestResponseCache:
    def _response(self, content: str = "raw text") -> ModelResponse:
        return ModelResponse(
            content=content,
            structured={"criteria": [{"id": "a", "score": 0.9}]},
            usage=TokenUsage(input_tokens=1, output_tokens=2, cost_usd=0.0),
            model="claude-sonnet-5",
            stop_reason="end_turn",
        )

    def test_make_key_deterministic(self) -> None:
        def key() -> str:
            return ResponseCache.make_key(
                provider="anthropic",
                model="claude-sonnet-5",
                prompt="grade this",
                rubric_version="1.0.0",
                temperature=0.0,
                sample_index=0,
            )

        assert key() == key()

    def test_make_key_changes_with_prompt(self) -> None:
        def key(prompt: str) -> str:
            return ResponseCache.make_key(
                provider="anthropic",
                model="claude-sonnet-5",
                prompt=prompt,
                rubric_version="1.0.0",
                temperature=0.0,
                sample_index=0,
            )

        assert key("a") != key("b")

    def test_miss_then_hit(self, tmp_path: Path) -> None:
        cache = ResponseCache(tmp_path / "cache.json")
        key = "some-key"
        assert cache.get(key) is None
        response = self._response()
        cache.put(key, response)
        cached = cache.get(key)
        assert cached is not None
        assert cached.structured == response.structured

    def test_content_omitted_by_default(self, tmp_path: Path) -> None:
        cache = ResponseCache(tmp_path / "cache.json")
        cache.put("key", self._response("sensitive candidate answer text"))
        assert "sensitive candidate answer text" not in (tmp_path / "cache.json").read_text()
        cached = cache.get("key")
        assert cached is not None
        assert cached.content == ""

    def test_content_capture_opt_in_preserves_content(self, tmp_path: Path) -> None:
        cache = ResponseCache(tmp_path / "cache.json", content_capture=True)
        cache.put("key", self._response("preserved text"))
        cached = cache.get("key")
        assert cached is not None
        assert cached.content == "preserved text"

    def test_corrupt_cache_file_treated_as_empty(self, tmp_path: Path) -> None:
        path = tmp_path / "cache.json"
        path.write_text("not json")
        cache = ResponseCache(path)
        assert cache.get("anything") is None


class TestFakeProvider:
    def test_scores_every_advertised_criterion(self) -> None:
        provider = FakeProvider(base_score=0.8, noise=0.0)
        prompt = "- id=accuracy: is it correct\n- id=tone: is it polite\n"
        request = ModelRequest(model="claude-sonnet-5", prompt=prompt, response_schema={})
        response = provider.complete(request)
        assert response.structured is not None
        ids = [c["id"] for c in response.structured["criteria"]]
        assert ids == ["accuracy", "tone"]
        assert all(c["score"] == 0.8 for c in response.structured["criteria"])

    def test_deterministic_for_same_prompt_and_seed(self) -> None:
        provider = FakeProvider(base_score=0.7, noise=0.3, seed="fixed")
        request = ModelRequest(model="m", prompt="- id=a: x\n")
        first = provider.complete(request)
        second = provider.complete(request)
        assert first.structured == second.structured

    def test_varies_with_prompt(self) -> None:
        provider = FakeProvider(base_score=0.7, noise=0.3, seed="fixed")
        r1 = provider.complete(ModelRequest(model="m", prompt="- id=a: x\n"))
        r2 = provider.complete(ModelRequest(model="m", prompt="- id=a: y\n"))
        assert r1.structured != r2.structured

    def test_no_criteria_yields_empty_result(self) -> None:
        provider = FakeProvider()
        response = provider.complete(ModelRequest(model="m", prompt="no criteria lines here"))
        assert response.structured == {
            "criteria": [],
            "overall_score": 0.0,
            "requires_human_review": False,
        }

    def test_usage_and_cost_are_free(self) -> None:
        provider = FakeProvider()
        response = provider.complete(ModelRequest(model="m", prompt="- id=a: x\n"))
        assert response.usage.cost_usd == 0.0
