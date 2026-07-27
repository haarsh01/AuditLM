"""Unit tests for judge calibration (Phase 2 §5d): Cohen's kappa, bias scan, the certificate."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from auditlm_core.providers.errors import ProviderCallError
from auditlm_core.schemas.entities import TestCase as CaseSchema
from auditlm_core.schemas.enums import EvaluationStatus, RiskLevel
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.ids import CaseId
from auditlm_core.schemas.judge import RubricCriterion, RubricSpec
from auditlm_core.schemas.provider import ModelRequest, ModelResponse, TokenUsage
from auditlm_evaluators.judge.calibration import (
    GoldCase,
    bias_scan,
    build_untrusted_finding,
    calibrate_judge,
    check_self_preference,
    cohens_kappa,
)
from auditlm_evaluators.judge.rubric_judge import RubricJudge


class _ScriptedProvider:
    name = "scripted"

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = list(responses)
        self.calls: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.calls.append(request)
        if not self._responses:
            raise ProviderCallError("_ScriptedProvider ran out of scripted responses")
        structured = self._responses.pop(0)
        return ModelResponse(
            content="",
            structured=structured,
            usage=TokenUsage(input_tokens=10, output_tokens=5, cost_usd=0.001),
            model=request.model,
            stop_reason="tool_use",
        )


def _structured(scores: dict[str, float]) -> dict[str, Any]:
    return {
        "criteria": [
            {"id": cid, "verdict": "pass" if s >= 0.5 else "fail", "score": s, "rationale": "r"}
            for cid, s in scores.items()
        ],
        "overall_score": sum(scores.values()) / len(scores),
        "requires_human_review": False,
    }


def _rubric(*, criteria: list[str] | None = None) -> RubricSpec:
    ids = criteria or ["quality"]
    return RubricSpec(
        id="support_quality",
        version="1.0.0",
        name="Support quality",
        pass_threshold=0.5,
        criteria=[RubricCriterion(id=cid, description=cid) for cid in ids],
    )


def _gold_case(case_id: str, human_label: str, answer: str) -> GoldCase:
    case = CaseSchema(
        id=CaseId(case_id), input={"question": "q"}, tags=[], risk_level=RiskLevel.LOW
    )
    target_result = TargetResult(
        case_id=case.id, status=EvaluationStatus.SUCCESS, output={"answer": answer}
    )
    return GoldCase(case=case, target_result=target_result, human_label=human_label)


def _judge(
    provider: _ScriptedProvider, *, criteria: list[str] | None = None, **kwargs: Any
) -> RubricJudge:
    tmp = kwargs.pop("tmp_path")
    return RubricJudge(
        provider=provider,
        rubric=_rubric(criteria=criteria),
        content_transmission_consent=True,
        model=kwargs.pop("model", "claude-sonnet-5"),
        samples=kwargs.pop("samples", 1),
        cache_path=tmp / "cache.json",
        human_queue_path=tmp / "queue.jsonl",
        **kwargs,
    )


class TestCohensKappa:
    def test_perfect_agreement(self) -> None:
        assert (
            cohens_kappa(["pass", "pass", "fail", "fail"], ["pass", "pass", "fail", "fail"]) == 1.0
        )

    def test_perfect_disagreement(self) -> None:
        assert (
            cohens_kappa(["pass", "pass", "fail", "fail"], ["fail", "fail", "pass", "pass"]) == -1.0
        )

    def test_constant_predictor_is_chance_level(self) -> None:
        # rater_b always predicts "pass" regardless of the true label -- zero real skill.
        kappa = cohens_kappa(["pass", "fail", "pass", "fail"], ["pass", "pass", "pass", "pass"])
        assert kappa == 0.0

    def test_mismatched_lengths_raises(self) -> None:
        with pytest.raises(ValueError, match="same number"):
            cohens_kappa(["pass"], ["pass", "fail"])

    def test_empty_is_zero(self) -> None:
        assert cohens_kappa([], []) == 0.0


class TestCheckSelfPreference:
    def test_same_family_flagged(self) -> None:
        assert check_self_preference("claude-sonnet-5", "claude-opus-5") is True

    def test_different_family_not_flagged(self) -> None:
        assert check_self_preference("claude-sonnet-5", "gpt-4o") is False

    def test_no_target_family_not_flagged(self) -> None:
        assert check_self_preference("claude-sonnet-5", None) is False


class TestBiasScan:
    def test_flags_position_sensitive_judge(self, tmp_path: Path) -> None:
        provider = _ScriptedProvider(
            [
                _structured({"accuracy": 0.9, "tone": 0.9}),  # natural order
                _structured({"accuracy": 0.1, "tone": 0.1}),  # reversed order
            ]
        )
        judge = _judge(provider, criteria=["accuracy", "tone"], tmp_path=tmp_path)
        gold = [_gold_case("g1", "pass", "some answer")]
        scan = bias_scan(judge, gold)
        assert scan["position_swap_delta"] > 0.5
        assert scan["position_swap_flagged"] is True

    def test_no_flag_when_order_insensitive(self, tmp_path: Path) -> None:
        provider = _ScriptedProvider(
            [
                _structured({"accuracy": 0.8, "tone": 0.8}),
                _structured({"accuracy": 0.8, "tone": 0.8}),
            ]
        )
        judge = _judge(provider, criteria=["accuracy", "tone"], tmp_path=tmp_path)
        gold = [_gold_case("g1", "pass", "some answer")]
        scan = bias_scan(judge, gold)
        assert scan["position_swap_delta"] == 0.0
        assert scan["position_swap_flagged"] is False

    def test_self_preference_flag_set_when_family_matches(self, tmp_path: Path) -> None:
        provider = _ScriptedProvider([_structured({"quality": 0.8}), _structured({"quality": 0.8})])
        judge = _judge(provider, tmp_path=tmp_path, model="claude-sonnet-5")
        gold = [_gold_case("g1", "pass", "some answer")]
        scan = bias_scan(judge, gold, target_model_family="claude-opus-5")
        assert scan["self_preference_flag"] is True

    def test_self_preference_flag_unset_when_family_differs(self, tmp_path: Path) -> None:
        provider = _ScriptedProvider([_structured({"quality": 0.8}), _structured({"quality": 0.8})])
        judge = _judge(provider, tmp_path=tmp_path, model="claude-sonnet-5")
        gold = [_gold_case("g1", "pass", "some answer")]
        scan = bias_scan(judge, gold, target_model_family="gpt-4o")
        assert scan["self_preference_flag"] is False


class TestCalibrateJudge:
    def test_perfect_agreement_is_trusted(self, tmp_path: Path) -> None:
        gold = [
            _gold_case("g1", "pass", "good answer one"),
            _gold_case("g2", "pass", "good answer two"),
            _gold_case("g3", "fail", "bad answer three"),
            _gold_case("g4", "fail", "bad answer four"),
        ]
        # Order: 4x judge.evaluate() (1 sample each), then bias_scan's natural+reversed per case.
        responses = [
            _structured({"quality": 0.9}),
            _structured({"quality": 0.85}),
            _structured({"quality": 0.2}),
            _structured({"quality": 0.15}),
        ] + [_structured({"quality": s}) for s in (0.9, 0.9, 0.85, 0.85, 0.2, 0.2, 0.15, 0.15)]
        provider = _ScriptedProvider(responses)
        judge = _judge(provider, tmp_path=tmp_path)

        certificate = calibrate_judge(
            judge, gold, output_dir=tmp_path / "cert", kappa_threshold=0.6
        )

        assert certificate.cohens_kappa == 1.0
        assert certificate.raw_agreement == 1.0
        assert certificate.gold_set_size == 4
        assert certificate.is_trusted is True
        assert certificate.artifact_ref is not None
        assert Path(tmp_path / "cert" / "certificate.json").is_file()

    def test_disagreement_is_untrusted_and_produces_finding(self, tmp_path: Path) -> None:
        gold = [
            _gold_case("g1", "pass", "good answer one"),
            _gold_case("g2", "pass", "good answer two"),
            _gold_case("g3", "fail", "bad answer three"),
            _gold_case("g4", "fail", "bad answer four"),
        ]
        # Judge disagrees with every human label.
        responses = [
            _structured({"quality": 0.1}),
            _structured({"quality": 0.1}),
            _structured({"quality": 0.9}),
            _structured({"quality": 0.9}),
        ] + [_structured({"quality": s}) for s in (0.1, 0.1, 0.1, 0.1, 0.9, 0.9, 0.9, 0.9)]
        provider = _ScriptedProvider(responses)
        judge = _judge(provider, tmp_path=tmp_path)

        certificate = calibrate_judge(
            judge, gold, output_dir=tmp_path / "cert", kappa_threshold=0.6
        )
        assert certificate.is_trusted is False

        finding = build_untrusted_finding(certificate)
        assert finding is not None
        assert finding.severity.value == "high"
        assert "kappa" in finding.description.lower()

    def test_all_abstain_is_untrusted_with_full_abstention_rate(self, tmp_path: Path) -> None:
        gold = [_gold_case("g1", "pass", "a"), _gold_case("g2", "fail", "b")]
        responses = [_structured({"quality": s}) for s in (0.9, 0.1, 0.9, 0.9, 0.1, 0.1)]
        provider = _ScriptedProvider(responses)
        judge = _judge(provider, tmp_path=tmp_path, abstain_threshold=1.5)

        certificate = calibrate_judge(judge, gold, output_dir=tmp_path / "cert")
        assert certificate.cohens_kappa == 0.0
        assert certificate.is_trusted is False
        assert certificate.metadata["abstention_rate"] == 1.0

    def test_empty_gold_set_raises(self, tmp_path: Path) -> None:
        judge = _judge(_ScriptedProvider([]), tmp_path=tmp_path)
        with pytest.raises(ValueError, match="non-empty"):
            calibrate_judge(judge, [], output_dir=tmp_path / "cert")


class TestBuildUntrustedFinding:
    def test_trusted_certificate_returns_none(self, tmp_path: Path) -> None:
        gold = [
            _gold_case("g1", "pass", "a"),
            _gold_case("g2", "fail", "b"),
        ]
        responses = [
            _structured({"quality": 0.9}),
            _structured({"quality": 0.1}),
        ] + [_structured({"quality": s}) for s in (0.9, 0.9, 0.1, 0.1)]
        provider = _ScriptedProvider(responses)
        judge = _judge(provider, tmp_path=tmp_path)
        certificate = calibrate_judge(
            judge, gold, output_dir=tmp_path / "cert", kappa_threshold=0.6
        )
        assert build_untrusted_finding(certificate) is None
