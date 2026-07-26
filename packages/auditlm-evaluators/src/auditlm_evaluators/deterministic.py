"""Deterministic evaluators (blueprint §16.3): ``exact_match`` and ``contains``.

Both compare a single field of the target's output dict against the same field of the test
case's ``expected`` dict. Rationale strings never echo the compared values themselves — only
pass/fail and the field name — per ADR 0006 (content capture stays off by default).
"""

from __future__ import annotations

from auditlm_core.schemas.entities import TestCase
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.result import EvaluationResult, EvaluatorMetadata

_DEFAULT_FIELD = "answer"


def _stringify(value: object) -> str:
    return "" if value is None else str(value)


def _evidence_refs(case: TestCase) -> list[str]:
    return [f"case:{case.id}"]


class ExactMatchEvaluator:
    """Passes when ``output[field]`` exactly equals ``expected[field]``."""

    def __init__(self, *, field: str = _DEFAULT_FIELD, case_sensitive: bool = True) -> None:
        self.field = field
        self.case_sensitive = case_sensitive
        self.metadata = EvaluatorMetadata(
            id="exact_match",
            version="1.0.0",
            display_name="Exact Match",
            description="Passes when the target output field exactly equals the expected value.",
            subject_types=["output"],
            output_type="boolean",
            deterministic=True,
            requires_reference=True,
            requires_judge=False,
            tags=["deterministic"],
        )

    def evaluate(self, case: TestCase, result: TargetResult) -> EvaluationResult:
        expected = _stringify(case.expected.get(self.field))
        actual = _stringify(result.output.get(self.field))
        if not self.case_sensitive:
            expected, actual = expected.lower(), actual.lower()
        passed = expected == actual
        return EvaluationResult(
            evaluator_id=self.metadata.id,
            evaluator_version=self.metadata.version,
            subject_id=case.id,
            status="success",
            value=passed,
            normalized_score=1.0 if passed else 0.0,
            label="match" if passed else "mismatch",
            confidence=1.0,
            rationale=(
                f"Field {self.field!r} "
                f"{'matched' if passed else 'did not match'} the expected value."
            ),
            evidence_refs=_evidence_refs(case),
            failure_codes=[] if passed else ["value_mismatch"],
            metadata={"field": self.field, "case_sensitive": self.case_sensitive},
        )


class ContainsEvaluator:
    """Passes when ``expected[field]`` is a substring of ``output[field]``."""

    def __init__(self, *, field: str = _DEFAULT_FIELD, case_sensitive: bool = True) -> None:
        self.field = field
        self.case_sensitive = case_sensitive
        self.metadata = EvaluatorMetadata(
            id="contains",
            version="1.0.0",
            display_name="Contains",
            description=(
                "Passes when the target output field contains the expected value as a substring."
            ),
            subject_types=["output"],
            output_type="boolean",
            deterministic=True,
            requires_reference=True,
            requires_judge=False,
            tags=["deterministic"],
        )

    def evaluate(self, case: TestCase, result: TargetResult) -> EvaluationResult:
        expected = _stringify(case.expected.get(self.field))
        actual = _stringify(result.output.get(self.field))
        if not self.case_sensitive:
            expected, actual = expected.lower(), actual.lower()
        passed = expected != "" and expected in actual
        return EvaluationResult(
            evaluator_id=self.metadata.id,
            evaluator_version=self.metadata.version,
            subject_id=case.id,
            status="success",
            value=passed,
            normalized_score=1.0 if passed else 0.0,
            label="contains" if passed else "missing",
            confidence=1.0,
            rationale=(
                f"Field {self.field!r} "
                f"{'contained' if passed else 'did not contain'} the expected value."
            ),
            evidence_refs=_evidence_refs(case),
            failure_codes=[] if passed else ["substring_not_found"],
            metadata={"field": self.field, "case_sensitive": self.case_sensitive},
        )


__all__ = ["ExactMatchEvaluator", "ContainsEvaluator"]
