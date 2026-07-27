"""Aggregation of judge samples into one verdict (blueprint §9.5, §9.9).

Kept behind a small ``Aggregator`` interface so a multi-model jury can slot in without changing
``RubricJudge``. Two implementations live here: ``SelfConsistencyAggregator`` (Phase 2, one
provider, order-swapped samples) and ``CorrelationAwareAggregator`` (Phase 2 remainder, multiple
panel members, CARE-style correlation-discounted weighting) — see its docstring for the "nine
judges, two effective votes" problem it addresses.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from auditlm_core.schemas.judge import JudgeCallResult, PanelMember, RubricSpec


@dataclass
class AggregationOutcome:
    normalized_score: float
    label: str
    confidence: float
    rationale: str
    per_criterion: list[dict[str, Any]] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)
    """Aggregator-specific detail beyond the common fields (e.g. jury per-member weights,
    correlation summary, effective-independent-judges) — merged into ``EvaluationResult.metadata``
    by the calling ``Evaluator``, never a new schema. Empty for ``SelfConsistencyAggregator``."""


class Aggregator(Protocol):
    def aggregate(
        self, samples: Sequence[JudgeCallResult], rubric: RubricSpec
    ) -> AggregationOutcome: ...


def _median_anchored_aggregate(scores: list[float]) -> tuple[float, float]:
    """Deviation-weighted mean + spread-based agreement — not a naive mean.

    Samples farther from the sample median are down-weighted (floor 0.1 so no sample is fully
    discarded); agreement is ``1 - (max - min)`` since scores are bounded to [0, 1].
    """
    if not scores:
        return 0.0, 0.0
    if len(scores) == 1:
        return scores[0], 1.0
    median = statistics.median(scores)
    deviations = [abs(s - median) for s in scores]
    max_dev = max(deviations)
    if max_dev == 0:
        weights = [1.0] * len(scores)
    else:
        weights = [max(0.1, 1.0 - d / max_dev) for d in deviations]
    total_weight = sum(weights)
    aggregated = sum(s * w for s, w in zip(scores, weights, strict=True)) / total_weight
    agreement = max(0.0, min(1.0, 1.0 - (max(scores) - min(scores))))
    return aggregated, agreement


class SelfConsistencyAggregator:
    """Aggregates order-swapped samples from a single provider (Phase 2's implemented variant)."""

    def aggregate(
        self, samples: Sequence[JudgeCallResult], rubric: RubricSpec
    ) -> AggregationOutcome:
        per_criterion_scores: dict[str, list[float]] = {c.id: [] for c in rubric.criteria}
        for sample in samples:
            for crit in sample.structured.get("criteria", []):
                cid = crit.get("id")
                score = crit.get("score")
                if cid in per_criterion_scores and isinstance(score, int | float):
                    per_criterion_scores[cid].append(float(score))

        per_criterion_detail: list[dict[str, Any]] = []
        weighted_total = 0.0
        agreements: list[float] = []
        for criterion in rubric.criteria:
            scores = per_criterion_scores[criterion.id]
            agg_score, agreement = _median_anchored_aggregate(scores)
            weighted_total += agg_score * criterion.weight
            agreements.append(agreement)
            per_criterion_detail.append(
                {
                    "id": criterion.id,
                    "score": round(agg_score, 4),
                    "agreement": round(agreement, 4),
                    "n_samples": len(scores),
                }
            )

        total_weight = sum(c.weight for c in rubric.criteria) or 1.0
        normalized_score = weighted_total / total_weight
        confidence = statistics.fmean(agreements) if agreements else 0.0
        label = "pass" if normalized_score >= rubric.pass_threshold else "fail"
        rationale = (
            f"Aggregated {len(samples)} order-swapped judge sample(s) across "
            f"{len(rubric.criteria)} criteria; mean per-criterion agreement {confidence:.2f}."
        )
        return AggregationOutcome(
            normalized_score=round(normalized_score, 4),
            label=label,
            confidence=round(confidence, 4),
            rationale=rationale,
            per_criterion=per_criterion_detail,
        )


def correlation_effective_n(n_members: int, mean_pairwise_correlation: float) -> float:
    """Design-effect-style effective independent count for ``n_members`` correlated judges.

    ``n / (1 + (n - 1) * mean_pairwise_correlation)`` — the standard adjustment for a batch of
    correlated observations (the same form as the design effect for intra-cluster correlation in
    survey sampling). All-independent (mean correlation 0) → ``n``; fully correlated (mean
    correlation 1) → ``1``. This — not weight concentration — is the "nine judges, two effective
    votes" quantity a jury needs to expose: nine judges that are pairwise near-copies of each
    other collapse toward 1 here even if every one of them is equally (and fully) weighted.
    """
    if n_members <= 1:
        return float(n_members)
    clamped = max(-1.0, min(1.0, mean_pairwise_correlation))
    denom = max(1e-6, 1.0 + (n_members - 1) * clamped)
    return min(float(n_members), n_members / denom)


class CorrelationAwareAggregator:
    """CARE-style aggregator for a multi-model jury panel (Phase 2 remainder).

    A panel of diverse models beats a single judge, but judge errors are correlated — naive
    averaging of N judges can be worth only ~2 effective independent votes. This aggregator
    down-weights each member by how correlated it is with the *other* members (weighted by their
    own reliability), so a block of near-identical models doesn't drown out one genuinely
    independent voice, and reports ``effective_independent_judges`` (via
    ``correlation_effective_n``, from the panel's mean pairwise correlation) so a jury that looks
    big but votes small is visible rather than hidden.

    This is a simplified, one-shot correlation-discounting scheme — ``effective weight_i =
    base_weight_i / (1 + sum_{j != i} correlation_ij * base_weight_j)`` — not a full iterative
    Dawid-Skene EM. ``base_weight``/``correlations`` are normally learned once during panel
    calibration (``judge.calibration.fit_panel_weights``) from gold-set agreement/co-variation;
    without calibration data they default to equal weights and zero correlation (an
    "assume independence until proven otherwise" default), so an uncalibrated panel's
    ``effective_independent_judges`` starts at the full member count.

    ``aggregate(samples, rubric)`` assumes ``samples[i]`` is ``self.members[i]``'s single-call
    verdict — ``JuryJudge`` guarantees this ordering. Keeping that assumption on the aggregator
    instance (not the call signature) preserves the ``Aggregator`` Protocol unchanged.
    """

    def __init__(
        self,
        members: Sequence[PanelMember],
        *,
        weights: dict[str, float] | None = None,
        correlations: dict[tuple[str, str], float] | None = None,
    ) -> None:
        self.members = list(members)
        self.weights = weights or {m.id: 1.0 for m in self.members}
        self.correlations = correlations or {}

    def _pair_correlation(self, a: str, b: str) -> float:
        if a == b:
            return 1.0
        return self.correlations.get((a, b), self.correlations.get((b, a), 0.0))

    def discounted_weights(self) -> list[float]:
        discounted = []
        for member in self.members:
            base = self.weights.get(member.id, 1.0)
            correlation_penalty = sum(
                self._pair_correlation(member.id, other.id) * self.weights.get(other.id, 1.0)
                for other in self.members
                if other.id != member.id
            )
            discounted.append(base / (1.0 + correlation_penalty))
        return discounted

    def aggregate(
        self, samples: Sequence[JudgeCallResult], rubric: RubricSpec
    ) -> AggregationOutcome:
        if len(samples) != len(self.members):
            raise ValueError(
                f"CorrelationAwareAggregator received {len(samples)} sample(s) for "
                f"{len(self.members)} panel member(s) — one verdict per member is required"
            )
        discounted = self.discounted_weights()
        pair_correlations = [
            self._pair_correlation(a.id, b.id)
            for i, a in enumerate(self.members)
            for b in self.members[i + 1 :]
        ]
        mean_correlation = statistics.fmean(pair_correlations) if pair_correlations else 0.0
        effective_n = correlation_effective_n(len(self.members), mean_correlation)

        per_criterion_pairs: dict[str, list[tuple[float, float]]] = {
            c.id: [] for c in rubric.criteria
        }
        for sample, weight in zip(samples, discounted, strict=True):
            for crit in sample.structured.get("criteria", []):
                cid = crit.get("id")
                score = crit.get("score")
                if cid in per_criterion_pairs and isinstance(score, int | float):
                    per_criterion_pairs[cid].append((float(score), weight))

        per_criterion_detail: list[dict[str, Any]] = []
        weighted_total = 0.0
        agreements: list[float] = []
        for criterion in rubric.criteria:
            pairs = per_criterion_pairs[criterion.id]
            if not pairs:
                agg_score, agreement = 0.0, 0.0
            elif len(pairs) == 1:
                agg_score, agreement = pairs[0][0], 1.0
            else:
                scores = [s for s, _ in pairs]
                total_w = sum(w for _, w in pairs) or 1.0
                agg_score = sum(s * w for s, w in pairs) / total_w
                agreement = max(0.0, min(1.0, 1.0 - (max(scores) - min(scores))))
            weighted_total += agg_score * criterion.weight
            agreements.append(agreement)
            per_criterion_detail.append(
                {
                    "id": criterion.id,
                    "score": round(agg_score, 4),
                    "agreement": round(agreement, 4),
                    "n_members": len(pairs),
                }
            )

        total_weight = sum(c.weight for c in rubric.criteria) or 1.0
        normalized_score = weighted_total / total_weight
        confidence = statistics.fmean(agreements) if agreements else 0.0
        label = "pass" if normalized_score >= rubric.pass_threshold else "fail"
        rationale = (
            f"Aggregated {len(samples)} panel member(s) via correlation-aware weighting "
            f"({effective_n:.2f} effective independent judge(s) of {len(self.members)}); "
            f"mean per-criterion agreement {confidence:.2f}."
        )

        per_member = [
            {
                "member_id": member.id,
                "provider": member.provider,
                "model": member.model,
                "base_weight": round(self.weights.get(member.id, 1.0), 4),
                "effective_weight": round(weight, 4),
                "overall_score": sample.structured.get("overall_score"),
            }
            for member, weight, sample in zip(self.members, discounted, samples, strict=True)
        ]
        correlation_summary = {
            "pairs": [
                {
                    "a": self.members[i].id,
                    "b": self.members[j].id,
                    "correlation": round(self._pair_correlation(a.id, b.id), 4),
                }
                for i, a in enumerate(self.members)
                for j, b in enumerate(self.members)
                if j > i
            ]
        }

        return AggregationOutcome(
            normalized_score=round(normalized_score, 4),
            label=label,
            confidence=round(confidence, 4),
            rationale=rationale,
            per_criterion=per_criterion_detail,
            extra={
                "per_member": per_member,
                "correlation_summary": correlation_summary,
                "effective_independent_judges": round(effective_n, 4),
            },
        )


__all__ = [
    "AggregationOutcome",
    "Aggregator",
    "SelfConsistencyAggregator",
    "CorrelationAwareAggregator",
    "correlation_effective_n",
]
