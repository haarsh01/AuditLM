"""Paired baseline-vs-candidate comparison over two ``EvalRun``s (blueprint §9.7/§21.3, Phase 5).

Pairs cases by id (both runs must cover the exact same case-id set — the same dataset version),
computes per-metric and per-slice statistics via ``auditlm_core.stats``, and corrects p-values once
across the *entire* metric×slice family (not per-slice separately — slicing more finely is exactly
the multiple-comparison problem the correction guards against).

A baseline is a prior run's results + manifest (``EvalRun.metadata["cases"]``, the same convention
``auditlm_core.runner.local`` and ``auditlm_reporting`` already use) — there is no separate baseline
store to build or maintain.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any, Literal

from auditlm_core.schemas.comparison import ComparisonResult, MetricComparison, SliceComparison
from auditlm_core.schemas.entities import EvalRun
from auditlm_core.stats import (
    benjamini_hochberg,
    cohens_d_paired,
    holm_bonferroni,
    mcnemar,
    paired_bootstrap_diff,
    paired_diff_variance,
    power_for_effect,
    required_n,
)
from auditlm_core.stats import mde as mde_fn

_DEFAULT_SEED = 0
_MISSING = object()

# Cohen's (1988) conventional "small" standardized effect size — the reference effect ``power``/
# ``mde``/``additional_cases_needed`` are computed against. This is a stats-methodology constant
# (how sensitive is this eval set, in the abstract), never a release-acceptability threshold: a
# specific policy's own regression threshold is a separate, policy-authored number the DSL's
# ``PowerRule``/``RegressionRule`` compare against independently (see ``auditlm_core.policy.dsl``).
_SMALL_EFFECT_D = 0.2


class ComparisonError(Exception):
    """Raised when a baseline/candidate run pair cannot be compared (fail closed)."""


def _coerce_numeric(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, int | float):
        return float(value)
    return None


def _case_metric_raw(case: dict[str, Any], metric_id: str) -> Any:
    for result in case.get("results", []):
        if result.get("evaluator_id") == metric_id:
            normalized = result.get("normalized_score")
            if normalized is not None:
                return normalized
            return result.get("value")
    return _MISSING


def case_metric_value(case: dict[str, Any], metric_id: str) -> float | None:
    """The comparable numeric value for ``metric_id`` (an evaluator id) on one case's report entry
    — ``normalized_score`` when present, else the coerced ``value`` (``bool`` -> ``1.0``/``0.0``).
    ``None`` if that evaluator has no result on this case, or its value isn't numeric."""
    raw = _case_metric_raw(case, metric_id)
    if raw is _MISSING:
        return None
    return _coerce_numeric(raw)


def metric_series(cases: Iterable[dict[str, Any]], metric_id: str) -> list[float]:
    """All of ``metric_id``'s comparable values across ``cases`` — order-independent; used by the
    policy DSL's single-run hard-block/requirement rules (no pairing/baseline involved)."""
    values: list[float] = []
    for case in cases:
        value = case_metric_value(case, metric_id)
        if value is not None:
            values.append(value)
    return values


def _metric_ids(cases: Iterable[dict[str, Any]]) -> set[str]:
    ids: set[str] = set()
    for case in cases:
        for result in case.get("results", []):
            evaluator_id = result.get("evaluator_id")
            if evaluator_id is not None:
                ids.add(evaluator_id)
    return ids


def _is_binary_metric(
    base_by_id: dict[str, dict[str, Any]],
    cand_by_id: dict[str, dict[str, Any]],
    case_ids: Iterable[str],
    metric_id: str,
) -> bool:
    saw_any = False
    for case_id in case_ids:
        for cases_by_id in (base_by_id, cand_by_id):
            raw = _case_metric_raw(cases_by_id[case_id], metric_id)
            if raw is _MISSING:
                continue
            saw_any = True
            if not isinstance(raw, bool):
                return False
    return saw_any


