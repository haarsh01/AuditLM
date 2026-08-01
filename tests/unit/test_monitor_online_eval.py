"""Online/sampled evaluation over production traces (§5b/§9): reuses the existing evaluators via
`run_suite`, unmodified — sampling fraction is respected and the resulting EvalRun's per-case
results come from the deterministic evaluator actually running against the replayed output.
"""

from __future__ import annotations

import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pytest

from auditlm_core.schemas.entities import TestCase
from auditlm_core.schemas.enums import SpanKind
from auditlm_core.schemas.execution import RunContext
from auditlm_core.schemas.ids import (
    ApplicationVersionId,
    CaseId,
    EvaluationSuiteId,
    ProjectId,
    RunId,
    SpanId,
    TraceId,
)
from auditlm_core.schemas.monitoring import ProductionTraceRecord, TraceSource
from auditlm_core.schemas.trace import Span, Trace
from auditlm_evaluators.deterministic import ExactMatchEvaluator
from auditlm_monitor.online_eval import (
    ReplayTarget,
    build_case_from_record,
    extract_captured_content,
    run_online_eval,
    sample_trace_records,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _record(n: int) -> ProductionTraceRecord:
    span = Span(
        span_id=SpanId(f"span_{n}"),
        kind=SpanKind.MODEL,
        name="chat",
        start_time=NOW,
        end_time=NOW,
        status="ok",
    )
    trace = Trace(
        trace_id=TraceId(f"trace_{n}"),
        project_id=ProjectId("proj_1"),
        target_version_id=ApplicationVersionId("claude-sonnet-5"),
        case_id=CaseId(f"prod_{n}"),
        start_time=NOW,
        end_time=NOW,
        status="ok",
        spans=[span],
    )
    return ProductionTraceRecord(
        id=f"ptrace_{n}", trace=trace, source=TraceSource.OTLP, ingested_at=NOW
    )


class TestExtractCapturedContent:
    def test_extracts_genai_prompt_and_completion(self) -> None:
        span = Span(
            span_id=SpanId("s1"),
            kind=SpanKind.MODEL,
            name="chat",
            start_time=NOW,
            end_time=NOW,
            status="ok",
            attributes={"gen_ai.prompt": "hi", "gen_ai.completion": "hello"},
        )
        trace = Trace(
            trace_id=TraceId("t1"),
            project_id=ProjectId("p1"),
            target_version_id=ApplicationVersionId("v1"),
            case_id=CaseId("c1"),
            start_time=NOW,
            end_time=NOW,
            status="ok",
            spans=[span],
        )
        input_content, output_content = extract_captured_content(trace)
        assert input_content == {"content": "hi"}
        assert output_content == {"content": "hello"}

    def test_falls_back_to_openinference_keys(self) -> None:
        span = Span(
            span_id=SpanId("s1"),
            kind=SpanKind.MODEL,
            name="llm",
            start_time=NOW,
            end_time=NOW,
            status="ok",
            attributes={"input.value": "hi", "output.value": "hello"},
        )
        trace = Trace(
            trace_id=TraceId("t1"),
            project_id=ProjectId("p1"),
            target_version_id=ApplicationVersionId("v1"),
            case_id=CaseId("c1"),
            start_time=NOW,
            end_time=NOW,
            status="ok",
            spans=[span],
        )
        input_content, output_content = extract_captured_content(trace)
        assert input_content == {"content": "hi"}
        assert output_content == {"content": "hello"}

    def test_no_recognizable_attributes_returns_none(self) -> None:
        span = Span(
            span_id=SpanId("s1"),
            kind=SpanKind.MODEL,
            name="chat",
            start_time=NOW,
            end_time=NOW,
            status="ok",
        )
        trace = Trace(
            trace_id=TraceId("t1"),
            project_id=ProjectId("p1"),
            target_version_id=ApplicationVersionId("v1"),
            case_id=CaseId("c1"),
            start_time=NOW,
            end_time=NOW,
            status="ok",
            spans=[span],
        )
        assert extract_captured_content(trace) == (None, None)

    def test_no_spans_returns_none(self) -> None:
        trace = Trace(
            trace_id=TraceId("t1"),
            project_id=ProjectId("p1"),
            target_version_id=ApplicationVersionId("v1"),
            case_id=CaseId("c1"),
            start_time=NOW,
            end_time=NOW,
            status="ok",
            spans=[],
        )
        assert extract_captured_content(trace) == (None, None)


class TestSampleTraceRecords:
    def test_fraction_respected(self) -> None:
        records = [_record(i) for i in range(100)]
        sampled = sample_trace_records(records, fraction=0.2, seed=0)
        assert len(sampled) == 20

    def test_deterministic_given_seed(self) -> None:
        records = [_record(i) for i in range(50)]
        first = sample_trace_records(records, fraction=0.3, seed=42)
        second = sample_trace_records(records, fraction=0.3, seed=42)
        assert [r.id for r in first] == [r.id for r in second]

    def test_different_seeds_can_differ(self) -> None:
        records = [_record(i) for i in range(200)]
        a = sample_trace_records(records, fraction=0.1, seed=1)
        b = sample_trace_records(records, fraction=0.1, seed=2)
        assert [r.id for r in a] != [r.id for r in b]

    def test_empty_input_returns_empty(self) -> None:
        assert sample_trace_records([], fraction=0.15, seed=0) == []

    def test_small_input_samples_at_least_one(self) -> None:
        records = [_record(0), _record(1), _record(2)]
        sampled = sample_trace_records(records, fraction=0.15, seed=0)
        assert len(sampled) == 1

    def test_invalid_fraction_raises(self) -> None:
        with pytest.raises(ValueError, match="fraction"):
            sample_trace_records([_record(0)], fraction=1.5, seed=0)


class TestRunOnlineEval:
    def test_evaluators_run_via_run_suite_against_replayed_output(self) -> None:
        record = _record(0)
        case, result = build_case_from_record(
            record, input_content={"question": "2+2"}, output_content={"answer": "4"}
        )
        case = case.model_copy(update={"expected": {"answer": "4"}})
        with tempfile.TemporaryDirectory() as tmp:
            eval_run = run_online_eval(
                [case],
                [result],
                [ExactMatchEvaluator(field="answer")],
                output_dir=Path(tmp),
            )
        assert eval_run.metadata["case_count"] == 1
        results = eval_run.metadata["cases"][0]["results"]
        assert results[0]["evaluator_id"] == "exact_match"

    def test_replay_target_returns_error_for_unmatched_case(self) -> None:
        target = ReplayTarget({})
        case = TestCase(id=CaseId("missing"), input={})
        context = RunContext(
            run_id=RunId("run_1"), suite_id=EvaluationSuiteId("suite_1"), case_id=case.id
        )
        result = target.invoke(case, context)
        assert result.status.value == "error"

    def test_empty_cases_raises(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            pytest.raises(ValueError, match="at least one"),
        ):
            run_online_eval([], [], [], output_dir=Path(tmp))
