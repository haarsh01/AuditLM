"""``POST /otlp/v1/traces`` (Phase 8, ADR 0016) via the real HTTP layer: a sample `gen_ai.*`
payload maps and stores; RBAC-gated, rate-limited, bounded payload size, invalid payload rejected.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from auditlm_api.models import ProductionTraceRow

_SAMPLE_PATH = Path(__file__).resolve().parents[3] / "examples" / "otlp" / "sample_traces.json"


def _sample_payload() -> dict[str, object]:
    payload: dict[str, object] = json.loads(_SAMPLE_PATH.read_text())
    return payload


class TestIngestOtlpTraces:
    def test_valid_payload_maps_and_stores(
        self, client: TestClient, db_session: Session, auth_headers: dict[str, str]
    ) -> None:
        response = client.post("/otlp/v1/traces", json=_sample_payload(), headers=auth_headers)
        assert response.status_code == 202
        body = response.json()
        assert body["traces_mapped"] == 2
        assert body["otlp_source_count"] == 1
        assert body["openinference_source_count"] == 1

        rows = db_session.execute(select(ProductionTraceRow)).scalars().all()
        assert len(rows) == 2
        assert {r.source for r in rows} == {"otlp", "openinference"}

    def test_without_token_is_401(self, client: TestClient) -> None:
        response = client.post(
            "/otlp/v1/traces", json=_sample_payload(), headers={"Authorization": ""}
        )
        assert response.status_code == 401

    def test_viewer_is_403(self, client: TestClient, viewer_auth_headers: dict[str, str]) -> None:
        response = client.post(
            "/otlp/v1/traces", json=_sample_payload(), headers=viewer_auth_headers
        )
        assert response.status_code == 403

    def test_missing_resource_spans_is_400(
        self, client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = client.post(
            "/otlp/v1/traces", json={"not_resource_spans": []}, headers=auth_headers
        )
        assert response.status_code == 400

    def test_oversized_declared_content_length_is_413(
        self, client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        headers = {**auth_headers, "Content-Length": str(10 * 1024 * 1024)}
        response = client.post(
            "/otlp/v1/traces",
            content=json.dumps(_sample_payload()),
            headers=headers,
        )
        assert response.status_code == 413

    def test_ingest_is_idempotent_by_trace_id(
        self, client: TestClient, db_session: Session, auth_headers: dict[str, str]
    ) -> None:
        client.post("/otlp/v1/traces", json=_sample_payload(), headers=auth_headers)
        client.post("/otlp/v1/traces", json=_sample_payload(), headers=auth_headers)
        rows = db_session.execute(select(ProductionTraceRow)).scalars().all()
        assert len(rows) == 2  # merged, not duplicated

    def test_rate_limit_is_enforced(
        self, client: TestClient, auth_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("AUDITLM_API_OTLP_INGEST_RATE_LIMIT_PER_MINUTE", "1")
        first = client.post("/otlp/v1/traces", json=_sample_payload(), headers=auth_headers)
        second = client.post("/otlp/v1/traces", json=_sample_payload(), headers=auth_headers)
        assert first.status_code == 202
        assert second.status_code == 429


class TestIngestContentCapture:
    def test_content_capture_disabled_by_default_leaves_refs_null(
        self, client: TestClient, db_session: Session, auth_headers: dict[str, str]
    ) -> None:
        client.post("/otlp/v1/traces", json=_sample_payload(), headers=auth_headers)
        rows = db_session.execute(select(ProductionTraceRow)).scalars().all()
        for row in rows:
            assert row.data["input_ref"] is None
            assert row.data["output_ref"] is None

    def test_content_capture_enabled_extracts_genai_attributes(
        self,
        client: TestClient,
        db_session: Session,
        auth_headers: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("AUDITLM_API_CONTENT_CAPTURE_ENABLED", "true")
        payload = {
            "resourceSpans": [
                {
                    "resource": {},
                    "scopeSpans": [
                        {
                            "spans": [
                                {
                                    "traceId": "trace_capture_1",
                                    "spanId": "span_1",
                                    "name": "chat",
                                    "startTimeUnixNano": "0",
                                    "endTimeUnixNano": "0",
                                    "status": {"code": 1},
                                    "attributes": [
                                        {
                                            "key": "gen_ai.operation.name",
                                            "value": {"stringValue": "chat"},
                                        },
                                        {
                                            "key": "gen_ai.prompt",
                                            "value": {"stringValue": "what is my order status?"},
                                        },
                                        {
                                            "key": "gen_ai.completion",
                                            "value": {"stringValue": "your order shipped"},
                                        },
                                    ],
                                }
                            ]
                        }
                    ],
                }
            ]
        }
        client.post("/otlp/v1/traces", json=payload, headers=auth_headers)
        row = db_session.get(ProductionTraceRow, "ptrace_trace_capture_1")
        assert row is not None
        assert row.data["input_ref"] is not None
        assert row.data["output_ref"] is not None
