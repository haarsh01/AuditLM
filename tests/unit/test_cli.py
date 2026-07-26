"""CLI smoke tests (task §10): --version, doctor, dataset validate exit codes."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from auditlm_cli.main import app

runner = CliRunner()

GOLDEN_PATH = Path(__file__).parents[2] / "evals" / "golden" / "sample_qa.jsonl"


def test_version_exits_zero() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert "auditlm" in result.stdout


def test_doctor_exits_zero_when_healthy() -> None:
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0
    assert "doctor: OK" in result.stdout


def test_dataset_validate_golden_file_exits_zero() -> None:
    result = runner.invoke(app, ["dataset", "validate", str(GOLDEN_PATH)])
    assert result.exit_code == 0
    assert "dataset validate: OK" in result.stdout


def test_dataset_validate_invalid_file_exits_one(tmp_path: Path) -> None:
    bad_file = tmp_path / "bad.jsonl"
    bad_file.write_text('{"id": "case_001", "input": {}}\nnot json\n')
    result = runner.invoke(app, ["dataset", "validate", str(bad_file)])
    assert result.exit_code == 1
    assert "dataset validate: FAIL" in result.stdout


def test_dataset_validate_missing_file_exits_one() -> None:
    result = runner.invoke(app, ["dataset", "validate", "does/not/exist.jsonl"])
    assert result.exit_code == 1
    assert "error:" in result.stdout


def test_dataset_validate_does_not_print_full_payload() -> None:
    result = runner.invoke(app, ["dataset", "validate", str(GOLDEN_PATH)])
    assert "return policy" not in result.stdout
