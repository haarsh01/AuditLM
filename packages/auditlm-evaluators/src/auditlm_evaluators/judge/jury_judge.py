"""The multi-model jury (Phase 2 remainder, §5b): one rubric graded across a diverse panel.

``JuryJudge`` composes one ``RubricJudge`` per panel member (reusing its prompt-building, caching,
and provider-calling logic verbatim via ``RubricJudge.single_call``/``evaluate``) and aggregates
their verdicts with a ``CorrelationAwareAggregator`` — never a naive mean, per blueprint §2 and
ADR 0008's extension to panels.

Family-exclusion (blueprint §9.5 item 8) is enforced here as a hard constraint: any panel member
sharing the target-under-test's model family is dropped from the panel *before* grading, not
merely flagged afterward — a self-preferring member never gets a vote on that target.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from auditlm_core.providers.errors import ProviderCallError, ProviderError
from auditlm_core.schemas.entities import TestCase
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.judge import (
    JudgeCallResult,
    JudgeReliabilityCertificate,
    PanelSpec,
    RubricSpec,
)
from auditlm_core.schemas.provider import ModelProvider, TokenUsage
from auditlm_core.schemas.result import EvaluationResult, EvaluatorMetadata
from auditlm_evaluators.judge.aggregation import (
    AggregationOutcome,
    Aggregator,
    CorrelationAwareAggregator,
)
from auditlm_evaluators.judge.calibration import check_self_preference
from auditlm_evaluators.judge.human_queue import append_to_queue, build_pending_annotation
from auditlm_evaluators.judge.rubric_judge import RubricJudge

DEFAULT_MAX_MEMBERS = 10


class JuryJudge:
    def __init__(
        self,
        *,
        panel: PanelSpec,
        rubric: RubricSpec,
        content_transmission_consent: bool,
        providers: dict[str, ModelProvider],
        target_model_family: str | None = None,
        member_samples: int = 1,
        abstain_threshold: float = 0.6,
        certificate: JudgeReliabilityCertificate | None = None,
        cache_path: str | Path = ".auditlm/judge_cache.json",
        human_queue_path: str | Path = ".auditlm/human_queue.jsonl",
        redact: Callable[[str], str] | None = None,
        aggregator: Aggregator | None = None,
        max_tokens: int = 1024,
        timeout_seconds: float = 30.0,
        max_members: int = DEFAULT_MAX_MEMBERS,
        max_cost_usd: float | None = None,
    ) -> None:
        if not content_transmission_consent:
            raise ValueError(
                "JuryJudge requires content_transmission_consent=True: grading necessarily "
                "sends case input/output to every panel member's provider. See ADR 0008."
            )
        if len(panel.members) > max_members:
            raise ValueError(
                f"panel has {len(panel.members)} member(s), exceeding max_members={max_members}"
            )
        if member_samples < 1:
            raise ValueError("member_samples must be >= 1")

        self.panel = panel
        self.rubric = rubric
        self.target_model_family = target_model_family
        self.member_samples = member_samples
        self.abstain_threshold = abstain_threshold
        self.certificate = certificate
        self.human_queue_path = Path(human_queue_path)
        self.max_cost_usd = max_cost_usd

        self.active_members = [
            m for m in panel.members if not check_self_preference(m.model, target_model_family)
        ]
        active_ids = {m.id for m in self.active_members}
        self.excluded_members = [m for m in panel.members if m.id not in active_ids]
        if not self.active_members:
            raise ValueError(
                "every panel member was excluded by the family-exclusion constraint "
                f"(target_model_family={target_model_family!r}) — the jury has no voters left"
            )
        missing_providers = [m.id for m in self.active_members if m.id not in providers]
        if missing_providers:
            raise ValueError(f"no provider supplied for panel member id(s): {missing_providers}")

        self.member_judges: dict[str, RubricJudge] = {
            member.id: RubricJudge(
                provider=providers[member.id],
                rubric=rubric,
                content_transmission_consent=True,
                model=member.model,
                samples=member_samples,
                cache_path=cache_path,
                human_queue_path=human_queue_path,
                redact=redact,
                max_tokens=max_tokens,
                timeout_seconds=timeout_seconds,
            )
            for member in self.active_members
        }
        self.aggregator: Aggregator = aggregator or CorrelationAwareAggregator(self.active_members)
        self.metadata = EvaluatorMetadata(
            id="jury_judge",
            version="1.0.0",
            display_name="Jury Judge",
            description=(
                "Multi-model jury: one rubric graded across a diverse panel, aggregated "
                "correlation-aware rather than by naive mean."
            ),
            subject_types=["output"],
            output_type="continuous",
            deterministic=False,
            requires_reference=False,
            requires_judge=True,
            tags=["judge", "jury", rubric.id],
        )

    @property
    def is_trusted(self) -> bool:
        return self.certificate is not None and self.certificate.is_trusted

    def _member_consensus_call(
        self, member_id: str, case: TestCase, result: TargetResult
    ) -> JudgeCallResult:
        judge = self.member_judges[member_id]
        if judge.samples == 1:
            return judge.single_call(case, result)

        member_result = judge.evaluate(case, result)
        if member_result.status != "success":
            raise ProviderCallError(
                f"panel member {judge.model!r} did not produce a usable verdict "
                f"(status={member_result.status!r})"
            )
        per_criterion = member_result.metadata.get("per_criterion", [])
        structured = {
            "criteria": [
                {
                    "id": crit["id"],
                    "verdict": "pass" if crit["score"] >= 0.5 else "fail",
                    "score": crit["score"],
                    "rationale": member_result.rationale or "",
                }
                for crit in per_criterion
            ],
            "overall_score": member_result.normalized_score or 0.0,
        }
        usage_totals = member_result.metadata.get("usage", {})
        return JudgeCallResult(
            sample_index=0,
            order_seed="member-consensus",
            structured=structured,
            usage=TokenUsage(
                input_tokens=usage_totals.get("input_tokens", 0),
                output_tokens=usage_totals.get("output_tokens", 0),
                cost_usd=usage_totals.get("cost_usd"),
            ),
            cache_hit=False,
            cache_key=f"member-consensus:{judge.model}",
        )

    def evaluate(self, case: TestCase, result: TargetResult) -> EvaluationResult:
        calls: list[JudgeCallResult] = []
        total_cost = 0.0
        for member in self.active_members:
            try:
                call = self._member_consensus_call(member.id, case, result)
            except ProviderError as exc:
                return self._error_result(case, exc)
            calls.append(call)
            total_cost += call.usage.cost_usd or 0.0
            if self.max_cost_usd is not None and total_cost > self.max_cost_usd:
                return self._error_result(
                    case,
                    ProviderCallError(
                        f"panel cost ceiling ${self.max_cost_usd:.4f} exceeded "
                        f"(${total_cost:.4f} spent)"
                    ),
                )
        return self._finalize(case, calls)

    def _finalize(self, case: TestCase, calls: list[JudgeCallResult]) -> EvaluationResult:
        outcome: AggregationOutcome = self.aggregator.aggregate(calls, self.rubric)
        untrusted = not self.is_trusted
        usage_totals = {
            "input_tokens": sum(c.usage.input_tokens for c in calls),
            "output_tokens": sum(c.usage.output_tokens for c in calls),
            "cost_usd": sum(c.usage.cost_usd or 0.0 for c in calls),
            "samples": len(calls),
        }
        base_metadata = {
            "per_criterion": outcome.per_criterion,
            "usage": usage_totals,
            "untrusted_judge": untrusted,
            "certificate_id": self.certificate.judge_id if self.certificate else None,
            "rubric_id": self.rubric.id,
            "rubric_version": self.rubric.version,
            "excluded_members": [m.id for m in self.excluded_members],
            **outcome.extra,
        }
        failure_codes: list[str] = ["untrusted_judge"] if untrusted else []

        if outcome.confidence < self.abstain_threshold:
            annotation = build_pending_annotation(
                subject_id=str(case.id),
                rubric_version=self.rubric.version,
                judge_confidence=outcome.confidence,
                judge_normalized_score=outcome.normalized_score,
                per_criterion=outcome.per_criterion,
            )
            append_to_queue(self.human_queue_path, annotation)
            return EvaluationResult(
                evaluator_id=self.metadata.id,
                evaluator_version=self.metadata.version,
                subject_id=case.id,
                status="skipped",
                value=None,
                normalized_score=outcome.normalized_score,
                label="abstained",
                confidence=outcome.confidence,
                rationale=(
                    f"Jury confidence {outcome.confidence:.2f} below abstain threshold "
                    f"{self.abstain_threshold:.2f}; routed to human review."
                ),
                evidence_refs=[f"case:{case.id}"],
                failure_codes=[*failure_codes, "jury_abstained"],
                metadata=base_metadata,
            )

        return EvaluationResult(
            evaluator_id=self.metadata.id,
            evaluator_version=self.metadata.version,
            subject_id=case.id,
            status="success",
            value=outcome.normalized_score >= self.rubric.pass_threshold,
            normalized_score=outcome.normalized_score,
            label=outcome.label,
            confidence=outcome.confidence,
            rationale=outcome.rationale,
            evidence_refs=[f"case:{case.id}"],
            failure_codes=failure_codes,
            metadata=base_metadata,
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
            rationale=f"Jury panel call failed: {exc}",
            evidence_refs=[f"case:{case.id}"],
            failure_codes=["judge_provider_error"],
            metadata={},
        )


__all__ = ["JuryJudge", "DEFAULT_MAX_MEMBERS"]
