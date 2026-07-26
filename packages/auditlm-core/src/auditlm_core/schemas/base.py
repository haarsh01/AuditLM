"""Shared Pydantic base model for all AuditLM domain schemas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class AuditLMModel(BaseModel):
    """Base model enabling strict-ish validation for every domain entity.

    ``extra="forbid"`` catches typos and schema drift in untrusted input (datasets, imported
    traces) instead of silently dropping unknown fields.
    """

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        str_strip_whitespace=True,
    )
