"""PSI/KS drift math verified against hand-computed fixtures (§9's explicit mandate) — the
recurring lesson from Phases 2/3 (Cohen's kappa, nDCG): correctness, not just shape.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime

import pytest

from auditlm_monitor.drift import (
    PSI_DRIFT_THRESHOLD,
    _kolmogorov_q,
    compute_drift_metric,
    compute_drift_report,
    ks_2samp,
    population_stability_index,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


class TestKolmogorovQ:
    def test_lambda_zero_is_maximal_consistency(self) -> None:
        assert _kolmogorov_q(0.0) == 1.0

    def test_lambda_one_matches_hand_derived_series(self) -> None:
        # Hand-derived: Q(1) = 2*(e^-2 - e^-8 + e^-18 - e^-32 + ...)
        #             ≈ 2*(0.1353353 - 0.0003355 + 0.0000000152) ≈ 0.2700000
        expected = 2.0 * (math.exp(-2) - math.exp(-8) + math.exp(-18) - math.exp(-32))
        assert _kolmogorov_q(1.0) == pytest.approx(expected, abs=1e-9)

    def test_large_lambda_approaches_zero(self) -> None:
        assert _kolmogorov_q(3.0) < 1e-6

    def test_monotonically_decreasing(self) -> None:
        values = [_kolmogorov_q(x) for x in (0.1, 0.5, 1.0, 1.5, 2.0)]
        assert values == sorted(values, reverse=True)


class TestKs2Samp:
    def test_identical_samples_have_zero_statistic_and_p_one(self) -> None:
        d, p = ks_2samp([1.0, 2.0, 3.0, 4.0, 5.0], [1.0, 2.0, 3.0, 4.0, 5.0])
        assert d == 0.0
        assert p == 1.0

    def test_fully_separated_samples_have_max_statistic(self) -> None:
        # base entirely below cand -> the empirical CDFs never overlap -> D = 1.0 exactly (at
        # x=max(base), F_base=1.0, F_cand=0.0).
        d, p = ks_2samp([1.0, 2.0, 3.0], [4.0, 5.0, 6.0])
        assert d == 1.0
        assert 0.0 < p < 0.05  # small samples, but still a clearly significant separation

    def test_larger_n_with_full_separation_gives_smaller_p(self) -> None:
        small_d, small_p = ks_2samp([1.0, 2.0], [10.0, 11.0])
        large_d, large_p = ks_2samp(list(range(50)), list(range(1000, 1050)))
        assert small_d == large_d == 1.0
        assert large_p < small_p  # more evidence of the same separation -> more significant

    def test_hand_computed_partial_overlap(self) -> None:
        # base = [1,2,3,4], cand = [2,3,4,5]. Empirical CDFs (evaluated at the pooled sorted
        # values 1,2,3,4,5): F_base = [.25,.5,.75,1,1], F_cand = [0,.25,.5,.75,1].
        # |diff| = [.25,.25,.25,.25,0] -> D = 0.25 (hand-computed).
        d, _ = ks_2samp([1.0, 2.0, 3.0, 4.0], [2.0, 3.0, 4.0, 5.0])
        assert d == pytest.approx(0.25, abs=1e-9)


class TestPopulationStabilityIndex:
    def test_identical_distributions_have_zero_psi(self) -> None:
        values = list(range(100))
        assert population_stability_index(values, values) == pytest.approx(0.0, abs=1e-9)

    def test_hand_computed_two_bucket_formula(self) -> None:
        # baseline=[0.0, 1.0], buckets=2 -> one quantile edge at sorted_baseline[round(0.5)] =
        # sorted_baseline[0] = 0.0 (Python's round-half-to-even), splitting into bucket0 (<=0.0)
        # and bucket1 (>0.0) — an exact 50/50 baseline split. current=[0.0, 0.0] falls entirely
        # into bucket0 (100/0). PSI = sum (curr_pct - base_pct) * ln(curr_pct / base_pct):
        #   bucket0: base=0.5, curr=1.0 -> (1.0-0.5)*ln(1.0/0.5)
        #   bucket1: base=0.5, curr=1e-6 (floored) -> (1e-6-0.5)*ln(1e-6/0.5)
        baseline = [0.0, 1.0]
        current = [0.0, 0.0]
        psi = population_stability_index(baseline, current, buckets=2)
        expected = (1.0 - 0.5) * math.log(1.0 / 0.5) + (1e-6 - 0.5) * math.log(1e-6 / 0.5)
        assert psi == pytest.approx(expected, abs=1e-9)

    def test_large_shift_exceeds_drift_threshold(self) -> None:
        baseline = list(range(100))
        current = [x + 200 for x in range(100)]  # a total, non-overlapping shift
        assert population_stability_index(baseline, current) > PSI_DRIFT_THRESHOLD

    def test_small_shift_stays_under_threshold(self) -> None:
        baseline = list(range(1000))
        current = list(range(1000))  # identical -> definitely under threshold
        assert population_stability_index(baseline, current) < PSI_DRIFT_THRESHOLD

    def test_boolean_metric_binning_does_not_crash(self) -> None:
        baseline = [0.0] * 80 + [1.0] * 20
        current = [0.0] * 60 + [1.0] * 40
        psi = population_stability_index(baseline, current)
        assert psi > 0.0


class TestComputeDriftMetric:
    def test_identical_windows_are_not_drifted(self) -> None:
        values = [0.9] * 50 + [1.0] * 50
        metric = compute_drift_metric("exact_match", values, values)
        assert metric.drifted is False
        assert metric.psi == pytest.approx(0.0, abs=1e-9)
        assert metric.ks_p_value == 1.0

    def test_a_seeded_shift_is_detected(self) -> None:
        baseline = [1.0] * 90 + [0.0] * 10  # 90% pass rate
        current = [1.0] * 40 + [0.0] * 60  # 40% pass rate — a real regression
        metric = compute_drift_metric("exact_match", baseline, current)
        assert metric.drifted is True
        assert metric.baseline_mean == pytest.approx(0.9)
        assert metric.current_mean == pytest.approx(0.4)


class TestComputeDriftReport:
    def test_report_assembles_only_shared_metrics_with_data(self) -> None:
        report = compute_drift_report(
            project_id="proj_1",
            baseline_window=(NOW, NOW),
            current_window=(NOW, NOW),
            baseline_metrics={"a": [1.0, 1.0], "b": []},
            current_metrics={"a": [1.0, 1.0], "c": [1.0]},
            baseline_failure_rate=0.05,
            current_failure_rate=0.10,
        )
        assert [m.metric for m in report.metrics] == ["a"]  # "b" empty, "c" not in baseline
        assert report.failure_rate_delta == pytest.approx(0.05)
