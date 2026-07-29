"""GET /runs pagination and filtering (ADR 0012 §8) — bounded page size, decision/suite_id/q
filters, all real ingested rows, no fabricated data."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from auditlm_api import ingest as service_ingest

REPO_ROOT = Path(__file__).resolve().parents[3]
RUNS_DIR = REPO_ROOT / "apps" / "web" / "fixtures" / "runs"


def _ingest_all(db_session: Session) -> list[dict[str, object]]:
    documents = [json.loads(p.read_text()) for p in sorted(RUNS_DIR.glob("*.json"))]
    for document in documents:
        service_ingest.ingest_report(db_session, document)
    db_session.commit()
    return documents


def test_page_size_bounds_the_result_and_reports_total(
    client: TestClient, db_session: Session
) -> None:
    documents = _ingest_all(db_session)
    response = client.get("/runs", params={"page_size": 2, "page": 1})
    body = response.json()
    assert response.status_code == 200
    assert len(body["items"]) == 2
    assert body["total"] == len(documents)
    assert body["page"] == 1
    assert body["page_size"] == 2


def test_page_size_over_the_maximum_is_rejected(client: TestClient) -> None:
    response = client.get("/runs", params={"page_size": 10_000})
    assert response.status_code == 422


def test_pagination_pages_through_every_run_without_overlap(
    client: TestClient, db_session: Session
) -> None:
    documents = _ingest_all(db_session)
    seen: set[str] = set()
    page = 1
    while True:
        body = client.get("/runs", params={"page_size": 2, "page": page}).json()
        ids = [row["id"] for row in body["items"]]
        assert not (seen & set(ids)), "pagination must not repeat a row across pages"
        seen.update(ids)
        if len(seen) >= body["total"]:
            break
        page += 1
    assert seen == {d["run"]["id"] for d in documents}  # type: ignore[index]


def test_filter_by_decision(client: TestClient, db_session: Session) -> None:
    documents = _ingest_all(db_session)
    expected = {d["run"]["id"] for d in documents if d["gate"]["decision"] == "BLOCK"}  # type: ignore[index]

    response = client.get("/runs", params={"decision": "BLOCK", "page_size": 200})
    ids = {row["id"] for row in response.json()["items"]}
    assert ids == expected
    assert len(expected) > 0


def test_filter_by_suite_id(client: TestClient, db_session: Session) -> None:
    documents = _ingest_all(db_session)
    target = documents[0]
    suite_id = target["run"]["suite_id"]  # type: ignore[index]
    expected = {d["run"]["id"] for d in documents if d["run"]["suite_id"] == suite_id}  # type: ignore[index]

    response = client.get("/runs", params={"suite_id": suite_id, "page_size": 200})
    ids = {row["id"] for row in response.json()["items"]}
    assert ids == expected


def test_search_matches_case_insensitively_on_id_or_suite_id(
    client: TestClient, db_session: Session
) -> None:
    documents = _ingest_all(db_session)
    target = documents[0]
    needle = target["run"]["id"][:8].upper()  # type: ignore[index]

    response = client.get("/runs", params={"q": needle, "page_size": 200})
    ids = {row["id"] for row in response.json()["items"]}
    assert target["run"]["id"] in ids  # type: ignore[index]
