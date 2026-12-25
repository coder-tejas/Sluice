"""Artifact storage backends.

The control plane never deserializes model content. It only stages, verifies,
and serves presigned access to opaque bytes.
"""

import asyncio
import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import boto3
from botocore.config import Config

CHUNK_SIZE = 1024 * 1024


class ArtifactStoreError(Exception):
    pass


class ArtifactNotFoundError(ArtifactStoreError):
    pass


class ArtifactVerificationError(ArtifactStoreError):
    pass


@dataclass(frozen=True)
class PartUpload:
    part_number: int
    url: str


@dataclass(frozen=True)
class MultipartSession:
    upload_id: str
    parts: tuple[PartUpload, ...]


class ArtifactStore(Protocol):
    async def presign_put(self, key: str, expires_in: int) -> str: ...

    async def create_multipart(
        self, key: str, part_size: int, part_count: int, expires_in: int
    ) -> MultipartSession: ...

    async def complete_multipart(
        self, key: str, upload_id: str, parts: list[tuple[int, str]]
    ) -> None: ...

    async def abort_multipart(self, key: str, upload_id: str) -> None: ...

    async def presign_get(
        self, key: str, expires_in: int, filename: str | None = None
    ) -> str: ...

    async def presign_worker_get(
        self, key: str, expires_in: int, filename: str | None = None
    ) -> str: ...

    async def verify(
        self, key: str, expected_size: int, expected_sha256: str
    ) -> None: ...

    async def delete(self, key: str) -> None: ...

    async def exists(self, key: str) -> bool: ...

    async def aclose(self) -> None: ...


def _hash_size_matches(
    *, actual_size: int, actual_sha256: str, expected_size: int, expected_sha256: str
) -> None:
    if actual_size != expected_size:
        raise ArtifactVerificationError(
            f"artifact size mismatch: expected {expected_size}, got {actual_size}"
        )
    normalized = expected_sha256.lower()
    normalized = normalized.removeprefix("sha256:")
    if actual_sha256 != normalized:
        raise ArtifactVerificationError("artifact SHA-256 mismatch")


class LocalArtifactStore:
    """Deterministic filesystem backend for tests and offline development."""

    name = "local"

    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        candidate = (self.root / key).resolve()
        if self.root not in candidate.parents and candidate != self.root:
            raise ArtifactStoreError("object key escapes the artifact root")
        return candidate

    async def presign_put(self, key: str, expires_in: int) -> str:
        return f"file://{self._path(key)}"

    async def create_multipart(
        self, key: str, part_size: int, part_count: int, expires_in: int
    ) -> MultipartSession:
        raise ArtifactStoreError("local backend does not support multipart uploads")

    async def complete_multipart(
        self, key: str, upload_id: str, parts: list[tuple[int, str]]
    ) -> None:
        raise ArtifactStoreError("local backend does not support multipart uploads")

    async def abort_multipart(self, key: str, upload_id: str) -> None:
        return None

    async def presign_get(
        self, key: str, expires_in: int, filename: str | None = None
    ) -> str:
        if not await self.exists(key):
            raise ArtifactNotFoundError(key)
        return f"file://{self._path(key)}"

    async def presign_worker_get(
        self, key: str, expires_in: int, filename: str | None = None
    ) -> str:
        return await self.presign_get(key, expires_in, filename)

    async def verify(self, key: str, expected_size: int, expected_sha256: str) -> None:
        def _verify():
            path = self._path(key)
            digest = hashlib.sha256()
            size = 0
            try:
                with path.open("rb") as handle:
                    while chunk := handle.read(CHUNK_SIZE):
                        size += len(chunk)
                        digest.update(chunk)
            except FileNotFoundError as exc:
                raise ArtifactNotFoundError(key) from exc
            _hash_size_matches(
                actual_size=size,
                actual_sha256=digest.hexdigest(),
                expected_size=expected_size,
                expected_sha256=expected_sha256,
            )

        await asyncio.to_thread(_verify)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(lambda: self._path(key).unlink(missing_ok=True))

    async def exists(self, key: str) -> bool:
        return await asyncio.to_thread(self._path(key).is_file)

    async def aclose(self) -> None:
        return None


