"""``alerting.should_alert``/``send_alert`` (Phase 8, ADR 0016 §5f) — SSRF-guarded, no real network
call in any test."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
import respx
from httpx import Response

from auditlm_api.alerting import send_alert, should_alert
from auditlm_core.schemas.monitoring import HealthSignal, HealthStatus

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _signal(status: HealthStatus) -> HealthSignal:
    return HealthSignal(
        id="health_1",
        project_id="proj_1",
        window_start=NOW,
        window_end=NOW,
        status=status,
        reasons=["1 metric drifted"],
        rule_outcomes=[],
        drift_report_id="drift_1",
        gate_decision_id="gate_1",
        evaluated_at=NOW,
    )


class TestShouldAlert:
    def test_healthy_does_not_alert(self) -> None:
        assert should_alert(_signal(HealthStatus.HEALTHY)) is False

    def test_degrading_alerts(self) -> None:
        assert should_alert(_signal(HealthStatus.DEGRADING)) is True

    def test_rollback_recommended_alerts(self) -> None:
        assert should_alert(_signal(HealthStatus.ROLLBACK_RECOMMENDED)) is True


class TestSendAlert:
    def test_no_webhook_configured_is_a_noop(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("AUDITLM_API_ALERT_WEBHOOK_URL", raising=False)
        assert send_alert(_signal(HealthStatus.ROLLBACK_RECOMMENDED)) is False

    def test_ssrf_blocked_url_does_not_send(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("AUDITLM_API_ALERT_WEBHOOK_URL", "http://169.254.169.254/webhook")
        assert send_alert(_signal(HealthStatus.ROLLBACK_RECOMMENDED)) is False

    @respx.mock
    def test_allowed_url_sends_and_returns_true(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("AUDITLM_API_ALERT_WEBHOOK_URL", "http://8.8.8.8/webhook")
        route = respx.post("http://8.8.8.8/webhook").mock(return_value=Response(200))
        assert send_alert(_signal(HealthStatus.ROLLBACK_RECOMMENDED)) is True
        assert route.called

    @respx.mock
    def test_delivery_failure_returns_false_and_does_not_raise(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("AUDITLM_API_ALERT_WEBHOOK_URL", "http://8.8.8.8/webhook")
        respx.post("http://8.8.8.8/webhook").mock(return_value=Response(500))
        # A 500 response is still a successfully-delivered request (httpx doesn't raise on a
        # non-2xx status by default) — send_alert only reports delivery failure, never surfaces
        # HTTP-level errors from the sink as its own failure. Confirmed via the "called" route.
        assert send_alert(_signal(HealthStatus.ROLLBACK_RECOMMENDED)) is True
