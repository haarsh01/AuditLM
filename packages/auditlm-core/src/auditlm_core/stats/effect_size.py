"""Cohen's d — effect size, not just significance (blueprint §9.7)."""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence


def cohens_d_paired(base: Sequence[float], cand: Sequence[float]) -> float:
    """Paired Cohen's ``d_z``: mean of the per-case differences divided by their sample std
    (``ddof=1``). ``0.0`` when the differences have zero variance (including a single pair, where
    sample variance is undefined) — a degenerate case with no meaningful standardized effect."""
    if len(base) != len(cand):
        raise ValueError(
            f"base and cand must be paired (equal length), got {len(base)}, {len(cand)}"
        )
    if len(base) == 0:
        raise ValueError("cohens_d_paired requires at least one paired case")

    diffs = [c - b for b, c in zip(base, cand, strict=True)]
    if len(diffs) < 2:
        return 0.0
    sd = statistics.stdev(diffs)
    if sd == 0.0:
        return 0.0
    return (sum(diffs) / len(diffs)) / sd


def cohens_d_independent(a: Sequence[float], b: Sequence[float]) -> float:
    """Cohen's d for two **independent** (unpaired) samples — the pooled-standard-deviation form:
    ``(mean(b) - mean(a)) / pooled_sd``, ``pooled_sd = sqrt(((n_a-1)*var_a + (n_b-1)*var_b) /
    (n_a+n_b-2))``. Distinct from ``cohens_d_paired`` (which needs equal-length, index-paired
    samples): Phase 8's production drift compares two different traffic windows, never the same
    request observed twice, so there is no pairing to exploit (blueprint §26 Phase 8). ``0.0``
    when either sample has fewer than 2 points or the pooled variance is zero — a degenerate case
    with no meaningful standardized effect."""
    n_a, n_b = len(a), len(b)
    if n_a < 2 or n_b < 2:
        return 0.0
    var_a = statistics.variance(a)
    var_b = statistics.variance(b)
    pooled_variance = ((n_a - 1) * var_a + (n_b - 1) * var_b) / (n_a + n_b - 2)
    if pooled_variance <= 0.0:
        return 0.0
    pooled_sd = math.sqrt(pooled_variance)
    return (statistics.fmean(b) - statistics.fmean(a)) / pooled_sd


__all__ = ["cohens_d_paired", "cohens_d_independent"]
