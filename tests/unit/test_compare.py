"""Unit tests for ``auditlm_core.compare.compare_runs`` (Phase 5 §8 acceptance criteria)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from auditlm_core.compare import ComparisonError, case_metric_value, compare_runs, metric_series
from auditlm_core.schemas.entities import EvalRun
from auditlm_core.schemas.enums import RunStatus
from auditlm_core.schemas.ids import ApplicationVersionId, EvaluationSuiteId, ProjectId, RunId

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _run(run_id: str, cases: list[dict[str, object]]) -> EvalRun:
    return EvalRun(
        id=RunId(run_id),
        project_id=ProjectId("proj_1"),
        suite_id=EvaluationSuiteId("suite_1"),
        application_version_id=ApplicationVersionId("version_1"),
        status=RunStatus.SUCCEEDED,
        started_at=NOW,
        completed_at=NOW,
        metadata={"cases": cases},
    )


def _case(
    case_id: str, tags: list[str], value: bool | float, *, evaluator_id: str = "exact_match"
) -> dict[str, object]:
    return {
        "case_id": case_id,
        "risk_level": "low",
        "tags": tags,
        "target_status": "success",
        "results": [{"evaluator_id": evaluator_id, "value": value}],
    }


def _unchanged_cases(n: int, tag: str) -> list[dict[str, object]]:
    return [_case(f"{tag}_{i}", [tag], True) for i in range(n)]


class TestCaseMetricValue:
    def test_prefers_normalized_score_over_value(self) -> None:
        case = {
            "case_id": "c1",
            "results": [{"evaluator_id": "faithfulness", "value": True, "normalized_score": 0.6}],
        }
        assert case_metric_value(case, "faithfulness") == 0.6

    def test_coerces_boolean_value(self) -> None:
        case = {"case_id": "c1", "results": [{"evaluator_id": "exact_match", "value": False}]}
        assert case_metric_value(case, "exact_match") == 0.0

    def test_missing_evaluator_is_none(self) -> None:
        case = {"case_id": "c1", "results": []}
        assert case_metric_value(case, "exact_match") is None

    def test_non_numeric_value_is_none(self) -> None:
        case = {"case_id": "c1", "results": [{"evaluator_id": "label", "value": "high"}]}
        assert case_metric_value(case, "label") is None


class TestMetricSeries:
    def test_skips_cases_without_the_metric(self) -> None:
        cases: list[dict[str, object]] = [_case("c1", [], True), {"case_id": "c2", "results": []}]
        assert metric_series(cases, "exact_match") == [1.0]


class TestCompareRunsPairing:
    def test_mismatched_case_ids_raises(self) -> None:
        baseline = _run("base", [_case("a", [], True)])
        candidate = _run("cand", [_case("b", [], True)])
        with pytest.raises(ComparisonError):
            compare_runs(baseline, candidate, seed=1)

    def test_identical_runs_show_no_regression(self) -> None:
        cases = _unchanged_cases(10, "core")
        baseline = _run("base", cases)
        candidate = _run("cand", cases)
        result = compare_runs(baseline, candidate, seed=1, b=500)
        assert result.paired_case_count == 10
        metric = result.metrics[0]
        assert metric.delta == pytest.approx(0.0)
        assert metric.statistically_significant is False
        assert metric.sufficient_power is True
        assert metric.additional_cases_needed == 0

    def test_reproducible_across_calls_with_same_seed(self) -> None:
        base_cases = _unchanged_cases(12, "core")
        cand_cases = [_case(f"core_{i}", ["core"], i >= 5) for i in range(12)]
        baseline, candidate = _run("base", base_cases), _run("cand", cand_cases)
        r1 = compare_runs(baseline, candidate, seed=99, b=300)
        r2 = compare_runs(baseline, candidate, seed=99, b=300)
        assert r1 == r2


class TestRegressionDetection:
    def _baseline_and_candidate(self) -> tuple[EvalRun, EvalRun]:
        base_cases = (
            [_case(f"core_{i}", ["core"], True) for i in range(20)]
            + [_case(f"rare_{i}", ["rare_locale"], True) for i in range(2)]
            + [_case(f"misc_{i}", ["misc"], True) for i in range(8)]
        )
        cand_cases = (
            [_case(f"core_{i}", ["core"], i >= 10) for i in range(20)]
            + [_case("rare_0", ["rare_locale"], True), _case("rare_1", ["rare_locale"], False)]
            + [_case(f"misc_{i}", ["misc"], True) for i in range(8)]
        )
        return _run("base", base_cases), _run("cand", cand_cases)

    def test_well_powered_slice_regression_is_significant_after_correction(self) -> None:
        baseline, candidate = self._baseline_and_candidate()
        result = compare_runs(baseline, candidate, seed=42, b=2000)
        core = next(sl for sl in result.slices if sl.slice == "core").metrics[0]
        assert core.n == 20
        assert core.delta == pytest.approx(-0.5)
        assert core.statistically_significant is True
        assert core.corrected_p_value < 0.05

    def test_underpowered_tiny_slice_is_not_flagged_significant(self) -> None:
        baseline, candidate = self._baseline_and_candidate()
        result = compare_runs(baseline, candidate, seed=42, b=2000)
        rare = next(sl for sl in result.slices if sl.slice == "rare_locale").metrics[0]
        assert rare.n == 2
        assert rare.statistically_significant is False
        assert rare.sufficient_power is False
        assert rare.additional_cases_needed is not None
        assert rare.additional_cases_needed > 0

    def test_unchanged_slice_reports_full_confidence_not_underpowered(self) -> None:
        baseline, candidate = self._baseline_and_candidate()
        result = compare_runs(baseline, candidate, seed=42, b=2000)
        misc = next(sl for sl in result.slices if sl.slice == "misc").metrics[0]
        assert misc.delta == pytest.approx(0.0)
        assert misc.sufficient_power is True
        assert misc.additional_cases_needed == 0

    def test_one_spurious_slice_among_many_noisy_slices_is_not_flagged(self) -> None:
        # One "regression" among many independently-noisy slices should not survive Holm
        # correction — the multiplicity-caution acceptance criterion (§8).
        base_cases = []
        cand_cases = []
        for slice_i in range(15):
            tag = f"slice_{slice_i}"
            for i in range(8):
                # Every slice has one discordant pair except slice 0, which is unchanged; none of
                # this is a real, decisive signal on its own.
                flips = i == 0 and slice_i != 7
                base_cases.append(_case(f"{tag}_{i}", [tag], True))
                cand_cases.append(_case(f"{tag}_{i}", [tag], not flips))
        baseline, candidate = _run("base", base_cases), _run("cand", cand_cases)
        result = compare_runs(baseline, candidate, seed=7, b=1000)
        assert all(not sl.metrics[0].statistically_significant for sl in result.slices)


class TestMultipleMetrics:
    def test_two_evaluators_are_compared_independently(self) -> None:
        base_cases: list[dict[str, object]] = [
            {
                "case_id": f"c{i}",
                "tags": [],
                "results": [
                    {"evaluator_id": "exact_match", "value": True},
                    {"evaluator_id": "faithfulness", "value": True, "normalized_score": 0.9},
                ],
            }
            for i in range(10)
        ]
        cand_cases: list[dict[str, object]] = [
            {
                "case_id": f"c{i}",
                "tags": [],
                "results": [
                    {"evaluator_id": "exact_match", "value": True},
                    {"evaluator_id": "faithfulness", "value": True, "normalized_score": 0.85},
                ],
            }
            for i in range(10)
        ]
        baseline, candidate = _run("base", base_cases), _run("cand", cand_cases)
        result = compare_runs(baseline, candidate, seed=3, b=300)
        metric_ids = {m.metric for m in result.metrics}
        assert metric_ids == {"exact_match", "faithfulness"}
        exact_match = next(m for m in result.metrics if m.metric == "exact_match")
        assert exact_match.method == "mcnemar"
        faithfulness = next(m for m in result.metrics if m.metric == "faithfulness")
        assert faithfulness.method == "paired_bootstrap"
