"""Paired bootstrap: resample the case (the independent unit), not the metric.

Per blueprint §9.7 and the Phase 5 design rationale: baseline and candidate share items, so the
per-case *difference* is what gets resampled with replacement — never two independently resampled
means compared via overlapping CIs, which is both less powerful and can be actively misleading.

``paired_bootstrap_diff``'s point estimate (``delta``) is computed directly from the input means,
never from the resample distribution — only the CI and p-value are stochastic. This keeps ``delta``
exactly reproducible (and hand-checkable) regardless of ``b``/``seed``.
"""

from __future__ import annotations

import random
import statistics
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class BootstrapResult:
    delta: float
    ci_low: float
    ci_high: float
    p_value: float
    b: int
    seed: int
    n: int


@dataclass(frozen=True)
class BootstrapMeanResult:
    mean: float
    ci_low: float
    ci_high: float
    b: int
    seed: int
    n: int


def _percentile(sorted_values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile, ``q`` in ``[0, 100]``, over an already-sorted sequence."""
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = (q / 100.0) * (len(sorted_values) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(sorted_values) - 1)
    frac = rank - lo
    return sorted_values[lo] + frac * (sorted_values[hi] - sorted_values[lo])


def paired_bootstrap_diff(
    base: Sequence[float], cand: Sequence[float], *, b: int = 10000, seed: int, alpha: float = 0.05
) -> BootstrapResult:
    """Bootstrap CI + two-sided p-value for ``mean(cand) - mean(base)`` over paired cases.

    Resamples case *indices* with replacement (``b`` times, seeded for determinism) and recomputes
    the mean difference for each resample. ``p_value`` is the doubled smaller tail of the resample
    distribution relative to zero: ``2 * min(P(Δ* <= 0), P(Δ* >= 0))``, capped at ``1.0``. The
    percentile CI width is ``1 - alpha`` (``alpha=0.05`` -> the standard 95% CI).
    """
    if len(base) != len(cand):
        raise ValueError(
            f"base and cand must be paired (equal length), got {len(base)}, {len(cand)}"
        )
    n = len(base)
    if n == 0:
        raise ValueError("paired_bootstrap_diff requires at least one paired case")

    diffs = [c - b_ for b_, c in zip(base, cand, strict=True)]
    delta = sum(diffs) / n

    rng = random.Random(seed)
    resampled_deltas = [0.0] * b
    for i in range(b):
        resampled_deltas[i] = sum(diffs[rng.randrange(n)] for _ in range(n)) / n
    resampled_deltas.sort()

    ci_low = _percentile(resampled_deltas, 100.0 * (alpha / 2.0))
    ci_high = _percentile(resampled_deltas, 100.0 * (1.0 - alpha / 2.0))

    le_zero = sum(1 for d in resampled_deltas if d <= 0.0) / b
    ge_zero = sum(1 for d in resampled_deltas if d >= 0.0) / b
    p_value = min(2.0 * min(le_zero, ge_zero), 1.0)

    return BootstrapResult(
        delta=delta, ci_low=ci_low, ci_high=ci_high, p_value=p_value, b=b, seed=seed, n=n
    )


def bootstrap_mean_ci(
    values: Sequence[float], *, b: int = 10000, seed: int, alpha: float = 0.05
) -> BootstrapMeanResult:
    """Bootstrap CI for a single sample's mean (used by absolute policy requirements — no
    baseline/pairing involved, just "is this run's own metric mean's lower confidence bound above
    the required threshold"). The percentile CI width is ``1 - alpha``."""
    n = len(values)
    if n == 0:
        raise ValueError("bootstrap_mean_ci requires at least one value")
    mean = sum(values) / n

    rng = random.Random(seed)
    resampled_means = [0.0] * b
    for i in range(b):
        resampled_means[i] = sum(values[rng.randrange(n)] for _ in range(n)) / n
    resampled_means.sort()

    ci_low = _percentile(resampled_means, 100.0 * (alpha / 2.0))
    ci_high = _percentile(resampled_means, 100.0 * (1.0 - alpha / 2.0))
    return BootstrapMeanResult(mean=mean, ci_low=ci_low, ci_high=ci_high, b=b, seed=seed, n=n)


def paired_diff_variance(base: Sequence[float], cand: Sequence[float]) -> float:
    """Sample variance (``ddof=1``) of the paired per-case differences — the ``variance`` input
    ``stats.power`` needs. Returns ``0.0`` for fewer than two paired cases (no variance defined)."""
    if len(base) != len(cand):
        raise ValueError("base and cand must be paired (equal length)")
    if len(base) < 2:
        return 0.0
    diffs = [c - b_ for b_, c in zip(base, cand, strict=True)]
    return statistics.variance(diffs)


__all__ = [
    "BootstrapResult",
    "BootstrapMeanResult",
    "paired_bootstrap_diff",
    "bootstrap_mean_ci",
    "paired_diff_variance",
]
