"""The Reliability-Certified Judge (blueprint §9.5-§9.6, Phase 2).

``RubricJudge`` is an ``Evaluator`` like the Phase 1 deterministic ones (exact_match, contains),
but backed by a ``ModelProvider``: it necessarily sends the case input and the target's output to
that provider to be graded (ADR 0008), which is why ``content_transmission_consent`` must be
explicitly set to ``True`` — there is no silent default-on path (extends ADR 0006's "explicit,
scoped" rule to judges).

Self-consistency here means order-swap sampling, not stochastic temperature sampling: every
sample is called at ``temperature=0`` (judge determinism), but samples after the first present the
rubric's criteria in an independently shuffled order. If the judge's per-criterion verdicts are
stable regardless of presentation order, agreement (and therefore confidence) is high; if verdicts
flip with order, confidence drops and the case abstains to a human reviewer. This directly
implements the position/order-swap bias audit from blueprint §9.5, reused as the confidence
signal rather than being a separate pass.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Sequence
from pathlib import Path

from auditlm_core.providers.cache import ResponseCache
from auditlm_core.providers.errors import ProviderError
from auditlm_core.schemas.entities import TestCase
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.judge import JudgeCallResult, JudgeReliabilityCertificate, RubricSpec
from auditlm_core.schemas.provider import ModelProvider, ModelRequest
from auditlm_core.schemas.result import EvaluationResult, EvaluatorMetadata
from auditlm_evaluators.judge.aggregation import (
    AggregationOutcome,
    Aggregator,
    SelfConsistencyAggregator,
)
from auditlm_evaluators.judge.human_queue import append_to_queue, build_pending_annotation
from auditlm_evaluators.judge.prompts import JUDGE_RESPONSE_SCHEMA, build_judge_prompt


def _shuffled_order(ids: list[str], *, seed: str) -> list[str]:
    return random.Random(seed).sample(ids, len(ids))


class RubricJudge:
    def __init__(
        self,
        *,
        provider: ModelProvider,
        rubric: RubricSpec,
        content_transmission_consent: bool,
        model: str,
        field: str = "answer",
        samples: int = 3,
        abstain_threshold: float = 0.6,
        certificate: JudgeReliabilityCertificate | None = None,
        cache_path: str | Path = ".auditlm/judge_cache.json",
        human_queue_path: str | Path = ".auditlm/human_queue.jsonl",
        redact: Callable[[str], str] | None = None,
        aggregator: Aggregator | None = None,
        max_tokens: int = 1024,
        timeout_seconds: float = 30.0,
    ) -> None:
        if not content_transmission_consent:
            raise ValueError(
                "RubricJudge requires content_transmission_consent=True: grading necessarily "
                "sends case input/output to the configured model provider. See ADR 0008."
            )
        if samples < 1:
            raise ValueError("samples must be >= 1")
        self.provider = provider
        self.rubric = rubric
        self.model = model
        self.field = field
        self.samples = samples
        self.abstain_threshold = abstain_threshold
        self.certificate = certificate
        self.cache = ResponseCache(cache_path)
        self.human_queue_path = Path(human_queue_path)
        self.redact = redact
        self.aggregator: Aggregator = aggregator or SelfConsistencyAggregator()
        self.max_tokens = max_tokens
        self.timeout_seconds = timeout_seconds
        self.metadata = EvaluatorMetadata(
            id="rubric_judge",
            version="1.0.0",
            display_name="Rubric Judge",
            description=(
                "Checklist-decomposed model judge with self-consistency order-swap sampling and "
                "abstention to human review below a confidence threshold."
            ),
            subject_types=["output"],
            output_type="continuous",
            deterministic=False,
            requires_reference=False,
            requires_judge=True,
            tags=["judge", rubric.id],
        )

    @property
    def is_trusted(self) -> bool:
        return self.certificate is not None and self.certificate.is_trusted

    def evaluate(self, case: TestCase, result: TargetResult) -> EvaluationResult:
        output_text = self._prepare_output_text(result)
        criterion_ids = [c.id for c in self.rubric.criteria]
        try:
            calls = [
                self._call_provider(
                    case,
                    output_text,
                    criterion_ids
                    if i == 0
                    else _shuffled_order(criterion_ids, seed=f"{case.id}:{i}"),
                    i,
                )
                for i in range(self.samples)
            ]
        except ProviderError as exc:
            return self._error_result(case, exc)
        return self._finalize(case, calls, record_abstention=True)

    def evaluate_with_order(
        self, case: TestCase, result: TargetResult, order: Sequence[str]
    ) -> EvaluationResult:
        """Single-sample evaluation with an explicit criterion order.

        Used by ``auditlm_evaluators.judge.calibration.bias_scan`` for the position-swap check;
        not part of the public ``Evaluator`` contract.
        """
        output_text = self._prepare_output_text(result)
        try:
            call = self._call_provider(case, output_text, list(order), 0)
        except ProviderError as exc:
            return self._error_result(case, exc)
        return self._finalize(case, [call], record_abstention=False)

    def single_call(self, case: TestCase, result: TargetResult) -> JudgeCallResult:
        """One provider call with the rubric's natural criterion order, raw (unaggregated).

        Lets ``JuryJudge`` reuse this judge's prompt-building/caching/provider-calling logic per
        panel member without duplicating rubric logic or going through this judge's own
        self-consistency sampling, aggregation, or abstention. May raise ``ProviderError``.
        """
        output_text = self._prepare_output_text(result)
        criterion_ids = [c.id for c in self.rubric.criteria]
        return self._call_provider(case, output_text, criterion_ids, 0)

    def structured_call(
        self, *, prompt: str, response_schema: dict[str, object], sample_index: int = 0
    ) -> JudgeCallResult:
        """One provider call with a caller-supplied prompt/schema, reusing this judge's cache,
        provider, model, and bounds (max_tokens/timeout) — but not ``rubric.criteria`` or
        ``build_judge_prompt``.

        For evaluators that need judge-backed grading shaped differently from fixed per-criterion
        rubric scoring (e.g. RAG claim decomposition, whose "criteria" are a variable, per-answer
        set of claims unknown in advance) — this is the seam that lets them "go through the judge"
        (reusing its cache/provider/error handling) without a provider call of their own. Cache key
        is scoped by the caller's own prompt text, so distinct callers never collide. May raise
        ``ProviderError``; not part of the public ``Evaluator`` contract.
        """
        cache_key = ResponseCache.make_key(
            provider=self.provider.name,
            model=self.model,
            prompt=prompt,
            rubric_version=self.rubric.version,
            temperature=0.0,
            sample_index=sample_index,
        )
        cached = self.cache.get(cache_key)
        if cached is not None:
            return JudgeCallResult(
                sample_index=sample_index,
                order_seed="structured-call",
                structured=cached.structured or {},
                usage=cached.usage,
                cache_hit=True,
                cache_key=cache_key,
                latency_ms=cached.latency_ms,
            )
        request = ModelRequest(
            model=self.model,
            prompt=prompt,
            response_schema=response_schema,
            temperature=0.0,
            max_tokens=self.max_tokens,
            timeout_seconds=self.timeout_seconds,
        )
        response = self.provider.complete(request)
        self.cache.put(cache_key, response)
        return JudgeCallResult(
            sample_index=sample_index,
            order_seed="structured-call",
            structured=response.structured or {},
            usage=response.usage,
            cache_hit=False,
            cache_key=cache_key,
            latency_ms=response.latency_ms,
        )

    def _prepare_output_text(self, result: TargetResult) -> str:
        raw = result.output.get(self.field)
        text = "" if raw is None else str(raw)
        return self.redact(text) if self.redact else text

    def _call_provider(
        self, case: TestCase, output_text: str, order: list[str], sample_index: int
    ) -> JudgeCallResult:
        prompt = build_judge_prompt(
            case=case, output_text=output_text, rubric=self.rubric, criteria_order=order
        )
        cache_key = ResponseCache.make_key(
            provider=self.provider.name,
            model=self.model,
            prompt=prompt,
            rubric_version=self.rubric.version,
            temperature=0.0,
            sample_index=sample_index,
        )
        cached = self.cache.get(cache_key)
        if cached is not None:
            return JudgeCallResult(
                sample_index=sample_index,
                order_seed=",".join(order),
                structured=cached.structured or {},
                usage=cached.usage,
                cache_hit=True,
                cache_key=cache_key,
                latency_ms=cached.latency_ms,
            )
        request = ModelRequest(
            model=self.model,
            prompt=prompt,
            response_schema=JUDGE_RESPONSE_SCHEMA,
            temperature=0.0,
            max_tokens=self.max_tokens,
            timeout_seconds=self.timeout_seconds,
        )
        response = self.provider.complete(request)
        self.cache.put(cache_key, response)
        return JudgeCallResult(
            sample_index=sample_index,
            order_seed=",".join(order),
            structured=response.structured or {},
            usage=response.usage,
            cache_hit=False,
            cache_key=cache_key,
            latency_ms=response.latency_ms,
        )

    def _finalize(
        self, case: TestCase, calls: list[JudgeCallResult], *, record_abstention: bool
    ) -> EvaluationResult:
        outcome: AggregationOutcome = self.aggregator.aggregate(calls, self.rubric)
        untrusted = not self.is_trusted
        usage_totals = {
            "input_tokens": sum(c.usage.input_tokens for c in calls),
            "output_tokens": sum(c.usage.output_tokens for c in calls),
            "cost_usd": sum(c.usage.cost_usd or 0.0 for c in calls),
            "cache_hits": sum(1 for c in calls if c.cache_hit),
            "samples": len(calls),
        }
        base_metadata = {
            "per_criterion": outcome.per_criterion,
            "usage": usage_totals,
            "untrusted_judge": untrusted,
            "certificate_id": self.certificate.judge_id if self.certificate else None,
            "rubric_id": self.rubric.id,
            "rubric_version": self.rubric.version,
        }
        failure_codes: list[str] = ["untrusted_judge"] if untrusted else []

        if outcome.confidence < self.abstain_threshold:
            if record_abstention:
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
                    f"Judge confidence {outcome.confidence:.2f} below abstain threshold "
                    f"{self.abstain_threshold:.2f}; routed to human review."
                ),
                evidence_refs=[f"case:{case.id}"],
                failure_codes=[*failure_codes, "judge_abstained"],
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
            rationale=f"Judge provider call failed: {exc}",
            evidence_refs=[f"case:{case.id}"],
            failure_codes=["judge_provider_error"],
            metadata={},
        )


__all__ = ["RubricJudge"]
