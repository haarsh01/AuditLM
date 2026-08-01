"""Append-only access audit log (Phase 6D, ADR 0014): writes record the principal + action + a
resource id; reads never touch it; no case/prompt/output content is ever stored (only ids)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import respx
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from auditlm_api import ingest as service_ingest
from auditlm_api.models import AuditLogRow
from auditlm_core.schemas.entities import HumanAnnotation

REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURES = REPO_ROOT / "apps" / "web" / "fixtures"
ALLOWED_TARGET = "http://8.8.8.8/answer"


def _ingest_queue(db_session: Session) -> list[dict[str, Any]]:
    raw = json.loads((FIXTURES / "review-queue" / "queue.json").read_text())
    for entry in raw:
        service_ingest.ingest_annotation(db_session, HumanAnnotation.model_validate(entry))
    db_session.commit()
    return raw  # type: ignore[no-any-return]


def _actions(db_session: Session) -> list[str]:
    rows = db_session.execute(select(AuditLogRow)).scalars().all()
    return [r.action for r in rows]


class TestAuditLogWrites:
    def test_review_submit_is_audited_with_principal_and_no_content(
        self, client: TestClient, db_session: Session, auth_headers: dict[str, str]
    ) -> None:
        raw = _ingest_queue(db_session)
        pending = next(a for a in raw if a["label"] == "pending_review")

        response = client.post(
            f"/review-queue/{pending['subject_id']}",
            json={"label": "pass", "reviewer": "qa-reviewer", "confidence": 0.9},
            headers=auth_headers,
        )
        assert response.status_code == 200

        entry = db_session.execute(
            select(AuditLogRow).where(AuditLogRow.action == "review_submit")
        ).scalar_one()
        assert entry.resource_id == pending["subject_id"]
        assert entry.principal_name == "test-operator"
        # Only ids ever land here — never the submitted label/reviewer/confidence content.
        assert "qa-reviewer" not in vars(entry).values()

    @respx.mock
    def test_run_trigger_is_audited(
        self, client: TestClient, db_session: Session, auth_headers: dict[str, str]
    ) -> None:
        respx.post("http://8.8.8.8/answer").mock(return_value=Response(200, json={"answer": "x"}))
        response = client.post(
            "/runs",
            json={"suite_key": "support-bot-http", "target_url": ALLOWED_TARGET},
            headers=auth_headers,
        )
        assert response.status_code == 202
        request_id = response.json()["request_id"]

        entry = db_session.execute(
            select(AuditLogRow).where(AuditLogRow.action == "run_trigger")
        ).scalar_one()
        assert entry.resource_id == request_id

    def test_key_issue_and_revoke_are_audited(
        self, client: TestClient, db_session: Session, admin_auth_headers: dict[str, str]
    ) -> None:
        created = client.post(
            "/admin/keys", json={"name": "carol", "role": "viewer"}, headers=admin_auth_headers
        ).json()
        client.delete(f"/admin/keys/{created['id']}", headers=admin_auth_headers)

        actions = _actions(db_session)
        assert "key_issue" in actions
        assert "key_revoke" in actions
        issue_entry = db_session.execute(
            select(AuditLogRow).where(AuditLogRow.action == "key_issue")
        ).scalar_one()
        assert issue_entry.resource_id == created["id"]


class TestReadsDoNotPolluteTheAuditLog:
    def test_get_runs_writes_no_audit_entry(
        self, client: TestClient, db_session: Session, auth_headers: dict[str, str]
    ) -> None:
        client.get("/runs", headers=auth_headers)
        client.get("/review-queue", headers=auth_headers)
        client.get("/policies", headers=auth_headers)
        assert _actions(db_session) == []
