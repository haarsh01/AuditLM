"""Unit tests for the run manifest (auditlm_core.runner.manifest)."""

from __future__ import annotations

from pathlib import Path

from auditlm_core.runner.manifest import build_manifest, hash_bytes, hash_file


def test_hash_file_is_deterministic(tmp_path: Path) -> None:
    path = tmp_path / "data.jsonl"
    path.write_text('{"id": "case_001"}\n')
    assert hash_file(path) == hash_file(path)


def test_hash_bytes_matches_hash_file(tmp_path: Path) -> None:
    path = tmp_path / "data.jsonl"
    content = b'{"id": "case_001"}\n'
    path.write_bytes(content)
    assert hash_file(path) == hash_bytes(content)


def test_different_content_yields_different_hash(tmp_path: Path) -> None:
    path_a = tmp_path / "a.jsonl"
    path_b = tmp_path / "b.jsonl"
    path_a.write_text("a")
    path_b.write_text("b")
    assert hash_file(path_a) != hash_file(path_b)


def test_reproducibility_fields_exclude_timestamps(tmp_path: Path) -> None:
    dataset = tmp_path / "data.jsonl"
    dataset.write_text('{"id": "case_001"}\n')

    manifest_a = build_manifest(
        dataset_path=dataset,
        config_sha256="cfg",
        evaluator_ids=["exact_match@1.0.0"],
        target_ref="module:fn",
        case_count=1,
        started_at="2026-01-01T00:00:00Z",
        completed_at="2026-01-01T00:00:01Z",
    )
    manifest_b = build_manifest(
        dataset_path=dataset,
        config_sha256="cfg",
        evaluator_ids=["exact_match@1.0.0"],
        target_ref="module:fn",
        case_count=1,
        started_at="2026-02-02T00:00:00Z",
        completed_at="2026-02-02T00:00:05Z",
    )
    assert manifest_a.reproducibility_fields() == manifest_b.reproducibility_fields()
    assert manifest_a.started_at != manifest_b.started_at


def test_reproducibility_fields_differ_on_dataset_change(tmp_path: Path) -> None:
    dataset_a = tmp_path / "a.jsonl"
    dataset_b = tmp_path / "b.jsonl"
    dataset_a.write_text('{"id": "case_001"}\n')
    dataset_b.write_text('{"id": "case_002"}\n')

    manifest_a = build_manifest(
        dataset_path=dataset_a,
        config_sha256="cfg",
        evaluator_ids=["exact_match@1.0.0"],
        target_ref="module:fn",
        case_count=1,
        started_at="2026-01-01T00:00:00Z",
        completed_at="2026-01-01T00:00:01Z",
    )
    manifest_b = build_manifest(
        dataset_path=dataset_b,
        config_sha256="cfg",
        evaluator_ids=["exact_match@1.0.0"],
        target_ref="module:fn",
        case_count=1,
        started_at="2026-01-01T00:00:00Z",
        completed_at="2026-01-01T00:00:01Z",
    )
    assert manifest_a.reproducibility_fields() != manifest_b.reproducibility_fields()
