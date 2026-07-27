"""Unit tests for jury calibration (Phase 2 remainder §5c): fit_panel_weights, calibrate_jury."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from auditlm_core.providers.errors import ProviderCallError
from auditlm_core.schemas.entities import TestCase as CaseSchema
from auditlm_core.schemas.enums import EvaluationStatus, RiskLevel
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.ids import CaseId
from auditlm_core.schemas.judge import PanelMember, PanelSpec, RubricCriterion, RubricSpec
from auditlm_core.schemas.provider import ModelProvider, ModelRequest, ModelResponse, TokenUsage
from auditlm_evaluators.judge.calibration import GoldCase, calibrate_jury, fit_panel_weights
from auditlm_evaluators.judge.jury_judge import JuryJudge


class ScriptedProvider:
    name = "scripted"

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = list(responses)

    def complete(self, request: ModelRequest) -> ModelResponse:
        if not self._responses:
            raise ProviderCallError("ScriptedProvider ran out of scripted responses")
        structured = self._responses.pop(0)
        return ModelResponse(
            content="",
            structured=structured,
            usage=TokenUsage(input_tokens=10, output_tokens=5, cost_usd=0.001),
            model=request.model,
            stop_reason="tool_use",
        )


def _structured(score: float) -> dict[str, Any]:
    return {
        "criteria": [
            {"id": "quality", "verdict": "pass" if score >= 0.5 else "fail", "score": score}
        ],
        "overall_score": score,
    }


def _rubric() -> RubricSpec:
    return RubricSpec(
        id="quality_rubric",
        version="1.0.0",
        name="quality",
        pass_threshold=0.5,
        criteria=[RubricCriterion(id="quality", description="quality")],
    )


def _panel(*member_ids: str) -> PanelSpec:
    return PanelSpec(
        id="panel1",
        version="1",
        name="panel",
        members=[PanelMember(id=mid, provider="fake", model=f"model-{mid}") for mid in member_ids],
    )


def _gold_case(case_id: str, human_label: str, answer: str) -> GoldCase:
    case = CaseSchema(
        id=CaseId(case_id), input={"question": "q"}, tags=[], risk_level=RiskLevel.LOW
    )
    target_result = TargetResult(
        case_id=case.id, status=EvaluationStatus.SUCCESS, output={"answer": answer}
    )
    return GoldCase(case=case, target_result=target_result, human_label=human_label)


def _jury(providers: dict[str, ModelProvider], tmp_path: Path, **kwargs: Any) -> JuryJudge:
    return JuryJudge(
        panel=_panel(*providers.keys()),
        rubric=_rubric(),
        content_transmission_consent=True,
        providers=providers,
        cache_path=tmp_path / "cache.json",
        human_queue_path=tmp_path / "queue.jsonl",
        **kwargs,
    )


class TestFitPanelWeights:
    def test_accurate_member_gets_higher_weight(self) -> None:
        members = [
            PanelMember(id="good", provider="fake", model="m1"),
            PanelMember(id="bad", provider="fake", model="m2"),
        ]
        member_scores = {"good": [0.9, 0.1, 0.9, 0.1], "bad": [0.1, 0.1, 0.1, 0.1]}
        human_labels = ["pass", "fail", "pass", "fail"]
        weights, _ = fit_panel_weights(members, member_scores, human_labels, pass_threshold=0.5)
        assert weights["good"] > weights["bad"]

    def test_weights_floored_above_zero(self) -> None:
        members = [PanelMember(id="terrible", provider="fake", model="m1")]
        member_scores = {"terrible": [0.9, 0.9, 0.1, 0.1]}
        human_labels = ["fail", "fail", "pass", "pass"]  # always wrong
        weights, _ = fit_panel_weights(members, member_scores, human_labels, pass_threshold=0.5)
        assert weights["terrible"] >= 0.05

    def test_identical_members_are_highly_correlated(self) -> None:
        members = [
            PanelMember(id="a", provider="fake", model="m1"),
            PanelMember(id="b", provider="fake", model="m2"),
        ]
        member_scores = {"a": [0.9, 0.1, 0.5, 0.7], "b": [0.9, 0.1, 0.5, 0.7]}
        _, correlations = fit_panel_weights(
            members, member_scores, ["pass", "fail", "pass", "fail"], pass_threshold=0.5
        )
        assert correlations[("a", "b")] > 0.99

    def test_uncorrelated_members_have_low_correlation(self) -> None:
        members = [
            PanelMember(id="a", provider="fake", model="m1"),
            PanelMember(id="b", provider="fake", model="m2"),
        ]
        member_scores = {"a": [0.9, 0.1, 0.9, 0.1], "b": [0.1, 0.9, 0.1, 0.9]}
        _, correlations = fit_panel_weights(
            members, member_scores, ["pass", "fail", "pass", "fail"], pass_threshold=0.5
        )
        assert correlations[("a", "b")] < 0.0


class TestCalibrateJury:
    def test_certificate_populates_member_and_correlation_detail(self, tmp_path: Path) -> None:
        gold = [
            _gold_case("g1", "pass", "good"),
            _gold_case("g2", "fail", "bad"),
        ]
        # Each member is called once per gold case during the per-member loop; the jury-level
        # replay hits the cache (identical case/order/sample_index=0), so no extra responses
        # are needed for that pass.
        providers: dict[str, ModelProvider] = {
            "m1": ScriptedProvider([_structured(0.9), _structured(0.1)]),
            "m2": ScriptedProvider([_structured(0.85), _structured(0.15)]),
        }
        jury = _jury(providers, tmp_path)

        certificate = calibrate_jury(jury, gold, output_dir=tmp_path / "cert", kappa_threshold=0.6)

        assert certificate.gold_set_size == 2
        assert certificate.members is not None
        assert {m["member_id"] for m in certificate.members} == {"m1", "m2"}
        assert certificate.correlation_summary is not None
        assert len(certificate.correlation_summary["pairs"]) == 1
        assert certificate.effective_independent_judges is not None
        assert certificate.artifact_ref is not None
        assert Path(tmp_path / "cert" / "certificate.json").is_file()

    def test_perfect_agreement_is_trusted(self, tmp_path: Path) -> None:
        gold = [
            _gold_case("g1", "pass", "good1"),
            _gold_case("g2", "pass", "good2"),
            _gold_case("g3", "fail", "bad1"),
            _gold_case("g4", "fail", "bad2"),
        ]
        providers: dict[str, ModelProvider] = {
            "m1": ScriptedProvider([_structured(s) for s in (0.9, 0.85, 0.1, 0.15)]),
            "m2": ScriptedProvider([_structured(s) for s in (0.9, 0.85, 0.1, 0.15)]),
        }
        jury = _jury(providers, tmp_path)
        certificate = calibrate_jury(jury, gold, output_dir=tmp_path / "cert", kappa_threshold=0.6)
        assert certificate.cohens_kappa == 1.0
        assert certificate.is_trusted is True

    def test_empty_gold_set_raises(self, tmp_path: Path) -> None:
        providers: dict[str, ModelProvider] = {"m1": ScriptedProvider([])}
        jury = _jury(providers, tmp_path)
        with pytest.raises(ValueError, match="non-empty"):
            calibrate_jury(jury, [], output_dir=tmp_path / "cert")

    def test_family_excluded_member_absent_from_certificate(self, tmp_path: Path) -> None:
        gold = [_gold_case("g1", "pass", "good")]
        providers: dict[str, ModelProvider] = {
            "claude-member": ScriptedProvider([_structured(0.9)]),
            "openai-member": ScriptedProvider([_structured(0.9)]),
        }
        panel = PanelSpec(
            id="panel1",
            version="1",
            name="panel",
            members=[
                PanelMember(id="claude-member", provider="fake", model="claude-sonnet-5"),
                PanelMember(id="openai-member", provider="fake", model="gpt-4o-mini"),
            ],
        )
        jury = JuryJudge(
            panel=panel,
            rubric=_rubric(),
            content_transmission_consent=True,
            providers=providers,
            target_model_family="claude-opus-5",
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        certificate = calibrate_jury(jury, gold, output_dir=tmp_path / "cert")
        assert certificate.members is not None
        assert {m["member_id"] for m in certificate.members} == {"openai-member"}
        assert certificate.bias_scan["excluded_member_ids"] == ["claude-member"]
