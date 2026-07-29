"""Known-answer tests for ``auditlm_core.stats`` (Phase 5 §8: "assert exact numbers, not shapes").

Every fixture below is either exactly hand-computable (constant-diff bootstrap, small McNemar
tables, textbook Cohen's d, Holm/BH on a small p-vector) or independently re-derived from the
closed-form power-analysis formulas using the same trusted stdlib ``statistics.NormalDist`` our
implementation itself wraps — never just "call the function and assert it doesn't crash."
"""

from __future__ import annotations

import math

import pytest

from auditlm_core.stats import (
    benjamini_hochberg,
    bootstrap_mean_ci,
    cohens_d_paired,
    holm_bonferroni,
    mcnemar,
    mde,
    norm_cdf,
    norm_ppf,
    paired_bootstrap_diff,
    paired_diff_variance,
    power_for_effect,
    required_n,
)


class TestNormal:
    def test_cdf_of_zero_is_one_half(self) -> None:
        assert norm_cdf(0.0) == pytest.approx(0.5)

    def test_ppf_of_one_half_is_zero(self) -> None:
        assert norm_ppf(0.5) == pytest.approx(0.0, abs=1e-12)

    def test_known_two_sided_95_percent_quantile(self) -> None:
        assert norm_ppf(0.975) == pytest.approx(1.959963984540054, abs=1e-9)

    def test_cdf_ppf_are_inverses(self) -> None:
        for p in (0.01, 0.1, 0.5, 0.8, 0.95, 0.999):
            assert norm_cdf(norm_ppf(p)) == pytest.approx(p, abs=1e-9)

    def test_ppf_rejects_out_of_range(self) -> None:
        with pytest.raises(ValueError):
            norm_ppf(0.0)
        with pytest.raises(ValueError):
            norm_ppf(1.0)


class TestPairedBootstrapDiff:
    def test_constant_diff_collapses_ci_to_a_point(self) -> None:
        # Every case has diff=2 exactly, so every resample's mean diff is exactly 2 — no
        # dependence on the RNG algorithm's internals, fully hand-verifiable.
        result = paired_bootstrap_diff([1, 2, 3], [3, 4, 5], b=500, seed=42)
        assert result.delta == pytest.approx(2.0)
        assert result.ci_low == pytest.approx(2.0)
        assert result.ci_high == pytest.approx(2.0)
        assert result.p_value == pytest.approx(0.0)

    def test_identical_baseline_and_candidate_is_not_significant(self) -> None:
        result = paired_bootstrap_diff([1, 1, 1], [1, 1, 1], b=500, seed=42)
        assert result.delta == pytest.approx(0.0)
        assert result.ci_low == pytest.approx(0.0)
        assert result.ci_high == pytest.approx(0.0)
        assert result.p_value == pytest.approx(1.0)

    def test_delta_is_exact_regardless_of_seed(self) -> None:
        base, cand = [0.1, 0.5, 0.9, 0.2], [0.3, 0.4, 0.95, 0.6]
        expected_delta = (sum(cand) - sum(base)) / len(base)
        for seed in (1, 2, 3):
            result = paired_bootstrap_diff(base, cand, b=200, seed=seed)
            assert result.delta == pytest.approx(expected_delta)

    def test_same_seed_is_reproducible(self) -> None:
        base, cand = [0.1, 0.5, 0.9, 0.2, 0.4], [0.3, 0.4, 0.95, 0.6, 0.1]
        a = paired_bootstrap_diff(base, cand, b=300, seed=7)
        b = paired_bootstrap_diff(base, cand, b=300, seed=7)
        assert a == b

    def test_rejects_unpaired_input(self) -> None:
        with pytest.raises(ValueError):
            paired_bootstrap_diff([1, 2], [1, 2, 3], seed=1)

    def test_rejects_empty_input(self) -> None:
        with pytest.raises(ValueError):
            paired_bootstrap_diff([], [], seed=1)

    def test_alpha_narrows_the_confidence_interval(self) -> None:
        base = [0.1, 0.5, 0.9, 0.2, 0.4, 0.6, 0.3, 0.8]
        cand = [0.3, 0.4, 0.95, 0.6, 0.1, 0.2, 0.5, 0.9]
        wide = paired_bootstrap_diff(base, cand, b=2000, seed=11, alpha=0.05)
        narrow = paired_bootstrap_diff(base, cand, b=2000, seed=11, alpha=0.5)
        assert (narrow.ci_high - narrow.ci_low) < (wide.ci_high - wide.ci_low)
        # Both must still bracket the (alpha-independent) point estimate.
        assert narrow.ci_low <= narrow.delta <= narrow.ci_high
        assert wide.ci_low <= wide.delta <= wide.ci_high


