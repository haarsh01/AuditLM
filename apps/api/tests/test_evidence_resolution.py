"""Evidence-endpoint artifact resolution (ADR 0013 §4b): ``GET /runs/:id/cases/:caseId`` resolves
``artifact_refs`` via the ``ArtifactStore`` only when content capture is explicitly on (ADR 0006
default-off), never otherwise — even when a resolvable ref is present on the ingested case.

Nothing in this repo actually produces ``artifact_refs`` yet (``run_suite``/the CLI/the Phase 6C
worker all reuse the same content-free case shape, ADR 0006) — this test proves the resolution
*mechanism* itself works by ingesting a report with a ref already attached, exactly what a future
capture-opting producer would submit.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from auditlm_api import ingest as service_ingest
from auditlm_api.storage import get_artifact_store

RUN_ID = "run_evidence_capture_test"


def _report_with_captured_output(artifact_ref: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now(UTC).isoformat()
    return {
        "report_schema_version": "1.3.0",
        "run": {
            "id": RUN_ID,
            "project_id": "demo",
            "suite_id": "capture-demo",
            "status": "succeeded",
            "started_at": now,
            "completed_at": now,
        },
        "manifest": None,
        "cases": [
            {
                "case_id": "case_captured",
                "risk_level": "low",
                "tags": [],
                "target_status": "success",
                "target_error": None,
                "results": [],
                "artifact_refs": {"output": artifact_ref},
            }
        ],
        "findings": [],
        "comparison": None,
        "gate": {
            "id": "gate_capture_test",
            "run_id": RUN_ID,
            "policy_id": "policy_capture_test",
            "decision": "PASS",
            "reasons": [],
            "rule_outcomes": [],
            "decided_at": now,
        },
    }


def _ingest_captured_report(db_session: Session) -> None:
    store = get_artifact_store()
    ref = store.put(
        json.dumps({"answer": "the real captured answer"}).encode("utf-8"),
        content_type="application/json",
    )
    document = _report_with_captured_output(ref.model_dump(mode="json"))
    service_ingest.ingest_report(db_session, document)
    db_session.commit()


def test_evidence_stays_null_when_capture_disabled(client: TestClient, db_session: Session) -> None:
    _ingest_captured_report(db_session)

    response = client.get(f"/runs/{RUN_ID}/cases/case_captured")
    assert response.status_code == 200
    assert response.json()["target_output"] is None


def test_evidence_resolves_when_capture_enabled(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AUDITLM_API_CONTENT_CAPTURE_ENABLED", "true")
    _ingest_captured_report(db_session)

    response = client.get(f"/runs/{RUN_ID}/cases/case_captured")
    assert response.status_code == 200
    assert response.json()["target_output"] == {"answer": "the real captured answer"}


def test_evidence_stays_null_when_no_ref_present(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AUDITLM_API_CONTENT_CAPTURE_ENABLED", "true")
    document = _report_with_captured_output({})
    document["cases"][0]["artifact_refs"] = None
    service_ingest.ingest_report(db_session, document)
    db_session.commit()

    response = client.get(f"/runs/{RUN_ID}/cases/case_captured")
    assert response.status_code == 200
    assert response.json()["target_output"] is None
