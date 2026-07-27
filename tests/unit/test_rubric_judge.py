"""Unit tests for RubricJudge (Phase 2 §5c): aggregation, self-consistency, abstention, errors.

Uses ``ScriptedProvider`` — a fully controllable ``ModelProvider`` test double — rather than
``FakeProvider``, so tests can assert exact agreement/disagreement scenarios instead of relying on
FakeProvider's heuristic noise.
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
from auditlm_core.schemas.judge import JudgeReliabilityCertificate, RubricCriterion, RubricSpec
from auditlm_core.schemas.provider import ModelRequest, ModelResponse, TokenUsage
from auditlm_evaluators.judge.rubric_judge import RubricJudge


class ScriptedProvider:
    """Returns pre-scripted structured responses in call order, for precise test control."""

    name = "scripted"

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = list(responses)
        self.calls: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.calls.append(request)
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


class RaisingProvider:
    name = "raising"

    def complete(self, request: ModelRequest) -> ModelResponse:
        raise ProviderCallError("provider is down")


def _structured(scores: dict[str, float]) -> dict[str, Any]:
    return {
        "criteria": [
            {
                "id": cid,
                "verdict": "pass" if score >= 0.5 else "fail",
                "score": score,
                "rationale": "scripted",
                "evidence_refs": [],
            }
            for cid, score in scores.items()
        ],
        "overall_score": sum(scores.values()) / len(scores),
        "requires_human_review": False,
    }


def _rubric(**overrides: Any) -> RubricSpec:
    defaults: dict[str, Any] = {
        "id": "support_quality",
        "version": "1.0.0",
        "name": "Support quality",
        "pass_threshold": 0.7,
        "criteria": [
            RubricCriterion(id="accuracy", description="factually correct"),
            RubricCriterion(id="tone", description="polite"),
        ],
    }
    defaults.update(overrides)
    return RubricSpec(**defaults)


def _case() -> CaseSchema:
    return CaseSchema(
        id=CaseId("case_001"),
        input={"question": "What is your return policy?"},
        expected={"answer": "30 days"},
        tags=[],
        risk_level=RiskLevel.LOW,
    )


def _result(answer: str = "Items can be returned within 30 days.") -> TargetResult:
    return TargetResult(
        case_id=CaseId("case_001"), status=EvaluationStatus.SUCCESS, output={"answer": answer}
    )


def _trusted_certificate() -> JudgeReliabilityCertificate:
    return JudgeReliabilityCertificate(
        judge_id="rubric_judge",
        judge_version="1.0.0",
        rubric_id="support_quality",
        rubric_version="1.0.0",
        provider="scripted",
        model="claude-sonnet-5",
        gold_set_size=6,
        cohens_kappa=0.8,
        raw_agreement=0.9,
        kappa_threshold=0.6,
        is_trusted=True,
        bias_scan={},
        generated_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


class TestConsentGate:
    def test_missing_consent_raises(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="content_transmission_consent"):
            RubricJudge(
                provider=ScriptedProvider([]),
                rubric=_rubric(),
                content_transmission_consent=False,
                model="claude-sonnet-5",
                cache_path=tmp_path / "cache.json",
                human_queue_path=tmp_path / "queue.jsonl",
            )

    def test_samples_must_be_positive(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="samples"):
            RubricJudge(
                provider=ScriptedProvider([]),
                rubric=_rubric(),
                content_transmission_consent=True,
                model="claude-sonnet-5",
                samples=0,
                cache_path=tmp_path / "cache.json",
                human_queue_path=tmp_path / "queue.jsonl",
            )


class TestAggregationAndConfidence:
    def test_high_agreement_yields_success(self, tmp_path: Path) -> None:
        responses = [_structured({"accuracy": 0.9, "tone": 0.9}) for _ in range(3)]
        judge = RubricJudge(
            provider=ScriptedProvider(responses),
            rubric=_rubric(),
            content_transmission_consent=True,
            model="claude-sonnet-5",
            samples=3,
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        result = judge.evaluate(_case(), _result())
        assert result.status == "success"
        assert result.label == "pass"
        assert result.value is True
        assert result.confidence is not None
        assert result.confidence > 0.9

    def test_low_agreement_abstains_and_queues_human_review(self, tmp_path: Path) -> None:
        responses = [
            _structured({"accuracy": 0.95, "tone": 0.95}),
            _structured({"accuracy": 0.1, "tone": 0.9}),
            _structured({"accuracy": 0.9, "tone": 0.1}),
        ]
        queue_path = tmp_path / "queue.jsonl"
        judge = RubricJudge(
            provider=ScriptedProvider(responses),
            rubric=_rubric(),
            content_transmission_consent=True,
            model="claude-sonnet-5",
            samples=3,
            abstain_threshold=0.9,
            cache_path=tmp_path / "cache.json",
            human_queue_path=queue_path,
        )
        result = judge.evaluate(_case(), _result())
        assert result.status == "skipped"
        assert result.label == "abstained"
        assert "judge_abstained" in result.failure_codes

        lines = queue_path.read_text().strip().splitlines()
        assert len(lines) == 1
        annotation = json.loads(lines[0])
        assert annotation["label"] == "pending_review"
        assert annotation["reviewer"] == "unassigned"
        assert annotation["subject_id"] == "case_001"

    def test_evaluate_with_order_does_not_queue_human_review(self, tmp_path: Path) -> None:
        # A single sample always has trivial (1.0) per-criterion agreement — there is nothing to
        # disagree with itself — so an abstain_threshold above 1.0 is used to force the abstention
        # branch anyway, isolating what's actually under test: evaluate_with_order() must never
        # write to the human queue even when it does abstain.
        responses = [_structured({"accuracy": 0.1, "tone": 0.9})]
        queue_path = tmp_path / "queue.jsonl"
        judge = RubricJudge(
            provider=ScriptedProvider(responses),
            rubric=_rubric(),
            content_transmission_consent=True,
            model="claude-sonnet-5",
            abstain_threshold=1.5,
            cache_path=tmp_path / "cache.json",
            human_queue_path=queue_path,
        )
        result = judge.evaluate_with_order(_case(), _result(), ["accuracy", "tone"])
        assert result.status == "skipped"
        assert not queue_path.exists()


class TestErrorHandling:
    def test_provider_error_fails_closed(self, tmp_path: Path) -> None:
        judge = RubricJudge(
            provider=RaisingProvider(),
            rubric=_rubric(),
            content_transmission_consent=True,
            model="claude-sonnet-5",
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        result = judge.evaluate(_case(), _result())
        assert result.status == "error"
        assert result.value is None
        assert "judge_provider_error" in result.failure_codes

    def test_provider_error_is_never_silently_pass(self, tmp_path: Path) -> None:
        judge = RubricJudge(
            provider=RaisingProvider(),
            rubric=_rubric(),
            content_transmission_consent=True,
            model="claude-sonnet-5",
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        result = judge.evaluate(_case(), _result())
        assert result.value is not True
        assert result.status != "success"


class TestCertificateTrust:
    def test_missing_certificate_marked_untrusted(self, tmp_path: Path) -> None:
        responses = [_structured({"accuracy": 0.9, "tone": 0.9}) for _ in range(3)]
        judge = RubricJudge(
            provider=ScriptedProvider(responses),
            rubric=_rubric(),
            content_transmission_consent=True,
            model="claude-sonnet-5",
            samples=3,
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        assert judge.is_trusted is False
        result = judge.evaluate(_case(), _result())
        assert "untrusted_judge" in result.failure_codes
        assert result.metadata["untrusted_judge"] is True

    def test_trusted_certificate_removes_untrusted_marker(self, tmp_path: Path) -> None:
        responses = [_structured({"accuracy": 0.9, "tone": 0.9}) for _ in range(3)]
        judge = RubricJudge(
            provider=ScriptedProvider(responses),
            rubric=_rubric(),
            content_transmission_consent=True,
            model="claude-sonnet-5",
            samples=3,
            certificate=_trusted_certificate(),
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        assert judge.is_trusted is True
        result = judge.evaluate(_case(), _result())
        assert "untrusted_judge" not in result.failure_codes


class TestCachingAndRedaction:
    def test_repeat_evaluation_uses_cache(self, tmp_path: Path) -> None:
        responses = [_structured({"accuracy": 0.9, "tone": 0.9}) for _ in range(3)]
        provider = ScriptedProvider(responses)
        judge = RubricJudge(
            provider=provider,
            rubric=_rubric(),
            content_transmission_consent=True,
            model="claude-sonnet-5",
            samples=3,
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        judge.evaluate(_case(), _result())
        assert len(provider.calls) == 3

        # Second evaluation of the identical case/output must hit the cache, not the provider —
        # ScriptedProvider would raise (out of responses) if it were called again.
        result = judge.evaluate(_case(), _result())
        assert result.status == "success"
        assert len(provider.calls) == 3

    def test_redact_hook_applied_before_prompting(self, tmp_path: Path) -> None:
        responses = [_structured({"accuracy": 0.9, "tone": 0.9}) for _ in range(3)]
        provider = ScriptedProvider(responses)
        judge = RubricJudge(
            provider=provider,
            rubric=_rubric(),
            content_transmission_consent=True,
            model="claude-sonnet-5",
            samples=3,
            redact=lambda text: text.replace("30 days", "[REDACTED]"),
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        judge.evaluate(_case(), _result("Items can be returned within 30 days."))
        assert all("30 days" not in call.prompt for call in provider.calls)
        assert all("[REDACTED]" in call.prompt for call in provider.calls)


class TestUsageAccounting:
    def test_usage_totals_sum_across_samples(self, tmp_path: Path) -> None:
        responses = [_structured({"accuracy": 0.9, "tone": 0.9}) for _ in range(3)]
        judge = RubricJudge(
            provider=ScriptedProvider(responses),
            rubric=_rubric(),
            content_transmission_consent=True,
            model="claude-sonnet-5",
            samples=3,
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        result = judge.evaluate(_case(), _result())
        usage = result.metadata["usage"]
        assert usage["input_tokens"] == 30
        assert usage["output_tokens"] == 15
        assert usage["samples"] == 3
        assert usage["cache_hits"] == 0


class TestEvidenceAndRationale:
    def test_evidence_refs_point_to_case_only(self, tmp_path: Path) -> None:
        responses = [_structured({"accuracy": 0.9, "tone": 0.9}) for _ in range(3)]
        judge = RubricJudge(
            provider=ScriptedProvider(responses),
            rubric=_rubric(),
            content_transmission_consent=True,
            model="claude-sonnet-5",
            samples=3,
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        result = judge.evaluate(_case(), _result())
        assert result.evidence_refs == ["case:case_001"]

    def test_rationale_never_echoes_case_content(self, tmp_path: Path) -> None:
        responses = [_structured({"accuracy": 0.9, "tone": 0.9}) for _ in range(3)]
        judge = RubricJudge(
            provider=ScriptedProvider(responses),
            rubric=_rubric(),
            content_transmission_consent=True,
            model="claude-sonnet-5",
            samples=3,
            cache_path=tmp_path / "cache.json",
            human_queue_path=tmp_path / "queue.jsonl",
        )
        result = judge.evaluate(_case(), _result("Items can be returned within 30 days."))
        assert result.rationale is not None
        assert "30 days" not in result.rationale
