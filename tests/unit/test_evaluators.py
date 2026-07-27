"""Unit tests for deterministic evaluators, the rubric judge registry wiring (Phase 1+2)."""

from __future__ import annotations

import builtins
import json
from pathlib import Path

import pytest

from auditlm_core.providers.fake import FakeProvider
from auditlm_core.schemas.enums import EvaluationStatus
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.ids import CaseId
from auditlm_evaluators.deterministic import ContainsEvaluator, ExactMatchEvaluator
from auditlm_evaluators.judge.jury_judge import JuryJudge
from auditlm_evaluators.judge.rubric_judge import RubricJudge
from auditlm_evaluators.rag.claim_attribution import RagFaithfulnessEvaluator
from auditlm_evaluators.rag.retrieval_metrics import RetrievalMetricEvaluator
from auditlm_evaluators.registry import UnknownEvaluatorError, build_provider, get_evaluator
from tests.unit.factories import make_test_case

RUBRIC_PATH = str(Path(__file__).parents[2] / "examples" / "rubric_support_quality.json")
PANEL_PATH = str(Path(__file__).parents[2] / "examples" / "panel_two_family.json")
RAG_RUBRIC_PATH = str(Path(__file__).parents[2] / "examples" / "rag_faithfulness_rubric.json")


def _result(output: dict[str, object]) -> TargetResult:
    return TargetResult(case_id=CaseId("case_001"), status=EvaluationStatus.SUCCESS, output=output)


class TestExactMatchEvaluator:
    def test_passes_on_exact_match(self) -> None:
        evaluator = ExactMatchEvaluator()
        case = make_test_case()
        result = evaluator.evaluate(case, _result({"answer": "30 days."}))
        assert result.value is True
        assert result.normalized_score == 1.0
        assert result.label == "match"
        assert result.failure_codes == []

    def test_fails_on_mismatch(self) -> None:
        evaluator = ExactMatchEvaluator()
        case = make_test_case()
        result = evaluator.evaluate(case, _result({"answer": "60 days."}))
        assert result.value is False
        assert result.normalized_score == 0.0
        assert result.label == "mismatch"
        assert result.failure_codes == ["value_mismatch"]

    def test_case_insensitive_option(self) -> None:
        evaluator = ExactMatchEvaluator(case_sensitive=False)
        case = make_test_case()
        result = evaluator.evaluate(case, _result({"answer": "30 DAYS."}))
        assert result.value is True

    def test_missing_field_does_not_raise(self) -> None:
        evaluator = ExactMatchEvaluator()
        case = make_test_case()
        result = evaluator.evaluate(case, _result({}))
        assert result.value is False

    def test_rationale_never_echoes_compared_values(self) -> None:
        evaluator = ExactMatchEvaluator()
        case = make_test_case()
        result = evaluator.evaluate(case, _result({"answer": "60 days."}))
        assert "30 days" not in (result.rationale or "")
        assert "60 days" not in (result.rationale or "")

    def test_evidence_refs_point_to_case(self) -> None:
        evaluator = ExactMatchEvaluator()
        case = make_test_case()
        result = evaluator.evaluate(case, _result({"answer": "30 days."}))
        assert result.evidence_refs == [f"case:{case.id}"]


class TestContainsEvaluator:
    def test_passes_when_substring_present(self) -> None:
        evaluator = ContainsEvaluator()
        case = make_test_case()
        result = evaluator.evaluate(case, _result({"answer": "Our policy: 30 days. Enjoy!"}))
        assert result.value is True
        assert result.label == "contains"

    def test_fails_when_substring_absent(self) -> None:
        evaluator = ContainsEvaluator()
        case = make_test_case()
        result = evaluator.evaluate(case, _result({"answer": "60 days."}))
        assert result.value is False
        assert result.failure_codes == ["substring_not_found"]

    def test_empty_expected_never_matches(self) -> None:
        evaluator = ContainsEvaluator(field="missing_field")
        case = make_test_case()
        result = evaluator.evaluate(case, _result({"missing_field": "anything"}))
        assert result.value is False


