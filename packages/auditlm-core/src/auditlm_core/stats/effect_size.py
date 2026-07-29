"""Cohen's d for paired samples — effect size, not just significance (blueprint §9.7)."""

from __future__ import annotations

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


__all__ = ["cohens_d_paired"]
