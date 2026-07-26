"""Run manifest for reproducibility checks (blueprint §12.2, "creating run manifests").

Reruns of a deterministic target should produce an equivalent manifest — everything except the
timestamps.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path


def hash_file(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class RunManifest:
    dataset_sha256: str
    config_sha256: str
    evaluator_ids: tuple[str, ...]
    target_ref: str
    case_count: int
    started_at: str
    completed_at: str

    def reproducibility_fields(self) -> tuple[object, ...]:
        """Fields that must match across reruns of a deterministic target — timestamps excluded."""
        return (
            self.dataset_sha256,
            self.config_sha256,
            self.evaluator_ids,
            self.target_ref,
            self.case_count,
        )


def build_manifest(
    *,
    dataset_path: str | Path,
    config_sha256: str,
    evaluator_ids: Sequence[str],
    target_ref: str,
    case_count: int,
    started_at: str,
    completed_at: str,
) -> RunManifest:
    return RunManifest(
        dataset_sha256=hash_file(dataset_path),
        config_sha256=config_sha256,
        evaluator_ids=tuple(evaluator_ids),
        target_ref=target_ref,
        case_count=case_count,
        started_at=started_at,
        completed_at=completed_at,
    )


__all__ = ["RunManifest", "build_manifest", "hash_file", "hash_bytes"]
