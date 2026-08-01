"""``GET/POST/DELETE /scheduled-jobs`` (Phase 8, ADR 0016, §5g) — admin-managed recurring-job
config. Reads are open to any authenticated principal; writes (create/delete) are admin-only,
mirroring ``admin_keys.py``'s permission split."""

from __future__ import annotations

from fastapi.testclient import TestClient


class TestCreateAndListScheduledJobs:
    def test_admin_can_create_and_list(
        self, client: TestClient, admin_auth_headers: dict[str, str]
    ) -> None:
        created = client.post(
            "/scheduled-jobs",
            json={
                "kind": "eval_suite",
                "target_key": "support-bot-http",
                "target_url": "http://8.8.8.8/answer",
                "cadence_seconds": 3600,
            },
            headers=admin_auth_headers,
        )
        assert created.status_code == 201
        job_id = created.json()["id"]
        assert created.json()["kind"] == "eval_suite"

        listed = client.get("/scheduled-jobs", headers=admin_auth_headers)
        assert listed.status_code == 200
        assert any(j["id"] == job_id for j in listed.json())

    def test_operator_cannot_create(self, client: TestClient, auth_headers: dict[str, str]) -> None:
        response = client.post(
            "/scheduled-jobs",
            json={"kind": "monitor_cycle"},
            headers=auth_headers,
        )
        assert response.status_code == 403

    def test_viewer_can_list(self, client: TestClient, viewer_auth_headers: dict[str, str]) -> None:
        assert client.get("/scheduled-jobs", headers=viewer_auth_headers).status_code == 200

    def test_without_token_is_401(self, client: TestClient) -> None:
        response = client.post(
            "/scheduled-jobs", json={"kind": "monitor_cycle"}, headers={"Authorization": ""}
        )
        assert response.status_code == 401


class TestDeleteScheduledJob:
    def test_admin_can_delete(self, client: TestClient, admin_auth_headers: dict[str, str]) -> None:
        created = client.post(
            "/scheduled-jobs", json={"kind": "monitor_cycle"}, headers=admin_auth_headers
        ).json()
        response = client.delete(f"/scheduled-jobs/{created['id']}", headers=admin_auth_headers)
        assert response.status_code == 200

        listed = client.get("/scheduled-jobs", headers=admin_auth_headers).json()
        assert all(j["id"] != created["id"] for j in listed)

    def test_operator_cannot_delete(
        self, client: TestClient, admin_auth_headers: dict[str, str], auth_headers: dict[str, str]
    ) -> None:
        created = client.post(
            "/scheduled-jobs", json={"kind": "monitor_cycle"}, headers=admin_auth_headers
        ).json()
        response = client.delete(f"/scheduled-jobs/{created['id']}", headers=auth_headers)
        assert response.status_code == 403

    def test_delete_unknown_is_404(
        self, client: TestClient, admin_auth_headers: dict[str, str]
    ) -> None:
        response = client.delete("/scheduled-jobs/does-not-exist", headers=admin_auth_headers)
        assert response.status_code == 404
