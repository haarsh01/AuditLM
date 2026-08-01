"""``POST /redteam`` and ``GET /redteam-requests[/:id]`` (Phase 7, ADR 0015) via the real HTTP
layer — Celery still runs eager (``conftest.celery_eager``), so a successful trigger really does
run the red-team engine (offline, ``provider=fake``) within the same request/response cycle.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from auditlm_api.models import RedTeamRequestRow


class TestTriggerRedteam:
    def test_trigger_redteam_executes_and_returns_succeeded(
        self, client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = client.post(
            "/redteam",
            json={"target_key": "demo-vulnerable", "framework": "owasp-llm"},
            headers=auth_headers,
        )
        assert response.status_code == 202
        body = response.json()
        assert body["status"] == "succeeded"
        assert body["target_key"] == "demo-vulnerable"
        assert body["report"] is not None
        assert body["report"]["overall_attempted"] > 0

    def test_trigger_redteam_with_unregistered_target_is_400(
        self, client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = client.post(
            "/redteam",
            json={"target_key": "not-a-real-target"},
            headers=auth_headers,
        )
        assert response.status_code == 400

    def test_trigger_redteam_without_token_is_401(self, client: TestClient) -> None:
        response = client.post(
            "/redteam",
            json={"target_key": "demo-vulnerable"},
            headers={"Authorization": ""},
        )
        assert response.status_code == 401

    def test_trigger_redteam_rejects_viewer(
        self, client: TestClient, viewer_auth_headers: dict[str, str]
    ) -> None:
        response = client.post(
            "/redteam",
            json={"target_key": "demo-vulnerable"},
            headers=viewer_auth_headers,
        )
        assert response.status_code == 403

    def test_trigger_redteam_allows_admin(
        self, client: TestClient, admin_auth_headers: dict[str, str]
    ) -> None:
        response = client.post(
            "/redteam",
            json={"target_key": "demo-vulnerable"},
            headers=admin_auth_headers,
        )
        assert response.status_code == 202

    def test_idempotent_enqueue_by_client_request_id(
        self, client: TestClient, db_session: Session, auth_headers: dict[str, str]
    ) -> None:
        body = {"target_key": "demo-vulnerable", "client_request_id": "redteam-dedup-1"}
        first = client.post("/redteam", json=body, headers=auth_headers)
        second = client.post("/redteam", json=body, headers=auth_headers)
        assert first.status_code == 202
        assert second.status_code == 202
        assert first.json()["request_id"] == second.json()["request_id"]

        rows = (
            db_session.query(RedTeamRequestRow)
            .filter(RedTeamRequestRow.client_request_id == "redteam-dedup-1")
            .all()
        )
        assert len(rows) == 1


class TestRedteamRequestsList:
    def test_list_and_get_by_id(self, client: TestClient, auth_headers: dict[str, str]) -> None:
        created = client.post(
            "/redteam",
            json={"target_key": "demo-vulnerable"},
            headers=auth_headers,
        ).json()

        listed = client.get("/redteam-requests").json()
        assert any(r["request_id"] == created["request_id"] for r in listed)

        fetched = client.get(f"/redteam-requests/{created['request_id']}")
        assert fetched.status_code == 200
        assert fetched.json()["request_id"] == created["request_id"]

    def test_list_rejects_no_token(self, client: TestClient) -> None:
        response = client.get("/redteam-requests", headers={"Authorization": ""})
        assert response.status_code == 401

    def test_get_unknown_request_is_404(self, client: TestClient) -> None:
        assert client.get("/redteam-requests/does-not-exist").status_code == 404
