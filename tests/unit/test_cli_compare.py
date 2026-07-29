"""Integration tests for ``auditlm compare`` and ``auditlm run --baseline`` (Phase 5 §8/§9)."""

from __future__ import annotations

import json
from pathlib import Path

import orjson
import pytest
from typer.testing import CliRunner

from auditlm_cli.exit_codes import ExitCode
from auditlm_cli.main import app

runner = CliRunner()
REPO_ROOT = Path(__file__).parents[2]
GOLDEN = str(REPO_ROOT / "evals" / "golden" / "sample_qa.jsonl")
RAG_SAMPLE = str(REPO_ROOT / "evals" / "rag" / "sample_rag.jsonl")
RAG_SUITE_PATH = REPO_ROOT / "examples" / "rag_suite.json"
AGENT_SUITE_PATH = REPO_ROOT / "examples" / "agent_suite.json"


def _write_suite(tmp_path: Path, name: str, *, target_ref: str, dataset_path: str = GOLDEN) -> Path:
    payload = {
        "name": name,
        "dataset_path": dataset_path,
        "target_ref": target_ref,
        "evaluators": [{"id": "exact_match", "config": {"field": "answer"}}],
        "project_id": "test",
    }
    path = tmp_path / f"{name}.json"
    path.write_text(json.dumps(payload))
    return path


def _run_suite(tmp_path: Path, name: str, target_ref: str, *, dataset_path: str = GOLDEN) -> Path:
    suite = _write_suite(tmp_path, name, target_ref=target_ref, dataset_path=dataset_path)
    out_dir = tmp_path / "out" / name
    result = runner.invoke(app, ["run", str(suite), "--output-dir", str(out_dir)])
    assert result.exit_code in (int(ExitCode.PASS), int(ExitCode.WARN), int(ExitCode.BLOCK))
    report = next(out_dir.rglob("*.report.json"))
    return report


def _write_noisy_report(tmp_path: Path, name: str, scores: list[float]) -> Path:
    """A hand-authored run report (bypassing ``auditlm run``) whose boolean ``value`` is always
    ``True`` (so no always-on case-failure guard fires) but whose continuous
    ``normalized_score`` varies across cases — the scenario a power/MDE rule exists to catch."""
    cases = [
        {
            "case_id": f"case_{i:03d}",
            "risk_level": "low",
            "tags": [],
            "target_status": "success",
            "target_error": None,
            "results": [{"evaluator_id": "faithfulness", "value": True, "normalized_score": score}],
        }
        for i, score in enumerate(scores)
    ]
    document = {
        "report_schema_version": "1.2.0",
        "run": {
            "id": f"run_{name}",
            "project_id": "test",
            "suite_id": "suite_1",
            "status": "succeeded",
            "started_at": "2026-01-01T00:00:00+00:00",
            "completed_at": "2026-01-01T00:00:01+00:00",
        },
        "manifest": None,
        "cases": cases,
        "findings": [],
        "comparison": None,
        "gate": {
            "id": "gate_placeholder",
            "run_id": f"run_{name}",
            "policy_id": "policy_placeholder",
            "decision": "PASS",
            "reasons": [],
            "rule_outcomes": [],
            "decided_at": "2026-01-01T00:00:01+00:00",
        },
    }
    path = tmp_path / f"{name}.report.json"
    path.write_text(json.dumps(document))
    return path


