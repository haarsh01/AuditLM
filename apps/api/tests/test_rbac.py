"""Permission-matrix and credential-validity tests (Phase 6D, ADR 0014). `client` already sends a
valid operator token by default (conftest.py) — every test here either overrides with a specific
role's headers or blanks the header to prove the missing/invalid/revoked-key paths fail closed.

Route choices are deliberately cheap/side-effect-free proxies for each permission tier: `GET /runs`
for read, `POST /review-queue/{unknown-id}` for write (a permission check runs before route logic,
so a 404 from the handler still proves the caller got *past* auth), `GET /admin/keys` for admin.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from auditlm_api.auth import Role, ensure_bootstrap_admin, issue_key
from auditlm_api.models import ApiKeyRow


class TestPermissionMatrix:
    def test_viewer_can_read_but_not_write_or_admin(
        self, client: TestClient, viewer_auth_headers: dict[str, str]
    ) -> None:
        assert client.get("/runs", headers=viewer_auth_headers).status_code == 200
        assert (
            client.post(
                "/review-queue/does-not-exist",
                json={"label": "pass", "reviewer": "x"},
                headers=viewer_auth_headers,
            ).status_code
            == 403
        )
        assert client.get("/admin/keys", headers=viewer_auth_headers).status_code == 403

    def test_operator_can_read_and_write_but_not_admin(
        self, client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        assert client.get("/runs", headers=auth_headers).status_code == 200
        # Past auth and into the route handler, which then 404s — proves write permission granted.
        assert (
            client.post(
                "/review-queue/does-not-exist",
                json={"label": "pass", "reviewer": "x"},
                headers=auth_headers,
            ).status_code
            == 404
        )
        assert client.get("/admin/keys", headers=auth_headers).status_code == 403

    def test_admin_can_do_everything(
        self, client: TestClient, admin_auth_headers: dict[str, str]
    ) -> None:
        assert client.get("/runs", headers=admin_auth_headers).status_code == 200
        assert (
            client.post(
                "/review-queue/does-not-exist",
                json={"label": "pass", "reviewer": "x"},
                headers=admin_auth_headers,
            ).status_code
            == 404
        )
        assert client.get("/admin/keys", headers=admin_auth_headers).status_code == 200


class TestCredentialValidity:
    def test_missing_key_is_401(self, client: TestClient) -> None:
        response = client.get("/runs", headers={"Authorization": ""})
        assert response.status_code == 401

    def test_unknown_key_is_401(self, client: TestClient) -> None:
        response = client.get("/runs", headers={"Authorization": "Bearer alm_not-a-real-key"})
        assert response.status_code == 401

    def test_malformed_header_is_401(self, client: TestClient) -> None:
        response = client.get("/runs", headers={"Authorization": "not-bearer-at-all"})
        assert response.status_code == 401

    def test_revoked_key_is_401(
        self, client: TestClient, db_session: Session, auth_headers: dict[str, str]
    ) -> None:
        issued = issue_key()
        row = ApiKeyRow(
            id=issued.id,
            name="soon-to-be-revoked",
            role=Role.OPERATOR.value,
            key_hash=issued.key_hash,
            key_salt=issued.salt,
            key_prefix=issued.prefix,
            created_at=datetime.now(UTC),
            revoked_at=None,
        )
        db_session.add(row)
        db_session.commit()
        headers = {"Authorization": f"Bearer {issued.raw_key}"}
        assert client.get("/runs", headers=headers).status_code == 200

        row.revoked_at = datetime.now(UTC)
        db_session.commit()
        assert client.get("/runs", headers=headers).status_code == 401


class TestBootstrapAdmin:
    def test_bootstrap_creates_admin_from_env(self, db_session: Session) -> None:
        # conftest.py sets AUDITLM_API_ADMIN_BOOTSTRAP_KEY=test-admin-bootstrap-key by default.
        row = ensure_bootstrap_admin(db_session)
        assert row is not None
        assert row.role == Role.ADMIN.value
        assert row.name == "bootstrap-admin"
        # The raw env value is never stored — only its salted hash.
        assert row.key_hash != "test-admin-bootstrap-key"

    def test_bootstrap_is_idempotent(self, db_session: Session) -> None:
        first = ensure_bootstrap_admin(db_session)
        second = ensure_bootstrap_admin(db_session)
        assert first is not None
        assert second is None

    def test_bootstrap_key_actually_authenticates_as_admin(
        self, client: TestClient, db_session: Session
    ) -> None:
        ensure_bootstrap_admin(db_session)
        headers = {"Authorization": "Bearer test-admin-bootstrap-key"}
        assert client.get("/admin/keys", headers=headers).status_code == 200

    def test_no_bootstrap_key_set_means_no_admin_credential_exists(
        self, db_session: Session, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("AUDITLM_API_ADMIN_BOOTSTRAP_KEY", raising=False)
        row = ensure_bootstrap_admin(db_session)
        assert row is None
