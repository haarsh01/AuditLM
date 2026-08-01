"""``ArtifactStore`` (ADR 0003/0013): content-addressed object storage. PostgreSQL keeps the
``ArtifactRef``; this module keeps the bytes — the exact split ADR 0003 specified in Phase 0,
finally implemented once Phase 6C needs somewhere for large/captured content to live.
"""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from auditlm_api.settings import get_settings
from auditlm_core.schemas.artifact import ArtifactRef


class ArtifactStore(Protocol):
    def put(self, content: bytes, *, content_type: str, redacted: bool = False) -> ArtifactRef: ...
    def get(self, ref: ArtifactRef) -> bytes: ...


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _verify_hash(content: bytes, ref: ArtifactRef) -> None:
    if _sha256(content) != ref.sha256:
        raise ValueError(
            f"content hash mismatch for {ref.uri!r} — possible tampering or corruption"
        )


class LocalFilesystemStore:
    """Dev/test default — content-addressed files under a local directory. No credentials, no
    network; every ``ArtifactRef`` this issues resolves only against this same store."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def put(self, content: bytes, *, content_type: str, redacted: bool = False) -> ArtifactRef:
        digest = _sha256(content)
        path = self.root / digest
        if not path.exists():
            path.write_bytes(content)
        return ArtifactRef(
            uri=f"file://{path}",
            content_type=content_type,
            sha256=digest,
            size=len(content),
            encrypted=False,
            redacted=redacted,
            retention_class="default",
            access_classification="internal",
        )

    def get(self, ref: ArtifactRef) -> bytes:
        if not ref.uri.startswith("file://"):
            raise ValueError(f"LocalFilesystemStore cannot resolve {ref.uri!r}")
        content = Path(ref.uri.removeprefix("file://")).read_bytes()
        _verify_hash(content, ref)
        return content


class S3Store:
    """S3-compatible backend — real AWS S3 or MinIO (via ``endpoint_url``). The bucket is expected
    to already exist and be private; this class never makes an object public and never generates a
    public URL — ``ArtifactRef.uri`` is an ``s3://`` locator the service itself resolves, not
    something handed to a browser."""

    def __init__(self, *, bucket: str, endpoint_url: str | None, region: str | None) -> None:
        import boto3

        self.bucket = bucket
        self._client = boto3.client("s3", endpoint_url=endpoint_url, region_name=region)

    def put(self, content: bytes, *, content_type: str, redacted: bool = False) -> ArtifactRef:
        digest = _sha256(content)
        self._client.put_object(
            Bucket=self.bucket, Key=digest, Body=content, ContentType=content_type
        )
        return ArtifactRef(
            uri=f"s3://{self.bucket}/{digest}",
            content_type=content_type,
            sha256=digest,
            size=len(content),
            encrypted=False,
            redacted=redacted,
            retention_class="default",
            access_classification="internal",
        )

    def get(self, ref: ArtifactRef) -> bytes:
        if not ref.uri.startswith("s3://"):
            raise ValueError(f"S3Store cannot resolve {ref.uri!r}")
        _, _, rest = ref.uri.partition("s3://")
        bucket, _, key = rest.partition("/")
        content: bytes = self._client.get_object(Bucket=bucket, Key=key)["Body"].read()
        _verify_hash(content, ref)
        return content


@lru_cache(maxsize=1)
def get_artifact_store() -> ArtifactStore:
    settings = get_settings()
    if settings.storage_backend == "s3":
        return S3Store(
            bucket=settings.s3_bucket,
            endpoint_url=settings.s3_endpoint_url,
            region=settings.s3_region,
        )
    return LocalFilesystemStore(Path(settings.local_storage_path))


__all__ = ["ArtifactStore", "LocalFilesystemStore", "S3Store", "get_artifact_store"]
