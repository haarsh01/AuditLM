"""Dataset loader security properties (task §9, §10).

The loader treats input files as untrusted: it must reject path traversal outside the working
directory, reject oversized synthetic input, and never execute embedded content (no eval/exec).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from auditlm_core.datasets.loader import DatasetLoadError, load_testcases, validate_file


def test_rejects_path_traversal_outside_cwd() -> None:
    with pytest.raises(DatasetLoadError):
        validate_file("../../../../../../etc/passwd")


def test_rejects_path_traversal_via_relative_dotdot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    secret = tmp_path / "secret.jsonl"
    secret.write_text('{"id": "leaked", "input": {}}\n')

    monkeypatch.chdir(sandbox)
    with pytest.raises(DatasetLoadError):
        validate_file("../secret.jsonl")


def test_rejects_non_regular_file(tmp_path: Path) -> None:
    directory = tmp_path / "a_directory.jsonl"
    directory.mkdir()
    with pytest.raises(DatasetLoadError):
        validate_file(directory)


def test_rejects_oversized_synthetic_file(tmp_path: Path) -> None:
    dataset = tmp_path / "big.jsonl"
    dataset.write_text('{"id": "case_001", "input": {}}\n' * 100)
    actual_size = dataset.stat().st_size
    with pytest.raises(DatasetLoadError):
        validate_file(dataset, max_file_size_bytes=actual_size - 1)


def test_oversized_line_is_rejected_not_executed(tmp_path: Path) -> None:
    dataset = tmp_path / "big_line.jsonl"
    dataset.write_text('{"id": "x", "input": {"padding": "' + ("a" * 10_000) + '"}}\n')
    report = validate_file(dataset, max_line_length_bytes=1024)
    assert not report.is_valid
    assert report.valid_count == 0


def test_embedded_code_like_content_is_treated_as_inert_data(tmp_path: Path) -> None:
    """JSON parsing must never evaluate embedded content, even if it looks like code."""
    marker = tmp_path / "pwned.txt"
    dataset = tmp_path / "malicious.jsonl"
    payload = (
        '{"id": "case_001", '
        '"input": {"code": "__import__(\'os\').system(\'touch ' + str(marker) + "')\"}, "
        '"metadata": {"eval_target": "eval(\'1+1\')"}}\n'
    )
    dataset.write_text(payload)

    cases = load_testcases(dataset)

    assert len(cases) == 1
    assert not marker.exists(), "embedded shell command must never be executed by the loader"
    assert cases[0].input["code"].startswith("__import__")


def test_loader_module_has_no_eval_exec_pickle_or_dynamic_import() -> None:
    loader_source = (
        Path(
            os.path.dirname(__file__),
            "..",
            "..",
            "packages",
            "auditlm-core",
            "src",
            "auditlm_core",
            "datasets",
            "loader.py",
        )
        .resolve()
        .read_text()
    )
    forbidden_usages = (
        "eval(",
        "exec(",
        "import pickle",
        "pickle.",
        "__import__(",
        "importlib.import_module",
    )
    for forbidden in forbidden_usages:
        assert forbidden not in loader_source, f"loader.py must not use {forbidden!r}"
