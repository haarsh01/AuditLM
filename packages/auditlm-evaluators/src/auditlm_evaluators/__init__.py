"""AuditLM evaluators: deterministic, rubric-judge, and jury evaluators, plus a registry."""

from __future__ import annotations

from auditlm_evaluators.agent import (
    AgentGoalEvaluator,
    ProvenanceInjectionEvaluator,
    ToolAuthorizationEvaluator,
    TrajectoryMetricEvaluator,
)
from auditlm_evaluators.deterministic import ContainsEvaluator, ExactMatchEvaluator
from auditlm_evaluators.judge import (
    GoldCase,
    JuryJudge,
    RubricJudge,
    bias_scan,
    build_untrusted_finding,
    calibrate_judge,
    calibrate_jury,
    cohens_kappa,
    load_gold_set,
)
from auditlm_evaluators.rag import RagFaithfulnessEvaluator, RetrievalMetricEvaluator
from auditlm_evaluators.registry import UnknownEvaluatorError, build_provider, get_evaluator

__all__ = [
    "ContainsEvaluator",
    "ExactMatchEvaluator",
    "UnknownEvaluatorError",
    "get_evaluator",
    "build_provider",
    "RubricJudge",
    "JuryJudge",
    "GoldCase",
    "load_gold_set",
    "calibrate_judge",
    "calibrate_jury",
    "cohens_kappa",
    "bias_scan",
    "build_untrusted_finding",
    "RagFaithfulnessEvaluator",
    "RetrievalMetricEvaluator",
    "AgentGoalEvaluator",
    "ProvenanceInjectionEvaluator",
    "ToolAuthorizationEvaluator",
    "TrajectoryMetricEvaluator",
]
