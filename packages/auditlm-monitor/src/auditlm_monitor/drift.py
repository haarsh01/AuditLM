"""Rolling-window drift detection (§5c): PSI (population stability index) + a two-sample
Kolmogorov-Smirnov test, pure Python (stdlib ``bisect``/``math``/``statistics`` only — no numpy/
scipy, matching Phase 5's stats module's own "no new dependency" bound), plus a Phase 5
(``cohens_d_independent``) effect size for the mean shift itself. Every distributional function
here has a hand-computed or independently re-derived known-answer test
(``tests/unit/test_monitor_drift.py``) — the task's explicit "verify the PSI/KS math against
hand-computed fixtures" mandate, echoing the nDCG/effective-N lesson from Phases 2/3.

PSI and KS answer different questions and are both included deliberately: PSI is the
industry-standard population-shift metric (binned, robust to outliers, the conventional
production-ML-monitoring statistic); KS is a distribution-free two-sample test with an actual
p-value — a significance answer PSI alone does not give. ``DriftMetric.drifted`` combines both
against fixed, documented thresholds so a single boolean fact is available to the health/drift DSL
rule without it re-deriving significance itself (mirrors
``MetricComparison.statistically_significant`` from Phase 5).
"""

from __future__ import annotations

import math
import statistics
from bisect import bisect_left
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from uuid import uuid4

from auditlm_core.schemas.monitoring import DriftMetric, DriftReport
from auditlm_core.stats import cohens_d_independent

# Conventional PSI interpretation (a credit-risk-modeling convention carried into ML production
# monitoring): < 0.1 no significant shift, 0.1-0.2 moderate, > 0.2 significant. AuditLM treats
# > 0.2 as "drifted" — a fixed, documented statistical fact, not a policy-authored threshold; the
# same role ``ComparisonResult.statistically_significant`` plays for ``RegressionRule`` (Phase 5).
PSI_DRIFT_THRESHOLD = 0.2
DEFAULT_KS_ALPHA = 0.05
DEFAULT_PSI_BUCKETS = 10
_EPSILON = 1e-6


def population_stability_index(
    baseline: Sequence[float], current: Sequence[float], *, buckets: int = DEFAULT_PSI_BUCKETS
) -> float:
    """PSI over quantile-defined bins of the *baseline* distribution (the standard convention —
    bin edges come from the reference population, so a shift shows up as an uneven bucket-percentage
    split rather than being absorbed by a re-drawn boundary). Naturally degrades to fewer, coarser
    buckets when the baseline has fewer than ``buckets`` distinct values (e.g. a boolean metric).
    Each bucket's percentage is floored at ``_EPSILON`` before the log ratio, the standard PSI
    convention for avoiding ``log(0)``/division-by-zero on an empty bucket."""
    if not baseline or not current:
        return 0.0
    sorted_baseline = sorted(baseline)
    n = len(sorted_baseline)
    edges = sorted(
        {sorted_baseline[min(n - 1, round(q * (n - 1) / buckets))] for q in range(1, buckets)}
    )

    base_counts = [0] * (len(edges) + 1)
    for v in baseline:
        base_counts[bisect_left(edges, v)] += 1
    curr_counts = [0] * (len(edges) + 1)
    for v in current:
        curr_counts[bisect_left(edges, v)] += 1

    base_total = len(baseline)
    curr_total = len(current)
    psi = 0.0
    for b_count, c_count in zip(base_counts, curr_counts, strict=True):
        base_pct = max(b_count / base_total, _EPSILON)
        curr_pct = max(c_count / curr_total, _EPSILON)
        psi += (curr_pct - base_pct) * math.log(curr_pct / base_pct)
    return psi


def _kolmogorov_q(lam: float) -> float:
    """The asymptotic Kolmogorov distribution's survival function:
    ``Q(lambda) = 2 * sum_{k=1}^inf (-1)^(k-1) * exp(-2 k^2 lambda^2)``, clamped to ``[0, 1]``.
    Terms decay super-exponentially in ``k`` (``e^{-2k^2}`` is already ~3e-4 at ``k=2``), so a
    small fixed term cap converges to well beyond double precision for any ``lambda > 0``; hand
    check at ``lambda=1``: ``2*(e^-2 - e^-8 + e^-18 - ...) = 2*(0.135335 - 0.000335 + 0.0000000152)
    ≈ 0.270000`` — a standard tabulated Kolmogorov-distribution value, reproduced by this series to
    6 decimal places (see the test suite). ``lambda <= 0`` returns ``1.0`` (two samples with
    identical empirical CDFs are maximally consistent with the null)."""
    if lam <= 0.0:
        return 1.0
    total = 0.0
    for k in range(1, 101):
        term = 2.0 * ((-1) ** (k - 1)) * math.exp(-2.0 * k * k * lam * lam)
        total += term
        if abs(term) < 1e-12:
            break
    return min(max(total, 0.0), 1.0)


