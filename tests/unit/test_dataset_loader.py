"""Dataset loader/validator behavior (task §10)."""

from __future__ import annotations

from pathlib import Path

import pytest

from auditlm_core.datasets.loader import (
    DatasetLoadError,
    DatasetValidationError,
    load_testcases,
    validate_file,
)

GOLDEN_PATH = Path(__file__).parents[2] / "evals" / "golden" / "sample_qa.jsonl"
ADVERSARIAL_PATH = Path(__file__).parents[2] / "evals" / "adversarial" / "sample_injection.jsonl"


def test_validate_file_all_valid_golden_dataset() -> None:
    report = validate_file(GOLDEN_PATH)
    assert report.is_valid
    assert report.valid_count >= 5
    assert report.errors == ()


def test_validate_file_all_valid_adversarial_dataset() -> None:
    report = validate_file(ADVERSARIAL_PATH)
    assert report.is_valid
    assert report.valid_count >= 3


def test_load_testcases_returns_parsed_cases() -> None:
    cases = load_testcases(GOLDEN_PATH)
    assert len(cases) == 6
    assert cases[0].id == "case_001"


def test_validate_file_malformed_json_line_reports_line_number(tmp_path: Path) -> None:
    dataset = tmp_path / "bad.jsonl"
    dataset.write_text(
        '{"id": "case_001", "input": {}}\nnot json at all\n{"id": "case_003", "input": {}}\n'
    )
    report = validate_file(dataset)
    assert not report.is_valid
    assert report.valid_count == 2
    assert len(report.errors) == 1
    assert report.errors[0].line_number == 2


def test_validate_file_schema_violation_reports_line_number(tmp_path: Path) -> None:
    dataset = tmp_path / "bad_schema.jsonl"
    dataset.write_text('{"id": "case_001", "input": {}}\n{"id": "case_002"}\n')
    report = validate_file(dataset)
    assert not report.is_valid
    assert report.valid_count == 1
    assert report.errors[0].line_number == 2
    assert "Schema validation failed" in report.errors[0].message


def test_validate_file_does_not_raise_on_malformed_lines(tmp_path: Path) -> None:
    dataset = tmp_path / "bad.jsonl"
    dataset.write_text("{broken\n" * 3)
    report = validate_file(dataset)  # must not raise
    assert report.valid_count == 0
    assert len(report.errors) == 3


def test_load_testcases_raises_on_invalid_lines(tmp_path: Path) -> None:
    dataset = tmp_path / "bad.jsonl"
    dataset.write_text('{"id": "case_001", "input": {}}\nnot json\n')
    with pytest.raises(DatasetValidationError) as exc_info:
        load_testcases(dataset)
    assert exc_info.value.report.valid_count == 1
    assert len(exc_info.value.report.errors) == 1


def test_validate_file_blank_lines_are_skipped(tmp_path: Path) -> None:
    dataset = tmp_path / "blank.jsonl"
    dataset.write_text('{"id": "case_001", "input": {}}\n\n\n{"id": "case_002", "input": {}}\n')
    report = validate_file(dataset)
    assert report.is_valid
    assert report.valid_count == 2


def test_validate_file_missing_file_raises() -> None:
    with pytest.raises(DatasetLoadError):
        validate_file("this/path/does/not/exist.jsonl")


def test_validate_file_rejects_oversized_file(tmp_path: Path) -> None:
    dataset = tmp_path / "huge.jsonl"
    dataset.write_text('{"id": "case_001", "input": {}}\n')
    with pytest.raises(DatasetLoadError):
        validate_file(dataset, max_file_size_bytes=10)


def test_validate_file_reports_oversized_line_without_raising(tmp_path: Path) -> None:
    dataset = tmp_path / "long_line.jsonl"
    huge_line = '{"id": "case_001", "input": {"padding": "' + ("x" * 500) + '"}}\n'
    dataset.write_text(huge_line)
    report = validate_file(dataset, max_line_length_bytes=50)
    assert not report.is_valid
    assert report.valid_count == 0
    assert "maximum length" in report.errors[0].message
