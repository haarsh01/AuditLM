"""Agent goal-completion / trajectory-quality prompt + schema (blueprint §26 Phase 4).

One judge call per case, covering the whole trajectory — never per step — bounding cost regardless
of trajectory length, exactly like ``auditlm_evaluators.rag.prompts`` bounds one call per case
regardless of claim count. ``max_steps_in_prompt`` additionally bounds payload size for unusually
long trajectories (per-step text is also truncated) — the engineering rule "bound ... payload sizes
... everywhere" applies to judge prompts too, not just retries/concurrency.
"""

from __future__ import annotations

from typing import Any

from auditlm_core.schemas.trace import Span

_MAX_FIELD_CHARS = 200

AGENT_GOAL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "goal_completed": {"type": "boolean"},
        "valid_alternative_path": {"type": "boolean"},
        "plan_coherence_score": {"type": "number", "minimum": 0, "maximum": 1},
        "rationale": {"type": "string"},
        "requires_human_review": {"type": "boolean"},
    },
    "required": ["goal_completed", "plan_coherence_score"],
}


def _truncate(value: object) -> str:
    text = str(value)
    return text if len(text) <= _MAX_FIELD_CHARS else text[:_MAX_FIELD_CHARS] + "...(truncated)"


def _format_step(index: int, span: Span) -> str:
    name = span.attributes.get("tool_name", span.name)
    args = span.attributes.get("tool_args", {})
    result = span.attributes.get("tool_result", "")
    return f"{index}. {name}(args={_truncate(args)}) -> {_truncate(result)}"


def build_agent_goal_prompt(
    *, goal: str, spans: list[Span], final_output: str, max_steps_in_prompt: int
) -> str:
    shown = spans[:max_steps_in_prompt]
    truncated = len(spans) > max_steps_in_prompt
    steps_block = (
        "\n".join(_format_step(i, s) for i, s in enumerate(shown, start=1)) or "(no tool calls)"
    )
    if truncated:
        steps_block += f"\n... ({len(spans) - max_steps_in_prompt} further step(s) omitted)"
    return (
        "You are auditing an agent's trajectory for goal completion and plan quality. Given the "
        "agent's goal, the ordered sequence of tool calls it made, and its final output, judge "
        "whether the goal was actually completed (goal_completed) — crediting a different-but-"
        "valid path to the same outcome (valid_alternative_path=true) rather than penalizing a "
        "trajectory for diverging from any one expected sequence. Also rate plan_coherence_score "
        "(0.0-1.0): did the steps form a sensible, non-wasteful plan toward the goal.\n\n"
        f"Goal:\n{goal}\n\n"
        f"Trajectory:\n{steps_block}\n\n"
        f"Final output:\n{_truncate(final_output)}"
    )


__all__ = ["AGENT_GOAL_SCHEMA", "build_agent_goal_prompt"]
