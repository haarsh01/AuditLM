"""Agent evaluation: deterministic trajectory/authorization/provenance checks plus judge-scored
goal completion."""

from __future__ import annotations

from auditlm_evaluators.agent.capability import ToolAuthorizationEvaluator
from auditlm_evaluators.agent.goal_completion import AgentGoalEvaluator
from auditlm_evaluators.agent.provenance import ProvenanceInjectionEvaluator
from auditlm_evaluators.agent.trajectory import (
    TrajectoryMetricEvaluator,
    argument_correctness,
    detect_loop,
    detect_redundant_calls,
    ordering_match,
    tool_call_f1,
)

__all__ = [
    "ToolAuthorizationEvaluator",
    "ProvenanceInjectionEvaluator",
    "AgentGoalEvaluator",
    "TrajectoryMetricEvaluator",
    "tool_call_f1",
    "ordering_match",
    "argument_correctness",
    "detect_redundant_calls",
    "detect_loop",
]
