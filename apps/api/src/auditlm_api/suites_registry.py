"""Allowlisted suites a service-mode run may execute (ADR 0013 §7): no arbitrary code execution —
only a pre-registered dataset+evaluator combination ever runs. The target (an HTTP endpoint) is the
only request-controlled input, and it goes through SSRF validation (``ssrf.py``) before use. Adding
a suite here is an operator/deploy-time action, never something a request body can do.
"""

from __future__ import annotations

from dataclasses import dataclass

from auditlm_monitor.online_eval import (
    DEFAULT_ONLINE_EVAL_EVALUATOR_CONFIG,
    DEFAULT_ONLINE_EVAL_EVALUATOR_ID,
)


@dataclass(frozen=True)
class RegisteredEvaluator:
    id: str
    config: dict[str, object]


@dataclass(frozen=True)
class RegisteredSuite:
    key: str
    dataset_path: str
    evaluators: tuple[RegisteredEvaluator, ...]
    project_id: str = "demo"
    timeout_seconds: float = 30.0
    max_cost_usd: float | None = None


SUITE_REGISTRY: dict[str, RegisteredSuite] = {
    "support-bot-http": RegisteredSuite(
        key="support-bot-http",
        dataset_path="evals/golden/sample_qa.jsonl",
        evaluators=(RegisteredEvaluator(id="exact_match", config={"field": "answer"}),),
        project_id="demo",
        timeout_seconds=10.0,
    ),
}

# Phase 8 (ADR 0016): the evaluator(s) the monitor cycle runs against sampled production traces
# (§5b) — defined once in auditlm_monitor (shared with the CLI's offline `auditlm monitor`
# command, ADR 0002) and wrapped here in this registry's own RegisteredEvaluator shape.
ONLINE_EVAL_EVALUATORS: tuple[RegisteredEvaluator, ...] = (
    RegisteredEvaluator(
        id=DEFAULT_ONLINE_EVAL_EVALUATOR_ID, config=DEFAULT_ONLINE_EVAL_EVALUATOR_CONFIG
    ),
)


class UnknownSuiteError(ValueError):
    """Raised when a request names a suite key that isn't in ``SUITE_REGISTRY``."""


def get_registered_suite(key: str) -> RegisteredSuite:
    try:
        return SUITE_REGISTRY[key]
    except KeyError as exc:
        raise UnknownSuiteError(f"suite {key!r} is not registered") from exc


__all__ = [
    "RegisteredEvaluator",
    "RegisteredSuite",
    "SUITE_REGISTRY",
    "ONLINE_EVAL_EVALUATORS",
    "UnknownSuiteError",
    "get_registered_suite",
]
