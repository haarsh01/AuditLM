"""Phase 8 (ADR 0016) — production feedback loop endpoints:

- ``POST /otlp/v1/traces``: OTLP `gen_ai.*` ingestion (§5a). RBAC-gated, rate-limited, bounded
  payload size. Maps and stores traces only; sampling + online evaluation + drift + the health
  signal happen in the scheduled monitor-cycle task (``tasks.py``), never synchronously here — an
  OTLP receiver must stay fast, and exporters retry aggressively on a slow/failing endpoint.
- ``POST /feedback``: a thumbs/correction event (§5e), rate-limited.
- ``GET /production-traces``, ``GET /drift-reports[/:id]``, ``GET /health-signals[/:id]``: read
  endpoints over what the monitor cycle produced.
- ``GET/POST/DELETE /scheduled-jobs``: admin-managed recurring-job config (§5g).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import uuid4

import orjson
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from auditlm_api.auth import Permission, Principal, record_audit, require_permission
from auditlm_api.db import get_db
from auditlm_api.models import (
    DriftReportRow,
    FeedbackEventRow,
    HealthSignalRow,
    ProductionTraceRow,
    ScheduledJobRow,
)
from auditlm_api.rate_limit import RateLimitExceededError, check_and_increment
from auditlm_api.schemas import (
    FeedbackEventRequest,
    OtlpIngestResponse,
    ScheduledJobCreateRequest,
)
from auditlm_api.settings import get_settings
from auditlm_api.storage import get_artifact_store
from auditlm_core.schemas.artifact import ArtifactRef
from auditlm_core.schemas.monitoring import (
    DriftReport,
    FeedbackEvent,
    HealthSignal,
    ProductionTraceRecord,
    ScheduledJobConfig,
    TraceSource,
)
from auditlm_monitor.online_eval import extract_captured_content
from auditlm_otel.mapper import OtlpMappingError, map_otlp_traces, validate_payload_size

router = APIRouter(tags=["monitor"])


def _capture_ref(content: dict[str, Any] | None) -> ArtifactRef | None:
    if content is None:
        return None
    return get_artifact_store().put(orjson.dumps(content), content_type="application/json")


@router.post(
    "/otlp/v1/traces", response_model=OtlpIngestResponse, status_code=status.HTTP_202_ACCEPTED
)
async def ingest_otlp_traces(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[Principal, Depends(require_permission(Permission.WRITE))],
) -> OtlpIngestResponse:
    settings = get_settings()
    try:
        check_and_increment(
            db,
            principal_id=principal.id,
            action="otlp_ingest",
            limit=settings.otlp_ingest_rate_limit_per_minute,
        )
    except RateLimitExceededError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc

    # Reject on a declared oversized Content-Length before buffering the body at all; still
    # re-checked against the actual byte count below (a missing/understated Content-Length,
    # chunked transfer, must not bypass the bound).
    declared_length = request.headers.get("content-length")
    if declared_length is not None and int(declared_length) > settings.otlp_max_payload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"OTLP payload exceeds max size of {settings.otlp_max_payload_bytes} bytes",
        )

    raw = await request.body()
    try:
        validate_payload_size(raw, max_bytes=settings.otlp_max_payload_bytes)
        payload = orjson.loads(raw)
        mapped = map_otlp_traces(payload)
    except (OtlpMappingError, orjson.JSONDecodeError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    now = datetime.now(UTC)
    otlp_count = 0
    openinference_count = 0
    for trace, source in mapped:
        input_ref: ArtifactRef | None = None
        output_ref: ArtifactRef | None = None
        if settings.content_capture_enabled:
            input_content, output_content = extract_captured_content(trace)
            input_ref = _capture_ref(input_content)
            output_ref = _capture_ref(output_content)

        record = ProductionTraceRecord(
            id=f"ptrace_{trace.trace_id}",
            trace=trace,
            source=TraceSource(source),
            input_ref=input_ref,
            output_ref=output_ref,
            ingested_at=now,
        )
        row = ProductionTraceRow(
            id=record.id,
            project_id=str(trace.project_id),
            trace_id=str(trace.trace_id),
            source=source,
            status=trace.status,
            sampled_for_eval=False,
            ingested_at=now,
            data=record.model_dump(mode="json"),
        )
        db.merge(row)
        if source == "openinference":
            openinference_count += 1
        else:
            otlp_count += 1

    record_audit(
        db, principal=principal, action="otlp_ingest", resource_id=f"{len(mapped)} trace(s)"
    )
    db.flush()

    return OtlpIngestResponse(
        traces_mapped=len(mapped),
        traces_stored=len(mapped),
        otlp_source_count=otlp_count,
        openinference_source_count=openinference_count,
    )


@router.post("/feedback", response_model=FeedbackEvent, status_code=status.HTTP_201_CREATED)
def submit_feedback(
    body: FeedbackEventRequest,
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[Principal, Depends(require_permission(Permission.WRITE))],
) -> FeedbackEvent:
    settings = get_settings()
    try:
        check_and_increment(
            db,
            principal_id=principal.id,
            action="feedback",
            limit=settings.feedback_rate_limit_per_minute,
        )
    except RateLimitExceededError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc

    event = FeedbackEvent(
        id=f"feedback_{uuid4().hex[:12]}",
        trace_id=body.trace_id,
        case_id=body.case_id,
        kind=body.kind,
        label=body.label,
        comment=body.comment,
        reviewer=body.reviewer,
        created_at=datetime.now(UTC),
    )
    row = FeedbackEventRow(
        id=event.id,
        trace_id=event.trace_id,
        case_id=event.case_id,
        kind=event.kind.value,
        label=event.label,
        reviewer=event.reviewer,
        created_at=event.created_at,
        data=event.model_dump(mode="json"),
    )
    db.add(row)
    record_audit(db, principal=principal, action="feedback_submit", resource_id=event.id)
    db.flush()
    return event


@router.get(
    "/production-traces",
    response_model=list[ProductionTraceRecord],
    dependencies=[Depends(require_permission(Permission.READ))],
)
def list_production_traces(
    db: Annotated[Session, Depends(get_db)], limit: int = 50
) -> list[ProductionTraceRecord]:
    bounded_limit = max(1, min(limit, 500))
    rows = (
        db.execute(
            select(ProductionTraceRow)
            .order_by(ProductionTraceRow.ingested_at.desc())
            .limit(bounded_limit)
        )
        .scalars()
        .all()
    )
    return [ProductionTraceRecord.model_validate(r.data) for r in rows]


@router.get(
    "/drift-reports",
    response_model=list[DriftReport],
    dependencies=[Depends(require_permission(Permission.READ))],
)
def list_drift_reports(db: Annotated[Session, Depends(get_db)]) -> list[DriftReport]:
    rows = (
        db.execute(select(DriftReportRow).order_by(DriftReportRow.generated_at.desc()))
        .scalars()
        .all()
    )
    return [DriftReport.model_validate(r.data) for r in rows]


@router.get(
    "/drift-reports/{report_id}",
    response_model=DriftReport,
    dependencies=[Depends(require_permission(Permission.READ))],
)
def get_drift_report(report_id: str, db: Annotated[Session, Depends(get_db)]) -> DriftReport:
    row = db.get(DriftReportRow, report_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Drift report {report_id} not found"
        )
    return DriftReport.model_validate(row.data)


@router.get(
    "/health-signals",
    response_model=list[HealthSignal],
    dependencies=[Depends(require_permission(Permission.READ))],
)
def list_health_signals(db: Annotated[Session, Depends(get_db)]) -> list[HealthSignal]:
    rows = (
        db.execute(select(HealthSignalRow).order_by(HealthSignalRow.evaluated_at.desc()))
        .scalars()
        .all()
    )
    return [HealthSignal.model_validate(r.data) for r in rows]


@router.get(
    "/health-signals/{signal_id}",
    response_model=HealthSignal,
    dependencies=[Depends(require_permission(Permission.READ))],
)
def get_health_signal(signal_id: str, db: Annotated[Session, Depends(get_db)]) -> HealthSignal:
    row = db.get(HealthSignalRow, signal_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Health signal {signal_id} not found"
        )
    return HealthSignal.model_validate(row.data)


def _to_scheduled_job_config(row: ScheduledJobRow) -> ScheduledJobConfig:
    return ScheduledJobConfig(
        id=row.id,
        kind=row.kind,  # type: ignore[arg-type]
        target_key=row.target_key,
        target_url=row.target_url,
        cadence_seconds=row.cadence_seconds,
        enabled=row.enabled,
        project_id=row.project_id,
    )


@router.get(
    "/scheduled-jobs",
    response_model=list[ScheduledJobConfig],
    dependencies=[Depends(require_permission(Permission.READ))],
)
def list_scheduled_jobs(db: Annotated[Session, Depends(get_db)]) -> list[ScheduledJobConfig]:
    rows = db.execute(select(ScheduledJobRow).order_by(ScheduledJobRow.created_at)).scalars().all()
    return [_to_scheduled_job_config(r) for r in rows]


@router.post(
    "/scheduled-jobs", response_model=ScheduledJobConfig, status_code=status.HTTP_201_CREATED
)
def create_scheduled_job(
    body: ScheduledJobCreateRequest,
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[Principal, Depends(require_permission(Permission.ADMIN))],
) -> ScheduledJobConfig:
    now = datetime.now(UTC)
    row = ScheduledJobRow(
        id=f"job_{uuid4().hex[:12]}",
        kind=body.kind.value,
        target_key=body.target_key,
        target_url=body.target_url,
        cadence_seconds=body.cadence_seconds,
        enabled=body.enabled,
        project_id=body.project_id,
        last_run_at=None,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    record_audit(db, principal=principal, action="scheduled_job_create", resource_id=row.id)
    db.flush()
    return _to_scheduled_job_config(row)


@router.delete(
    "/scheduled-jobs/{job_id}",
    response_model=ScheduledJobConfig,
    dependencies=[Depends(require_permission(Permission.ADMIN))],
)
def delete_scheduled_job(
    job_id: str,
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[Principal, Depends(require_permission(Permission.ADMIN))],
) -> ScheduledJobConfig:
    row = db.get(ScheduledJobRow, job_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Scheduled job {job_id} not found"
        )
    config = _to_scheduled_job_config(row)
    db.delete(row)
    record_audit(db, principal=principal, action="scheduled_job_delete", resource_id=job_id)
    db.flush()
    return config


__all__ = ["router"]
