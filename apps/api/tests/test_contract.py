"""Contract tests (ADR 0012 §8): ingest real 6A fixtures, hit the matching endpoint, assert the
response validates against the schema *and* matches the fixture — proving the seam swap (fixture
JSON in 6A, this service in 6B) is invisible to the frontend. Every fixture ingested here is the
same real-engine-output committed under ``apps/web/fixtures/`` that ADR 0011 describes.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from auditlm_api import ingest as service_ingest
from auditlm_core.policy.dsl import load_policy
from auditlm_core.schemas.entities import HumanAnnotation
from auditlm_core.schemas.judge import JudgeReliabilityCertificate
from auditlm_reporting.schema import ReportCase

REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURES = REPO_ROOT / "apps" / "web" / "fixtures"


def _load(*parts: str) -> dict[str, Any]:
    return json.loads((FIXTURES.joinpath(*parts)).read_text())  # type: ignore[no-any-return]


def _ingest_report(db_session: Session, *parts: str) -> dict[str, Any]:
    document = _load(*parts)
    service_ingest.ingest_report(db_session, document)
    db_session.commit()
    return document


class TestRunsContract:
    def test_block_on_injection_run_appears_with_correct_decision(
        self, client: TestClient, db_session: Session
    ) -> None:
        document = _ingest_report(db_session, "runs", "run-agent.json")

        response = client.get("/runs")
        assert response.status_code == 200
        items = {row["id"]: row for row in response.json()["items"]}
        assert items[document["run"]["id"]]["decision"] == "BLOCK"
        assert items[document["run"]["id"]]["critical_finding_count"] == sum(
            1 for f in document["findings"] if f["severity"] == "critical"
        )

    def test_insufficient_evidence_run_appears_with_correct_decision(
        self, client: TestClient, db_session: Session
    ) -> None:
        document = _ingest_report(db_session, "runs", "run-insufficient-evidence.json")

        response = client.get("/runs")
        items = {row["id"]: row for row in response.json()["items"]}
        assert items[document["run"]["id"]]["decision"] == "INSUFFICIENT_EVIDENCE"
        assert items[document["run"]["id"]]["has_comparison"] is True

    def test_get_run_round_trips_the_ingested_report_document(
        self, client: TestClient, db_session: Session
    ) -> None:
        document = _ingest_report(db_session, "runs", "run-local.json")

        response = client.get(f"/runs/{document['run']['id']}")
        assert response.status_code == 200
        body = response.json()
        assert body["run"]["id"] == document["run"]["id"]
        assert body["gate"]["decision"] == document["gate"]["decision"]
        assert len(body["cases"]) == len(document["cases"])
        # Compare through the schema on both sides, not raw dicts: the fixture predates the
        # additive `artifact_refs` field (ADR 0013), which the response now round-trips as
        # `null` — semantically identical, structurally a new key the raw fixture never had.
        assert [ReportCase.model_validate(c) for c in body["cases"]] == [
            ReportCase.model_validate(c) for c in document["cases"]
        ]

    def test_get_run_not_found_is_404(self, client: TestClient) -> None:
        response = client.get("/runs/does-not-exist")
        assert response.status_code == 404

    def test_comparison_matches_the_regression_compare_fixture(
        self, client: TestClient, db_session: Session
    ) -> None:
        document = _load("comparisons", "regression-compare.json")
        service_ingest.ingest_report(db_session, document)
        db_session.commit()

        comparison = document["comparison"]
        response = client.get(
            f"/runs/{comparison['candidate_run_id']}/comparison",
            params={"baseline": comparison["baseline_run_id"]},
        )
        assert response.status_code == 200
        assert response.json() == comparison

    def test_run_with_baseline_embeds_comparison_without_withcomparison_helper(
        self, client: TestClient, db_session: Session
    ) -> None:
        """The candidate run's own report has ``comparison: null`` (it was produced by a separate
        ``auditlm compare`` call) — the service must resolve it server-side from the comparisons
        table, exactly what 6A's now-removed ``withComparison`` helper did client-side."""
        document = _load("comparisons", "regression-compare.json")
        assert document["comparison"] is not None
        candidate_id = document["run"]["id"]
        service_ingest.ingest_report(db_session, document)
        db_session.commit()

        response = client.get(f"/runs/{candidate_id}")
        assert response.json()["comparison"] == document["comparison"]


