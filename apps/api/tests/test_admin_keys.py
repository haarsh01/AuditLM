"""``GET/POST /admin/keys``, ``DELETE /admin/keys/:id`` (Phase 6D, ADR 0014): key lifecycle,
admin-only enforcement, and the "raw key is never stored" invariant."""

from __future__ import annotations

from datetime import datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from auditlm_api.models import ApiKeyRow


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


class TestKeyLifecycle:
    def test_issue_list_use_then_revoke(
        self,
        client: TestClient,
        db_session: Session,
        admin_auth_headers: dict[str, str],
    ) -> None:
        created = client.post(
            "/admin/keys",
            json={"name": "alice", "role": "viewer"},
            headers=admin_auth_headers,
        )
        assert created.status_code == 201
        body = created.json()
        assert body["name"] == "alice"
        assert body["role"] == "viewer"
        raw_key = body["api_key"]
        assert raw_key.startswith("alm_")
        assert body["key_prefix"] == raw_key[:12]

        # The raw key is never persisted — only its salted hash.
        row = db_session.execute(select(ApiKeyRow).where(ApiKeyRow.id == body["id"])).scalar_one()
        assert row.key_hash != raw_key
        assert raw_key not in row.key_hash
        assert row.key_prefix == body["key_prefix"]

        listed = client.get("/admin/keys", headers=admin_auth_headers).json()
        assert any(k["id"] == body["id"] for k in listed)
        assert all("api_key" not in k and "key_hash" not in k for k in listed)

        # The freshly issued key actually authenticates (as viewer — read-only).
        new_key_headers = {"Authorization": f"Bearer {raw_key}"}
        assert client.get("/runs", headers=new_key_headers).status_code == 200
        assert (
            client.post(
                "/review-queue/does-not-exist",
                json={"label": "pass", "reviewer": "x"},
                headers=new_key_headers,
            ).status_code
            == 403
        )

        revoked = client.delete(f"/admin/keys/{body['id']}", headers=admin_auth_headers)
        assert revoked.status_code == 200
        assert revoked.json()["revoked_at"] is not None

        assert client.get("/runs", headers=new_key_headers).status_code == 401

    def test_revoke_unknown_key_is_404(
        self, client: TestClient, admin_auth_headers: dict[str, str]
    ) -> None:
        response = client.delete("/admin/keys/key_does_not_exist", headers=admin_auth_headers)
        assert response.status_code == 404

    def test_revoke_is_idempotent(
        self, client: TestClient, admin_auth_headers: dict[str, str]
    ) -> None:
        created = client.post(
            "/admin/keys", json={"name": "bob", "role": "operator"}, headers=admin_auth_headers
        ).json()
        first = client.delete(f"/admin/keys/{created['id']}", headers=admin_auth_headers)
        second = client.delete(f"/admin/keys/{created['id']}", headers=admin_auth_headers)
        assert first.status_code == 200
        assert second.status_code == 200
        # Same instant — compare parsed datetimes, not raw strings (Postgres round-trips
        # TIMESTAMPTZ through the session's local offset, not necessarily "Z").
        assert _parse(first.json()["revoked_at"]) == _parse(second.json()["revoked_at"])

    def test_non_admin_cannot_manage_keys(
        self, client: TestClient, auth_headers: dict[str, str], viewer_auth_headers: dict[str, str]
    ) -> None:
        assert client.get("/admin/keys", headers=auth_headers).status_code == 403  # operator
        assert (
            client.post(
                "/admin/keys", json={"name": "x", "role": "viewer"}, headers=viewer_auth_headers
            ).status_code
            == 403
        )
