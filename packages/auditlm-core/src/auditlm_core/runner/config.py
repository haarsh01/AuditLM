"""Phase 1 local suite configuration loading.

Suite config files are parsed as strict JSON — a valid, restricted subset of YAML — via
``orjson``, adding no new dependency. A full YAML parser (anchors, comments, multi-document
support) is deferred to a later phase; until then, the ``.yaml``/``.yml`` suite configs this CLI
reads must be written in JSON syntax.

``resolve_target_fn`` resolves a ``"module.path:attribute"`` reference via standard
``importlib`` module import — the same mechanism CLI tools like gunicorn/uvicorn use for their
``module:attribute`` entry points. This is a *different* trust boundary from dataset content: the
suite config is operator-authored configuration (the operator already has full code-execution
ability on their own machine), whereas the dataset loader (Phase 0) never imports or evaluates
anything found inside a dataset file.

``target_type`` picks how ``target_ref`` is interpreted: ``"callable"`` (default) treats it as a
``module.path:attribute`` reference resolved via ``resolve_target_fn``; ``"http"`` treats it as an
endpoint URL passed straight to ``HTTPTarget``.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any, Literal

import orjson
from pydantic import Field, ValidationError

from auditlm_core.schemas.base import AuditLMModel
from auditlm_core.targets.callable_target import TargetFn


class SuiteConfigError(Exception):
    """Raised when a suite config file cannot be loaded, parsed, or resolved."""


class EvaluatorConfig(AuditLMModel):
    id: str
    config: dict[str, Any] = Field(default_factory=dict)


class LocalSuiteConfig(AuditLMModel):
    name: str
    dataset_path: str
    target_ref: str
    target_type: Literal["callable", "http"] = "callable"
    evaluators: list[EvaluatorConfig]
    project_id: str = "local"
    timeout_seconds: float = 30.0


def load_suite_config(path: str | Path) -> tuple[LocalSuiteConfig, bytes]:
    """Load and validate a suite config, returning the parsed config and its raw bytes.

    The raw bytes are returned alongside the config so callers can hash exactly what was parsed
    for the run manifest, without re-reading the file.
    """
    resolved = Path(path)
    if not resolved.is_file():
        raise SuiteConfigError(f"Suite config file not found: {path}")

    raw = resolved.read_bytes()
    try:
        payload = orjson.loads(raw)
    except orjson.JSONDecodeError as exc:
        raise SuiteConfigError(
            f"Suite config must be JSON-syntax (a valid YAML subset): {exc}"
        ) from exc

    try:
        config = LocalSuiteConfig.model_validate(payload)
    except ValidationError as exc:
        raise SuiteConfigError(f"Invalid suite config {path}: {exc}") from exc

    return config, raw


def resolve_target_fn(target_ref: str) -> TargetFn:
    """Resolve a ``"module.path:attribute"`` reference to a callable via standard import."""
    if ":" not in target_ref:
        raise SuiteConfigError(
            f"target_ref must be in 'module.path:attribute' form, got {target_ref!r}"
        )
    module_name, _, attr_name = target_ref.partition(":")

    cwd = str(Path.cwd())
    if cwd not in sys.path:
        sys.path.insert(0, cwd)

    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        raise SuiteConfigError(f"Could not import target module {module_name!r}: {exc}") from exc

    try:
        fn = getattr(module, attr_name)
    except AttributeError as exc:
        raise SuiteConfigError(f"Module {module_name!r} has no attribute {attr_name!r}") from exc

    if not callable(fn):
        raise SuiteConfigError(f"{target_ref!r} is not callable")
    return fn  # type: ignore[no-any-return]


__all__ = [
    "SuiteConfigError",
    "EvaluatorConfig",
    "LocalSuiteConfig",
    "load_suite_config",
    "resolve_target_fn",
]
