"""Python-callable target adapter (blueprint §12.2, "Python callable").

Wraps a plain ``fn(input: dict) -> dict`` function. No HTTP, no network, no provider SDK — the
caller owns the safety of the function it supplies; this adapter adds no eval/exec/dynamic import
of its own, it only calls the function object it was given.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from auditlm_core.schemas.entities import TestCase
from auditlm_core.schemas.enums import EvaluationStatus
from auditlm_core.schemas.execution import RunContext, TargetResult

TargetFn = Callable[[dict[str, Any]], dict[str, Any]]


class CallableTarget:
    """Adapts a plain Python function to the ``TargetAdapter`` protocol."""

    def __init__(self, fn: TargetFn, *, name: str = "callable-target") -> None:
        self._fn = fn
        self.name = name

    def invoke(self, case: TestCase, context: RunContext) -> TargetResult:
        del context  # unused by this adapter; part of the TargetAdapter protocol signature
        start = time.monotonic()
        try:
            output = self._fn(case.input)
        except Exception as exc:  # noqa: BLE001 - the wrapped function is arbitrary user code
            return TargetResult(
                case_id=case.id,
                status=EvaluationStatus.ERROR,
                output={},
                error_message=str(exc),
                latency_ms=(time.monotonic() - start) * 1000,
            )
        latency_ms = (time.monotonic() - start) * 1000
        if not isinstance(output, dict):
            return TargetResult(
                case_id=case.id,
                status=EvaluationStatus.ERROR,
                output={},
                error_message=f"Target function must return a dict, got {type(output).__name__}",
                latency_ms=latency_ms,
            )
        return TargetResult(
            case_id=case.id,
            status=EvaluationStatus.SUCCESS,
            output=output,
            latency_ms=latency_ms,
        )
