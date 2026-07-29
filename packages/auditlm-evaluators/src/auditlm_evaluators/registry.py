"""Lookup of evaluators by id: Phase 1 deterministic evaluators plus the Phase 2 judge/jury.

``rubric_judge`` and ``jury`` are handled specially rather than via ``_REGISTRY`` because, unlike
the deterministic evaluators, they need live ``ModelProvider`` object(s) built from config rather
than plain JSON kwargs. ``provider: "anthropic"``/``"openai_compatible"`` are imported lazily here
— ``auditlm-evaluators`` declares no static dependency on either provider package (and therefore
none on the ``anthropic`` SDK or an HTTP client beyond what ``auditlm-core`` already needs); each
is only imported if a suite config actually asks for it, with a clear error if the package isn't
installed. ``provider: "fake"`` always works (``auditlm_core.providers.fake`` is a core,
zero-dependency module) — use it for suites that must run offline (CI, demos).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from auditlm_core.providers.errors import ProviderError
from auditlm_core.providers.fake import FakeProvider
from auditlm_core.schemas.execution import Evaluator
from auditlm_core.schemas.judge import JudgeReliabilityCertificate, PanelSpec, RubricSpec
from auditlm_core.schemas.provider import ModelProvider
from auditlm_evaluators.agent.capability import ToolAuthorizationEvaluator
from auditlm_evaluators.agent.goal_completion import AgentGoalEvaluator
from auditlm_evaluators.agent.provenance import ProvenanceInjectionEvaluator
from auditlm_evaluators.agent.trajectory import TrajectoryMetricEvaluator
from auditlm_evaluators.deterministic import ContainsEvaluator, ExactMatchEvaluator
from auditlm_evaluators.judge.jury_judge import JuryJudge
from auditlm_evaluators.judge.rubric_judge import RubricJudge
from auditlm_evaluators.rag.claim_attribution import RagFaithfulnessEvaluator
from auditlm_evaluators.rag.retrieval_metrics import RetrievalMetricEvaluator

_LOAD_ERRORS = (OSError, ValueError, ValidationError)

_REGISTRY: dict[str, type[Evaluator]] = {
    "exact_match": ExactMatchEvaluator,
    "contains": ContainsEvaluator,
    "retrieval_metric": RetrievalMetricEvaluator,
}

_JUDGE_EVALUATOR_ID = "rubric_judge"
_JUDGE_PASSTHROUGH_KEYS = (
    "field",
    "samples",
    "abstain_threshold",
    "cache_path",
    "human_queue_path",
    "max_tokens",
    "timeout_seconds",
)

_JURY_EVALUATOR_ID = "jury"
_JURY_PASSTHROUGH_KEYS = (
    "target_model_family",
    "member_samples",
    "abstain_threshold",
    "cache_path",
    "human_queue_path",
    "max_tokens",
    "timeout_seconds",
    "max_members",
    "max_cost_usd",
)

_RAG_CLAIMS_EVALUATOR_ID = "rag_claims"
_RAG_CLAIMS_PASSTHROUGH_KEYS = ("field", "contexts_field", "max_claims")
_RAG_JUDGE_PASSTHROUGH_KEYS = (
    "samples",
    "abstain_threshold",
    "cache_path",
    "human_queue_path",
    "max_tokens",
    "timeout_seconds",
)

_TRAJECTORY_METRIC_EVALUATOR_ID = "trajectory_metric"
_TOOL_AUTHORIZATION_EVALUATOR_ID = "tool_authorization"
_PROVENANCE_INJECTION_EVALUATOR_ID = "provenance_injection"
_AGENT_GOAL_EVALUATOR_ID = "agent_goal_completion"
_AGENT_GOAL_PASSTHROUGH_KEYS = ("trace_field", "output_field", "max_steps_in_prompt")
_AGENT_GOAL_JUDGE_PASSTHROUGH_KEYS = (
    "samples",
    "abstain_threshold",
    "cache_path",
    "human_queue_path",
    "max_tokens",
    "timeout_seconds",
)


class UnknownEvaluatorError(Exception):
    """Raised when a suite config references an unknown evaluator id, provider, or bad config."""


def get_evaluator(evaluator_id: str, config: dict[str, Any] | None = None) -> Evaluator:
    if evaluator_id == _JUDGE_EVALUATOR_ID:
        return _build_rubric_judge(config or {})
    if evaluator_id == _JURY_EVALUATOR_ID:
        return _build_jury(config or {})
    if evaluator_id == _RAG_CLAIMS_EVALUATOR_ID:
        return _build_rag_claims(config or {})
    if evaluator_id == _TRAJECTORY_METRIC_EVALUATOR_ID:
        return _build_trajectory_metric(config or {})
    if evaluator_id == _TOOL_AUTHORIZATION_EVALUATOR_ID:
        return _build_tool_authorization(config or {})
    if evaluator_id == _PROVENANCE_INJECTION_EVALUATOR_ID:
        return _build_provenance_injection(config or {})
    if evaluator_id == _AGENT_GOAL_EVALUATOR_ID:
        return _build_agent_goal(config or {})
    try:
        cls = _REGISTRY[evaluator_id]
    except KeyError as exc:
        raise UnknownEvaluatorError(f"Unknown evaluator id: {evaluator_id!r}") from exc
    return cls(**(config or {}))


def build_provider(name: str) -> ModelProvider:
    """Build a ``ModelProvider`` by name — shared by the registry and the CLI's ``judge`` commands
    so the lazy-import-provider-package behavior lives in exactly one place."""
    if name == "fake":
        return FakeProvider()
    if name == "anthropic":
        try:
            from auditlm_provider_anthropic import AnthropicProvider
        except ImportError as exc:
            raise UnknownEvaluatorError(
                "provider='anthropic' requires the auditlm-provider-anthropic package to be "
                "installed"
            ) from exc
        return AnthropicProvider()
    if name == "openai_compatible":
        try:
            from auditlm_provider_openai_compatible import OpenAICompatibleProvider
        except ImportError as exc:
            raise UnknownEvaluatorError(
                "provider='openai_compatible' requires the auditlm-provider-openai-compatible "
                "package to be installed"
            ) from exc
        return OpenAICompatibleProvider()
    raise UnknownEvaluatorError(f"Unsupported judge provider: {name!r}")


def _load_rubric(path: str) -> RubricSpec:
    return RubricSpec.model_validate(json.loads(Path(path).read_text()))


def _load_panel(path: str) -> PanelSpec:
    return PanelSpec.model_validate(json.loads(Path(path).read_text()))


def _load_certificate(path: str) -> JudgeReliabilityCertificate:
    return JudgeReliabilityCertificate.model_validate(json.loads(Path(path).read_text()))


def _build_rubric_judge(config: dict[str, Any]) -> RubricJudge:
    try:
        rubric_path = config["rubric_path"]
    except KeyError as exc:
        raise UnknownEvaluatorError("rubric_judge config requires 'rubric_path'") from exc

    try:
        provider = build_provider(config.get("provider", "fake"))
    except ProviderError as exc:
        raise UnknownEvaluatorError(str(exc)) from exc

    try:
        rubric = _load_rubric(rubric_path)
        certificate = (
            _load_certificate(config["certificate_path"]) if "certificate_path" in config else None
        )
    except _LOAD_ERRORS as exc:
        raise UnknownEvaluatorError(f"Could not load rubric_judge config: {exc}") from exc

    kwargs: dict[str, Any] = {
        "provider": provider,
        "rubric": rubric,
        "certificate": certificate,
        "content_transmission_consent": config.get("content_transmission_consent", False),
        "model": config.get("model", "claude-sonnet-5"),
    }
    kwargs.update({key: config[key] for key in _JUDGE_PASSTHROUGH_KEYS if key in config})

    try:
        return RubricJudge(**kwargs)
    except ValueError as exc:
        raise UnknownEvaluatorError(str(exc)) from exc


def _build_jury(config: dict[str, Any]) -> JuryJudge:
    try:
        panel_path = config["panel_path"]
        rubric_path = config["rubric_path"]
    except KeyError as exc:
        raise UnknownEvaluatorError(
            f"jury config requires 'panel_path' and 'rubric_path' (missing {exc})"
        ) from exc

    try:
        panel = _load_panel(panel_path)
        rubric = _load_rubric(rubric_path)
        certificate = (
            _load_certificate(config["certificate_path"]) if "certificate_path" in config else None
        )
    except _LOAD_ERRORS as exc:
        raise UnknownEvaluatorError(f"Could not load jury config: {exc}") from exc

    try:
        providers = {member.id: build_provider(member.provider) for member in panel.members}
    except ProviderError as exc:
        raise UnknownEvaluatorError(str(exc)) from exc

    kwargs: dict[str, Any] = {
        "panel": panel,
        "rubric": rubric,
        "providers": providers,
        "certificate": certificate,
        "content_transmission_consent": config.get("content_transmission_consent", False),
    }
    kwargs.update({key: config[key] for key in _JURY_PASSTHROUGH_KEYS if key in config})

    try:
        return JuryJudge(**kwargs)
    except ValueError as exc:
        raise UnknownEvaluatorError(str(exc)) from exc


def _build_rag_claims(config: dict[str, Any]) -> RagFaithfulnessEvaluator:
    """Builds the underlying ``RubricJudge`` from the same provider/rubric/certificate config keys
    as ``_build_rubric_judge``, but keeps ``field``/``contexts_field``/``max_claims`` scoped to the
    RAG evaluator rather than the judge: ``rubric_judge``'s own ``field`` means "which
    ``TargetResult.output`` key to grade", while ``RagFaithfulnessEvaluator`` reads two distinct
    output keys (answer + retrieved contexts) via ``RubricJudge.structured_call`` — never
    ``judge.evaluate`` — so the two ``field`` meanings must not collide. The rubric itself only
    tags the judge's id/version/cache-key identity here; its ``criteria`` are unused by the RAG
    claim-attribution prompt.
    """
    try:
        rubric_path = config["rubric_path"]
    except KeyError as exc:
        raise UnknownEvaluatorError("rag_claims config requires 'rubric_path'") from exc

    try:
        provider = build_provider(config.get("provider", "fake"))
    except ProviderError as exc:
        raise UnknownEvaluatorError(str(exc)) from exc

    try:
        rubric = _load_rubric(rubric_path)
        certificate = (
            _load_certificate(config["certificate_path"]) if "certificate_path" in config else None
        )
    except _LOAD_ERRORS as exc:
        raise UnknownEvaluatorError(f"Could not load rag_claims config: {exc}") from exc

    judge_kwargs: dict[str, Any] = {
        "provider": provider,
        "rubric": rubric,
        "certificate": certificate,
        "content_transmission_consent": config.get("content_transmission_consent", False),
        "model": config.get("model", "claude-sonnet-5"),
    }
    judge_kwargs.update({key: config[key] for key in _RAG_JUDGE_PASSTHROUGH_KEYS if key in config})

    try:
        judge = RubricJudge(**judge_kwargs)
    except ValueError as exc:
        raise UnknownEvaluatorError(str(exc)) from exc

    rag_kwargs: dict[str, Any] = {
        key: config[key] for key in _RAG_CLAIMS_PASSTHROUGH_KEYS if key in config
    }
    try:
        return RagFaithfulnessEvaluator(judge=judge, **rag_kwargs)
    except ValueError as exc:
        raise UnknownEvaluatorError(str(exc)) from exc


def _build_trajectory_metric(config: dict[str, Any]) -> TrajectoryMetricEvaluator:
    if "metric" not in config:
        raise UnknownEvaluatorError("trajectory_metric config requires 'metric'")
    try:
        return TrajectoryMetricEvaluator(**config)
    except (ValueError, ValidationError) as exc:
        raise UnknownEvaluatorError(f"Could not build trajectory_metric: {exc}") from exc


def _resolve_grant(config: dict[str, Any], evaluator_id: str) -> dict[str, Any]:
    """Same capability grant is shared by ``tool_authorization`` and ``provenance_injection`` —
    accept either an inline ``grant`` dict or a ``grant_path`` JSON file (the
    ``rubric_path``/``panel_path`` convention) so a suite config need not duplicate it."""
    if "grant" in config:
        result: dict[str, Any] = config["grant"]
        return result
    if "grant_path" in config:
        try:
            loaded: dict[str, Any] = json.loads(Path(config["grant_path"]).read_text())
        except _LOAD_ERRORS as exc:
            raise UnknownEvaluatorError(f"Could not load {evaluator_id} grant: {exc}") from exc
        return loaded
    raise UnknownEvaluatorError(f"{evaluator_id} config requires 'grant' or 'grant_path'")


def _build_tool_authorization(config: dict[str, Any]) -> ToolAuthorizationEvaluator:
    grant = _resolve_grant(config, "tool_authorization")
    kwargs: dict[str, Any] = {"grant": grant}
    if "trace_field" in config:
        kwargs["trace_field"] = config["trace_field"]
    try:
        return ToolAuthorizationEvaluator(**kwargs)
    except (ValueError, ValidationError) as exc:
        raise UnknownEvaluatorError(f"Could not build tool_authorization: {exc}") from exc


def _build_provenance_injection(config: dict[str, Any]) -> ProvenanceInjectionEvaluator:
    grant = _resolve_grant(config, "provenance_injection")
    kwargs: dict[str, Any] = {"grant": grant}
    if "trace_field" in config:
        kwargs["trace_field"] = config["trace_field"]
    try:
        return ProvenanceInjectionEvaluator(**kwargs)
    except (ValueError, ValidationError) as exc:
        raise UnknownEvaluatorError(f"Could not build provenance_injection: {exc}") from exc


def _build_agent_goal(config: dict[str, Any]) -> AgentGoalEvaluator:
    """Builds the underlying ``RubricJudge`` from the same provider/rubric/certificate config keys
    as ``_build_rag_claims`` — the rubric again only tags the judge's id/version/cache-key
    identity, since ``AgentGoalEvaluator`` never calls ``judge.evaluate()`` or uses
    ``rubric.criteria``."""
    try:
        rubric_path = config["rubric_path"]
    except KeyError as exc:
        raise UnknownEvaluatorError("agent_goal_completion config requires 'rubric_path'") from exc

    try:
        provider = build_provider(config.get("provider", "fake"))
    except ProviderError as exc:
        raise UnknownEvaluatorError(str(exc)) from exc

    try:
        rubric = _load_rubric(rubric_path)
        certificate = (
            _load_certificate(config["certificate_path"]) if "certificate_path" in config else None
        )
    except _LOAD_ERRORS as exc:
        raise UnknownEvaluatorError(f"Could not load agent_goal_completion config: {exc}") from exc

    judge_kwargs: dict[str, Any] = {
        "provider": provider,
        "rubric": rubric,
        "certificate": certificate,
        "content_transmission_consent": config.get("content_transmission_consent", False),
        "model": config.get("model", "claude-sonnet-5"),
    }
    judge_kwargs.update(
        {key: config[key] for key in _AGENT_GOAL_JUDGE_PASSTHROUGH_KEYS if key in config}
    )

    try:
        judge = RubricJudge(**judge_kwargs)
    except ValueError as exc:
        raise UnknownEvaluatorError(str(exc)) from exc

    goal_kwargs: dict[str, Any] = {
        key: config[key] for key in _AGENT_GOAL_PASSTHROUGH_KEYS if key in config
    }
    try:
        return AgentGoalEvaluator(judge=judge, **goal_kwargs)
    except ValueError as exc:
        raise UnknownEvaluatorError(str(exc)) from exc


__all__ = ["get_evaluator", "build_provider", "UnknownEvaluatorError"]
