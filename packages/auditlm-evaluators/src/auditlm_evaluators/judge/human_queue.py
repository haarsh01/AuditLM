"""Abstention queue: reuses ``HumanAnnotation`` (blueprint §15.1) as a pending-review request.

``HumanAnnotation`` is shaped for a *completed* human label (``label``, ``reviewer``,
``confidence``). A queued request has neither yet, so this module writes it with the sentinel
values ``label="pending_review"`` and ``reviewer="unassigned"`` — a real reviewer overwrites both
when they act on it. Context the reviewer needs (case id, rubric id/version, the judge's own
low-confidence verdict) goes in ``metadata``, never raw case input/output (ADR 0006).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import orjson

from auditlm_core.schemas.entities import HumanAnnotation
from auditlm_core.schemas.ids import AnnotationId

PENDING_LABEL = "pending_review"
UNASSIGNED_REVIEWER = "unassigned"


def build_pending_annotation(
    *,
    subject_id: str,
    rubric_version: str,
    judge_confidence: float,
    judge_normalized_score: float | None,
    per_criterion: list[dict[str, object]],
) -> HumanAnnotation:
    return HumanAnnotation(
        id=AnnotationId(f"annotation_{uuid4().hex[:12]}"),
        subject_id=subject_id,
        label=PENDING_LABEL,
        reviewer=UNASSIGNED_REVIEWER,
        rubric_version=rubric_version,
        confidence=None,
        created_at=datetime.now(UTC),
        metadata={
            "judge_confidence": judge_confidence,
            "judge_normalized_score": judge_normalized_score,
            "per_criterion": per_criterion,
        },
    )


def append_to_queue(path: str | Path, annotation: HumanAnnotation) -> None:
    resolved = Path(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    with resolved.open("ab") as fh:
        fh.write(orjson.dumps(annotation.model_dump(mode="json")))
        fh.write(b"\n")


__all__ = ["PENDING_LABEL", "UNASSIGNED_REVIEWER", "build_pending_annotation", "append_to_queue"]