class TestRunWithBaseline:
    def test_unchanged_candidate_stays_pass_with_comparison_embedded(self, tmp_path: Path) -> None:
        baseline_report = _run_suite(
            tmp_path, "baseline", "tests.unit.fixtures.demo_targets:all_correct"
        )

        suite = _write_suite(
            tmp_path, "candidate", target_ref="tests.unit.fixtures.demo_targets:all_correct"
        )
        out_dir = tmp_path / "out" / "candidate"
        result = runner.invoke(
            app,
            [
                "run",
                str(suite),
                "--output-dir",
                str(out_dir),
                "--baseline",
                str(baseline_report),
                "--seed",
                "1",
            ],
        )
        assert result.exit_code == int(ExitCode.PASS)
        assert "Comparison:" in result.stdout
        report = next(out_dir.rglob("*.report.json"))
        document = orjson.loads(report.read_bytes())
        assert document["comparison"] is not None
        assert document["comparison"]["paired_case_count"] == 6

    def test_missing_baseline_report_exits_error(self, tmp_path: Path) -> None:
        suite = _write_suite(
            tmp_path, "candidate", target_ref="tests.unit.fixtures.demo_targets:all_correct"
        )
        result = runner.invoke(
            app,
            [
                "run",
                str(suite),
                "--output-dir",
                str(tmp_path / "out"),
                "--baseline",
                str(tmp_path / "missing.report.json"),
            ],
        )
        assert result.exit_code == int(ExitCode.ERROR)
        assert "error:" in result.stdout

    def test_invalid_policy_file_exits_error(self, tmp_path: Path) -> None:
        bad_policy = tmp_path / "policy.json"
        bad_policy.write_text(json.dumps({"spec": {"hardBlocks": [{"id": "bad"}]}}))
        suite = _write_suite(
            tmp_path, "candidate", target_ref="tests.unit.fixtures.demo_targets:all_correct"
        )
        result = runner.invoke(
            app,
            [
                "run",
                str(suite),
                "--output-dir",
                str(tmp_path / "out"),
                "--policy",
                str(bad_policy),
            ],
        )
        assert result.exit_code == int(ExitCode.ERROR)
        assert "error:" in result.stdout