class TestJudgesContract:
    def _ingest_certificate(self, db_session: Session, slug: str) -> dict[str, Any]:
        raw = _load("judges", f"certificate-{slug}.json")
        certificate = JudgeReliabilityCertificate.model_validate(raw)
        service_ingest.ingest_certificate(db_session, certificate, id=f"certificate-{slug}")
        db_session.commit()
        return raw

    def test_trusted_and_untrusted_certificates_are_distinguishable(
        self, client: TestClient, db_session: Session
    ) -> None:
        self._ingest_certificate(db_session, "trusted")
        self._ingest_certificate(db_session, "untrusted")

        response = client.get("/judges/certificates")
        assert response.status_code == 200
        by_id = {row["id"]: row for row in response.json()}
        assert by_id["certificate-trusted"]["certificate"]["is_trusted"] is True
        assert by_id["certificate-untrusted"]["certificate"]["is_trusted"] is False

    def test_get_certificate_by_id_matches_the_fixture(
        self, client: TestClient, db_session: Session
    ) -> None:
        raw = self._ingest_certificate(db_session, "trusted")

        response = client.get("/judges/certificates/certificate-trusted")
        assert response.status_code == 200
        body = response.json()
        assert body["id"] == "certificate-trusted"
        assert body["certificate"]["cohens_kappa"] == raw["cohens_kappa"]
        assert body["certificate"]["judge_id"] == raw["judge_id"]

    def test_unknown_certificate_is_404(self, client: TestClient) -> None:
        assert client.get("/judges/certificates/nope").status_code == 404


class TestReviewQueueContract:
    def _ingest_queue(self, db_session: Session) -> list[dict[str, Any]]:
        raw = json.loads((FIXTURES / "review-queue" / "queue.json").read_text())
        for entry in raw:
            service_ingest.ingest_annotation(db_session, HumanAnnotation.model_validate(entry))
        db_session.commit()
        return raw  # type: ignore[no-any-return]

    def test_list_matches_the_fixture_count(self, client: TestClient, db_session: Session) -> None:
        raw = self._ingest_queue(db_session)
        response = client.get("/review-queue")
        assert response.status_code == 200
        assert len(response.json()) == len(raw)

    def test_submit_annotation_persists_and_returns_updated_state(
        self, client: TestClient, db_session: Session, auth_headers: dict[str, str]
    ) -> None:
        raw = self._ingest_queue(db_session)
        pending = next(a for a in raw if a["label"] == "pending_review")

        response = client.post(
            f"/review-queue/{pending['subject_id']}",
            json={"label": "pass", "reviewer": "qa-reviewer", "confidence": 0.9},
            headers=auth_headers,
        )
        assert response.status_code == 200
        body = response.json()
        assert body["label"] == "pass"
        assert body["reviewer"] == "qa-reviewer"

        listed = client.get("/review-queue").json()
        updated = next(a for a in listed if a["subject_id"] == pending["subject_id"])
        assert updated["label"] == "pass"
        assert updated["reviewer"] == "qa-reviewer"

    def test_submit_annotation_without_token_is_401(
        self, client: TestClient, db_session: Session
    ) -> None:
        self._ingest_queue(db_session)
        # `client` sends a valid operator bearer token by default (conftest.py) — blank it
        # explicitly here to simulate a real request with no credential at all.
        response = client.post(
            "/review-queue/case_001",
            json={"label": "pass", "reviewer": "x"},
            headers={"Authorization": ""},
        )
        assert response.status_code == 401

    def test_submit_annotation_with_wrong_token_is_401(
        self, client: TestClient, db_session: Session
    ) -> None:
        self._ingest_queue(db_session)
        response = client.post(
            "/review-queue/case_001",
            json={"label": "pass", "reviewer": "x"},
            headers={"Authorization": "Bearer wrong-token"},
        )
        assert response.status_code == 401

    def test_submit_annotation_for_unknown_case_is_404(
        self, client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = client.post(
            "/review-queue/does-not-exist",
            json={"label": "pass", "reviewer": "x"},
            headers=auth_headers,
        )
        assert response.status_code == 404


class TestPoliciesContract:
    def _ingest_policy(self, db_session: Session) -> dict[str, Any]:
        policy = load_policy(REPO_ROOT / "examples" / "production_policy.yaml", project_id="demo")
        service_ingest.ingest_policy(db_session, policy)
        db_session.commit()
        return _load("policies", "production-policy.json")

    def test_list_matches_the_fixture(self, client: TestClient, db_session: Session) -> None:
        raw = self._ingest_policy(db_session)
        response = client.get("/policies")
        assert response.status_code == 200
        body = response.json()
        assert len(body) == 1
        assert body[0]["id"] == raw["id"]
        assert body[0]["name"] == raw["name"]
        assert body[0]["spec"] == raw["spec"]

    def test_get_by_id_matches_the_fixture(self, client: TestClient, db_session: Session) -> None:
        raw = self._ingest_policy(db_session)
        response = client.get(f"/policies/{raw['id']}")
        assert response.status_code == 200
        body = response.json()
        assert body["version"] == raw["version"]
        assert body["spec"] == raw["spec"]

    def test_unknown_policy_is_404(self, client: TestClient) -> None:
        assert client.get("/policies/does-not-exist").status_code == 404
