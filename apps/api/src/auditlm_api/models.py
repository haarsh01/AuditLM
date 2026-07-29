"""SQLAlchemy ORM models (ADR 0012): small indexed columns for listing/filtering/joining, plus one
JSONB column per table holding the full, byte-faithful ingested Pydantic document. Never the other
way around — every indexed column here is *redundant* with data already in the JSONB blob, computed
once at ingest time so list/filter queries never need to scan JSONB paths.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from auditlm_api.db import Base


class RunRow(Base):
    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(String, index=True)
    suite_id: Mapped[str] = mapped_column(String, index=True)
    status: Mapped[str] = mapped_column(String)
    decision: Mapped[str] = mapped_column(String, index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    case_count: Mapped[int] = mapped_column(Integer, default=0)
    pass_count: Mapped[int] = mapped_column(Integer, default=0)
    fail_count: Mapped[int] = mapped_column(Integer, default=0)
    abstained_count: Mapped[int] = mapped_column(Integer, default=0)
    critical_finding_count: Mapped[int] = mapped_column(Integer, default=0)
    has_comparison: Mapped[bool] = mapped_column(Boolean, default=False)
    has_untrusted_judge: Mapped[bool] = mapped_column(Boolean, default=False)
    cost_usd: Mapped[float | None] = mapped_column(Float)
    tokens: Mapped[int | None] = mapped_column(Integer)
    content_hash: Mapped[str] = mapped_column(String)
    report: Mapped[dict[str, Any]] = mapped_column(JSONB)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class FindingRow(Base):
    __tablename__ = "findings"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(String, index=True)
    severity: Mapped[str] = mapped_column(String, index=True)
    evaluator_id: Mapped[str] = mapped_column(String)
    title: Mapped[str] = mapped_column(String)
    case_execution_id: Mapped[str | None] = mapped_column(String)
    evidence_refs: Mapped[list[str]] = mapped_column(JSONB, default=list)
    tags: Mapped[list[str]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)

    __table_args__ = (Index("ix_findings_run_severity", "run_id", "severity"),)


class ComparisonRow(Base):
    __tablename__ = "comparisons"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    baseline_run_id: Mapped[str] = mapped_column(String, index=True)
    candidate_run_id: Mapped[str] = mapped_column(String, index=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index(
            "ix_comparisons_baseline_candidate", "baseline_run_id", "candidate_run_id", unique=True
        ),
    )


class CertificateRow(Base):
    __tablename__ = "judge_certificates"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    judge_id: Mapped[str] = mapped_column(String, index=True)
    judge_version: Mapped[str] = mapped_column(String)
    model: Mapped[str] = mapped_column(String)
    provider: Mapped[str] = mapped_column(String)
    is_trusted: Mapped[bool] = mapped_column(Boolean, index=True)
    cohens_kappa: Mapped[float] = mapped_column(Float)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AnnotationRow(Base):
    __tablename__ = "human_annotations"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    subject_id: Mapped[str] = mapped_column(String, index=True)
    label: Mapped[str] = mapped_column(String)
    reviewer: Mapped[str] = mapped_column(String)
    rubric_version: Mapped[str] = mapped_column(String)
    confidence: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    extra_metadata: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict)


class PolicyRow(Base):
    __tablename__ = "policies"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(String, index=True)
    name: Mapped[str] = mapped_column(String)
    version: Mapped[str] = mapped_column(String)
    spec: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    extra_metadata: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict)


__all__ = ["RunRow", "FindingRow", "ComparisonRow", "CertificateRow", "AnnotationRow", "PolicyRow"]