class TestBootstrapMeanCi:
    def test_constant_values_collapse_ci_to_a_point(self) -> None:
        result = bootstrap_mean_ci([0.9, 0.9, 0.9], b=300, seed=1)
        assert result.mean == pytest.approx(0.9)
        assert result.ci_low == pytest.approx(0.9)
        assert result.ci_high == pytest.approx(0.9)

    def test_alpha_narrows_the_confidence_interval(self) -> None:
        values = [0.6, 0.9, 0.2, 0.7, 0.5, 0.8, 0.3, 0.95]
        wide = bootstrap_mean_ci(values, b=2000, seed=3, alpha=0.05)
        narrow = bootstrap_mean_ci(values, b=2000, seed=3, alpha=0.5)
        assert (narrow.ci_high - narrow.ci_low) < (wide.ci_high - wide.ci_low)


class TestMcNemar:
    def test_known_two_by_two_table(self) -> None:
        # 2 discordant pairs where baseline passed and candidate regressed, 8 where baseline
        # failed and candidate improved -> exact binomial p on Binomial(10, 0.5).
        base = [True, True] + [False] * 8
        cand = [False, False] + [True] * 8
        result = mcnemar(base, cand)
        assert result.b == 2
        assert result.c == 8
        assert result.n_discordant == 10
        assert result.p_value == pytest.approx(0.109375)

    def test_symmetric_discordance_is_not_significant(self) -> None:
        base = [True] * 3 + [False] * 3 + [True] * 4
        cand = [False] * 3 + [True] * 3 + [True] * 4
        result = mcnemar(base, cand)
        assert result.b == 3
        assert result.c == 3
        assert result.p_value == pytest.approx(1.0)

    def test_no_discordant_pairs_is_not_significant(self) -> None:
        result = mcnemar([True, False, True], [True, False, True])
        assert result.n_discordant == 0
        assert result.p_value == pytest.approx(1.0)

    def test_rejects_unpaired_input(self) -> None:
        with pytest.raises(ValueError):
            mcnemar([True], [True, False])


class TestCohensDPaired:
    def test_known_paired_differences(self) -> None:
        # diffs = [1, 2, 3, 4, 5]: mean=3, sample std (ddof=1)=sqrt(2.5)=1.5811388300841898
        d = cohens_d_paired([0, 0, 0, 0, 0], [1, 2, 3, 4, 5])
        assert d == pytest.approx(1.8973665961010275, abs=1e-9)

    def test_zero_variance_diffs_is_zero(self) -> None:
        assert cohens_d_paired([0, 0, 0], [2, 2, 2]) == pytest.approx(0.0)

    def test_single_pair_is_zero(self) -> None:
        assert cohens_d_paired([0.0], [1.0]) == pytest.approx(0.0)

    def test_rejects_empty_input(self) -> None:
        with pytest.raises(ValueError):
            cohens_d_paired([], [])


class TestPairedDiffVariance:
    def test_known_variance(self) -> None:
        # diffs = [1, 2, 3, 4, 5] -> sample variance (ddof=1) = 2.5
        assert paired_diff_variance([0, 0, 0, 0, 0], [1, 2, 3, 4, 5]) == pytest.approx(2.5)

    def test_fewer_than_two_cases_is_zero(self) -> None:
        assert paired_diff_variance([0.0], [1.0]) == 0.0


