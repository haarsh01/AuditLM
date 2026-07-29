"""Idempotent upsert-by-id ingestion (ADR 0012). Report JSON (already produced by ``auditlm run``/
``auditlm compare``) is the only source of truth — these functions validate, then write; they never
run an evaluation and never reshape what they're given. Shared by the CLI's ``auditlm ingest``
command and any future service-side ingestion endpoint, so there is exactly one definition of "what
an upsert means" for each entity.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from auditlm_api.models import (
    AnnotationRow,
    CertificateRow,
    ComparisonRow,
    FindingRow,
    PolicyRow,
    RunRow,
)
from auditlm_api.summarize import compute_run_aggregates
from auditlm_core.schemas.entities import HumanAnnotation, Policy
from auditlm_core.schemas.judge import JudgeReliabilityCertificate
from auditlm_reporting.schema import ReportDocument


def content_hash(document: dict[str, Any]) -> str:
    canonical = json.dumps(document, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _parse_dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def ingest_report(session: Session, document: dict[str, Any]) -> tuple[RunRow, bool]:
    """Validate and upsert one report document. Returns ``(row, changed)`` — ``changed`` is
    ``False`` when the content hash matches what's already stored (a true no-op)."""
    validated = ReportDocument.model_validate(document)
    run_id = validated.run.id
    doc_hash = content_hash(document)

    existing = session.get(RunRow, run_id)
    if existing is not None and existing.content_hash == doc_hash:
        return existing, False

    aggregates = compute_run_aggregates(document)
    now = datetime.now(UTC)

    row = RunRow(
        id=run_id,
        project_id=validated.run.project_id,
        suite_id=validated.run.suite_id,
        status=validated.run.status.value,
        decision=validated.gate.decision.value,
        started_at=validated.run.started_at,
        completed_at=validated.run.completed_at,
        case_count=aggregates.case_count,
        pass_count=aggregates.pass_count,
        fail_count=aggregates.fail_count,
        abstained_count=aggregates.abstained_count,
        critical_finding_count=aggregates.critical_finding_count,
        has_comparison=aggregates.has_comparison,
        has_untrusted_judge=aggregates.has_untrusted_judge,
        cost_usd=aggregates.cost_usd,
        tokens=aggregates.tokens,
        content_hash=doc_hash,
        report=document,
        ingested_at=existing.ingested_at if existing is not None else now,
        updated_at=now,
    )
    row = session.merge(row)

    session.query(FindingRow).filter(FindingRow.run_id == run_id).delete()
    for finding in document.get("findings") or []:
        session.add(
            FindingRow(
                id=finding["id"],
                run_id=run_id,
                severity=finding["severity"],
                evaluator_id=finding["evaluator_id"],
                title=finding["title"],
                case_execution_id=finding.get("case_execution_id"),
                evidence_refs=finding.get("evidence_refs") or [],
                tags=finding.get("tags") or [],
                created_at=_parse_dt(finding.get("created_at")) or now,
                data=finding,
            )
        )

    comparison = document.get("comparison")
    if comparison is not None:
        ingest_comparison(session, comparison)

    return row, True


def ingest_comparison(session: Session, comparison: dict[str, Any]) -> ComparisonRow:
    baseline_id = comparison["baseline_run_id"]
    candidate_id = comparison["candidate_run_id"]
    row = ComparisonRow(
        id=f"{baseline_id}__{candidate_id}",
        baseline_run_id=baseline_id,
        candidate_run_id=candidate_id,
        data=comparison,
        ingested_at=datetime.now(UTC),
    )
    return session.merge(row)


def ingest_policy(session: Session, policy: Policy) -> PolicyRow:
    row = PolicyRow(
        id=policy.id,
        project_id=policy.project_id,
        name=policy.name,
        version=policy.version,
        spec=policy.spec,
        created_at=policy.created_at,
        extra_metadata=policy.metadata,
    )
    return session.merge(row)


def ingest_certificate(
    session: Session, certificate: JudgeReliabilityCertificate, *, id: str
) -> CertificateRow:
    row = CertificateRow(
        id=id,
        judge_id=certificate.judge_id,
        judge_version=certificate.judge_version,
        model=certificate.model,
        provider=certificate.provider,
        is_trusted=certificate.is_trusted,
        cohens_kappa=certificate.cohens_kappa,
        data=certificate.model_dump(mode="json"),
        ingested_at=datetime.now(UTC),
    )
    return session.merge(row)


def ingest_annotation(session: Session, annotation: HumanAnnotation) -> AnnotationRow:
    row = AnnotationRow(
        id=annotation.id,
        subject_id=annotation.subject_id,
        label=annotation.label,
        reviewer=annotation.reviewer,
        rubric_version=annotation.rubric_version,
        confidence=annotation.confidence,
        created_at=annotation.created_at,
        extra_metadata=annotation.metadata,
    )
    return session.merge(row)


__all__ = [
    "content_hash",
    "ingest_report",
    "ingest_comparison",
    "ingest_policy",
    "ingest_certificate",
    "ingest_annotation",
]