class TestCompareCommand:
    def test_produces_report_and_pass_exit_code(self, tmp_path: Path) -> None:
        baseline_report = _run_suite(
            tmp_path, "baseline", "tests.unit.fixtures.demo_targets:all_correct"
        )
        candidate_report = _run_suite(
            tmp_path, "candidate", "tests.unit.fixtures.demo_targets:all_correct"
        )

        result = runner.invoke(
            app,
            [
                "compare",
                "--baseline",
                str(baseline_report),
                "--candidate",
                str(candidate_report),
                "--output-dir",
                str(tmp_path / "cmp"),
                "--seed",
                "5",
            ],
        )
        assert result.exit_code == int(ExitCode.PASS)
        assert "Comparison:" in result.stdout
        reports = list((tmp_path / "cmp").rglob("*.compare.report.json"))
        assert len(reports) == 1

    def test_accepts_report_directories(self, tmp_path: Path) -> None:
        baseline_report = _run_suite(
            tmp_path, "baseline", "tests.unit.fixtures.demo_targets:all_correct"
        )
        candidate_report = _run_suite(
            tmp_path, "candidate", "tests.unit.fixtures.demo_targets:all_correct"
        )

        result = runner.invoke(
            app,
            [
                "compare",
                "--baseline",
                str(baseline_report.parent),
                "--candidate",
                str(candidate_report.parent),
                "--output-dir",
                str(tmp_path / "cmp"),
            ],
        )
        assert result.exit_code == int(ExitCode.PASS)

    def test_mismatched_datasets_exit_error(self, tmp_path: Path) -> None:
        baseline_report = _run_suite(
            tmp_path, "baseline", "tests.unit.fixtures.demo_targets:all_correct"
        )
        candidate_report = _run_suite(
            tmp_path,
            "candidate",
            "examples.rag_target:answer",
            dataset_path=RAG_SAMPLE,
        )

        result = runner.invoke(
            app,
            [
                "compare",
                "--baseline",
                str(baseline_report),
                "--candidate",
                str(candidate_report),
                "--output-dir",
                str(tmp_path / "cmp"),
            ],
        )
        assert result.exit_code == int(ExitCode.ERROR)
        assert "error:" in result.stdout

    def test_invalid_correction_method_exits_error(self, tmp_path: Path) -> None:
        baseline_report = _run_suite(
            tmp_path, "baseline", "tests.unit.fixtures.demo_targets:all_correct"
        )
        result = runner.invoke(
            app,
            [
                "compare",
                "--baseline",
                str(baseline_report),
                "--candidate",
                str(baseline_report),
                "--output-dir",
                str(tmp_path / "cmp"),
                "--correction",
                "not_a_method",
            ],
        )
        assert result.exit_code == int(ExitCode.ERROR)

    def test_underpowered_metric_maps_to_insufficient_evidence_warn_by_default(
        self, tmp_path: Path
    ) -> None:
        # A run that would otherwise PASS (every case's boolean `value` is True, so no always-on
        # guard fires) but whose continuous `normalized_score` is too noisy, at n=6, to meet an
        # aggressive min_power bar — this is the scenario INSUFFICIENT_EVIDENCE exists for: never
        # silently PASS an underpowered comparison.
        baseline_report = _write_noisy_report(tmp_path, "baseline", [0.90] * 6)
        candidate_report = _write_noisy_report(
            tmp_path, "candidate", [0.88, 0.92, 0.89, 0.91, 0.90, 0.90]
        )

        policy_path = tmp_path / "policy.json"
        policy_path.write_text(
            json.dumps(
                {
                    "spec": {
                        "powerRequirements": [
                            {"id": "p1", "metric": "faithfulness", "min_power": 0.99}
                        ]
                    }
                }
            )
        )

        result = runner.invoke(
            app,
            [
                "compare",
                "--baseline",
                str(baseline_report),
                "--candidate",
                str(candidate_report),
                "--policy",
                str(policy_path),
                "--output-dir",
                str(tmp_path / "cmp"),
            ],
        )
        assert result.exit_code == int(ExitCode.WARN)
        assert "INSUFFICIENT_EVIDENCE" in result.stdout

    def test_insufficient_evidence_severity_block_maps_to_block_exit_code(
        self, tmp_path: Path
    ) -> None:
        baseline_report = _write_noisy_report(tmp_path, "baseline", [0.90] * 6)
        candidate_report = _write_noisy_report(
            tmp_path, "candidate", [0.88, 0.92, 0.89, 0.91, 0.90, 0.90]
        )

        policy_path = tmp_path / "policy.json"
        policy_path.write_text(
            json.dumps(
                {
                    "spec": {
                        "insufficient_evidence_severity": "block",
                        "powerRequirements": [
                            {"id": "p1", "metric": "faithfulness", "min_power": 0.99}
                        ],
                    }
                }
            )
        )

        result = runner.invoke(
            app,
            [
                "compare",
                "--baseline",
                str(baseline_report),
                "--candidate",
                str(candidate_report),
                "--policy",
                str(policy_path),
                "--output-dir",
                str(tmp_path / "cmp"),
            ],
        )
        assert result.exit_code == int(ExitCode.BLOCK)


@pytest.mark.parametrize("suite_path", [RAG_SUITE_PATH, AGENT_SUITE_PATH], ids=["rag", "agent"])
def test_seeded_security_suites_still_block_under_a_nontrivial_dsl_policy(
    tmp_path: Path, suite_path: Path
) -> None:
    """Critical regression guard (§8): the Phase 3 fabricated-citation suite and the Phase 4
    seeded-injection suite must still exit BLOCK once evaluated through a real DSL policy, not
    just the historical empty-spec default."""
    policy_path = tmp_path / "policy.json"
    policy_path.write_text(
        json.dumps(
            {
                "spec": {
                    "minimumCases": 1,
                    "requirements": [
                        {
                            "id": "always_true",
                            "metric": "does_not_exist",
                            "comparator": ">=",
                            "threshold": 0.0,
                        }
                    ],
                }
            }
        )
    )
    result = runner.invoke(
        app,
        [
            "run",
            str(suite_path),
            "--output-dir",
            str(tmp_path / "out"),
            "--policy",
            str(policy_path),
        ],
    )
    assert result.exit_code == int(ExitCode.BLOCK)
    assert "Verdict: BLOCK" in result.stdout
