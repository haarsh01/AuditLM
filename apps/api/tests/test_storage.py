"""``ArtifactStore`` (ADR 0003/0013): content-addressed put/get round-trip, both backends. The S3
backend is exercised via ``moto`` (a fake AWS), never a real bucket."""

from __future__ import annotations

from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from auditlm_api.storage import LocalFilesystemStore, S3Store
from auditlm_core.schemas.artifact import ArtifactRef

LARGE_PAYLOAD = b"x" * (2 * 1024 * 1024)  # 2MB — exercises the "large payload" path


def test_local_store_round_trips_by_hash(tmp_path: Path) -> None:
    store = LocalFilesystemStore(tmp_path)
    ref = store.put(b"hello world", content_type="text/plain")
    assert ref.sha256
    assert ref.size == 11
    assert ref.uri.startswith("file://")

    assert store.get(ref) == b"hello world"


def test_local_store_deduplicates_identical_content(tmp_path: Path) -> None:
    store = LocalFilesystemStore(tmp_path)
    ref1 = store.put(b"same content", content_type="text/plain")
    ref2 = store.put(b"same content", content_type="text/plain")
    assert ref1.sha256 == ref2.sha256
    assert ref1.uri == ref2.uri


def test_local_store_round_trips_a_large_payload(tmp_path: Path) -> None:
    store = LocalFilesystemStore(tmp_path)
    ref = store.put(LARGE_PAYLOAD, content_type="application/octet-stream")
    assert ref.size == len(LARGE_PAYLOAD)
    assert store.get(ref) == LARGE_PAYLOAD


def test_local_store_detects_tampering(tmp_path: Path) -> None:
    store = LocalFilesystemStore(tmp_path)
    ref = store.put(b"original", content_type="text/plain")
    Path(ref.uri.removeprefix("file://")).write_bytes(b"tampered")
    with pytest.raises(ValueError, match="hash mismatch"):
        store.get(ref)


def test_local_store_rejects_a_ref_it_does_not_own(tmp_path: Path) -> None:
    store = LocalFilesystemStore(tmp_path)
    ref = ArtifactRef(
        uri="s3://some-bucket/abc",
        content_type="text/plain",
        sha256="abc",
        size=1,
        encrypted=False,
        redacted=False,
        retention_class="default",
        access_classification="internal",
    )
    with pytest.raises(ValueError, match="cannot resolve"):
        store.get(ref)


@mock_aws
def test_s3_store_round_trips_by_hash() -> None:
    boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="auditlm-artifacts-test")
    store = S3Store(bucket="auditlm-artifacts-test", endpoint_url=None, region="us-east-1")

    ref = store.put(b"hello s3", content_type="text/plain")
    assert ref.uri == f"s3://auditlm-artifacts-test/{ref.sha256}"
    assert store.get(ref) == b"hello s3"


@mock_aws
def test_s3_store_round_trips_a_large_payload() -> None:
    boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="auditlm-artifacts-test")
    store = S3Store(bucket="auditlm-artifacts-test", endpoint_url=None, region="us-east-1")

    ref = store.put(LARGE_PAYLOAD, content_type="application/octet-stream")
    assert store.get(ref) == LARGE_PAYLOAD


@mock_aws
def test_s3_store_detects_tampering() -> None:
    boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="auditlm-artifacts-test")
    store = S3Store(bucket="auditlm-artifacts-test", endpoint_url=None, region="us-east-1")
    ref = store.put(b"original", content_type="text/plain")

    store._client.put_object(Bucket="auditlm-artifacts-test", Key=ref.sha256, Body=b"tampered")
    with pytest.raises(ValueError, match="hash mismatch"):
        store.get(ref)