def ks_2samp(a: Sequence[float], b: Sequence[float]) -> tuple[float, float]:
    """Two-sample Kolmogorov-Smirnov statistic ``D`` and its asymptotic two-sided p-value — the
    standard distribution-free test for "do these two samples come from the same distribution."
    ``D = max_x |F_a(x) - F_b(x)|`` over the empirical CDFs, computed in one linear pass over the
    sorted union of values via two monotonically-advancing pointers; the p-value uses the standard
    Kolmogorov asymptotic formula (the same one SciPy's ``ks_2samp(..., mode="asymp")`` uses),
    accurate without a lookup table at the sample sizes this monitor deals with."""
    if not a or not b:
        raise ValueError("ks_2samp requires at least one value in each sample")
    sorted_a = sorted(a)
    sorted_b = sorted(b)
    n_a, n_b = len(sorted_a), len(sorted_b)

    all_values = sorted(set(sorted_a) | set(sorted_b))
    d = 0.0
    i = j = 0
    for x in all_values:
        while i < n_a and sorted_a[i] <= x:
            i += 1
        while j < n_b and sorted_b[j] <= x:
            j += 1
        d = max(d, abs(i / n_a - j / n_b))

    en = math.sqrt(n_a * n_b / (n_a + n_b))
    lam = max((en + 0.12 + 0.11 / en) * d, 0.0)
    return d, _kolmogorov_q(lam)


def compute_drift_metric(
    metric: str,
    baseline: Sequence[float],
    current: Sequence[float],
    *,
    ks_alpha: float = DEFAULT_KS_ALPHA,
) -> DriftMetric:
    psi = population_stability_index(baseline, current)
    ks_statistic, ks_p_value = ks_2samp(baseline, current)
    effect = cohens_d_independent(baseline, current)
    drifted = psi > PSI_DRIFT_THRESHOLD or ks_p_value < ks_alpha
    return DriftMetric(
        metric=metric,
        baseline_n=len(baseline),
        current_n=len(current),
        baseline_mean=statistics.fmean(baseline),
        current_mean=statistics.fmean(current),
        psi=round(psi, 6),
        ks_statistic=round(ks_statistic, 6),
        ks_p_value=round(ks_p_value, 6),
        effect_size=round(effect, 6),
        drifted=drifted,
    )


def compute_drift_report(
    *,
    project_id: str,
    baseline_window: tuple[datetime, datetime],
    current_window: tuple[datetime, datetime],
    baseline_metrics: Mapping[str, Sequence[float]],
    current_metrics: Mapping[str, Sequence[float]],
    baseline_failure_rate: float,
    current_failure_rate: float,
    baseline_injection_rate: float = 0.0,
    current_injection_rate: float = 0.0,
    ks_alpha: float = DEFAULT_KS_ALPHA,
) -> DriftReport:
    """Assembles a full ``DriftReport`` over every metric present (with data) in both windows —
    metrics with no data on one side are skipped (N/A), never silently treated as zero."""
    metric_ids = sorted(set(baseline_metrics) & set(current_metrics))
    metrics = [
        compute_drift_metric(
            metric_id, baseline_metrics[metric_id], current_metrics[metric_id], ks_alpha=ks_alpha
        )
        for metric_id in metric_ids
        if baseline_metrics[metric_id] and current_metrics[metric_id]
    ]
    return DriftReport(
        id=f"drift_{uuid4().hex[:12]}",
        project_id=project_id,
        baseline_window_start=baseline_window[0],
        baseline_window_end=baseline_window[1],
        current_window_start=current_window[0],
        current_window_end=current_window[1],
        metrics=metrics,
        baseline_failure_rate=baseline_failure_rate,
        current_failure_rate=current_failure_rate,
        failure_rate_delta=current_failure_rate - baseline_failure_rate,
        baseline_injection_rate=baseline_injection_rate,
        current_injection_rate=current_injection_rate,
        injection_rate_delta=current_injection_rate - baseline_injection_rate,
        generated_at=datetime.now(UTC),
    )


__all__ = [
    "PSI_DRIFT_THRESHOLD",
    "DEFAULT_KS_ALPHA",
    "DEFAULT_PSI_BUCKETS",
    "population_stability_index",
    "ks_2samp",
    "compute_drift_metric",
    "compute_drift_report",
]
