"""Target adapters (blueprint §12.2 Target adapter layer)."""

from __future__ import annotations

from auditlm_core.targets.callable_target import CallableTarget, TargetFn
from auditlm_core.targets.http_target import HTTPTarget

__all__ = ["CallableTarget", "TargetFn", "HTTPTarget"]