class S3ArtifactStore:
    """AWS S3 and S3-compatible storage (MinIO).

    Two clients are used: a private endpoint for server-side verification and a
    public endpoint for presigned URLs. This prevents Docker-internal hostnames
    from leaking into browser- or client-facing URLs.
    """

    name = "s3"

    def __init__(
        self,
        *,
        bucket: str,
        endpoint_url: str | None,
        public_endpoint_url: str | None,
        region: str,
        access_key: str | None,
        secret_key: str | None,
    ):
        common = {
            "region_name": region,
            "aws_access_key_id": access_key,
            "aws_secret_access_key": secret_key,
            "config": Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                connect_timeout=5,
                read_timeout=60,
                retries={"max_attempts": 3},
            ),
        }
        self.bucket = bucket
        self.client = boto3.client("s3", endpoint_url=endpoint_url, **common)
        self.public_client = boto3.client(
            "s3",
            endpoint_url=public_endpoint_url or endpoint_url,
            **common,
        )

    async def presign_put(self, key: str, expires_in: int) -> str:
        return await asyncio.to_thread(
            self.public_client.generate_presigned_url,
            "put_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=expires_in,
        )

    async def create_multipart(
        self, key: str, part_size: int, part_count: int, expires_in: int
    ) -> MultipartSession:
        def _create():
            response = self.client.create_multipart_upload(Bucket=self.bucket, Key=key)
            upload_id = response["UploadId"]
            parts = tuple(
                PartUpload(
                    part_number=number,
                    url=self.public_client.generate_presigned_url(
                        "upload_part",
                        Params={
                            "Bucket": self.bucket,
                            "Key": key,
                            "UploadId": upload_id,
                            "PartNumber": number,
                        },
                        ExpiresIn=expires_in,
                    ),
                )
                for number in range(1, part_count + 1)
            )
            return MultipartSession(upload_id=upload_id, parts=parts)

        return await asyncio.to_thread(_create)

    async def complete_multipart(
        self, key: str, upload_id: str, parts: list[tuple[int, str]]
    ) -> None:
        await asyncio.to_thread(
            self.client.complete_multipart_upload,
            Bucket=self.bucket,
            Key=key,
            UploadId=upload_id,
            MultipartUpload={
                "Parts": [
                    {"PartNumber": number, "ETag": etag} for number, etag in parts
                ]
            },
        )

    async def abort_multipart(self, key: str, upload_id: str) -> None:
        await asyncio.to_thread(
            self.client.abort_multipart_upload,
            Bucket=self.bucket,
            Key=key,
            UploadId=upload_id,
        )

    async def presign_get(
        self, key: str, expires_in: int, filename: str | None = None
    ) -> str:
        params = {"Bucket": self.bucket, "Key": key}
        if filename:
            params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
        return await asyncio.to_thread(
            self.public_client.generate_presigned_url,
            "get_object",
            Params=params,
            ExpiresIn=expires_in,
        )

    async def presign_worker_get(
        self, key: str, expires_in: int, filename: str | None = None
    ) -> str:
        params = {"Bucket": self.bucket, "Key": key}
        if filename:
            params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
        return await asyncio.to_thread(
            self.client.generate_presigned_url,
            "get_object",
            Params=params,
            ExpiresIn=expires_in,
        )

    async def verify(self, key: str, expected_size: int, expected_sha256: str) -> None:
        def _verify():
            try:
                head = self.client.head_object(Bucket=self.bucket, Key=key)
            except self.client.exceptions.NoSuchKey as exc:
                raise ArtifactNotFoundError(key) from exc
            size = head["ContentLength"]
            if size != expected_size:
                raise ArtifactVerificationError(
                    f"artifact size mismatch: expected {expected_size}, got {size}"
                )
            body = self.client.get_object(Bucket=self.bucket, Key=key)["Body"]
            digest = hashlib.sha256()
            actual = 0
            for chunk in body.iter_chunks(chunk_size=CHUNK_SIZE):
                actual += len(chunk)
                digest.update(chunk)
            _hash_size_matches(
                actual_size=actual,
                actual_sha256=digest.hexdigest(),
                expected_size=expected_size,
                expected_sha256=expected_sha256,
            )

        await asyncio.to_thread(_verify)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self.client.delete_object, Bucket=self.bucket, Key=key)

    async def exists(self, key: str) -> bool:
        def _exists():
            try:
                self.client.head_object(Bucket=self.bucket, Key=key)
                return True
            except self.client.exceptions.ClientError:
                return False

        return await asyncio.to_thread(_exists)

    async def aclose(self) -> None:
        return None


def build_artifact_store(settings) -> ArtifactStore:
    if settings.artifact_backend == "s3":
        return S3ArtifactStore(
            bucket=settings.artifact_bucket,
            endpoint_url=settings.artifact_s3_endpoint,
            public_endpoint_url=settings.artifact_s3_public_endpoint,
            region=settings.artifact_s3_region,
            access_key=settings.artifact_s3_access_key,
            secret_key=settings.artifact_s3_secret_key,
        )
    if settings.artifact_backend == "local":
        return LocalArtifactStore(settings.artifact_local_path)
    raise ValueError(f"unknown artifact backend: {settings.artifact_backend}")


def safe_object_path(path: str) -> str:
    """Validate a manifest path without allowing traversal or absolute paths."""
    if not path or len(path) > 512:
        raise ValueError("artifact file path must be 1-512 characters")
    if path.startswith("/") or "\\" in path or "\x00" in path:
        raise ValueError("artifact file path must be relative")
    parts = path.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("artifact file path must not contain traversal segments")
    if any(len(part) > 128 for part in parts):
        raise ValueError("artifact file path segment is too long")
    return path


def object_key_for(prefix: str, path: str) -> str:
    return f"{prefix}{safe_object_path(path)}"


def file_extension(path: str) -> str:
    return os.path.splitext(path)[1].lower()
