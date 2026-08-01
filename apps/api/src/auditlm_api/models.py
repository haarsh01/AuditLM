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


class ApiKeyRow(Base):
    """A per-principal API key (Phase 6D, ADR 0014). Only ``key_hash``/``key_salt`` are ever
    stored — the raw key is generated once (``rbac.issue_key``) and shown to the caller exactly
    once, never persisted or logged. ``key_prefix`` (the first few characters of the raw key) is
    an index-only lookup aid so verification doesn't need to hash every row on every request."""

    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    role: Mapped[str] = mapped_column(String)
    key_hash: Mapped[str] = mapped_column(String)
    key_salt: Mapped[str] = mapped_column(String)
    key_prefix: Mapped[str] = mapped_column(String, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditLogRow(Base):
    """Append-only access audit log (Phase 6D, ADR 0014): who (``principal_name``/``principal_id``)
    did what (``action``) to which resource (``resource_id``), when. Never carries case/prompt/
    output content — only ids, matching ADR 0006's "never log content" rule."""

    __tablename__ = "audit_log"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    principal_id: Mapped[str] = mapped_column(String, index=True)
    principal_name: Mapped[str] = mapped_column(String)
    action: Mapped[str] = mapped_column(String, index=True)
    resource_id: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class RunRequestRow(Base):
    """A service-mode trigger (ADR 0013). Tracks status from ``pending`` (enqueued) through
    ``running`` to ``succeeded``/``failed``, independent of ``RunRow`` — the real ``run_id`` isn't
    known until the worker's ``run_suite`` call actually generates one, and a failed run may never
    produce one at all. Reuses ``RunStatus`` values verbatim, never a parallel enum."""

    __tablename__ = "run_requests"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    client_request_id: Mapped[str | None] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, index=True)
    suite_key: Mapped[str] = mapped_column(String)
    target_url: Mapped[str] = mapped_column(String)
    target_headers: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict)
    requested_by: Mapped[str] = mapped_column(String)
    run_id: Mapped[str | None] = mapped_column(String, index=True)
    error: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_run_requests_client_request_id", "client_request_id", unique=True),)


class RedTeamRequestRow(Base):
    """A service-mode red-team trigger (Phase 7, ADR 0015) — mirrors ``RunRequestRow``'s
    status-lifecycle shape (``pending``/``running``/``succeeded``/``failed``, ``RunStatus`` reused
    verbatim). ``report`` stores the byte-faithful ``RedTeamReport`` once the run completes, the
    same "store the artifact as JSONB" convention ``RunRow.report`` already uses."""

    __tablename__ = "redteam_requests"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    client_request_id: Mapped[str | None] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, index=True)
    target_key: Mapped[str] = mapped_column(String)
    framework: Mapped[str] = mapped_column(String)
    provider: Mapped[str] = mapped_column(String)
    model: Mapped[str] = mapped_column(String)
    requested_by: Mapped[str] = mapped_column(String)
    report: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    gate_decision: Mapped[str | None] = mapped_column(String)
    new_regression_cases: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("ix_redteam_requests_client_request_id", "client_request_id", unique=True),
    )


class ProductionTraceRow(Base):
    """One ingested production trace (Phase 8, ADR 0016) — mirrors ``RunRow``'s "indexed columns
    + one JSONB blob" shape. ``data`` holds the full, byte-faithful ``ProductionTraceRecord``."""

    __tablename__ = "production_traces"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(String, index=True)
    trace_id: Mapped[str] = mapped_column(String, index=True)
    source: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String)
    sampled_for_eval: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)


class FeedbackEventRow(Base):
    """A production human feedback event (Phase 8, ADR 0016) attached to a trace/case."""

    __tablename__ = "feedback_events"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    trace_id: Mapped[str] = mapped_column(String, index=True)
    case_id: Mapped[str | None] = mapped_column(String, index=True)
    kind: Mapped[str] = mapped_column(String)
    label: Mapped[str | None] = mapped_column(String)
    reviewer: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)


class DriftReportRow(Base):
    """A rolling-window drift report (Phase 8, ADR 0016)."""

    __tablename__ = "drift_reports"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(String, index=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)


class HealthSignalRow(Base):
    """A continuous health/rollback signal (Phase 8, ADR 0016) — never an executed action."""

    __tablename__ = "health_signals"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(String, index=True)
    status: Mapped[str] = mapped_column(String, index=True)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    drift_report_id: Mapped[str | None] = mapped_column(String)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)


class ScheduledJobRow(Base):
    """An operator/admin-configured recurring job (Phase 8, ADR 0016), dispatched by
    ``tasks.run_due_scheduled_jobs_task`` via Celery beat. ``last_run_at`` (an operational field
    with no equivalent on the core ``ScheduledJobConfig`` schema, exactly like ``RunRow`` carries
    extra indexed columns beyond ``EvalRun``) is how due-ness is computed:
    ``last_run_at is None or now - last_run_at >= cadence_seconds``."""

    __tablename__ = "scheduled_jobs"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    kind: Mapped[str] = mapped_column(String)
    target_key: Mapped[str] = mapped_column(String, default="")
    target_url: Mapped[str] = mapped_column(String, default="")
    cadence_seconds: Mapped[int] = mapped_column(Integer, default=86400)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    project_id: Mapped[str] = mapped_column(String, default="default")
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RateLimitCounterRow(Base):
    """Fixed-window rate-limit counter (Phase 8) — one row per (principal, action, window),
    incremented atomically via an upsert (``rate_limit.py``). Closes the ingestion rate-limit gap
    ADR 0013/0014 flagged and left open."""

    __tablename__ = "rate_limit_counters"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    principal_id: Mapped[str] = mapped_column(String, index=True)
    action: Mapped[str] = mapped_column(String)
    bucket_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    count: Mapped[int] = mapped_column(Integer, default=0)


__all__ = [
    "RunRow",
    "FindingRow",
    "ComparisonRow",
    "CertificateRow",
    "AnnotationRow",
    "PolicyRow",
    "RunRequestRow",
    "ApiKeyRow",
    "AuditLogRow",
    "RedTeamRequestRow",
    "ProductionTraceRow",
    "FeedbackEventRow",
    "DriftReportRow",
    "HealthSignalRow",
    "ScheduledJobRow",
    "RateLimitCounterRow",
]
