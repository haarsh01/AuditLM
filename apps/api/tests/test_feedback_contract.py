"""``POST /feedback`` (Phase 8, ADR 0016) via the real HTTP layer."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


class TestSubmitFeedback:
    def test_thumbs_down_is_recorded(
        self, client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = client.post(
            "/feedback",
            json={
                "trace_id": "trace_1",
                "case_id": "case_1",
                "kind": "thumbs_down",
                "comment": "wrong answer",
                "reviewer": "user_42",
            },
            headers=auth_headers,
        )
        assert response.status_code == 201
        body = response.json()
        assert body["kind"] == "thumbs_down"
        assert body["trace_id"] == "trace_1"
        assert body["id"].startswith("feedback_")

    def test_without_token_is_401(self, client: TestClient) -> None:
        response = client.post(
            "/feedback",
            json={"trace_id": "trace_1", "kind": "thumbs_up"},
            headers={"Authorization": ""},
        )
        assert response.status_code == 401

    def test_viewer_is_403(self, client: TestClient, viewer_auth_headers: dict[str, str]) -> None:
        response = client.post(
            "/feedback",
            json={"trace_id": "trace_1", "kind": "thumbs_up"},
            headers=viewer_auth_headers,
        )
        assert response.status_code == 403

    def test_rate_limit_is_enforced(
        self, client: TestClient, auth_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("AUDITLM_API_FEEDBACK_RATE_LIMIT_PER_MINUTE", "1")
        body = {"trace_id": "trace_1", "kind": "thumbs_up"}
        first = client.post("/feedback", json=body, headers=auth_headers)
        second = client.post("/feedback", json=body, headers=auth_headers)
        assert first.status_code == 201
        assert second.status_code == 429
