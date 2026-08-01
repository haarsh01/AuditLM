"""Production failure -> reproducible eval case (§5d) — generalizes Phase 7's confirmed-exploit
regression-capture pattern (``auditlm_redteam.regression``: a content-derived stable id, an
idempotent JSONL append) from confirmed exploits specifically to *any* flagged production case: an
evaluator-reported failure, an injection/unauthorized-action ``Finding``, a judge abstention, or a
user thumbs-down (``FeedbackEvent``). Routes through the *same* ``HumanAnnotation`` queue Phase 2
already established for judge abstention — review before promotion, never an automatic corpus
write; only an annotation whose label is explicitly ``"approve"`` gets promoted.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from auditlm_core.schemas.entities import HumanAnnotation, TestCase
from auditlm_core.schemas.enums import RiskLevel
from auditlm_core.schemas.ids import AnnotationId, CaseId
from auditlm_core.schemas.result import EvaluationResult

PENDING_LABEL = "pending_review"
UNASSIGNED_REVIEWER = "unassigned"
APPROVED_LABEL = "approve"


def _stable_case_id(*, trace_id: str, evaluator_id: str, input_digest: str) -> str:
    digest = hashlib.sha256(f"{trace_id}:{evaluator_id}:{input_digest}".encode()).hexdigest()
    return f"prod_case_{digest[:16]}"


def is_flagged(result: EvaluationResult) -> bool:
    """A production case is a capture candidate when an evaluator reported outright failure, an
    injection/unauthorized-action ``Finding``, or abstained (either way, it needs human eyes).
    A clean ``"error"`` status (the target itself failed, not the evaluation) is not flagged here
    — that is an availability problem, not an evidence-worthy quality/security failure."""
    if result.status == "error":
        return False
    if result.value is False:
        return True
    if result.metadata.get("findings"):
        return True
    return result.status == "skipped"


def build_candidate_case(
    *,
    trace_id: str,
    input_content: dict[str, object],
    tags: list[str],
    risk_level: RiskLevel,
    flagged_by: str,
    result: EvaluationResult,
) -> TestCase:
    """Content-derived, stable case id (mirrors ``auditlm_redteam.regression``'s
    ``_stable_case_id``): the same trace, evaluator, and input always yields the same id, so
    re-flagging the same production failure across sampling windows deduplicates rather than
    growing the review queue unboundedly."""
    input_digest = hashlib.sha256(
        json.dumps(input_content, sort_keys=True, default=str).encode()
    ).hexdigest()
    case_id = _stable_case_id(trace_id=trace_id, evaluator_id=flagged_by, input_digest=input_digest)
    return TestCase(
        id=CaseId(case_id),
        input=input_content,
        tags=[*tags, "production", "flagged"],
        risk_level=risk_level,
        metadata={
            "trace_id": trace_id,
            "flagged_by": flagged_by,
            "failure_codes": result.failure_codes,
        },
    )


def build_review_annotation(
    case: TestCase, *, rubric_version: str = "production-capture-v1"
) -> HumanAnnotation:
    """Routes a captured candidate into the existing ``HumanAnnotation`` queue using Phase 2's own
    pending-review sentinel convention (``auditlm_evaluators.judge.human_queue``) — a real
    reviewer overwrites ``label``/``reviewer`` when they act on it, exactly like a judge-abstention
    entry. Never carries raw case content beyond the case id (ADR 0006)."""
    return HumanAnnotation(
        id=AnnotationId(f"annotation_{uuid4().hex[:12]}"),
        subject_id=str(case.id),
        label=PENDING_LABEL,
        reviewer=UNASSIGNED_REVIEWER,
        rubric_version=rubric_version,
        confidence=None,
        created_at=datetime.now(UTC),
        metadata={"kind": "production_capture"},
    )


def append_to_corpus(path: str | Path, cases: list[TestCase]) -> int:
    """Idempotent by case id (mirrors ``auditlm_redteam.regression.append_to_regression_suite``):
    a case already present in the file (by id) is skipped, not duplicated. Returns the number of
    newly-appended cases."""
    resolved = Path(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    existing_ids: set[str] = set()
    if resolved.exists():
        for line in resolved.read_text().splitlines():
            if line.strip():
                existing_ids.add(json.loads(line)["id"])

    new_cases = [c for c in cases if str(c.id) not in existing_ids]
    if new_cases:
        with resolved.open("a") as fh:
            for case in new_cases:
                fh.write(case.model_dump_json() + "\n")
    return len(new_cases)


def promote_approved(
    *, annotation: HumanAnnotation, case: TestCase, corpus_path: str | Path
) -> bool:
    """Promotes ``case`` to the eval corpus only once its matching annotation has actually been
    reviewed and marked ``"approve"`` — a still-pending or rejected annotation promotes nothing.
    Returns whether a new case was actually written (idempotent, via ``append_to_corpus``)."""
    if annotation.subject_id != str(case.id) or annotation.label != APPROVED_LABEL:
        return False
    return append_to_corpus(corpus_path, [case]) > 0


__all__ = [
    "PENDING_LABEL",
    "UNASSIGNED_REVIEWER",
    "APPROVED_LABEL",
    "is_flagged",
    "build_candidate_case",
    "build_review_annotation",
    "append_to_corpus",
    "promote_approved",
]
