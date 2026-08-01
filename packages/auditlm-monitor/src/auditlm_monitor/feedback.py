"""Feedback capture + judge re-certification (§5e) — a thumbs/correction ``FeedbackEvent``
attaches to a trace, feeds ``capture.py`` (§5d, via the caller composing ``is_flagged``-equivalent
logic for a thumbs-down), and periodically supplies human labels to ``calibrate_judge`` (Phase 2,
reused verbatim), refreshing the judge's ``JudgeReliabilityCertificate`` — closing the
calibration-drift loop: a judge that silently drifted out of calibration is the failure mode the
task's design rationale calls out explicitly.
"""

from __future__ import annotations

from typing import Any

from auditlm_core.schemas.entities import TestCase
from auditlm_core.schemas.enums import EvaluationStatus
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.monitoring import FeedbackEvent, FeedbackKind
from auditlm_evaluators.judge.calibration import GoldCase


def default_label_for_kind(kind: FeedbackKind) -> str | None:
    """Maps a thumbs event to a pass/fail gold label when no explicit ``label`` was supplied.
    Correction events always require an explicit label — there is no default "correct" text to
    infer one from."""
    if kind == FeedbackKind.THUMBS_UP:
        return "pass"
    if kind == FeedbackKind.THUMBS_DOWN:
        return "fail"
    return None


def feedback_to_gold_case(
    event: FeedbackEvent, *, case: TestCase, output: dict[str, Any]
) -> GoldCase | None:
    """A ``FeedbackEvent`` becomes a calibration gold label only when it (or
    ``default_label_for_kind``) resolves to an explicit label — never inferred from a free-text
    comment alone. Returns ``None`` when there is nothing usable, so a caller batching many
    feedback events into a gold set can simply filter ``None``s out."""
    label = event.label or default_label_for_kind(event.kind)
    if label is None:
        return None
    return GoldCase(
        case=case,
        target_result=TargetResult(case_id=case.id, status=EvaluationStatus.SUCCESS, output=output),
        human_label=label,
    )


def build_gold_set(
    events: list[FeedbackEvent],
    cases_by_case_id: dict[str, TestCase],
    outputs_by_case_id: dict[str, dict[str, Any]],
) -> list[GoldCase]:
    """Batches many ``FeedbackEvent``s into a ``calibrate_judge``-ready gold set — events with no
    matching case/output (not yet sampled/captured) or no usable label are silently dropped, never
    raising, since a periodic re-certification run should use whatever gold labels are actually
    available rather than fail closed on partial data (unlike judge grading itself, which fails
    closed — see ADR 0008)."""
    gold_set: list[GoldCase] = []
    for event in events:
        if event.case_id is None:
            continue
        case = cases_by_case_id.get(event.case_id)
        output = outputs_by_case_id.get(event.case_id)
        if case is None or output is None:
            continue
        gold_case = feedback_to_gold_case(event, case=case, output=output)
        if gold_case is not None:
            gold_set.append(gold_case)
    return gold_set


__all__ = ["default_label_for_kind", "feedback_to_gold_case", "build_gold_set"]
