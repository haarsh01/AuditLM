"""SSRF/allowlist protection (ADR 0013 §7 — the headline risk of server-side execution). Uses IP
literals throughout so nothing here depends on real DNS/network access."""

from __future__ import annotations

import pytest

from auditlm_api.ssrf import SsrfValidationError, validate_target_url


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest/meta-data/",  # cloud metadata endpoint
        "http://169.254.169.254",
        "http://127.0.0.1:8000",
        "http://127.0.0.1",
        "http://localhost",
        "http://10.0.0.5",
        "http://172.16.0.1",
        "http://192.168.1.1",
        "http://0.0.0.0",
        "http://[::1]",
        "http://[fc00::1]",
        "http://[fe80::1]",
        "http://224.0.0.1",  # multicast
        "ftp://8.8.8.8",  # disallowed scheme
        "not-a-url",
        "http://metadata.google.internal",
    ],
)
def test_blocks_private_link_local_and_disallowed_targets(url: str) -> None:
    with pytest.raises(SsrfValidationError):
        validate_target_url(url)


@pytest.mark.parametrize("url", ["http://8.8.8.8/answer", "https://1.1.1.1:443/answer"])
def test_allows_public_ip_targets(url: str) -> None:
    validate_target_url(url)  # must not raise


def test_rejects_url_with_no_hostname() -> None:
    with pytest.raises(SsrfValidationError):
        validate_target_url("http:///no-host")


def test_rejects_unresolvable_hostname() -> None:
    with pytest.raises(SsrfValidationError):
        validate_target_url("http://this-host-does-not-exist.invalid.")
