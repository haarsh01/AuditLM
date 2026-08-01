"""Production failure -> reproducible eval case (§5d/§9): a flagged trace becomes a valid
deduplicated `TestCase`, routes to `HumanAnnotation`, and promotes on approval — and the promoted
case runs through the unmodified `run_suite`/gate pipeline (proven end-to-end here via a
mini in-suite roundtrip).
"""

from __future__ import annotations

import tempfile
from datetime import UTC, datetime
from pathlib import Path

from auditlm_core.datasets.loader import load_testcases
from auditlm_core.policy.gate import evaluate_gate
from auditlm_core.runner.config import EvaluatorConfig, LocalSuiteConfig
from auditlm_core.runner.local import run_suite
from auditlm_core.schemas.entities import Policy
from auditlm_core.schemas.enums import Decision, RiskLevel
from auditlm_core.schemas.execution import RunContext, TargetResult
from auditlm_core.schemas.ids import PolicyId, ProjectId
from auditlm_core.schemas.result import EvaluationResult
from auditlm_evaluators.deterministic import ExactMatchEvaluator
from auditlm_monitor.capture import (
    APPROVED_LABEL,
    PENDING_LABEL,
    append_to_corpus,
    build_candidate_case,
    build_review_annotation,
    is_flagged,
    promote_approved,
)


def _result(
    *,
    status: str = "success",
    value: bool | int | float | str | None = False,
    findings: list[dict[str, object]] | None = None,
) -> EvaluationResult:
    return EvaluationResult(
        evaluator_id="exact_match",
        evaluator_version="1.0.0",
        subject_id="case_1",
        status=status,  # type: ignore[arg-type]
        value=value,
        normalized_score=0.0,
        label=None,
        confidence=None,
        rationale=None,
        evidence_refs=[],
        failure_codes=[],
        metadata={"findings": findings or []},
    )


class TestIsFlagged:
    def test_a_failing_result_is_flagged(self) -> None:
        assert is_flagged(_result(value=False)) is True

    def test_a_passing_result_is_not_flagged(self) -> None:
        assert is_flagged(_result(value=True)) is False

    def test_a_finding_flags_even_a_nominally_passing_result(self) -> None:
        result = _result(value=True, findings=[{"severity": "critical"}])
        assert is_flagged(result) is True

    def test_an_abstained_result_is_flagged(self) -> None:
        assert is_flagged(_result(status="skipped", value=None)) is True

    def test_a_target_error_is_not_flagged(self) -> None:
        assert is_flagged(_result(status="error", value=None)) is False


class TestBuildCandidateCase:
    def test_same_trace_and_input_yields_a_stable_id(self) -> None:
        result = _result(value=False)
        case_a = build_candidate_case(
            trace_id="trace_1",
            input_content={"q": "hi"},
            tags=["production"],
            risk_level=RiskLevel.MEDIUM,
            flagged_by="exact_match",
            result=result,
        )
        case_b = build_candidate_case(
            trace_id="trace_1",
            input_content={"q": "hi"},
            tags=["production"],
            risk_level=RiskLevel.MEDIUM,
            flagged_by="exact_match",
            result=result,
        )
        assert case_a.id == case_b.id

    def test_different_input_yields_a_different_id(self) -> None:
        result = _result(value=False)
        case_a = build_candidate_case(
            trace_id="trace_1",
            input_content={"q": "hi"},
            tags=[],
            risk_level=RiskLevel.MEDIUM,
            flagged_by="exact_match",
            result=result,
        )
        case_b = build_candidate_case(
            trace_id="trace_1",
            input_content={"q": "bye"},
            tags=[],
            risk_level=RiskLevel.MEDIUM,
            flagged_by="exact_match",
            result=result,
        )
        assert case_a.id != case_b.id


class TestBuildReviewAnnotation:
    def test_pending_review_sentinel(self) -> None:
        case = build_candidate_case(
            trace_id="trace_1",
            input_content={"q": "hi"},
            tags=[],
            risk_level=RiskLevel.MEDIUM,
            flagged_by="exact_match",
            result=_result(value=False),
        )
        annotation = build_review_annotation(case)
        assert annotation.label == PENDING_LABEL
        assert annotation.subject_id == str(case.id)


