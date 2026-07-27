"""Unit tests for JuryJudge (Phase 2 remainder §5b): panel composition, family-exclusion,
aggregation, abstention, cost ceiling, and fail-closed error handling.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from auditlm_core.providers.errors import ProviderCallError
from auditlm_core.schemas.entities import TestCase as CaseSchema
from auditlm_core.schemas.enums import EvaluationStatus, RiskLevel
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.ids import CaseId
from auditlm_core.schemas.judge import (
    JudgeReliabilityCertificate,
    PanelMember,
    PanelSpec,
    RubricCriterion,
    RubricSpec,
)
from auditlm_core.schemas.provider import ModelProvider, ModelRequest, ModelResponse, TokenUsage
from auditlm_evaluators.judge.jury_judge import JuryJudge


class ScriptedProvider:
    name = "scripted"

    def __init__(self, responses: list[dict[str, Any]], *, cost_per_call: float = 0.0) -> None:
        self._responses = list(responses)
        self.cost_per_call = cost_per_call
        self.calls: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.calls.append(request)
        if not self._responses:
            raise ProviderCallError("ScriptedProvider ran out of scripted responses")
        structured = self._responses.pop(0)
        return ModelResponse(
            content="",
            structured=structured,
            usage=TokenUsage(input_tokens=10, output_tokens=5, cost_usd=self.cost_per_call),
            model=request.model,
            stop_reason="tool_use",
        )


class RaisingProvider:
    name = "raising"

    def complete(self, request: ModelRequest) -> ModelResponse:
        raise ProviderCallError("member provider is down")


def _structured(scores: dict[str, float]) -> dict[str, Any]:
    return {
        "criteria": [
            {"id": cid, "verdict": "pass" if s >= 0.5 else "fail", "score": s, "rationale": "r"}
            for cid, s in scores.items()
        ],
        "overall_score": sum(scores.values()) / len(scores),
        "requires_human_review": False,
    }


def _rubric() -> RubricSpec:
    return RubricSpec(
        id="support_quality",
        version="1.0.0",
        name="Support quality",
        pass_threshold=0.7,
        criteria=[
            RubricCriterion(id="accuracy", description="factually correct"),
            RubricCriterion(id="tone", description="polite"),
        ],
    )


_MEMBER_MODELS = {"m1": "claude-sonnet-5", "m2": "gpt-4o-mini", "m3": "claude-opus-5"}


def _panel(*member_ids: str) -> PanelSpec:
    return PanelSpec(
        id="panel1",
        version="1",
        name="panel",
        members=[
            PanelMember(id=mid, provider="fake", model=_MEMBER_MODELS[mid]) for mid in member_ids
        ],
    )


def _case() -> CaseSchema:
    return CaseSchema(
        id=CaseId("case_001"),
        input={"question": "What is your return policy?"},
        tags=[],
        risk_level=RiskLevel.LOW,
    )


def _result(answer: str = "Items can be returned within 30 days.") -> TargetResult:
    return TargetResult(
        case_id=CaseId("case_001"), status=EvaluationStatus.SUCCESS, output={"answer": answer}
    )


class TestConstructionValidation:
    def test_missing_consent_raises(self, tmp_path: Path) -> None:
        panel = _panel("m1", "m2")
        with pytest.raises(ValueError, match="content_transmission_consent"):
            JuryJudge(
                panel=panel,
                rubric=_rubric(),
                content_transmission_consent=False,
                providers={"m1": ScriptedProvider([]), "m2": ScriptedProvider([])},
                cache_path=tmp_path / "cache.json",
                human_queue_path=tmp_path / "queue.jsonl",
            )

    def test_max_members_exceeded_raises(self, tmp_path: Path) -> None:
        panel = _panel("m1", "m2", "m3")
        with pytest.raises(ValueError, match="max_members"):
            JuryJudge(
                panel=panel,
                rubric=_rubric(),
                content_transmission_consent=True,
                providers={mid: ScriptedProvider([]) for mid in ("m1", "m2", "m3")},
                max_members=2,
                cache_path=tmp_path / "cache.json",
                human_queue_path=tmp_path / "queue.jsonl",
            )

    def test_member_samples_must_be_positive(self, tmp_path: Path) -> None:
        panel = _panel("m1", "m2")
        with pytest.raises(ValueError, match="member_samples"):
            JuryJudge(
                panel=panel,
                rubric=_rubric(),
                content_transmission_consent=True,
                providers={"m1": ScriptedProvider([]), "m2": ScriptedProvider([])},
                member_samples=0,
                cache_path=tmp_path / "cache.json",
                human_queue_path=tmp_path / "queue.jsonl",
            )

    def test_missing_provider_for_member_raises(self, tmp_path: Path) -> None:
        panel = _panel("m1", "m2")
        with pytest.raises(ValueError, match="no provider"):
            JuryJudge(
                panel=panel,
                rubric=_rubric(),
                content_transmission_consent=True,
                providers={"m1": ScriptedProvider([])},
                cache_path=tmp_path / "cache.json",
                human_queue_path=tmp_path / "queue.jsonl",
            )

    def test_all_members_excluded_raises(self, tmp_path: Path) -> None:
        panel = _panel("m1", "m3")  # both claude family
        with pytest.raises(ValueError, match="no voters left"):
            JuryJudge(
                panel=panel,
                rubric=_rubric(),
                content_transmission_consent=True,
                providers={"m1": ScriptedProvider([]), "m3": ScriptedProvider([])},
                target_model_family="claude-sonnet-5",
                cache_path=tmp_path / "cache.json",
                human_queue_path=tmp_path / "queue.jsonl",
            )


class TestFamilyExclusion:
    def test_matching_family_member_excluded(self, tmp_path: Path) -> None:
        panel = _panel("m1", "m2")  # m1=claude-sonnet-5, m2=gpt-4o-mini
        responses = [_structured({"accuracy": 0.9, "tone": 0.9})]
        jury = JuryJudge(
            panel=panel,
            rubric=_rubric(),
            content_transmission_consent=True,
            providers={"m1": ScriptedProvider(responses), "m2": ScriptedProvider([])},
            target_model_family="claude-opus-5",
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        assert [m.id for m in jury.active_members] == ["m2"]
        assert [m.id for m in jury.excluded_members] == ["m1"]

    def test_no_exclusion_when_family_differs(self, tmp_path: Path) -> None:
        panel = _panel("m1", "m2")
        jury = JuryJudge(
            panel=panel,
            rubric=_rubric(),
            content_transmission_consent=True,
            providers={"m1": ScriptedProvider([]), "m2": ScriptedProvider([])},
            target_model_family="gpt-4o",
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        assert len(jury.active_members) == 1
        assert jury.active_members[0].id == "m1"


class TestEvaluateAggregation:
    def test_high_agreement_yields_success(self, tmp_path: Path) -> None:
        panel = _panel("m1", "m2")
        providers: dict[str, ModelProvider] = {
            "m1": ScriptedProvider([_structured({"accuracy": 0.9, "tone": 0.9})]),
            "m2": ScriptedProvider([_structured({"accuracy": 0.85, "tone": 0.85})]),
        }
        jury = JuryJudge(
            panel=panel,
            rubric=_rubric(),
            content_transmission_consent=True,
            providers=providers,
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        result = jury.evaluate(_case(), _result())
        assert result.status == "success"
        assert result.label == "pass"
        assert result.metadata["effective_independent_judges"] == 2.0
        assert len(result.metadata["per_member"]) == 2

    def test_low_agreement_abstains_and_queues_human_review(self, tmp_path: Path) -> None:
        panel = _panel("m1", "m2")
        providers: dict[str, ModelProvider] = {
            "m1": ScriptedProvider([_structured({"accuracy": 0.95, "tone": 0.95})]),
            "m2": ScriptedProvider([_structured({"accuracy": 0.05, "tone": 0.05})]),
        }
        queue_path = tmp_path / "queue.jsonl"
        jury = JuryJudge(
            panel=panel,
            rubric=_rubric(),
            content_transmission_consent=True,
            providers=providers,
            abstain_threshold=0.99,
            cache_path=tmp_path / "cache.json",
            human_queue_path=queue_path,
        )
        result = jury.evaluate(_case(), _result())
        assert result.status == "skipped"
        assert result.label == "abstained"
        assert "jury_abstained" in result.failure_codes
        lines = queue_path.read_text().strip().splitlines()
        assert len(lines) == 1
        annotation = json.loads(lines[0])
        assert annotation["label"] == "pending_review"

    def test_evidence_refs_and_rationale_never_echo_case_content(self, tmp_path: Path) -> None:
        panel = _panel("m1", "m2")
        providers: dict[str, ModelProvider] = {
            "m1": ScriptedProvider([_structured({"accuracy": 0.9, "tone": 0.9})]),
            "m2": ScriptedProvider([_structured({"accuracy": 0.9, "tone": 0.9})]),
        }
        jury = JuryJudge(
            panel=panel,
            rubric=_rubric(),
            content_transmission_consent=True,
            providers=providers,
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        result = jury.evaluate(_case(), _result("Items can be returned within 30 days."))
        assert result.evidence_refs == ["case:case_001"]
        assert "30 days" not in (result.rationale or "")


class TestUntrustedMarking:
    def test_missing_certificate_marked_untrusted(self, tmp_path: Path) -> None:
        panel = _panel("m1", "m2")
        providers: dict[str, ModelProvider] = {
            "m1": ScriptedProvider([_structured({"accuracy": 0.9, "tone": 0.9})]),
            "m2": ScriptedProvider([_structured({"accuracy": 0.9, "tone": 0.9})]),
        }
        jury = JuryJudge(
            panel=panel,
            rubric=_rubric(),
            content_transmission_consent=True,
            providers=providers,
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        assert jury.is_trusted is False
        result = jury.evaluate(_case(), _result())
        assert "untrusted_judge" in result.failure_codes

    def test_trusted_certificate_removes_marker(self, tmp_path: Path) -> None:
        panel = _panel("m1", "m2")
        providers: dict[str, ModelProvider] = {
            "m1": ScriptedProvider([_structured({"accuracy": 0.9, "tone": 0.9})]),
            "m2": ScriptedProvider([_structured({"accuracy": 0.9, "tone": 0.9})]),
        }
        certificate = JudgeReliabilityCertificate(
            judge_id="jury_judge",
            judge_version="1.0.0",
            rubric_id="support_quality",
            rubric_version="1.0.0",
            provider="jury",
            model="claude-sonnet-5,gpt-4o-mini",
            gold_set_size=6,
            cohens_kappa=0.8,
            raw_agreement=0.9,
            kappa_threshold=0.6,
            is_trusted=True,
            bias_scan={},
            generated_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
        jury = JuryJudge(
            panel=panel,
            rubric=_rubric(),
            content_transmission_consent=True,
            providers=providers,
            certificate=certificate,
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        assert jury.is_trusted is True
        result = jury.evaluate(_case(), _result())
        assert "untrusted_judge" not in result.failure_codes


class TestErrorHandling:
    def test_member_provider_error_fails_whole_case_closed(self, tmp_path: Path) -> None:
        panel = _panel("m1", "m2")
        providers: dict[str, ModelProvider] = {
            "m1": ScriptedProvider([_structured({"accuracy": 0.9, "tone": 0.9})]),
            "m2": RaisingProvider(),
        }
        jury = JuryJudge(
            panel=panel,
            rubric=_rubric(),
            content_transmission_consent=True,
            providers=providers,
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        result = jury.evaluate(_case(), _result())
        assert result.status == "error"
        assert result.value is None
        assert "judge_provider_error" in result.failure_codes

    def test_cost_ceiling_exceeded_fails_closed(self, tmp_path: Path) -> None:
        panel = _panel("m1", "m2")
        providers: dict[str, ModelProvider] = {
            "m1": ScriptedProvider(
                [_structured({"accuracy": 0.9, "tone": 0.9})], cost_per_call=0.6
            ),
            "m2": ScriptedProvider(
                [_structured({"accuracy": 0.9, "tone": 0.9})], cost_per_call=0.6
            ),
        }
        jury = JuryJudge(
            panel=panel,
            rubric=_rubric(),
            content_transmission_consent=True,
            providers=providers,
            max_cost_usd=1.0,
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        result = jury.evaluate(_case(), _result())
        assert result.status == "error"
        assert "cost ceiling" in (result.rationale or "").lower()

    def test_cost_under_ceiling_succeeds(self, tmp_path: Path) -> None:
        panel = _panel("m1", "m2")
        providers: dict[str, ModelProvider] = {
            "m1": ScriptedProvider(
                [_structured({"accuracy": 0.9, "tone": 0.9})], cost_per_call=0.1
            ),
            "m2": ScriptedProvider(
                [_structured({"accuracy": 0.9, "tone": 0.9})], cost_per_call=0.1
            ),
        }
        jury = JuryJudge(
            panel=panel,
            rubric=_rubric(),
            content_transmission_consent=True,
            providers=providers,
            max_cost_usd=1.0,
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        result = jury.evaluate(_case(), _result())
        assert result.status == "success"


class TestMemberSelfConsistency:
    def test_member_samples_greater_than_one_uses_consensus_call(self, tmp_path: Path) -> None:
        # member_samples=2 -> each member does its own 2-sample order-swap self-consistency.
        panel = _panel("m1", "m2")
        providers: dict[str, ModelProvider] = {
            "m1": ScriptedProvider(
                [
                    _structured({"accuracy": 0.9, "tone": 0.9}),
                    _structured({"accuracy": 0.9, "tone": 0.9}),
                ]
            ),
            "m2": ScriptedProvider(
                [
                    _structured({"accuracy": 0.85, "tone": 0.85}),
                    _structured({"accuracy": 0.85, "tone": 0.85}),
                ]
            ),
        }
        jury = JuryJudge(
            panel=panel,
            rubric=_rubric(),
            content_transmission_consent=True,
            providers=providers,
            member_samples=2,
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        result = jury.evaluate(_case(), _result())
        assert result.status == "success"
        assert result.metadata["usage"]["samples"] == 2  # one consensus call per member
