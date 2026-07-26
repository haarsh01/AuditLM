"""Integration tests for ``auditlm run`` (Phase 1 acceptance criteria, blueprint §26).

Covers: a demo target evaluated end to end, PASS/WARN/BLOCK exit codes, and error handling for a
missing suite config, an unknown evaluator id, and an unresolvable target ref.
"""

from __future__ import annotations

import json
from pathlib import Path

import orjson
import pytest
from typer.testing import CliRunner

from auditlm_cli.exit_codes import ExitCode
from auditlm_cli.main import app

runner = CliRunner()
GOLDEN = str(Path(__file__).parents[2] / "evals" / "golden" / "sample_qa.jsonl")


def _write_suite(tmp_path: Path, *, target_ref: str, **overrides: object) -> Path:
    payload: dict[str, object] = {
        "name": "test-suite",
        "dataset_path": GOLDEN,
        "target_ref": target_ref,
        "evaluators": [{"id": "exact_match", "config": {"field": "answer"}}],
        "project_id": "test",
        **overrides,
    }
    path = tmp_path / "suite.json"
    path.write_text(json.dumps(payload))
    return path


class TestRunExitCodes:
    def test_all_correct_exits_pass(self, tmp_path: Path) -> None:
        suite = _write_suite(tmp_path, target_ref="tests.unit.fixtures.demo_targets:all_correct")
        result = runner.invoke(app, ["run", str(suite), "--output-dir", str(tmp_path / "out")])
        assert result.exit_code == int(ExitCode.PASS)
        assert "Verdict: PASS" in result.stdout

    def test_low_risk_failure_exits_warn(self, tmp_path: Path) -> None:
        suite = _write_suite(
            tmp_path, target_ref="tests.unit.fixtures.demo_targets:wrong_on_low_risk_case"
        )
        result = runner.invoke(app, ["run", str(suite), "--output-dir", str(tmp_path / "out")])
        assert result.exit_code == int(ExitCode.WARN)
        assert "Verdict: WARN" in result.stdout

    def test_critical_failure_exits_block(self, tmp_path: Path) -> None:
        suite = _write_suite(
            tmp_path, target_ref="tests.unit.fixtures.demo_targets:wrong_on_critical_case"
        )
        result = runner.invoke(app, ["run", str(suite), "--output-dir", str(tmp_path / "out")])
        assert result.exit_code == int(ExitCode.BLOCK)
        assert "Verdict: BLOCK" in result.stdout

    def test_writes_valid_json_report(self, tmp_path: Path) -> None:
        suite = _write_suite(tmp_path, target_ref="tests.unit.fixtures.demo_targets:all_correct")
        out_dir = tmp_path / "out"
        result = runner.invoke(app, ["run", str(suite), "--output-dir", str(out_dir)])
        assert result.exit_code == int(ExitCode.PASS)
        reports = list(out_dir.rglob("*.report.json"))
        assert len(reports) == 1
        document = orjson.loads(reports[0].read_bytes())
        assert document["gate"]["decision"] == "PASS"
        assert document["manifest"]["case_count"] == 6

    def test_report_never_echoes_raw_case_payloads(self, tmp_path: Path) -> None:
        suite = _write_suite(tmp_path, target_ref="tests.unit.fixtures.demo_targets:all_correct")
        out_dir = tmp_path / "out"
        runner.invoke(app, ["run", str(suite), "--output-dir", str(out_dir)])
        report = next(out_dir.rglob("*.report.json"))
        assert "unused and in original packaging" not in report.read_text()


class TestRunErrors:
    def test_missing_suite_file_exits_error(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app, ["run", str(tmp_path / "missing.json"), "--output-dir", str(tmp_path / "out")]
        )
        assert result.exit_code == int(ExitCode.ERROR)
        assert "error:" in result.stdout

    def test_unknown_evaluator_exits_error(self, tmp_path: Path) -> None:
        suite = _write_suite(
            tmp_path,
            target_ref="tests.unit.fixtures.demo_targets:all_correct",
            evaluators=[{"id": "does_not_exist", "config": {}}],
        )
        result = runner.invoke(app, ["run", str(suite), "--output-dir", str(tmp_path / "out")])
        assert result.exit_code == int(ExitCode.ERROR)
        assert "error:" in result.stdout

    def test_unresolvable_target_ref_exits_error(self, tmp_path: Path) -> None:
        suite = _write_suite(tmp_path, target_ref="tests.unit.fixtures.demo_targets:no_such_fn")
        result = runner.invoke(app, ["run", str(suite), "--output-dir", str(tmp_path / "out")])
        assert result.exit_code == int(ExitCode.ERROR)
        assert "error:" in result.stdout

    def test_service_mode_rejected(self, tmp_path: Path) -> None:
        suite = _write_suite(tmp_path, target_ref="tests.unit.fixtures.demo_targets:all_correct")
        result = runner.invoke(
            app, ["run", str(suite), "--service", "--output-dir", str(tmp_path / "out")]
        )
        assert result.exit_code == int(ExitCode.ERROR)
        assert "Phase 6" in result.stdout


@pytest.mark.parametrize("target_ref", ["tests.unit.fixtures.demo_targets:all_correct"])
def test_demo_target_evaluated_end_to_end(tmp_path: Path, target_ref: str) -> None:
    """Phase 1 acceptance criterion: a demo target can be evaluated end to end."""
    suite = _write_suite(tmp_path, target_ref=target_ref)
    result = runner.invoke(app, ["run", str(suite), "--output-dir", str(tmp_path / "out")])
    assert result.exit_code == int(ExitCode.PASS)
    for question in ("PASS", "case_001", "case_006", "Verdict"):
        assert question in result.stdout
