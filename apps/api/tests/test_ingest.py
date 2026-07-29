"""Ingestion idempotency (ADR 0012 §8): re-ingesting identical content is a true no-op;
re-ingesting the same id with changed content updates in place rather than duplicating."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from auditlm_api import ingest as service_ingest
from auditlm_api.models import FindingRow, RunRow

REPO_ROOT = Path(__file__).resolve().parents[3]
RUN_AGENT_PATH = REPO_ROOT / "apps" / "web" / "fixtures" / "runs" / "run-agent.json"
RUN_AGENT = json.loads(RUN_AGENT_PATH.read_text())


def test_reingesting_identical_content_is_a_no_op(db_session: Session) -> None:
    _row, changed_first = service_ingest.ingest_report(db_session, RUN_AGENT)
    db_session.commit()
    assert changed_first is True

    _row, changed_second = service_ingest.ingest_report(db_session, RUN_AGENT)
    db_session.commit()
    assert changed_second is False

    rows = (
        db_session.execute(select(RunRow).where(RunRow.id == RUN_AGENT["run"]["id"]))
        .scalars()
        .all()
    )
    assert len(rows) == 1


def test_reingesting_same_id_with_changed_content_updates_in_place(db_session: Session) -> None:
    service_ingest.ingest_report(db_session, RUN_AGENT)
    db_session.commit()

    mutated = json.loads(json.dumps(RUN_AGENT))
    mutated["gate"]["reasons"] = [*mutated["gate"]["reasons"], "a new reason appended in a re-run"]
    row, changed = service_ingest.ingest_report(db_session, mutated)
    db_session.commit()

    assert changed is True
    assert row.report["gate"]["reasons"] == mutated["gate"]["reasons"]
    rows = (
        db_session.execute(select(RunRow).where(RunRow.id == RUN_AGENT["run"]["id"]))
        .scalars()
        .all()
    )
    assert len(rows) == 1


def test_reingesting_a_run_replaces_its_findings_rather_than_duplicating(
    db_session: Session,
) -> None:
    service_ingest.ingest_report(db_session, RUN_AGENT)
    db_session.commit()
    service_ingest.ingest_report(db_session, RUN_AGENT)
    db_session.commit()

    findings = (
        db_session.execute(select(FindingRow).where(FindingRow.run_id == RUN_AGENT["run"]["id"]))
        .scalars()
        .all()
    )
    assert len(findings) == len(RUN_AGENT["findings"])


def test_content_hash_changes_when_content_changes() -> None:
    hash_a = service_ingest.content_hash(RUN_AGENT)
    mutated = json.loads(json.dumps(RUN_AGENT))
    mutated["gate"]["decision"] = "WARN"
    hash_b = service_ingest.content_hash(mutated)
    assert hash_a != hash_b
    assert hash_a == service_ingest.content_hash(json.loads(json.dumps(RUN_AGENT)))
