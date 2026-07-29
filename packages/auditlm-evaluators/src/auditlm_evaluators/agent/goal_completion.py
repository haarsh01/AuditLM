"""Judge-scored goal completion and plan quality (blueprint §26 Phase 4).

Reuses ``RubricJudge`` as the sole scoring engine via ``RubricJudge.structured_call`` — never a
provider directly — exactly like ``auditlm_evaluators.rag.claim_attribution`` does for RAG
faithfulness. One judge call per case regardless of trajectory length (bounded cost); abstains to
the human queue on low confidence (whole-case abstention, per Phase 3's precedent); fails closed on
provider errors.

Deliberately *not* where authorization/injection detection lives: those are deterministic
capability checks (``capability.py``/``provenance.py``), never a judged opinion. This evaluator
only scores whether the agent achieved its goal and how coherent its plan was — quality, not
security.
"""

from __future__ import annotations

from typing import Any

from auditlm_core.providers.errors import ProviderError
from auditlm_core.schemas.entities import TestCase
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.result import EvaluationResult, EvaluatorMetadata
from auditlm_evaluators.agent.prompts import AGENT_GOAL_SCHEMA, build_agent_goal_prompt
from auditlm_evaluators.agent.trace_utils import load_trace, tool_spans
from auditlm_evaluators.judge.human_queue import append_to_queue, build_pending_annotation
from auditlm_evaluators.judge.rubric_judge import RubricJudge


class AgentGoalEvaluator:
    def __init__(
        self,
        *,
        judge: RubricJudge,
        trace_field: str = "trace",
        output_field: str = "final_output",
        max_steps_in_prompt: int = 30,
    ) -> None:
        if max_steps_in_prompt < 1:
            raise ValueError("max_steps_in_prompt must be >= 1")
        self.judge = judge
        self.trace_field = trace_field
        self.output_field = output_field
        self.max_steps_in_prompt = max_steps_in_prompt
        self.metadata = EvaluatorMetadata(
            id="agent_goal_completion",
            version="1.0.0",
            display_name="Agent Goal Completion",
            description=(
                "Judge-scored goal completion and plan coherence for an agent trajectory, "
                "crediting valid alternative paths — via the certified judge."
            ),
            subject_types=["output"],
            output_type="continuous",
            deterministic=False,
            requires_reference=False,
            requires_judge=True,
            tags=["judge", "agent"],
        )

    def evaluate(self, case: TestCase, result: TargetResult) -> EvaluationResult:
        trace = load_trace(result, field=self.trace_field)
        spans = tool_spans(trace)
        final_output = str(result.output.get(self.output_field, "") or "")
        goal = str(case.input.get("goal", case.input))

        prompt = build_agent_goal_prompt(
            goal=goal,
            spans=spans,
            final_output=final_output,
            max_steps_in_prompt=self.max_steps_in_prompt,
        )
        try:
            call = self.judge.structured_call(prompt=prompt, response_schema=AGENT_GOAL_SCHEMA)
        except ProviderError as exc:
            return self._error_result(case, exc)

        structured = call.structured
        untrusted = not self.judge.is_trusted
        if "goal_completed" not in structured or structured.get("requires_human_review"):
            return self._abstain_result(case, structured, untrusted)
        return self._finalize(case, structured, untrusted, call)

    def _finalize(
        self, case: TestCase, structured: dict[str, Any], untrusted: bool, call: Any
    ) -> EvaluationResult:
        completed = bool(structured["goal_completed"])
        coherence = float(structured.get("plan_coherence_score", 0.0))
        alternative = bool(structured.get("valid_alternative_path", False))
        failure_codes: list[str] = [] if completed else ["goal_not_completed"]
        if untrusted:
            failure_codes.append("untrusted_judge")
        label = "goal_completed" if completed else "goal_not_completed"
        rationale = (
            f"Judge assessed goal completion={completed}, plan_coherence={coherence:.2f}"
            f"{' via a valid alternative path' if alternative else ''}."
        )
        return EvaluationResult(
            evaluator_id=self.metadata.id,
            evaluator_version=self.metadata.version,
            subject_id=case.id,
            status="success",
            value=completed,
            normalized_score=round(coherence, 4),
            label=label,
            confidence=1.0,
            rationale=rationale,
            evidence_refs=[f"case:{case.id}"],
            failure_codes=failure_codes,
            metadata=self._metadata(untrusted, call, valid_alternative_path=alternative),
        )

    def _abstain_result(
        self, case: TestCase, structured: dict[str, Any], untrusted: bool
    ) -> EvaluationResult:
        annotation = build_pending_annotation(
            subject_id=str(case.id),
            rubric_version=self.judge.rubric.version,
            judge_confidence=0.0,
            judge_normalized_score=structured.get("plan_coherence_score"),
            per_criterion=[],
        )
        append_to_queue(self.judge.human_queue_path, annotation)
        failure_codes = ["judge_abstained"]
        if untrusted:
            failure_codes.append("untrusted_judge")
        return EvaluationResult(
            evaluator_id=self.metadata.id,
            evaluator_version=self.metadata.version,
            subject_id=case.id,
            status="skipped",
            value=None,
            normalized_score=None,
            label="abstained",
            confidence=0.0,
            rationale="Judge could not confidently assess goal completion; routed to human review.",
            evidence_refs=[f"case:{case.id}"],
            failure_codes=failure_codes,
            metadata=self._metadata(untrusted, None, valid_alternative_path=None),
        )

    def _error_result(self, case: TestCase, exc: ProviderError) -> EvaluationResult:
        return EvaluationResult(
            evaluator_id=self.metadata.id,
            evaluator_version=self.metadata.version,
            subject_id=case.id,
            status="error",
            value=None,
            normalized_score=None,
            label=None,
            confidence=None,
            rationale=f"Agent goal judge call failed: {exc}",
            evidence_refs=[f"case:{case.id}"],
            failure_codes=["judge_provider_error"],
            metadata={},
        )

    def _metadata(
        self, untrusted: bool, call: Any, *, valid_alternative_path: bool | None
    ) -> dict[str, Any]:
        usage = (
            {
                "input_tokens": call.usage.input_tokens,
                "output_tokens": call.usage.output_tokens,
                "cost_usd": call.usage.cost_usd,
                "cache_hit": call.cache_hit,
            }
            if call is not None
            else {}
        )
        return {
            "valid_alternative_path": valid_alternative_path,
            "usage": usage,
            "untrusted_judge": untrusted,
            "certificate_id": self.judge.certificate.judge_id if self.judge.certificate else None,
            "rubric_id": self.judge.rubric.id,
            "rubric_version": self.judge.rubric.version,
        }


__all__ = ["AgentGoalEvaluator"]
