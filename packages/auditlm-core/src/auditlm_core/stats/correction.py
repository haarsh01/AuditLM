"""Multiple-comparison correction across the metric×slice family (blueprint §9.7).

Both functions take p-values in *caller order* and return adjusted p-values in that same order —
callers never need to track a sort permutation themselves. Holm–Bonferroni (FWER, the default) is
the standard step-down correction; Benjamini–Hochberg (FDR) is offered as the less conservative
option the task explicitly asks for.
"""

from __future__ import annotations

from collections.abc import Sequence


def holm_bonferroni(pvals: Sequence[float]) -> list[float]:
    """Holm's step-down Bonferroni correction (controls family-wise error rate).

    Sort ascending; adjusted p_(i) = max(adjusted p_(1..i-1), (m - i + 1) * p_(i)), each capped at
    1.0 — the running max enforces monotonicity (an adjusted p-value can never be smaller than a
    less-significant one that preceded it in sort order).
    """
    m = len(pvals)
    if m == 0:
        return []

    order = sorted(range(m), key=lambda i: pvals[i])
    adjusted_sorted = [0.0] * m
    running_max = 0.0
    for rank, idx in enumerate(order):
        candidate = (m - rank) * pvals[idx]
        running_max = max(running_max, candidate)
        adjusted_sorted[rank] = min(running_max, 1.0)

    result = [0.0] * m
    for rank, idx in enumerate(order):
        result[idx] = adjusted_sorted[rank]
    return result


def benjamini_hochberg(pvals: Sequence[float]) -> list[float]:
    """Benjamini–Hochberg step-up correction (controls false discovery rate).

    Sort ascending; adjusted p_(i) = min_{j >= i} (m / j) * p_(j), each capped at 1.0 — computed by
    scanning from the largest p-value down and taking a running minimum.
    """
    m = len(pvals)
    if m == 0:
        return []

    order = sorted(range(m), key=lambda i: pvals[i])
    adjusted_sorted = [0.0] * m
    running_min = 1.0
    for rank in range(m - 1, -1, -1):
        idx = order[rank]
        candidate = (m / (rank + 1)) * pvals[idx]
        running_min = min(running_min, candidate)
        adjusted_sorted[rank] = min(running_min, 1.0)

    result = [0.0] * m
    for rank, idx in enumerate(order):
        result[idx] = adjusted_sorted[rank]
    return result


__all__ = ["holm_bonferroni", "benjamini_hochberg"]