def _paired_series(
    base_by_id: dict[str, dict[str, Any]],
    cand_by_id: dict[str, dict[str, Any]],
    case_ids: Iterable[str],
    metric_id: str,
) -> tuple[list[float], list[float]]:
    base_values: list[float] = []
    cand_values: list[float] = []
    for case_id in case_ids:
        bv = case_metric_value(base_by_id[case_id], metric_id)
        cv = case_metric_value(cand_by_id[case_id], metric_id)
        if bv is not None and cv is not None:
            base_values.append(bv)
            cand_values.append(cv)
    return base_values, cand_values


def _compare_metric(
    metric_id: str,
    base_values: list[float],
    cand_values: list[float],
    *,
    is_binary: bool,
    alpha: float,
    power_target: float,
    b: int,
    seed: int,
) -> MetricComparison:
    n = len(base_values)
    baseline_mean = sum(base_values) / n
    candidate_mean = sum(cand_values) / n

    bootstrap = paired_bootstrap_diff(base_values, cand_values, b=b, seed=seed, alpha=alpha)
    variance = paired_diff_variance(base_values, cand_values)
    effect_size = cohens_d_paired(base_values, cand_values)

    method: Literal["paired_bootstrap", "mcnemar"]
    if is_binary:
        method = "mcnemar"
        p_value = mcnemar([bool(v) for v in base_values], [bool(v) for v in cand_values]).p_value
    else:
        method = "paired_bootstrap"
        p_value = bootstrap.p_value

    # power/mde/additional-cases are computed against a conventional small real effect, not the
    # observed delta — "power to detect a true effect of exactly zero" is always ~alpha regardless
    # of n (the well-known post-hoc-power paradox), which would misreport a genuinely unchanged
    # candidate as underpowered.
    power: float
    detectable: float
    sufficient_power: bool
    additional_cases_needed: int | None
    if variance <= 0.0 and bootstrap.delta == 0.0:
        # Every paired case matched exactly on both sides: zero noise, zero difference. There is
        # no variance to be "underpowered" against, so report maximal evidence of no regression
        # rather than the paradox above (which would otherwise still fire here, since the small-
        # effect reference itself collapses to 0 whenever variance is 0).
        power, detectable, sufficient_power, additional_cases_needed = 1.0, 0.0, True, 0
    else:
        reference_effect = (
            _SMALL_EFFECT_D * math.sqrt(variance) if variance > 0.0 else abs(bootstrap.delta)
        )
        power = power_for_effect(n, effect=reference_effect, variance=variance, alpha=alpha)
        detectable = mde_fn(n, variance=variance, alpha=alpha, power=power_target)
        sufficient_power = power >= power_target
        additional_cases_needed = None
        if reference_effect != 0.0:
            needed = required_n(reference_effect, variance, alpha=alpha, power=power_target)
            additional_cases_needed = max(0, needed - n)

    return MetricComparison(
        metric=metric_id,
        method=method,
        n=n,
        baseline_mean=baseline_mean,
        candidate_mean=candidate_mean,
        delta=bootstrap.delta,
        ci_low=bootstrap.ci_low,
        ci_high=bootstrap.ci_high,
        p_value=p_value,
        corrected_p_value=p_value,
        effect_size=effect_size,
        diff_variance=variance,
        statistically_significant=False,
        power=power,
        mde=detectable,
        sufficient_power=sufficient_power,
        additional_cases_needed=additional_cases_needed,
    )


def _metrics_for_case_subset(
    metric_ids: list[str],
    base_by_id: dict[str, dict[str, Any]],
    cand_by_id: dict[str, dict[str, Any]],
    case_ids: list[str],
    *,
    alpha: float,
    power_target: float,
    b: int,
    seed: int,
) -> list[MetricComparison]:
    metrics: list[MetricComparison] = []
    for metric_id in metric_ids:
        base_values, cand_values = _paired_series(base_by_id, cand_by_id, case_ids, metric_id)
        if not base_values:
            continue
        is_binary = _is_binary_metric(base_by_id, cand_by_id, case_ids, metric_id)
        metrics.append(
            _compare_metric(
                metric_id,
                base_values,
                cand_values,
                is_binary=is_binary,
                alpha=alpha,
                power_target=power_target,
                b=b,
                seed=seed,
            )
        )
    return metrics


