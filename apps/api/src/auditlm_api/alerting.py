"""SSRF-guarded alert webhook (§5f) — POSTs a ``HealthSignal`` breach summary to an
operator-configured sink (Slack incoming webhook, or any generic JSON webhook). Unset
``AUDITLM_API_ALERT_WEBHOOK_URL`` means alerting is a no-op — never a silent default target.
Reuses ``ssrf.py``'s validator, the same allowlist every other service-mode-controlled outbound
request already goes through (ADR 0013 §7) — an alert sink URL is operator-configured, but the
same defense-in-depth applies (a misconfigured or compromised config value should not turn into an
SSRF primitive).
"""

from __future__ import annotations

import logging

import httpx

from auditlm_api.settings import get_settings
from auditlm_api.ssrf import SsrfValidationError, validate_target_url
from auditlm_core.schemas.monitoring import HealthSignal, HealthStatus

logger = logging.getLogger(__name__)

_ALERT_STATUSES = frozenset({HealthStatus.DEGRADING, HealthStatus.ROLLBACK_RECOMMENDED})


def should_alert(signal: HealthSignal) -> bool:
    return signal.status in _ALERT_STATUSES


def send_alert(signal: HealthSignal) -> bool:
    """Best-effort — never raises (a broken alert sink must not break the monitor cycle). Returns
    whether an alert was actually sent: ``False`` when no webhook is configured, the URL fails
    SSRF validation, or the request itself fails."""
    settings = get_settings()
    if not settings.alert_webhook_url:
        return False
    try:
        validate_target_url(settings.alert_webhook_url)
    except SsrfValidationError:
        logger.exception("alert webhook URL failed SSRF validation")
        return False

    payload = {
        "text": (
            f"AuditLM health signal: {signal.status.value} (project={signal.project_id}, "
            f"window {signal.window_start.isoformat()} - {signal.window_end.isoformat()})"
        ),
        "reasons": signal.reasons,
        "signal_id": signal.id,
    }
    try:
        httpx.post(settings.alert_webhook_url, json=payload, timeout=10.0)
    except httpx.HTTPError:
        logger.exception("alert webhook delivery failed")
        return False
    return True


__all__ = ["should_alert", "send_alert"]
