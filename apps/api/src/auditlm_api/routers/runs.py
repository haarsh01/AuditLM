"""GET /runs, GET /runs/:id, GET /runs/:id/cases/:caseId, GET /runs/:id/comparison — every field
resolved straight from what ingestion already stored; no evaluation, no reshaping (ADR 0012)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from auditlm_api.auth import require_token_for_reads
from auditlm_api.db import get_db
from auditlm_api.models import ComparisonRow, RunRow
from auditlm_api.schemas import CaseEvidence, PaginatedRuns, RunSummary
from auditlm_core.schemas.comparison import ComparisonResult
from auditlm_reporting.schema import ReportDocument

router = APIRouter(tags=["runs"], dependencies=[Depends(require_token_for_reads)])


def _to_summary(row: RunRow) -> RunSummary:
    return RunSummary(
        id=row.id,
        suite_id=row.suite_id,
        status=row.status,  # type: ignore[arg-type]
        decision=row.decision,  # type: ignore[arg-type]
        started_at=row.started_at,
        completed_at=row.completed_at,
        case_count=row.case_count,
        pass_count=row.pass_count,
        fail_count=row.fail_count,
        abstained_count=row.abstained_count,
        critical_finding_count=row.critical_finding_count,
        has_comparison=row.has_comparison,
        has_untrusted_judge=row.has_untrusted_judge,
    )


@router.get("/runs", response_model=PaginatedRuns)
def list_runs(
    db: Annotated[Session, Depends(get_db)],
    decision: Annotated[str | None, Query()] = None,
    suite_id: Annotated[str | None, Query()] = None,
    q: Annotated[
        str | None, Query(description="Case-insensitive substring match on id/suite_id")
    ] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> PaginatedRuns:
    stmt = select(RunRow)
    if decision is not None:
        stmt = stmt.where(RunRow.decision == decision)
    if suite_id is not None:
        stmt = stmt.where(RunRow.suite_id == suite_id)
    if q is not None:
        needle = f"%{q.lower()}%"
        stmt = stmt.where((RunRow.id.ilike(needle)) | (RunRow.suite_id.ilike(needle)))

    total = len(db.execute(stmt).scalars().all())
    rows = (
        db.execute(
            stmt.order_by(RunRow.started_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
        .scalars()
        .all()
    )
    return PaginatedRuns(
        items=[_to_summary(r) for r in rows], total=total, page=page, page_size=page_size
    )


def _latest_comparison_for(db: Session, run_id: str) -> dict[str, object] | None:
    row = db.execute(
        select(ComparisonRow)
        .where(ComparisonRow.candidate_run_id == run_id)
        .order_by(ComparisonRow.ingested_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    return row.data if row is not None else None


@router.get("/runs/{run_id}", response_model=ReportDocument)
def get_run(run_id: str, db: Annotated[Session, Depends(get_db)]) -> ReportDocument:
    row = db.get(RunRow, run_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Run {run_id} not found")
    document = dict(row.report)
    if document.get("comparison") is None:
        document["comparison"] = _latest_comparison_for(db, run_id)
    return ReportDocument.model_validate(document)


@router.get("/runs/{run_id}/cases/{case_id}", response_model=CaseEvidence)
def get_case_evidence(
    run_id: str, case_id: str, db: Annotated[Session, Depends(get_db)]
) -> CaseEvidence:
    row = db.get(RunRow, run_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Run {run_id} not found")
    document = row.report
    case = next((c for c in document.get("cases") or [] if c.get("case_id") == case_id), None)
    if case is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Case {case_id} in run {run_id} not found",
        )
    findings = [
        f
        for f in document.get("findings") or []
        if f"case:{case_id}" in (f.get("evidence_refs") or [])
    ]
    return CaseEvidence(
        case_id=case_id,
        run_id=run_id,
        test_case=None,
        target_output=None,
        trace=None,
        results=case.get("results") or [],
        findings=findings,
    )


@router.get("/runs/{run_id}/comparison", response_model=ComparisonResult)
def get_comparison(
    run_id: str, baseline: Annotated[str, Query()], db: Annotated[Session, Depends(get_db)]
) -> ComparisonResult:
    row = db.execute(
        select(ComparisonRow).where(
            ComparisonRow.candidate_run_id == run_id, ComparisonRow.baseline_run_id == baseline
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Comparison for run {run_id} against baseline {baseline} not found",
        )
    return ComparisonResult.model_validate(row.data)


__all__ = ["router"]