def compare_runs(
    baseline: EvalRun,
    candidate: EvalRun,
    *,
    alpha: float = 0.05,
    power_target: float = 0.8,
    b: int = 10000,
    seed: int = _DEFAULT_SEED,
    correction: Literal["holm", "benjamini_hochberg"] = "holm",
) -> ComparisonResult:
    """Paired comparison of ``candidate`` against ``baseline`` over the shared dataset.

    Raises ``ComparisonError`` if the two runs don't cover the exact same case-id set (fail
    closed — comparing across different datasets silently would be actively misleading, not just
    unhelpful). Multiple-comparison correction is applied once across every (metric, slice)
    combination together, per blueprint §9.7's "multiple-comparison caution."
    """
    base_cases: list[dict[str, Any]] = baseline.metadata.get("cases", [])
    cand_cases: list[dict[str, Any]] = candidate.metadata.get("cases", [])

    base_by_id = {c["case_id"]: c for c in base_cases}
    cand_by_id = {c["case_id"]: c for c in cand_cases}

    base_ids = set(base_by_id)
    cand_ids = set(cand_by_id)
    if base_ids != cand_ids:
        only_base = sorted(base_ids - cand_ids)[:5]
        only_cand = sorted(cand_ids - base_ids)[:5]
        raise ComparisonError(
            "Baseline and candidate runs do not share the same case-id set — are they the same "
            f"dataset version? {len(base_ids)} baseline case(s) vs {len(cand_ids)} candidate "
            f"case(s); e.g. only-in-baseline={only_base}, only-in-candidate={only_cand}"
        )
    case_ids = sorted(base_ids)

    metric_ids = sorted(_metric_ids(base_cases) | _metric_ids(cand_cases))

    overall_metrics = _metrics_for_case_subset(
        metric_ids,
        base_by_id,
        cand_by_id,
        case_ids,
        alpha=alpha,
        power_target=power_target,
        b=b,
        seed=seed,
    )

    tags = sorted({tag for case in cand_cases for tag in case.get("tags", [])})
    slices: list[SliceComparison] = []
    for tag in tags:
        tagged_ids = [cid for cid in case_ids if tag in cand_by_id[cid].get("tags", [])]
        slice_metrics = _metrics_for_case_subset(
            metric_ids,
            base_by_id,
            cand_by_id,
            tagged_ids,
            alpha=alpha,
            power_target=power_target,
            b=b,
            seed=seed,
        )
        if slice_metrics:
            slices.append(SliceComparison(slice=tag, metrics=slice_metrics))

    all_metrics = list(overall_metrics)
    for sl in slices:
        all_metrics.extend(sl.metrics)

    pvals = [m.p_value for m in all_metrics]
    corrected = holm_bonferroni(pvals) if correction == "holm" else benjamini_hochberg(pvals)
    corrected_metrics = [
        m.model_copy(update={"corrected_p_value": cp, "statistically_significant": cp < alpha})
        for m, cp in zip(all_metrics, corrected, strict=True)
    ]

    n_overall = len(overall_metrics)
    final_overall = corrected_metrics[:n_overall]
    idx = n_overall
    final_slices: list[SliceComparison] = []
    for sl in slices:
        count = len(sl.metrics)
        final_slices.append(
            SliceComparison(slice=sl.slice, metrics=corrected_metrics[idx : idx + count])
        )
        idx += count

    return ComparisonResult(
        baseline_run_id=baseline.id,
        candidate_run_id=candidate.id,
        paired_case_count=len(case_ids),
        seed=seed,
        b=b,
        alpha=alpha,
        power_target=power_target,
        correction_method=correction,
        metrics=final_overall,
        slices=final_slices,
    )


__all__ = ["ComparisonError", "compare_runs", "case_metric_value", "metric_series"]
