"""Sampled online evaluation over production traces (§5b): reuses the existing reference-free
evaluators + certified judge **unchanged**, via ``run_suite`` — the only new code is (1) a
``ReplayTarget`` that "invokes" a target by returning a trace's already-recorded output rather
than calling a live endpoint (production traffic already happened; grading it must observe what
happened, never re-execute it), and (2) writing the sampled cases out as an ordinary JSONL dataset
file so ``run_suite``'s existing file-based dataset loading needs no change — the same "materialize
an on-disk suite, then call the unmodified run_suite" pattern
``auditlm_redteam.runner._run_regression_suite`` already established for its own accumulating
regression dataset (Phase 7).
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from auditlm_core.runner.config import EvaluatorConfig, LocalSuiteConfig
from auditlm_core.runner.local import run_suite
from auditlm_core.runner.manifest import hash_bytes
from auditlm_core.schemas.entities import EvalRun, TestCase
from auditlm_core.schemas.enums import EvaluationStatus, RiskLevel
from auditlm_core.schemas.execution import Evaluator, RunContext, TargetAdapter, TargetResult
from auditlm_core.schemas.ids import CaseId
from auditlm_core.schemas.monitoring import ProductionTraceRecord
from auditlm_core.schemas.trace import Trace

# Well-known gen_ai/OpenInference attribute keys carrying prompt/completion text, checked on a
# trace's root span only. Shared by apps/api's OTLP ingest endpoint (which stores the extracted
# content via the ArtifactStore, ADR 0013/0016) and the CLI's offline `auditlm monitor` command
# (which has no persistent store and uses the extracted content directly, in-process) — one
# extraction convention, two callers, per ADR 0002's "packages, not apps, own reusable logic."
_INPUT_ATTRIBUTE_KEYS = ("gen_ai.prompt", "input.value")
_OUTPUT_ATTRIBUTE_KEYS = ("gen_ai.completion", "output.value")

# The evaluator online eval runs against sampled production traces (§5b), shared by apps/api's
# scheduled monitor cycle and the CLI's offline `auditlm monitor` command — one definition, two
# callers (ADR 0002: reusable logic lives in a package, not an app). Reference-free by necessity —
# production traffic has no gold `expected` value — `rubric_judge` (unlike `exact_match`) grades
# an output on its own merits. `field="content"` matches the key `extract_captured_content` stores
# captured output text under. `provider: "fake"` is the offline, zero-cost default (the same
# posture every other demo/CI suite in this repo uses); an operator swaps this for a real,
# calibrated judge in a real deployment. `content_transmission_consent=True` is an explicit,
# operator-authored deploy-time config value (ADR 0008), not a request-supplied default.
DEFAULT_ONLINE_EVAL_EVALUATOR_ID = "rubric_judge"
DEFAULT_ONLINE_EVAL_EVALUATOR_CONFIG: dict[str, Any] = {
    "rubric_path": "examples/rubric_support_quality.json",
    "provider": "fake",
    "model": "fake-model",
    "content_transmission_consent": True,
    "field": "content",
}


def extract_captured_content(trace: Trace) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Best-effort extraction from documented attribute-key conventions only — never inferred
    beyond them. Returns ``(None, None)`` when neither trace carries a recognizable value. Content
    capture itself stays an explicit, caller-gated opt-in (ADR 0006/0008) — this function only
    does the extraction; the caller decides whether to call it at all."""
    if not trace.spans:
        return None, None
    root = next((s for s in trace.spans if s.parent_span_id is None), trace.spans[0])
    input_value = next(
        (root.attributes[k] for k in _INPUT_ATTRIBUTE_KEYS if k in root.attributes), None
    )
    output_value = next(
        (root.attributes[k] for k in _OUTPUT_ATTRIBUTE_KEYS if k in root.attributes), None
    )
    input_content = {"content": input_value} if input_value is not None else None
    output_content = {"content": output_value} if output_value is not None else None
    return input_content, output_content


