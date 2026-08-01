"""``POST /runs`` and ``GET /run-requests[/:id]`` (ADR 0013 §4a/§8) via the real HTTP layer —
Celery still runs eager (``conftest.celery_eager``), so a successful trigger really does execute
and ingest within the same request/response cycle, proving the whole path end to end."""

from __future__ import annotations

import pytest
import respx
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy.orm import Session

from auditlm_api.models import RunRequestRow

ALLOWED_TARGET = "http://8.8.8.8/answer"


class TestTriggerRun:
    @respx.mock
    def test_trigger_run_executes_and_returns_succeeded(
        self, client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        respx.post("http://8.8.8.8/answer").mock(return_value=Response(200, json={"answer": "x"}))
        response = client.post(
            "/runs",
            json={"suite_key": "support-bot-http", "target_url": ALLOWED_TARGET},
            headers=auth_headers,
        )
        assert response.status_code == 202
        body = response.json()
        assert body["status"] == "succeeded"
        assert body["run_id"] is not None

        run_response = client.get(f"/runs/{body['run_id']}")
        assert run_response.status_code == 200

    def test_trigger_run_without_token_is_401(self, client: TestClient) -> None:
        # `client` sends a valid operator bearer token by default (conftest.py) — blank it
        # explicitly here to simulate a real request with no credential at all.
        response = client.post(
            "/runs",
            json={"suite_key": "support-bot-http", "target_url": ALLOWED_TARGET},
            headers={"Authorization": ""},
        )
        assert response.status_code == 401

    def test_trigger_run_with_unregistered_suite_is_400(
        self, client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = client.post(
            "/runs",
            json={"suite_key": "not-a-real-suite", "target_url": ALLOWED_TARGET},
            headers=auth_headers,
        )
        assert response.status_code == 400

    def test_trigger_run_with_private_target_is_400(
        self, client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = client.post(
            "/runs",
            json={"suite_key": "support-bot-http", "target_url": "http://169.254.169.254/"},
            headers=auth_headers,
        )
        assert response.status_code == 400
        assert "disallowed" in response.json()["detail"]

    @respx.mock
    def test_idempotent_enqueue_by_client_request_id(
        self, client: TestClient, db_session: Session, auth_headers: dict[str, str]
    ) -> None:
        respx.post("http://8.8.8.8/answer").mock(return_value=Response(200, json={"answer": "x"}))
        body = {
            "suite_key": "support-bot-http",
            "target_url": ALLOWED_TARGET,
            "client_request_id": "dedup-key-1",
        }
        first = client.post("/runs", json=body, headers=auth_headers)
        second = client.post("/runs", json=body, headers=auth_headers)
        assert first.status_code == 202
        assert second.status_code == 202
        assert first.json()["request_id"] == second.json()["request_id"]

        rows = (
            db_session.query(RunRequestRow)
            .filter(RunRequestRow.client_request_id == "dedup-key-1")
            .all()
        )
        assert len(rows) == 1

    def test_queue_at_capacity_is_429(
        self,
        client: TestClient,
        db_session: Session,
        auth_headers: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("AUDITLM_API_MAX_QUEUED_RUN_REQUESTS", "0")
        response = client.post(
            "/runs",
            json={"suite_key": "support-bot-http", "target_url": ALLOWED_TARGET},
            headers=auth_headers,
        )
        assert response.status_code == 429


class TestRunRequestsList:
    @respx.mock
    def test_list_and_get_by_id(self, client: TestClient, auth_headers: dict[str, str]) -> None:
        respx.post("http://8.8.8.8/answer").mock(return_value=Response(200, json={"answer": "x"}))
        created = client.post(
            "/runs",
            json={"suite_key": "support-bot-http", "target_url": ALLOWED_TARGET},
            headers=auth_headers,
        ).json()

        listed = client.get("/run-requests").json()
        assert any(r["request_id"] == created["request_id"] for r in listed)

        fetched = client.get(f"/run-requests/{created['request_id']}")
        assert fetched.status_code == 200
        assert fetched.json()["request_id"] == created["request_id"]

    def test_get_unknown_request_is_404(self, client: TestClient) -> None:
        assert client.get("/run-requests/does-not-exist").status_code == 404
