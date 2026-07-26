"""HTTP JSON target adapter (blueprint §12.2, "HTTP/JSON").

POSTs ``case.input`` as a JSON body to a configured endpoint and expects a JSON object back.
Bounded per the engineering rules (CLAUDE.md §9): a hard request timeout, no retries (retries are
the caller's concern via evaluator/suite-level repetition, not this adapter's), and a capped
response body size to avoid unbounded memory use from a misbehaving or malicious endpoint. Never
logs headers or payload content — errors carry only the exception message and HTTP status.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

from auditlm_core.schemas.entities import TestCase
from auditlm_core.schemas.enums import EvaluationStatus
from auditlm_core.schemas.execution import RunContext, TargetResult

DEFAULT_MAX_RESPONSE_BYTES = 10 * 1024 * 1024


class HTTPTarget:
    """Adapts an HTTP/JSON endpoint to the ``TargetAdapter`` protocol.

    Sends ``POST {endpoint} {"input": case.input}`` and expects a JSON object response, used
    verbatim as ``TargetResult.output``.
    """

    def __init__(
        self,
        endpoint: str,
        *,
        headers: dict[str, str] | None = None,
        timeout_seconds: float = 30.0,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
        name: str = "http-target",
    ) -> None:
        self.endpoint = endpoint
        self.headers = headers or {}
        self.timeout_seconds = timeout_seconds
        self.max_response_bytes = max_response_bytes
        self.name = name

    def invoke(self, case: TestCase, context: RunContext) -> TargetResult:
        timeout = min(self.timeout_seconds, context.timeout_seconds)
        start = time.monotonic()
        try:
            with httpx.Client(timeout=timeout) as client:
                response = client.post(
                    self.endpoint,
                    json={"input": case.input},
                    headers=self.headers,
                )
        except httpx.TimeoutException:
            return TargetResult(
                case_id=case.id,
                status=EvaluationStatus.ERROR,
                output={},
                error_message=f"HTTP request exceeded {timeout}s timeout",
                latency_ms=(time.monotonic() - start) * 1000,
            )
        except httpx.HTTPError as exc:
            return TargetResult(
                case_id=case.id,
                status=EvaluationStatus.ERROR,
                output={},
                error_message=f"HTTP request failed: {exc}",
                latency_ms=(time.monotonic() - start) * 1000,
            )
        latency_ms = (time.monotonic() - start) * 1000

        if len(response.content) > self.max_response_bytes:
            return TargetResult(
                case_id=case.id,
                status=EvaluationStatus.ERROR,
                output={},
                error_message=(
                    f"Response body of {len(response.content)} bytes exceeds "
                    f"{self.max_response_bytes} byte limit"
                ),
                latency_ms=latency_ms,
            )

        if response.status_code >= 400:
            return TargetResult(
                case_id=case.id,
                status=EvaluationStatus.ERROR,
                output={},
                error_message=f"HTTP {response.status_code}",
                latency_ms=latency_ms,
            )

        try:
            payload: Any = response.json()
        except ValueError:
            return TargetResult(
                case_id=case.id,
                status=EvaluationStatus.ERROR,
                output={},
                error_message="Response body was not valid JSON",
                latency_ms=latency_ms,
            )

        if not isinstance(payload, dict):
            return TargetResult(
                case_id=case.id,
                status=EvaluationStatus.ERROR,
                output={},
                error_message=f"Response JSON must be an object, got {type(payload).__name__}",
                latency_ms=latency_ms,
            )

        return TargetResult(
            case_id=case.id,
            status=EvaluationStatus.SUCCESS,
            output=payload,
            latency_ms=latency_ms,
        )


__all__ = ["HTTPTarget", "DEFAULT_MAX_RESPONSE_BYTES"]
