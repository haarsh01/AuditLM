"""Unit tests for suite config loading and target_ref resolution (auditlm_core.runner.config)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from auditlm_core.runner.config import SuiteConfigError, load_suite_config, resolve_target_fn


def _write_suite(tmp_path: Path, **overrides: object) -> Path:
    payload = {
        "name": "demo",
        "dataset_path": "evals/golden/sample_qa.jsonl",
        "target_ref": "examples.demo_target:answer",
        "evaluators": [{"id": "exact_match", "config": {"field": "answer"}}],
        **overrides,
    }
    path = tmp_path / "suite.json"
    path.write_text(json.dumps(payload))
    return path


class TestLoadSuiteConfig:
    def test_loads_valid_config(self, tmp_path: Path) -> None:
        path = _write_suite(tmp_path)
        config, raw = load_suite_config(path)
        assert config.name == "demo"
        assert config.target_type == "callable"
        assert raw == path.read_bytes()

    def test_target_type_defaults_to_callable(self, tmp_path: Path) -> None:
        path = _write_suite(tmp_path)
        config, _ = load_suite_config(path)
        assert config.target_type == "callable"

    def test_explicit_http_target_type(self, tmp_path: Path) -> None:
        path = _write_suite(tmp_path, target_type="http", target_ref="https://example.invalid")
        config, _ = load_suite_config(path)
        assert config.target_type == "http"

    def test_missing_file_raises(self, tmp_path: Path) -> None:
        with pytest.raises(SuiteConfigError, match="not found"):
            load_suite_config(tmp_path / "missing.json")

    def test_invalid_json_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "bad.json"
        path.write_text("{not valid json")
        with pytest.raises(SuiteConfigError, match="JSON-syntax"):
            load_suite_config(path)

    def test_schema_violation_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "bad.json"
        path.write_text(json.dumps({"name": "demo"}))
        with pytest.raises(SuiteConfigError, match="Invalid suite config"):
            load_suite_config(path)

    def test_unknown_target_type_rejected(self, tmp_path: Path) -> None:
        path = _write_suite(tmp_path, target_type="grpc")
        with pytest.raises(SuiteConfigError):
            load_suite_config(path)


class TestResolveTargetFn:
    def test_resolves_callable(self) -> None:
        fn = resolve_target_fn("examples.demo_target:answer")
        assert callable(fn)
        assert fn({"question": "What are your customer support hours?"})["answer"]

    def test_missing_colon_raises(self) -> None:
        with pytest.raises(SuiteConfigError, match="module.path:attribute"):
            resolve_target_fn("examples.demo_target")

    def test_unimportable_module_raises(self) -> None:
        with pytest.raises(SuiteConfigError, match="Could not import"):
            resolve_target_fn("no_such_module_xyz:fn")

    def test_missing_attribute_raises(self) -> None:
        with pytest.raises(SuiteConfigError, match="no attribute"):
            resolve_target_fn("examples.demo_target:does_not_exist")

    def test_non_callable_attribute_raises(self) -> None:
        with pytest.raises(SuiteConfigError, match="not callable"):
            resolve_target_fn("examples.demo_target:__name__")
