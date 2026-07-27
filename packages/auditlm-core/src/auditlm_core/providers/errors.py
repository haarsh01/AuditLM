"""Vendor-neutral provider error types (ADR 0007).

Concrete provider packages (e.g. ``auditlm-provider-anthropic``) catch their SDK's own exceptions
and re-raise one of these, so callers in ``auditlm-evaluators`` (the judge) never import or catch
a provider SDK's exception types — that would leak the vendor dependency back into core-adjacent
code the same way a direct SDK import would.
"""

from __future__ import annotations


class ProviderError(Exception):
    """Base class for all provider call failures."""


class ProviderAuthError(ProviderError):
    """Raised when a provider is missing or was given invalid credentials."""


class ProviderTimeoutError(ProviderError):
    """Raised when a provider call exceeds its bounded timeout."""


class ProviderCallError(ProviderError):
    """Raised for any other provider call failure (bad request, rate limit, server error)."""


__all__ = ["ProviderError", "ProviderAuthError", "ProviderTimeoutError", "ProviderCallError"]
