"""Minimum detectable effect and statistical power for a paired-difference test.

The Phase 5 differentiator: an eval set can be too small (or too noisy) to say anything reliable
about a given regression threshold, and the gate must say so instead of defaulting to PASS.

All three functions model a one-sample (paired-difference) two-sided z-test on the mean of the
per-case differences — the same statistic ``stats.bootstrap.paired_bootstrap_diff`` estimates via
resampling. ``variance`` throughout is the *sample variance of the paired differences*
(``stats.bootstrap.paired_diff_variance``), not a per-arm variance.
"""

from __future__ import annotations

import math

from auditlm_core.stats.normal import norm_cdf, norm_ppf


def power_for_effect(n: int, effect: float, variance: float, alpha: float = 0.05) -> float:
    """Probability of detecting ``effect`` (the true paired-difference mean) as statistically
    significant at level ``alpha``, given ``n`` paired cases and diff-variance ``variance``.

    Closed-form two-sided z-test power: ``Φ(|effect| * sqrt(n / variance) - z_(1-α/2)) +
    Φ(-|effect| * sqrt(n / variance) - z_(1-α/2))`` — both tails, since a two-sided test can
    reject in either direction (the second term is negligible for any effect worth detecting, but
    included for correctness rather than assumed away).
    """
    if n < 2:
        return 0.0
    if variance <= 0.0:
        return 1.0 if effect != 0.0 else alpha
    z_alpha = norm_ppf(1.0 - alpha / 2.0)
    ncp = abs(effect) * math.sqrt(n / variance)
    return norm_cdf(ncp - z_alpha) + norm_cdf(-ncp - z_alpha)


def mde(n: int, variance: float, alpha: float = 0.05, power: float = 0.8) -> float:
    """Minimum detectable effect: the smallest true paired-difference mean that ``n`` cases (at
    diff-variance ``variance``) could detect with the given ``power`` at level ``alpha``.

    Standard closed-form sample-size-formula inversion, ``δ = (z_(1-α/2) + z_power) * σ / sqrt(n)``
    — the conventional approximation that drops the (here negligible) opposite-tail power term
    ``power_for_effect`` itself includes; see the module docstring's power-analysis literature note.
    """
    if n < 2:
        return math.inf
    if variance <= 0.0:
        return 0.0
    z_alpha = norm_ppf(1.0 - alpha / 2.0)
    z_power = norm_ppf(power)
    return (z_alpha + z_power) * math.sqrt(variance / n)


def required_n(effect: float, variance: float, alpha: float = 0.05, power: float = 0.8) -> int:
    """Minimum paired-case count to detect ``effect`` with the given ``power`` at level ``alpha``.

    Inverse of ``mde``: ``n = ((z_(1-α/2) + z_power)^2 * variance) / effect^2``, rounded up.
    """
    if effect == 0.0:
        raise ValueError("required_n is undefined for effect == 0.0 (infinite cases needed)")
    if variance <= 0.0:
        return 2
    z_alpha = norm_ppf(1.0 - alpha / 2.0)
    z_power = norm_ppf(power)
    n = ((z_alpha + z_power) ** 2) * variance / (effect**2)
    return max(2, math.ceil(n))


__all__ = ["power_for_effect", "mde", "required_n"]
