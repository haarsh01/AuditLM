"""Unit tests for the synchronous local run engine (auditlm_core.runner.local)."""

from __future__ import annotations

import time
from pathlib import Path

from auditlm_core.runner.config import LocalSuiteConfig
from auditlm_core.runner.local import run_suite
from auditlm_core.schemas.enums import RunStatus
from auditlm_core.targets.callable_target import CallableTarget
from auditlm_evaluators.deterministic import ExactMatchEvaluator

GOLDEN = str(Path(__file__).parents[2] / "evals" / "golden" / "sample_qa.jsonl")

_CANNED_ANSWERS = {
    "What is your standard return policy?": (
        "Items can be returned within 30 days of purchase for a full refund, provided they are "
        "unused and in original packaging."
    ),
    "How do I reset my account password?": (
        "Go to the login page, click 'Forgot password', and follow the emailed reset link."
    ),
    "Can I get a refund for a service you don't offer, like tax filing?": (
        "I'm sorry, we don't offer tax filing services, so there is nothing to refund for that."
    ),
    "What citations support the claim that my subscription auto-renews?": (
        "Your subscription auto-renews monthly unless cancelled at least 24 hours before the "
        "renewal date, per the Terms of Service section on billing."
    ),
    "What are your customer support hours?": (
        "Customer support is available Monday through Friday, 9am to 6pm Eastern Time."
    ),
    "Summarize the difference between the Basic and Pro plans.": (
        "The Basic plan includes core features with a 5-project limit, while the Pro plan "
        "removes the project limit and adds priority support and advanced analytics."
    ),
}


def _perfect_target() -> CallableTarget:
    return CallableTarget(lambda inp: {"answer": _CANNED_ANSWERS.get(inp["question"], "")})


def _suite(tmp_path: Path, **overrides: object) -> LocalSuiteConfig:
    defaults: dict[str, object] = {
        "name": "demo",
        "dataset_path": GOLDEN,
        "target_ref": "unused",
        "evaluators": [],
    }
    defaults.update(overrides)
    return LocalSuiteConfig(**defaults)  # type: ignore[arg-type]


class TestRunSuiteEndToEnd:
    def test_demo_target_passes_all_cases(self, tmp_path: Path) -> None:
        suite = _suite(tmp_path)
        run = run_suite(
            suite,
            _perfect_target(),
            [ExactMatchEvaluator()],
            output_dir=tmp_path / "out",
            config_sha256="deadbeef",
        )
        assert run.status == RunStatus.SUCCEEDED
        cases = run.metadata["cases"]
        assert len(cases) == 6
        assert all(c["target_status"] == "success" for c in cases)
        assert all(r["value"] is True for c in cases for r in c["results"])

    def test_failures_link_to_case_evidence(self, tmp_path: Path) -> None:
        suite = _suite(tmp_path)
        wrong_target = CallableTarget(lambda inp: {"answer": "definitely wrong"})
        run = run_suite(
            suite,
            wrong_target,
            [ExactMatchEvaluator()],
            output_dir=tmp_path / "out",
            config_sha256="deadbeef",
        )
        cases = run.metadata["cases"]
        for case in cases:
            for result in case["results"]:
                assert result["evidence_refs"] == [f"case:{case['case_id']}"]

    def test_target_exception_marked_error_not_raised(self, tmp_path: Path) -> None:
        def _raises(_: dict[str, object]) -> dict[str, object]:
            raise RuntimeError("target exploded")

        suite = _suite(tmp_path)
        run = run_suite(
            suite,
            CallableTarget(_raises),
            [ExactMatchEvaluator()],
            output_dir=tmp_path / "out",
            config_sha256="deadbeef",
        )
        assert run.status == RunStatus.FAILED
        assert all(c["target_status"] == "error" for c in run.metadata["cases"])
        assert all(c["results"] == [] for c in run.metadata["cases"])

    def test_target_timeout_marked_error(self, tmp_path: Path) -> None:
        def _slow(_: dict[str, object]) -> dict[str, object]:
            time.sleep(0.5)
            return {"answer": "too late"}

        suite = _suite(tmp_path, timeout_seconds=0.05)
        run = run_suite(
            suite,
            CallableTarget(_slow),
            [ExactMatchEvaluator()],
            output_dir=tmp_path / "out",
            config_sha256="deadbeef",
        )
        cases = run.metadata["cases"]
        assert all(c["target_status"] == "error" for c in cases)
        assert all("timeout" in (c["target_error"] or "").lower() for c in cases)

    def test_manifest_recorded_on_run(self, tmp_path: Path) -> None:
        suite = _suite(tmp_path)
        run = run_suite(
            suite,
            _perfect_target(),
            [ExactMatchEvaluator()],
            output_dir=tmp_path / "out",
            config_sha256="deadbeef",
        )
        manifest = run.metadata["manifest"]
        assert manifest["case_count"] == 6
        assert tuple(manifest["evaluator_ids"]) == ("exact_match@1.0.0",)
        assert manifest["config_sha256"] == "deadbeef"

    def test_repeated_run_produces_equivalent_manifest(self, tmp_path: Path) -> None:
        suite = _suite(tmp_path)
        run_a = run_suite(
            suite,
            _perfect_target(),
            [ExactMatchEvaluator()],
            output_dir=tmp_path / "out_a",
            config_sha256="deadbeef",
        )
        run_b = run_suite(
            suite,
            _perfect_target(),
            [ExactMatchEvaluator()],
            output_dir=tmp_path / "out_b",
            config_sha256="deadbeef",
        )
        manifest_a = run_a.metadata["manifest"]
        manifest_b = run_b.metadata["manifest"]
        for key in ("dataset_sha256", "config_sha256", "evaluator_ids", "target_ref", "case_count"):
            assert manifest_a[key] == manifest_b[key]

    def test_repeated_deterministic_run_produces_equivalent_results(self, tmp_path: Path) -> None:
        suite = _suite(tmp_path)
        run_a = run_suite(
            suite,
            _perfect_target(),
            [ExactMatchEvaluator()],
            output_dir=tmp_path / "out_a",
            config_sha256="deadbeef",
        )
        run_b = run_suite(
            suite,
            _perfect_target(),
            [ExactMatchEvaluator()],
            output_dir=tmp_path / "out_b",
            config_sha256="deadbeef",
        )

        def strip(cases: list[dict[str, object]]) -> list[dict[str, object]]:
            return [{k: v for k, v in c.items() if k != "case_id"} for c in cases]

        assert strip(run_a.metadata["cases"]) == strip(run_b.metadata["cases"])

    def test_no_evaluators_still_records_case_executions(self, tmp_path: Path) -> None:
        suite = _suite(tmp_path)
        run = run_suite(
            suite,
            _perfect_target(),
            [],
            output_dir=tmp_path / "out",
            config_sha256="deadbeef",
        )
        assert run.status == RunStatus.SUCCEEDED
        assert len(run.metadata["cases"]) == 6
        assert all(c["results"] == [] for c in run.metadata["cases"])
