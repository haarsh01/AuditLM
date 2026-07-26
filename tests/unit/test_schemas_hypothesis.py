"""Property-based round-trip stability for TestCase, Trace, Span, and Score (task §10)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from auditlm_core.schemas import (
    ApplicationVersionId,
    CaseExecutionId,
    CaseId,
    ProjectId,
    RiskLevel,
    RunId,
    Score,
    ScoreId,
    ScoreType,
    Span,
    SpanId,
    SpanKind,
    Trace,
    TraceId,
)
from auditlm_core.schemas import TestCase as CaseSchema

_json_scalar = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-1_000_000, max_value=1_000_000),
    st.floats(allow_nan=False, allow_infinity=False),
    st.text(max_size=50),
)
_json_dict = st.dictionaries(st.text(min_size=1, max_size=20), _json_scalar, max_size=5)
_id_text = st.text(
    alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd"), max_codepoint=0x7A),
    min_size=1,
    max_size=20,
)
_datetime = st.datetimes(
    min_value=datetime(2000, 1, 1),
    max_value=datetime(2100, 1, 1),
).map(lambda dt: dt.replace(tzinfo=UTC))


test_case_strategy = st.builds(
    CaseSchema,
    id=_id_text.map(CaseId),
    input=_json_dict,
    expected=_json_dict,
    reference_contexts=st.lists(st.text(max_size=200), max_size=5),
    rubric=_json_dict,
    tags=st.lists(st.text(min_size=1, max_size=20), max_size=5),
    risk_level=st.sampled_from(RiskLevel),
    metadata=_json_dict,
)


@given(case=test_case_strategy)
@settings(max_examples=50)
def test_testcase_roundtrip_property(case: CaseSchema) -> None:
    assert CaseSchema.model_validate(case.model_dump()) == case


span_strategy = st.builds(
    Span,
    span_id=_id_text.map(SpanId),
    parent_span_id=st.none() | _id_text.map(SpanId),
    kind=st.sampled_from(SpanKind),
    name=st.text(min_size=1, max_size=50),
    start_time=_datetime,
    end_time=_datetime,
    status=st.sampled_from(["ok", "error"]),
    input_ref=st.none() | st.text(min_size=1, max_size=50),
    output_ref=st.none() | st.text(min_size=1, max_size=50),
    attributes=_json_dict,
)


@given(span=span_strategy)
@settings(max_examples=50)
def test_span_roundtrip_property(span: Span) -> None:
    assert Span.model_validate(span.model_dump()) == span


@given(
    trace_id=_id_text.map(TraceId),
    project_id=_id_text.map(ProjectId),
    target_version_id=_id_text.map(ApplicationVersionId),
    case_id=_id_text.map(CaseId),
    start_time=_datetime,
    status=st.sampled_from(["ok", "error"]),
    attributes=_json_dict,
    spans=st.lists(span_strategy, max_size=3),
)
@settings(max_examples=50)
def test_trace_roundtrip_property(
    trace_id: TraceId,
    project_id: ProjectId,
    target_version_id: ApplicationVersionId,
    case_id: CaseId,
    start_time: datetime,
    status: str,
    attributes: dict[str, object],
    spans: list[Span],
) -> None:
    trace = Trace(
        trace_id=trace_id,
        parent_trace_id=None,
        project_id=project_id,
        target_version_id=target_version_id,
        case_id=case_id,
        start_time=start_time,
        end_time=start_time + timedelta(seconds=1),
        status=status,
        input_ref=None,
        output_ref=None,
        attributes=attributes,
        spans=spans,
    )
    assert Trace.model_validate(trace.model_dump()) == trace


score_strategy = st.builds(
    Score,
    id=_id_text.map(ScoreId),
    run_id=_id_text.map(RunId),
    case_execution_id=_id_text.map(CaseExecutionId),
    evaluator_id=st.text(min_size=1, max_size=30),
    evaluator_version=st.text(min_size=1, max_size=10),
    score_type=st.sampled_from(ScoreType),
    value=st.one_of(
        st.booleans(),
        st.integers(-100, 100),
        st.floats(allow_nan=False, allow_infinity=False),
        st.text(max_size=20),
        st.none(),
    ),
    normalized_score=st.none() | st.floats(min_value=0.0, max_value=1.0, allow_nan=False),
    label=st.none() | st.text(max_size=20),
    confidence=st.none() | st.floats(min_value=0.0, max_value=1.0, allow_nan=False),
    evidence_refs=st.lists(st.text(min_size=1, max_size=30), max_size=5),
    created_at=_datetime,
    metadata=_json_dict,
)


@given(score=score_strategy)
@settings(max_examples=50)
def test_score_roundtrip_property(score: Score) -> None:
    assert Score.model_validate(score.model_dump()) == score