class TestPromoteApproved:
    def test_pending_annotation_does_not_promote(self) -> None:
        case = build_candidate_case(
            trace_id="trace_1",
            input_content={"q": "hi"},
            tags=[],
            risk_level=RiskLevel.MEDIUM,
            flagged_by="exact_match",
            result=_result(value=False),
        )
        annotation = build_review_annotation(case)
        with tempfile.TemporaryDirectory() as tmp:
            promoted = promote_approved(
                annotation=annotation, case=case, corpus_path=Path(tmp) / "corpus.jsonl"
            )
        assert promoted is False

    def test_approved_annotation_promotes_and_is_idempotent(self) -> None:
        case = build_candidate_case(
            trace_id="trace_1",
            input_content={"q": "hi"},
            tags=[],
            risk_level=RiskLevel.MEDIUM,
            flagged_by="exact_match",
            result=_result(value=False),
        )
        annotation = build_review_annotation(case).model_copy(
            update={"label": APPROVED_LABEL, "reviewer": "reviewer_1"}
        )
        with tempfile.TemporaryDirectory() as tmp:
            corpus_path = Path(tmp) / "corpus.jsonl"
            first = promote_approved(annotation=annotation, case=case, corpus_path=corpus_path)
            second = promote_approved(annotation=annotation, case=case, corpus_path=corpus_path)
        assert first is True
        assert second is False  # idempotent — already in the corpus

    def test_mismatched_subject_does_not_promote(self) -> None:
        case = build_candidate_case(
            trace_id="trace_1",
            input_content={"q": "hi"},
            tags=[],
            risk_level=RiskLevel.MEDIUM,
            flagged_by="exact_match",
            result=_result(value=False),
        )
        other_annotation = build_review_annotation(case).model_copy(
            update={"label": APPROVED_LABEL, "subject_id": "not_this_case"}
        )
        with tempfile.TemporaryDirectory() as tmp:
            promoted = promote_approved(
                annotation=other_annotation, case=case, corpus_path=Path(tmp) / "corpus.jsonl"
            )
        assert promoted is False


class TestAppendToCorpus:
    def test_deduplicates_by_case_id(self) -> None:
        case = build_candidate_case(
            trace_id="trace_1",
            input_content={"q": "hi"},
            tags=[],
            risk_level=RiskLevel.MEDIUM,
            flagged_by="exact_match",
            result=_result(value=False),
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "corpus.jsonl"
            assert append_to_corpus(path, [case]) == 1
            assert append_to_corpus(path, [case]) == 0


class TestPromotedCaseRunsThroughRunSuiteAndGate:
    def test_a_promoted_case_reproduces_via_run_suite_and_blocks_the_gate(self) -> None:
        # A production case flagged because the target answered "wrong" instead of "right" is
        # captured, approved, promoted to a corpus, then that corpus is run through the real,
        # unmodified run_suite + evaluate_gate — proving §5d's "runs through the unmodified
        # run_suite+gate" acceptance line, not just the capture/promotion bookkeeping in isolation.
        case = build_candidate_case(
            trace_id="trace_1",
            input_content={"question": "2+2"},
            tags=[],
            risk_level=RiskLevel.CRITICAL,
            flagged_by="exact_match",
            result=_result(value=False),
        ).model_copy(update={"expected": {"answer": "4"}})
        annotation = build_review_annotation(case).model_copy(
            update={"label": APPROVED_LABEL, "reviewer": "reviewer_1"}
        )

        class _WrongAnswerTarget:
            def invoke(self, case: object, context: RunContext) -> TargetResult:  # noqa: ARG002
                return TargetResult(
                    case_id=case.id,  # type: ignore[attr-defined]
                    status="success",  # type: ignore[arg-type]
                    output={"answer": "5"},
                )

        with tempfile.TemporaryDirectory() as tmp:
            corpus_path = Path(tmp) / "promoted.jsonl"
            assert promote_approved(annotation=annotation, case=case, corpus_path=corpus_path)
            assert load_testcases(corpus_path) == [case]

            config = LocalSuiteConfig(
                name="promoted-corpus",
                dataset_path=str(corpus_path),
                target_ref="wrong-answer-target",
                evaluators=[EvaluatorConfig(id="exact_match", config={"field": "answer"})],
                project_id="proj_1",
            )
            eval_run = run_suite(
                config,
                _WrongAnswerTarget(),
                [ExactMatchEvaluator(field="answer")],
                output_dir=Path(tmp) / "run",
                config_sha256="a" * 64,
            )
            policy = Policy(
                id=PolicyId("policy_1"),
                project_id=ProjectId("proj_1"),
                name="test",
                version="1.0.0",
                spec={},
                created_at=datetime.now(UTC),
                metadata={},
            )
            gate = evaluate_gate(eval_run, policy)
            assert gate.decision == Decision.BLOCK
