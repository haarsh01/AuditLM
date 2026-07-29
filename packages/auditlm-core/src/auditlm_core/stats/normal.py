"""Standard normal CDF/quantile — the only non-elementary math the power module needs.

Thin wrappers over ``statistics.NormalDist`` (stdlib since Python 3.8, exact — not a hand-rolled
approximation), kept as free functions so ``stats.power`` doesn't need to know about the
``NormalDist`` object.
"""

from __future__ import annotations

from statistics import NormalDist

_STANDARD_NORMAL = NormalDist(mu=0.0, sigma=1.0)


def norm_cdf(x: float) -> float:
    """Standard normal CDF ``Φ(x)``."""
    return _STANDARD_NORMAL.cdf(x)


def norm_ppf(p: float) -> float:
    """Inverse standard normal CDF (quantile function) ``Φ⁻¹(p)`` for ``0 < p < 1``."""
    if not 0.0 < p < 1.0:
        raise ValueError(f"norm_ppf requires 0 < p < 1, got {p!r}")
    return _STANDARD_NORMAL.inv_cdf(p)


__all__ = ["norm_cdf", "norm_ppf"]