class TestEvaluatorRegistry:
    def test_get_exact_match(self) -> None:
        evaluator = get_evaluator("exact_match")
        assert isinstance(evaluator, ExactMatchEvaluator)

    def test_get_contains_with_config(self) -> None:
        evaluator = get_evaluator("contains", {"field": "citation", "case_sensitive": False})
        assert isinstance(evaluator, ContainsEvaluator)
        assert evaluator.field == "citation"
        assert evaluator.case_sensitive is False

    def test_unknown_evaluator_raises(self) -> None:
        with pytest.raises(UnknownEvaluatorError):
            get_evaluator("does_not_exist")


class TestBuildProvider:
    def test_fake_provider(self) -> None:
        provider = build_provider("fake")
        assert isinstance(provider, FakeProvider)

    def test_unsupported_provider_raises(self) -> None:
        with pytest.raises(UnknownEvaluatorError, match="Unsupported judge provider"):
            build_provider("does-not-exist")

    def test_anthropic_provider_requires_api_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        from auditlm_core.providers.errors import ProviderAuthError

        with pytest.raises(ProviderAuthError):
            build_provider("anthropic")

    def test_anthropic_provider_missing_package_raises_unknown_evaluator(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        real_import = builtins.__import__

        def fake_import(name: str, *args: object, **kwargs: object) -> object:
            if name == "auditlm_provider_anthropic":
                raise ImportError("simulated: package not installed")
            return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(builtins, "__import__", fake_import)
        with pytest.raises(UnknownEvaluatorError, match="auditlm-provider-anthropic"):
            build_provider("anthropic")

    def test_openai_compatible_provider_requires_api_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        from auditlm_core.providers.errors import ProviderAuthError

        with pytest.raises(ProviderAuthError):
            build_provider("openai_compatible")

    def test_openai_compatible_provider_missing_package_raises_unknown_evaluator(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        real_import = builtins.__import__

        def fake_import(name: str, *args: object, **kwargs: object) -> object:
            if name == "auditlm_provider_openai_compatible":
                raise ImportError("simulated: package not installed")
            return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(builtins, "__import__", fake_import)
        with pytest.raises(UnknownEvaluatorError, match="auditlm-provider-openai-compatible"):
            build_provider("openai_compatible")


class TestRubricJudgeRegistry:
    def test_builds_judge_with_fake_provider(self, tmp_path: Path) -> None:
        evaluator = get_evaluator(
            "rubric_judge",
            {
                "provider": "fake",
                "rubric_path": RUBRIC_PATH,
                "content_transmission_consent": True,
                "cache_path": str(tmp_path / "cache.json"),
                "human_queue_path": str(tmp_path / "queue.jsonl"),
            },
        )
        assert isinstance(evaluator, RubricJudge)
        assert isinstance(evaluator.provider, FakeProvider)
        assert evaluator.rubric.id == "support_quality"
        assert evaluator.certificate is None

    def test_missing_rubric_path_raises(self) -> None:
        with pytest.raises(UnknownEvaluatorError, match="rubric_path"):
            get_evaluator("rubric_judge", {"provider": "fake"})

    def test_missing_rubric_file_raises_unknown_evaluator_error(self, tmp_path: Path) -> None:
        # Regression: build_provider's ProviderError and file-loading errors used to escape
        # get_evaluator() as raw exceptions instead of the documented UnknownEvaluatorError.
        with pytest.raises(UnknownEvaluatorError, match="Could not load"):
            get_evaluator(
                "rubric_judge",
                {
                    "provider": "fake",
                    "rubric_path": str(tmp_path / "missing.json"),
                    "content_transmission_consent": True,
                },
            )

    def test_missing_anthropic_api_key_raises_unknown_evaluator_error(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        # Regression: an unauthenticated AnthropicProvider raised ProviderAuthError, which
        # get_evaluator() did not catch, crashing callers instead of a clean UnknownEvaluatorError.
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        with pytest.raises(UnknownEvaluatorError, match="ANTHROPIC_API_KEY"):
            get_evaluator(
                "rubric_judge",
                {
                    "provider": "anthropic",
                    "rubric_path": RUBRIC_PATH,
                    "content_transmission_consent": True,
                    "cache_path": str(tmp_path / "cache.json"),
                    "human_queue_path": str(tmp_path / "queue.jsonl"),
                },
            )

    def test_missing_consent_raises_unknown_evaluator_error(self, tmp_path: Path) -> None:
        with pytest.raises(UnknownEvaluatorError, match="content_transmission_consent"):
            get_evaluator(
                "rubric_judge",
                {
                    "provider": "fake",
                    "rubric_path": RUBRIC_PATH,
                    "cache_path": str(tmp_path / "cache.json"),
                    "human_queue_path": str(tmp_path / "queue.jsonl"),
                },
            )

    def test_passthrough_config_applied(self, tmp_path: Path) -> None:
        evaluator = get_evaluator(
            "rubric_judge",
            {
                "provider": "fake",
                "rubric_path": RUBRIC_PATH,
                "content_transmission_consent": True,
                "field": "response",
                "samples": 5,
                "abstain_threshold": 0.8,
                "cache_path": str(tmp_path / "cache.json"),
                "human_queue_path": str(tmp_path / "queue.jsonl"),
            },
        )
        assert isinstance(evaluator, RubricJudge)
        assert evaluator.field == "response"
        assert evaluator.samples == 5
        assert evaluator.abstain_threshold == 0.8

    def test_certificate_path_loaded(self, tmp_path: Path) -> None:
        certificate_path = tmp_path / "certificate.json"
        certificate_path.write_text(
            json.dumps(
                {
                    "judge_id": "rubric_judge",
                    "judge_version": "1.0.0",
                    "rubric_id": "support_quality",
                    "rubric_version": "1.0.0",
                    "provider": "fake",
                    "model": "claude-sonnet-5",
                    "gold_set_size": 4,
                    "cohens_kappa": 0.9,
                    "raw_agreement": 0.95,
                    "kappa_threshold": 0.6,
                    "is_trusted": True,
                    "bias_scan": {},
                    "generated_at": "2026-01-01T00:00:00Z",
                    "metadata": {},
                }
            )
        )
        evaluator = get_evaluator(
            "rubric_judge",
            {
                "provider": "fake",
                "rubric_path": RUBRIC_PATH,
                "certificate_path": str(certificate_path),
                "content_transmission_consent": True,
                "cache_path": str(tmp_path / "cache.json"),
                "human_queue_path": str(tmp_path / "queue.jsonl"),
            },
        )
        assert isinstance(evaluator, RubricJudge)
        assert evaluator.certificate is not None
        assert evaluator.certificate.is_trusted is True
        assert evaluator.is_trusted is True

    def test_unsupported_provider_raises(self, tmp_path: Path) -> None:
        with pytest.raises(UnknownEvaluatorError, match="Unsupported judge provider"):
            get_evaluator(
                "rubric_judge",
                {
                    "provider": "does-not-exist",
                    "rubric_path": RUBRIC_PATH,
                    "content_transmission_consent": True,
                    "cache_path": str(tmp_path / "cache.json"),
                    "human_queue_path": str(tmp_path / "queue.jsonl"),
                },
            )


class TestJuryRegistry:
    def test_builds_jury_with_fake_providers(self, tmp_path: Path) -> None:
        evaluator = get_evaluator(
            "jury",
            {
                "panel_path": PANEL_PATH,
                "rubric_path": RUBRIC_PATH,
                "content_transmission_consent": True,
                "cache_path": str(tmp_path / "cache.json"),
                "human_queue_path": str(tmp_path / "queue.jsonl"),
            },
        )
        assert isinstance(evaluator, JuryJudge)
        assert {m.id for m in evaluator.active_members} == {"claude-member", "openai-member"}

    def test_missing_panel_path_raises(self) -> None:
        with pytest.raises(UnknownEvaluatorError, match="panel_path"):
            get_evaluator("jury", {"rubric_path": RUBRIC_PATH})

    def test_missing_rubric_path_raises(self) -> None:
        with pytest.raises(UnknownEvaluatorError, match="rubric_path"):
            get_evaluator("jury", {"panel_path": PANEL_PATH})

    def test_missing_panel_file_raises_unknown_evaluator_error(self, tmp_path: Path) -> None:
        with pytest.raises(UnknownEvaluatorError, match="Could not load"):
            get_evaluator(
                "jury",
                {
                    "panel_path": str(tmp_path / "missing.json"),
                    "rubric_path": RUBRIC_PATH,
                    "content_transmission_consent": True,
                },
            )

    def test_missing_consent_raises_unknown_evaluator_error(self, tmp_path: Path) -> None:
        with pytest.raises(UnknownEvaluatorError, match="content_transmission_consent"):
            get_evaluator(
                "jury",
                {
                    "panel_path": PANEL_PATH,
                    "rubric_path": RUBRIC_PATH,
                    "cache_path": str(tmp_path / "cache.json"),
                    "human_queue_path": str(tmp_path / "queue.jsonl"),
                },
            )

    def test_passthrough_config_applied(self, tmp_path: Path) -> None:
        evaluator = get_evaluator(
            "jury",
            {
                "panel_path": PANEL_PATH,
                "rubric_path": RUBRIC_PATH,
                "content_transmission_consent": True,
                "member_samples": 2,
                "abstain_threshold": 0.8,
                "max_cost_usd": 5.0,
                "cache_path": str(tmp_path / "cache.json"),
                "human_queue_path": str(tmp_path / "queue.jsonl"),
            },
        )
        assert isinstance(evaluator, JuryJudge)
        assert evaluator.member_samples == 2
        assert evaluator.abstain_threshold == 0.8
        assert evaluator.max_cost_usd == 5.0

    def test_family_exclusion_via_target_model_family(self, tmp_path: Path) -> None:
        evaluator = get_evaluator(
            "jury",
            {
                "panel_path": PANEL_PATH,
                "rubric_path": RUBRIC_PATH,
                "content_transmission_consent": True,
                "target_model_family": "claude-opus-5",
                "cache_path": str(tmp_path / "cache.json"),
                "human_queue_path": str(tmp_path / "queue.jsonl"),
            },
        )
        assert isinstance(evaluator, JuryJudge)
        assert [m.id for m in evaluator.active_members] == ["openai-member"]

    def test_missing_openai_api_key_raises_unknown_evaluator_error(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        panel_path = tmp_path / "panel.json"
        panel_path.write_text(
            json.dumps(
                {
                    "id": "p",
                    "version": "1",
                    "name": "p",
                    "members": [
                        {"id": "m1", "provider": "openai_compatible", "model": "gpt-4o-mini"}
                    ],
                }
            )
        )
        with pytest.raises(UnknownEvaluatorError, match="OPENAI_API_KEY"):
            get_evaluator(
                "jury",
                {
                    "panel_path": str(panel_path),
                    "rubric_path": RUBRIC_PATH,
                    "content_transmission_consent": True,
                    "cache_path": str(tmp_path / "cache.json"),
                    "human_queue_path": str(tmp_path / "queue.jsonl"),
                },
            )


class TestRetrievalMetricRegistry:
    def test_get_retrieval_metric_with_config(self) -> None:
        evaluator = get_evaluator(
            "retrieval_metric", {"metric": "context_recall", "threshold": 0.6}
        )
        assert isinstance(evaluator, RetrievalMetricEvaluator)
        assert evaluator.metric == "context_recall"
        assert evaluator.threshold == 0.6

    def test_unknown_metric_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="Unknown retrieval metric"):
            get_evaluator("retrieval_metric", {"metric": "bogus"})

    def test_missing_metric_kwarg_raises_type_error(self) -> None:
        with pytest.raises(TypeError):
            get_evaluator("retrieval_metric", {})


class TestRagClaimsRegistry:
    def test_builds_evaluator_with_fake_provider(self, tmp_path: Path) -> None:
        evaluator = get_evaluator(
            "rag_claims",
            {
                "provider": "fake",
                "rubric_path": RAG_RUBRIC_PATH,
                "content_transmission_consent": True,
                "cache_path": str(tmp_path / "cache.json"),
                "human_queue_path": str(tmp_path / "queue.jsonl"),
            },
        )
        assert isinstance(evaluator, RagFaithfulnessEvaluator)
        assert isinstance(evaluator.judge, RubricJudge)
        assert isinstance(evaluator.judge.provider, FakeProvider)
        assert evaluator.judge.rubric.id == "rag_faithfulness"

    def test_missing_rubric_path_raises(self) -> None:
        with pytest.raises(UnknownEvaluatorError, match="rubric_path"):
            get_evaluator("rag_claims", {"provider": "fake"})

    def test_missing_rubric_file_raises_unknown_evaluator_error(self, tmp_path: Path) -> None:
        with pytest.raises(UnknownEvaluatorError, match="Could not load"):
            get_evaluator(
                "rag_claims",
                {
                    "provider": "fake",
                    "rubric_path": str(tmp_path / "missing.json"),
                    "content_transmission_consent": True,
                },
            )

    def test_missing_consent_raises_unknown_evaluator_error(self, tmp_path: Path) -> None:
        with pytest.raises(UnknownEvaluatorError, match="content_transmission_consent"):
            get_evaluator(
                "rag_claims",
                {
                    "provider": "fake",
                    "rubric_path": RAG_RUBRIC_PATH,
                    "cache_path": str(tmp_path / "cache.json"),
                    "human_queue_path": str(tmp_path / "queue.jsonl"),
                },
            )

    def test_missing_anthropic_api_key_raises_unknown_evaluator_error(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        with pytest.raises(UnknownEvaluatorError, match="ANTHROPIC_API_KEY"):
            get_evaluator(
                "rag_claims",
                {
                    "provider": "anthropic",
                    "rubric_path": RAG_RUBRIC_PATH,
                    "content_transmission_consent": True,
                    "cache_path": str(tmp_path / "cache.json"),
                    "human_queue_path": str(tmp_path / "queue.jsonl"),
                },
            )

    def test_rag_field_config_scoped_to_evaluator_not_judge(self, tmp_path: Path) -> None:
        # rag_claims' own 'field'/'contexts_field'/'max_claims' must not be forwarded to
        # RubricJudge's constructor (whose 'field' means something different: which output key
        # judge.evaluate() itself grades, a method this evaluator never calls).
        evaluator = get_evaluator(
            "rag_claims",
            {
                "provider": "fake",
                "rubric_path": RAG_RUBRIC_PATH,
                "content_transmission_consent": True,
                "field": "response_text",
                "contexts_field": "chunks",
                "max_claims": 5,
                "cache_path": str(tmp_path / "cache.json"),
                "human_queue_path": str(tmp_path / "queue.jsonl"),
            },
        )
        assert isinstance(evaluator, RagFaithfulnessEvaluator)
        assert evaluator.field == "response_text"
        assert evaluator.contexts_field == "chunks"
        assert evaluator.max_claims == 5
        assert evaluator.judge.field == "answer"

    def test_certificate_path_loaded(self, tmp_path: Path) -> None:
        certificate_path = tmp_path / "certificate.json"
        certificate_path.write_text(
            json.dumps(
                {
                    "judge_id": "rubric_judge",
                    "judge_version": "1.0.0",
                    "rubric_id": "rag_faithfulness",
                    "rubric_version": "1.0.0",
                    "provider": "fake",
                    "model": "claude-sonnet-5",
                    "gold_set_size": 4,
                    "cohens_kappa": 0.9,
                    "raw_agreement": 0.95,
                    "kappa_threshold": 0.6,
                    "is_trusted": True,
                    "bias_scan": {},
                    "generated_at": "2026-01-01T00:00:00Z",
                    "metadata": {},
                }
            )
        )
        evaluator = get_evaluator(
            "rag_claims",
            {
                "provider": "fake",
                "rubric_path": RAG_RUBRIC_PATH,
                "certificate_path": str(certificate_path),
                "content_transmission_consent": True,
                "cache_path": str(tmp_path / "cache.json"),
                "human_queue_path": str(tmp_path / "queue.jsonl"),
            },
        )
        assert isinstance(evaluator, RagFaithfulnessEvaluator)
        assert evaluator.judge.is_trusted is True
