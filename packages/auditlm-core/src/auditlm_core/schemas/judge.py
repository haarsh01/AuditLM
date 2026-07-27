"""Judge-specific contracts (blueprint §9.5-§9.6, §16, Phase 2).

The judge's per-case *output* reuses the existing ``EvaluationResult`` verbatim (blueprint §16.2)
— nothing here duplicates it. These types cover what ``EvaluationResult`` cannot: the rubric a
judge grades against, a single provider call's bookkeeping for self-consistency aggregation, and
the judge's own reliability record (blueprint §9.5 judge calibration).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field

from auditlm_core.schemas.artifact import ArtifactRef
from auditlm_core.schemas.base import AuditLMModel
from auditlm_core.schemas.provider import TokenUsage


class RubricCriterion(AuditLMModel):
    id: str
    description: str
    weight: float = 1.0


class RubricSpec(AuditLMModel):
    id: str
    version: str
    name: str
    criteria: list[RubricCriterion]
    pass_threshold: float = 0.7


class PanelMember(AuditLMModel):
    """One model in a jury panel (Phase 2 remainder, §5b)."""

    id: str
    provider: str
    model: str
    weight: float = 1.0


class PanelSpec(AuditLMModel):
    """A jury's roster — one rubric graded across ``members`` (blueprint §9.5 diverse panel)."""

    id: str
    version: str
    name: str
    members: list[PanelMember]


class JudgeCallResult(AuditLMModel):
    """One provider call within a self-consistency sample set — internal judge bookkeeping.

    ``structured`` is the parsed per-criterion verdict payload for *this* sample only; the judge
    aggregates several of these (see ``auditlm_evaluators.judge.aggregation``) into one
    ``EvaluationResult``.
    """

    sample_index: int
    order_seed: str
    structured: dict[str, Any]
    usage: TokenUsage
    cache_hit: bool
    cache_key: str
    latency_ms: float | None = None


class JudgeReliabilityCertificate(AuditLMModel):
    """A judge's (or jury's) calibration record against a human-labeled gold set (blueprint §9.5).

    ``is_trusted`` is the single field the policy gate and ``RubricJudge``/``JuryJudge`` consult —
    see ``auditlm_core.policy.gate`` and ADR 0008. It reflects both the kappa threshold *and* the
    hard self-preference constraint (never both trusted and self-preferring).

    ``members``, ``correlation_summary``, and ``effective_independent_judges`` are Phase 2
    remainder additions for jury certificates — all optional, default ``None``, so a single-judge
    certificate (Phase 2) still validates unchanged.
    """

    judge_id: str
    judge_version: str
    rubric_id: str
    rubric_version: str
    provider: str
    model: str
    gold_set_size: int
    cohens_kappa: float
    raw_agreement: float
    kappa_threshold: float
    is_trusted: bool
    bias_scan: dict[str, Any]
    generated_at: datetime
    artifact_ref: ArtifactRef | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    members: list[dict[str, Any]] | None = None
    correlation_summary: dict[str, Any] | None = None
    effective_independent_judges: float | None = None


__all__ = [
    "RubricCriterion",
    "RubricSpec",
    "PanelMember",
    "PanelSpec",
    "JudgeCallResult",
    "JudgeReliabilityCertificate",
]
