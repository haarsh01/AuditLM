"""Artifact reference schema (blueprint §15.3, ADR 0003).

Large or sensitive payloads (trace inputs/outputs, dataset files, reports) are never duplicated
inline; every reference to one carries enough metadata to locate, verify, and govern it without
this package implementing a backing store.
"""

from __future__ import annotations

from auditlm_core.schemas.base import AuditLMModel


class ArtifactRef(AuditLMModel):
    uri: str
    content_type: str
    sha256: str
    size: int
    encrypted: bool
    redacted: bool
    retention_class: str
    access_classification: str


__all__ = ["ArtifactRef"]