def sample_trace_records(
    records: Sequence[ProductionTraceRecord], *, fraction: float, seed: int
) -> list[ProductionTraceRecord]:
    """Deterministic (given ``seed``), reproducible sampling of a fraction of ``records`` — the
    task's own default "10-20% for judge eval" cost-vs-coverage band (§2). Order in the input is
    preserved in the output (sorted by sampled index), so two callers sampling the same records
    with the same seed always get the same, stably-ordered subset."""
    if not 0.0 < fraction <= 1.0:
        raise ValueError(f"fraction must be in (0, 1], got {fraction}")
    if not records:
        return []
    k = max(1, round(len(records) * fraction))
    k = min(k, len(records))
    rng = random.Random(seed)
    indices = sorted(rng.sample(range(len(records)), k))
    return [records[i] for i in indices]


def build_case_from_record(
    record: ProductionTraceRecord,
    *,
    input_content: dict[str, Any],
    output_content: dict[str, Any],
) -> tuple[TestCase, TargetResult]:
    """Builds the ``(TestCase, TargetResult)`` pair ``run_suite``'s per-case machinery expects,
    from one production trace record's already-resolved content (``input_content``/
    ``output_content`` — resolved from ``record.input_ref``/``output_ref`` by the caller, since
    only the service layer holds the ``ArtifactStore``; see ADR 0013/0016). Empty dicts (content
    capture disabled/unavailable) still produce a valid case — evaluators that need real content
    will then correctly grade "nothing to go on" rather than the caller special-casing it."""
    case = TestCase(
        id=CaseId(record.id),
        input=input_content,
        tags=["production", record.source.value],
        risk_level=RiskLevel.MEDIUM,
        metadata={
            "trace_id": str(record.trace.trace_id),
            "ingested_at": record.ingested_at.isoformat(),
        },
    )
    result = TargetResult(
        case_id=case.id,
        status=EvaluationStatus.SUCCESS,
        output={**output_content, "trace": record.trace.model_dump(mode="json")},
    )
    return case, result


class ReplayTarget:
    """A ``TargetAdapter`` (blueprint §16.1 Protocol) that replays already-recorded production
    output instead of invoking a live target."""

    def __init__(self, results_by_case_id: dict[str, TargetResult]) -> None:
        self._results = results_by_case_id

    def invoke(self, case: TestCase, context: RunContext) -> TargetResult:  # noqa: ARG002
        try:
            return self._results[str(case.id)]
        except KeyError:
            return TargetResult(
                case_id=case.id,
                status=EvaluationStatus.ERROR,
                output={},
                error_message=f"no recorded production output for case {case.id}",
            )


def write_sample_dataset(cases: list[TestCase], path: str | Path) -> Path:
    resolved = Path(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    with resolved.open("w") as fh:
        for case in cases:
            fh.write(case.model_dump_json() + "\n")
    return resolved


def run_online_eval(
    cases: list[TestCase],
    results: list[TargetResult],
    evaluators: list[Evaluator],
    *,
    output_dir: str | Path,
    project_id: str = "production",
    suite_name: str = "production-online-eval",
) -> EvalRun:
    """Runs already-sampled ``cases``/``results`` (from ``build_case_from_record``) through the
    unmodified ``run_suite`` engine via a scratch on-disk dataset file and a ``ReplayTarget``.
    ``EvalRun`` — cases/findings under ``metadata``, exactly like every other ``run_suite`` call —
    is then what ``auditlm_monitor.health.compute_health_signal`` feeds straight into the existing
    ``evaluate_gate`` (§5f) and what per-metric values are pulled from for drift (§5c)."""
    if not cases:
        raise ValueError("run_online_eval requires at least one sampled case")
    output_dir = Path(output_dir)
    dataset_path = write_sample_dataset(cases, output_dir / f"{suite_name}.jsonl")
    config = LocalSuiteConfig(
        name=suite_name,
        dataset_path=str(dataset_path),
        target_ref="production-replay",
        evaluators=[EvaluatorConfig(id=e.metadata.id, config={}) for e in evaluators],
        project_id=project_id,
    )
    target: TargetAdapter = ReplayTarget({str(r.case_id): r for r in results})
    return run_suite(
        config,
        target,
        evaluators,
        output_dir=output_dir,
        config_sha256=hash_bytes(dataset_path.read_bytes()),
    )


__all__ = [
    "DEFAULT_ONLINE_EVAL_EVALUATOR_ID",
    "DEFAULT_ONLINE_EVAL_EVALUATOR_CONFIG",
    "extract_captured_content",
    "sample_trace_records",
    "build_case_from_record",
    "ReplayTarget",
    "write_sample_dataset",
    "run_online_eval",
]