class TestHolmBonferroni:
    def test_known_p_vector_already_sorted(self) -> None:
        adjusted = holm_bonferroni([0.005, 0.01, 0.03, 0.04])
        assert adjusted == pytest.approx([0.02, 0.03, 0.06, 0.06])

    def test_preserves_caller_order(self) -> None:
        # Same four p-values, permuted: positions map to sorted ranks [1, 3, 0, 2].
        adjusted = holm_bonferroni([0.03, 0.005, 0.04, 0.01])
        assert adjusted == pytest.approx([0.06, 0.02, 0.06, 0.03])

    def test_one_spurious_low_p_among_many_is_not_flagged(self) -> None:
        # 1 nominally-significant p among 20 near-uniform noise p-values should not survive
        # Holm correction at alpha=0.05.
        pvals = [0.04] + [0.5 + 0.02 * i for i in range(19)]
        adjusted = holm_bonferroni(pvals)
        assert adjusted[0] > 0.05

    def test_empty_input(self) -> None:
        assert holm_bonferroni([]) == []


class TestBenjaminiHochberg:
    def test_known_p_vector(self) -> None:
        adjusted = benjamini_hochberg([0.005, 0.01, 0.03, 0.04])
        assert adjusted == pytest.approx([0.02, 0.02, 0.04, 0.04])

    def test_empty_input(self) -> None:
        assert benjamini_hochberg([]) == []


class TestPowerAndMde:
    def test_known_mde_fixture(self) -> None:
        # z_(0.975)=1.9599639845400534, z_(0.8)=0.8416212335729144 (stdlib NormalDist, exact) ->
        # mde = (z_a + z_p) * sqrt(variance / n) = 2.8015852181129678 * sqrt(0.25/100)
        assert mde(100, variance=0.25, alpha=0.05, power=0.8) == pytest.approx(
            0.1400792609056484, abs=1e-9
        )

    def test_mde_is_self_consistent_with_power_for_effect(self) -> None:
        # The effect mde() says is detectable at 80% power must itself achieve ~80% power.
        effect = mde(100, variance=0.25, alpha=0.05, power=0.8)
        assert power_for_effect(100, effect, variance=0.25, alpha=0.05) == pytest.approx(
            0.8, abs=1e-4
        )

    def test_known_required_n_fixture(self) -> None:
        # n = (z_a + z_p)^2 * variance / effect^2 = 7.848879... * 1.0 / 0.01 -> ceil(784.888) = 785
        assert required_n(effect=0.1, variance=1.0, alpha=0.05, power=0.8) == 785

    def test_larger_effect_needs_fewer_cases(self) -> None:
        small = required_n(effect=0.05, variance=1.0, alpha=0.05, power=0.8)
        large = required_n(effect=0.2, variance=1.0, alpha=0.05, power=0.8)
        assert large < small

    def test_zero_effect_is_undefined(self) -> None:
        with pytest.raises(ValueError):
            required_n(effect=0.0, variance=1.0, alpha=0.05, power=0.8)

    def test_zero_variance_is_always_detected(self) -> None:
        assert power_for_effect(100, effect=0.1, variance=0.0, alpha=0.05) == 1.0
        assert mde(100, variance=0.0, alpha=0.05, power=0.8) == 0.0

    def test_fewer_than_two_cases_has_zero_power_and_infinite_mde(self) -> None:
        assert power_for_effect(1, effect=0.5, variance=1.0, alpha=0.05) == 0.0
        assert mde(1, variance=1.0, alpha=0.05, power=0.8) == math.inf

    def test_more_cases_increases_power(self) -> None:
        small_n = power_for_effect(20, effect=0.1, variance=1.0, alpha=0.05)
        large_n = power_for_effect(2000, effect=0.1, variance=1.0, alpha=0.05)
        assert large_n > small_n
