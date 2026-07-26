"""Unit tests for the callable and HTTP target adapters (Phase 1)."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from auditlm_core.schemas.enums import EvaluationStatus
from auditlm_core.schemas.execution import RunContext
from auditlm_core.schemas.ids import EvaluationSuiteId, RunId
from auditlm_core.targets.callable_target import CallableTarget
from auditlm_core.targets.http_target import HTTPTarget
from tests.unit.factories import make_test_case

CONTEXT = RunContext(
    run_id=RunId("run_1"),
    suite_id=EvaluationSuiteId("suite_1"),
    case_id=make_test_case().id,
    timeout_seconds=5.0,
)

_RealClient = httpx.Client


def _patch_client(
    monkeypatch: pytest.MonkeyPatch, handler: Callable[[httpx.Request], httpx.Response]
) -> None:
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: _RealClient(transport=httpx.MockTransport(handler))
    )


class TestCallableTarget:
    def test_success_wraps_dict_output(self) -> None:
        target = CallableTarget(lambda inp: {"answer": inp["question"]})
        case = make_test_case()
        result = target.invoke(case, CONTEXT)
        assert result.status == EvaluationStatus.SUCCESS
        assert result.output == {"answer": case.input["question"]}
        assert result.latency_ms is not None

    def test_exception_becomes_error_status(self) -> None:
        def _raises(_: dict[str, object]) -> dict[str, object]:
            raise RuntimeError("boom")

        target = CallableTarget(_raises)
        result = target.invoke(make_test_case(), CONTEXT)
        assert result.status == EvaluationStatus.ERROR
        assert result.error_message == "boom"
        assert result.output == {}

    def test_non_dict_return_becomes_error_status(self) -> None:
        target = CallableTarget(lambda inp: "not a dict")  # type: ignore[arg-type, return-value]
        result = target.invoke(make_test_case(), CONTEXT)
        assert result.status == EvaluationStatus.ERROR
        assert "dict" in (result.error_message or "")


class TestHTTPTarget:
    def test_success_returns_json_object(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"answer": "hi"})

        _patch_client(monkeypatch, handler)
        target = HTTPTarget("https://example.invalid/chat")
        result = target.invoke(make_test_case(), CONTEXT)
        assert result.status == EvaluationStatus.SUCCESS
        assert result.output == {"answer": "hi"}

    def test_timeout_becomes_error_status(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.TimeoutException("timed out")

        _patch_client(monkeypatch, handler)
        target = HTTPTarget("https://example.invalid/chat", timeout_seconds=1.0)
        result = target.invoke(make_test_case(), CONTEXT)
        assert result.status == EvaluationStatus.ERROR
        assert "timeout" in (result.error_message or "").lower()

    def test_http_error_status_becomes_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(500, json={"detail": "server error"})

        _patch_client(monkeypatch, handler)
        target = HTTPTarget("https://example.invalid/chat")
        result = target.invoke(make_test_case(), CONTEXT)
        assert result.status == EvaluationStatus.ERROR
        assert "500" in (result.error_message or "")

    def test_non_json_body_becomes_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="not json")

        _patch_client(monkeypatch, handler)
        target = HTTPTarget("https://example.invalid/chat")
        result = target.invoke(make_test_case(), CONTEXT)
        assert result.status == EvaluationStatus.ERROR

    def test_non_object_json_becomes_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=["not", "an", "object"])

        _patch_client(monkeypatch, handler)
        target = HTTPTarget("https://example.invalid/chat")
        result = target.invoke(make_test_case(), CONTEXT)
        assert result.status == EvaluationStatus.ERROR
        assert "object" in (result.error_message or "")

    def test_oversized_response_becomes_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"answer": "x" * 100})

        _patch_client(monkeypatch, handler)
        target = HTTPTarget("https://example.invalid/chat", max_response_bytes=10)
        result = target.invoke(make_test_case(), CONTEXT)
        assert result.status == EvaluationStatus.ERROR
        assert "exceeds" in (result.error_message or "")

    def test_request_body_wraps_case_input(self, monkeypatch: pytest.MonkeyPatch) -> None:
        captured: dict[str, object] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["body"] = json.loads(request.content)
            return httpx.Response(200, json={"answer": "ok"})

        _patch_client(monkeypatch, handler)
        case = make_test_case()
        target = HTTPTarget("https://example.invalid/chat")
        target.invoke(case, CONTEXT)
        assert captured["body"] == {"input": case.input}
