"""Paired baseline-vs-candidate comparison result (blueprint §9.7/§21.3, Phase 5).

Deliberately carries only statistical facts about the comparison — no accept/reject judgement.
Whether a given delta constitutes an unacceptable regression, or a given power level is "enough,"
is the policy DSL's job (``auditlm_core.policy.dsl``), reading these fields against a specific
policy's thresholds. This keeps the "no thresholds hard-coded in metrics" rule (``CLAUDE.md`` §9)
intact: the only parameters here are statistical-methodology ones (``alpha``, ``power_target``,
bootstrap ``b``/``seed``), not business/release thresholds.

JSON-native and transformation-free per the Phase 5 task's forward-compat requirement: every field
is a plain string/bool/int/float, ready for a future dashboard diff view with zero server-side
reshaping.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from auditlm_core.schemas.base import AuditLMModel
from auditlm_core.schemas.ids import RunId


class MetricComparison(AuditLMModel):
    """One metric's (an evaluator id's) paired baseline-vs-candidate comparison."""

    metric: str
    method: Literal["paired_bootstrap", "mcnemar"]
    n: int
    baseline_mean: float
    candidate_mean: float
    delta: float
    ci_low: float
    ci_high: float
    p_value: float
    corrected_p_value: float
    effect_size: float
    diff_variance: float
    statistically_significant: bool
    power: float
    mde: float
    sufficient_power: bool
    additional_cases_needed: int | None = None


class SliceComparison(AuditLMModel):
    """The same per-metric comparisons, restricted to cases carrying a given tag."""

    slice: str
    metrics: list[MetricComparison] = Field(default_factory=list)


class ComparisonResult(AuditLMModel):
    """A full baseline-vs-candidate comparison: overall metrics plus per-slice breakdowns."""

    baseline_run_id: RunId
    candidate_run_id: RunId
    paired_case_count: int
    seed: int
    b: int
    alpha: float
    power_target: float
    correction_method: Literal["holm", "benjamini_hochberg"]
    metrics: list[MetricComparison] = Field(default_factory=list)
    slices: list[SliceComparison] = Field(default_factory=list)


__all__ = ["MetricComparison", "SliceComparison", "ComparisonResult"]
