"""Phase 1 local run engine: suite config loading, run manifest, and the synchronous runner."""

from __future__ import annotations

from auditlm_core.runner.config import (
    EvaluatorConfig,
    LocalSuiteConfig,
    SuiteConfigError,
    load_suite_config,
    resolve_target_fn,
)
from auditlm_core.runner.local import run_suite
from auditlm_core.runner.manifest import RunManifest, build_manifest

__all__ = [
    "EvaluatorConfig",
    "LocalSuiteConfig",
    "SuiteConfigError",
    "load_suite_config",
    "resolve_target_fn",
    "run_suite",
    "RunManifest",
    "build_manifest",
]
