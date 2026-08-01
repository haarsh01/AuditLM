"""Feedback capture -> judge re-certification (§5e/§9): a thumbs-down attaches to a trace and
supplies a gold label to `calibrate_judge` (Phase 2, reused verbatim).
"""

from __future__ import annotations

import tempfile
from datetime import UTC, datetime
from pathlib import Path

from auditlm_core.providers.fake import FakeProvider
from auditlm_core.schemas.entities import TestCase
from auditlm_core.schemas.ids import CaseId
from auditlm_core.schemas.judge import RubricCriterion, RubricSpec
from auditlm_core.schemas.monitoring import FeedbackEvent, FeedbackKind
from auditlm_evaluators.judge.calibration import calibrate_judge
from auditlm_evaluators.judge.rubric_judge import RubricJudge
from auditlm_monitor.feedback import build_gold_set, default_label_for_kind, feedback_to_gold_case

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _event(
    *, kind: FeedbackKind, label: str | None = None, case_id: str | None = "case_1"
) -> FeedbackEvent:
    return FeedbackEvent(
        id="feedback_1",
        trace_id="trace_1",
        case_id=case_id,
        kind=kind,
        label=label,
        reviewer="user_1",
        created_at=NOW,
    )


def _case() -> TestCase:
    return TestCase(id=CaseId("case_1"), input={"question": "hi"})


class TestDefaultLabelForKind:
    def test_thumbs_up_is_pass(self) -> None:
        assert default_label_for_kind(FeedbackKind.THUMBS_UP) == "pass"

    def test_thumbs_down_is_fail(self) -> None:
        assert default_label_for_kind(FeedbackKind.THUMBS_DOWN) == "fail"

    def test_correction_has_no_default(self) -> None:
        assert default_label_for_kind(FeedbackKind.CORRECTION) is None


class TestFeedbackToGoldCase:
    def test_thumbs_down_becomes_a_fail_gold_case(self) -> None:
        gold = feedback_to_gold_case(
            _event(kind=FeedbackKind.THUMBS_DOWN), case=_case(), output={"answer": "wrong"}
        )
        assert gold is not None
        assert gold.human_label == "fail"

    def test_explicit_label_overrides_default(self) -> None:
        gold = feedback_to_gold_case(
            _event(kind=FeedbackKind.CORRECTION, label="pass"),
            case=_case(),
            output={"answer": "ok"},
        )
        assert gold is not None
        assert gold.human_label == "pass"

    def test_correction_with_no_label_yields_nothing(self) -> None:
        gold = feedback_to_gold_case(_event(kind=FeedbackKind.CORRECTION), case=_case(), output={})
        assert gold is None


class TestBuildGoldSet:
    def test_batches_multiple_events_and_drops_unusable_ones(self) -> None:
        events = [
            _event(kind=FeedbackKind.THUMBS_UP, case_id="case_1"),
            _event(kind=FeedbackKind.CORRECTION, case_id="case_1"),  # no label -> dropped
            _event(kind=FeedbackKind.THUMBS_DOWN, case_id="case_missing"),  # no case -> dropped
            FeedbackEvent(
                id="feedback_no_case",
                trace_id="trace_2",
                case_id=None,
                kind=FeedbackKind.THUMBS_DOWN,
                reviewer="user_1",
                created_at=NOW,
            ),  # no case_id at all -> dropped
        ]
        cases_by_id = {"case_1": _case()}
        outputs_by_id = {"case_1": {"answer": "hi"}}
        gold_set = build_gold_set(events, cases_by_id, outputs_by_id)
        assert len(gold_set) == 1
        assert gold_set[0].human_label == "pass"


class TestFeedsRealCalibration:
    def test_gold_set_from_feedback_feeds_calibrate_judge(self) -> None:
        # A small but non-degenerate gold set (mixed pass/fail) built entirely from feedback
        # events, run through the real, unmodified calibrate_judge — proving §9's "feedback ...
        # supplies a gold label to calibrate_judge" acceptance line end to end.
        cases = {
            f"case_{i}": TestCase(id=CaseId(f"case_{i}"), input={"q": f"q{i}"}) for i in range(6)
        }
        outputs = {f"case_{i}": {"answer": f"a{i}"} for i in range(6)}
        events = [
            _event(kind=FeedbackKind.THUMBS_UP, case_id="case_0"),
            _event(kind=FeedbackKind.THUMBS_UP, case_id="case_1"),
            _event(kind=FeedbackKind.THUMBS_UP, case_id="case_2"),
            _event(kind=FeedbackKind.THUMBS_DOWN, case_id="case_3"),
            _event(kind=FeedbackKind.THUMBS_DOWN, case_id="case_4"),
            _event(kind=FeedbackKind.THUMBS_DOWN, case_id="case_5"),
        ]
        gold_set = build_gold_set(events, cases, outputs)
        assert len(gold_set) == 6

        rubric = RubricSpec(
            id="rubric_1",
            version="1.0.0",
            name="production feedback rubric",
            criteria=[RubricCriterion(id="quality", description="Is the answer good?")],
        )
        judge = RubricJudge(
            provider=FakeProvider(),
            rubric=rubric,
            content_transmission_consent=True,
            model="fake-model",
        )
        with tempfile.TemporaryDirectory() as tmp:
            certificate = calibrate_judge(judge, gold_set, output_dir=Path(tmp))
        assert certificate.gold_set_size == 6
