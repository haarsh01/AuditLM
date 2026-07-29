"""McNemar's exact test for paired binary outcomes (blueprint §9.7).

Only the *discordant* pairs matter (cases where baseline and candidate disagree) — concordant
pairs carry no information about a change between the two. The exact two-sided p-value is a
binomial tail test on the discordant count, not the large-sample chi-squared approximation, so it
stays valid for the small discordant counts a single slice will often have.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class McNemarResult:
    b: int
    """Discordant count: baseline True, candidate False (candidate regressed)."""
    c: int
    """Discordant count: baseline False, candidate True (candidate improved)."""
    n_discordant: int
    p_value: float


def _binomial_pmf(k: int, n: int, p: float = 0.5) -> float:
    return math.comb(n, k) * (p**k) * ((1 - p) ** (n - k))


def _binomial_cdf(k: int, n: int, p: float = 0.5) -> float:
    return sum(_binomial_pmf(i, n, p) for i in range(0, k + 1))


def mcnemar(base: Sequence[bool], cand: Sequence[bool]) -> McNemarResult:
    """Exact two-sided McNemar's test on paired binary outcomes.

    ``p_value = 2 * min(P(X <= min(b, c)), P(X >= max(b, c)))`` for ``X ~ Binomial(b + c, 0.5)``,
    capped at ``1.0`` — the standard exact-binomial formulation of McNemar's test.
    """
    if len(base) != len(cand):
        raise ValueError(
            f"base and cand must be paired (equal length), got {len(base)}, {len(cand)}"
        )
    if len(base) == 0:
        raise ValueError("mcnemar requires at least one paired case")

    b = sum(1 for b_, c_ in zip(base, cand, strict=True) if b_ and not c_)
    c = sum(1 for b_, c_ in zip(base, cand, strict=True) if not b_ and c_)
    n_discordant = b + c

    if n_discordant == 0:
        return McNemarResult(b=b, c=c, n_discordant=0, p_value=1.0)

    lo, hi = min(b, c), max(b, c)
    p_lower_tail = _binomial_cdf(lo, n_discordant)
    p_upper_tail = 1.0 - _binomial_cdf(hi - 1, n_discordant)
    p_value = min(2.0 * min(p_lower_tail, p_upper_tail), 1.0)

    return McNemarResult(b=b, c=c, n_discordant=n_discordant, p_value=p_value)


__all__ = ["McNemarResult", "mcnemar"]
