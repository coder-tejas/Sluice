"""Artifact upload sessions, verification, and immutable storage metadata."""

import asyncio
import math
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.artifact import Artifact
from app.repositories.artifact import ArtifactRepository
from app.schemas.artifact import (
    ArtifactDownload,
    ArtifactRead,
    ArtifactUploadCreate,
    ArtifactUploadFileRead,
    ArtifactUploadRead,
)
from app.services.artifact_store import (
    ArtifactStore,
    ArtifactStoreError,
    ArtifactVerificationError,
    object_key_for,
    safe_object_path,
)

logger = structlog.get_logger("sluice.artifacts")


class ArtifactNotFoundError(Exception):
    def __init__(self, artifact_id: int | str):
        super().__init__(f"artifact not found: {artifact_id}")
        self.artifact_id = artifact_id


class ArtifactConflictError(Exception):
    pass


class ArtifactExpiredError(Exception):
    pass


class ArtifactQuotaError(Exception):
    pass


class ArtifactNotReadyError(Exception):
    pass


class ArtifactTooLargeError(Exception):
    pass


def _normalize_sha256(value: str) -> str:
    value = value.lower()
    return value if value.startswith("sha256:") else f"sha256:{value}"


def _file_records(
    body: ArtifactUploadCreate,
) -> tuple[str, list[dict]]:
    if body.files is None:
        if body.size_bytes is None or body.sha256 is None:
            raise ValueError("single-file uploads require size_bytes and sha256")
        path = safe_object_path(PurePosixPath(body.name).name)
        return "single", [
            {
                "path": path,
                "size_bytes": body.size_bytes,
                "sha256": _normalize_sha256(body.sha256),
            }
        ]

    if not body.files:
        raise ValueError("bundle uploads require at least one file")
    if body.size_bytes is not None or body.sha256 is not None:
        raise ValueError("bundle uploads derive size and checksum from their files")
    records: list[dict] = []
    seen: set[str] = set()
    for spec in body.files:
        path = safe_object_path(spec.path)
        if path in seen:
            raise ValueError(f"duplicate artifact file path: {path}")
        seen.add(path)
        records.append(
            {
                "path": path,
                "size_bytes": spec.size_bytes,
                "sha256": _normalize_sha256(spec.sha256),
            }
        )
    return "bundle", records


class ArtifactService:
    def __init__(
        self,
        session: AsyncSession,
        store: ArtifactStore,
        settings,
        metrics=None,
    ):
        self.session = session
        self.store = store
        self.settings = settings
        self.metrics = metrics
        self.repo = ArtifactRepository(session)
        self.verify_semaphore = asyncio.Semaphore(
            max(1, settings.artifact_verify_concurrency)
        )

    def _metric(self, name: str, labels: dict, value: int = 1) -> None:
        if self.metrics is None:
            return
        metric = getattr(self.metrics, name, None)
        if metric is None:
            return
        metric.labels(**labels).inc(value)

    async def create_upload(self, body: ArtifactUploadCreate) -> ArtifactUploadRead:
        kind, files = _file_records(body)
        total_size = sum(item["size_bytes"] for item in files)
        if total_size <= 0:
            raise ValueError("artifact size must be greater than zero")
        if total_size > self.settings.artifact_max_size_bytes:
            self._metric("artifact_quota_rejections", {"reason": "artifact_size"})
            raise ArtifactTooLargeError(
                f"artifact exceeds maximum size of "
                f"{self.settings.artifact_max_size_bytes} bytes"
            )
        if len(files) > 1024:
            raise ValueError("artifact bundles support at most 1024 files")
        if body.multipart and (kind != "single" or len(files) != 1):
            raise ValueError("multipart uploads support exactly one file")

        part_count = 1
        if body.multipart:
            part_count = math.ceil(total_size / self.settings.artifact_part_size_bytes)
            if part_count > self.settings.artifact_max_parts:
                raise ArtifactTooLargeError(
                    f"multipart upload exceeds {self.settings.artifact_max_parts} parts"
                )

        prefix = f"artifacts/{uuid.uuid4().hex}/"
        manifest = [
            {
                "path": item["path"],
                "size_bytes": item["size_bytes"],
                "sha256": item["sha256"],
                "object_key": object_key_for(prefix, item["path"]),
            }
            for item in files
        ]
        single_sha = manifest[0]["sha256"] if kind == "single" else None

        await self.repo.lock_storage_quota()
        if (
            await self.repo.active_uploads()
            >= self.settings.artifact_max_active_uploads
        ):
            raise ArtifactQuotaError("maximum active artifact uploads reached")
        reserved = await self.repo.reserved_bytes()
        if reserved + total_size > self.settings.artifact_storage_quota_bytes:
            raise ArtifactQuotaError("artifact storage quota exceeded")

        artifact = await self.repo.create(
            name=body.name,
            kind=kind,
            artifact_format=body.artifact_format,
            size_bytes=total_size,
            sha256=single_sha,
            object_prefix=prefix,
            backend=self.store.name,
            manifest=manifest,
        )
        upload_id = str(uuid.uuid4())
        expires_at = datetime.now(UTC) + timedelta(
            seconds=self.settings.artifact_upload_ttl_seconds
        )
        await self.repo.create_upload(
            upload_id=upload_id,
            artifact_id=artifact.id,
            expires_at=expires_at,
            storage_upload_id=None,
            parts=[],
        )

        try:
            read_files = await self._authorize_upload(
                artifact, upload_id, multipart=body.multipart, part_count=part_count
            )
        except Exception:
            artifact.status = "failed"
            artifact.failure_reason = "upload authorization failed"
            await self.repo.save(artifact)
            await self._abort_storage(artifact, None)
            raise

        artifact.status = "uploading"
        await self.repo.save(artifact)
        self._metric("artifact_upload_attempts", {"operation": "create"})
        logger.info(
            "artifact_upload_created",
            artifact_id=artifact.id,
            upload_id=upload_id,
            kind=kind,
            size_bytes=total_size,
        )
        return ArtifactUploadRead(
            upload_id=upload_id,
            artifact_id=artifact.id,
            status="active",
            expires_at=expires_at,
            files=read_files,
        )

    async def _authorize_upload(
        self, artifact: Artifact, upload_id: str, *, multipart: bool, part_count: int
    ) -> list[ArtifactUploadFileRead]:
        expires = self.settings.artifact_presign_ttl_seconds
        if multipart:
            entry = artifact.manifest[0]
            session = await self._storage_call(
                "create_multipart",
                lambda: self.store.create_multipart(
                    entry["object_key"],
                    self.settings.artifact_part_size_bytes,
                    part_count,
                    expires,
                ),
            )
            upload = await self.repo.get_upload(upload_id)
            upload.storage_upload_id = session.upload_id
            upload.parts = [{"part_number": part.part_number} for part in session.parts]
            await self.repo.save(upload)
            return [
                ArtifactUploadFileRead(
                    path=entry["path"],
                    size_bytes=entry["size_bytes"],
                    sha256=entry["sha256"],
                    upload_type="multipart",
                    parts=[
                        {
                            "part_number": part.part_number,
                            "url": part.url,
                        }
                        for part in session.parts
                    ],
                )
            ]

        authorized = []
        for entry in artifact.manifest:
            url = await self._storage_call(
                "presign_put",
                lambda entry=entry: self.store.presign_put(
                    entry["object_key"], expires
                ),
            )
            authorized.append(
                ArtifactUploadFileRead(
                    path=entry["path"],
                    size_bytes=entry["size_bytes"],
                    sha256=entry["sha256"],
                    upload_type="single",
                    url=url,
                )
            )
        return authorized

    async def complete_upload(
        self, upload_id: str, parts: list[dict] | None
    ) -> ArtifactRead:
        await self.repo.lock_upload(upload_id)
        upload = await self.repo.get_upload(upload_id)
        if upload is None:
            raise ArtifactNotFoundError(upload_id)
        artifact = await self.repo.get(upload.artifact_id)
        if artifact is None:
            raise ArtifactNotFoundError(upload.artifact_id)

        if artifact.status == "ready":
            return ArtifactRead.model_validate(artifact)
        if artifact.status == "verifying":
            raise ArtifactConflictError("artifact verification is already in progress")
        if upload.status != "active":
            raise ArtifactConflictError(f"upload is {upload.status}")
        if upload.expires_at <= datetime.now(UTC):
            upload.status = "expired"
            artifact.status = "failed"
            artifact.failure_reason = "upload session expired"
            await self.repo.save(artifact)
            await self.repo.save(upload)
            await self._abort_storage(artifact, upload)
            raise ArtifactExpiredError("upload session expired")

        if upload.storage_upload_id:
            provided = {
                int(part["part_number"]): str(part["etag"])
                for part in (parts or [])
                if "part_number" in part and "etag" in part
            }
            expected = [int(part["part_number"]) for part in upload.parts]
            if sorted(provided) != sorted(expected):
                raise ValueError("multipart completion requires every uploaded part")
            try:
                await self._storage_call(
                    "complete_multipart",
                    lambda: self.store.complete_multipart(
                        artifact.manifest[0]["object_key"],
                        upload.storage_upload_id,
                        sorted(provided.items()),
                    ),
                )
            except ArtifactStoreError as exc:
                artifact.status = "failed"
                artifact.failure_reason = f"multipart completion failed: {exc}"
                await self.repo.save(artifact)
                raise ArtifactStoreError(str(exc)) from exc

        artifact.status = "verifying"
        await self.repo.save(artifact)

        started = datetime.now(UTC)
        try:
            await self._verify_manifest(artifact)
        except (ArtifactVerificationError, ArtifactStoreError) as exc:
            artifact.status = "failed"
            artifact.failure_reason = str(exc)[:1000]
            upload.status = "aborted"
            upload.completed_at = datetime.now(UTC)
            await self.repo.save(artifact)
            await self.repo.save(upload)
            self._metric("artifact_upload_failures", {"reason": "verification"})
            logger.warning(
                "artifact_verification_failed",
                artifact_id=artifact.id,
                upload_id=upload_id,
                error=str(exc)[:300],
            )
            raise

        upload.status = "completed"
        upload.completed_at = datetime.now(UTC)
        artifact.status = "ready"
        artifact.failure_reason = None
        await self.repo.save(upload)
        await self.repo.save(artifact)
        self._metric("artifact_uploads_succeeded", {"operation": "complete"})
        self._metric(
            "artifact_bytes_uploaded",
            {"backend": artifact.backend},
            artifact.size_bytes,
        )
        duration = (datetime.now(UTC) - started).total_seconds()
        if self.metrics is not None:
            self.metrics.artifact_verification_duration.observe(duration)
        logger.info(
            "artifact_ready",
            artifact_id=artifact.id,
            upload_id=upload_id,
            size_bytes=artifact.size_bytes,
            duration_seconds=round(duration, 4),
        )
        return ArtifactRead.model_validate(artifact)

    async def _verify_manifest(self, artifact: Artifact) -> None:
        async def verify(entry: dict) -> None:
            async with self.verify_semaphore:
                await asyncio.wait_for(
                    self._storage_call(
                        "verify",
                        lambda: self.store.verify(
                            entry["object_key"],
                            entry["size_bytes"],
                            entry["sha256"],
                        ),
                    ),
                    timeout=self.settings.artifact_verify_timeout_seconds,
                )

        async with asyncio.timeout(self.settings.artifact_verify_timeout_seconds):
            await asyncio.gather(*(verify(entry) for entry in artifact.manifest))

    async def abort_upload(self, upload_id: str) -> None:
        upload = await self.repo.get_upload(upload_id)
        if upload is None:
            raise ArtifactNotFoundError(upload_id)
        if upload.status == "completed":
            raise ArtifactConflictError("completed uploads cannot be aborted")
        artifact = await self.repo.get(upload.artifact_id)
        if artifact is None:
            raise ArtifactNotFoundError(upload.artifact_id)
        upload.status = "aborted"
        artifact.status = "failed"
        artifact.failure_reason = "upload aborted"
        await self.repo.save(upload)
        await self.repo.save(artifact)
        await self._abort_storage(artifact, upload)
        self._metric("artifact_upload_failures", {"reason": "aborted"})

    async def _abort_storage(self, artifact: Artifact, upload) -> None:
        if upload is not None and upload.storage_upload_id:
            await self._safe(
                self.store.abort_multipart(
                    artifact.manifest[0]["object_key"], upload.storage_upload_id
                )
            )
        for entry in artifact.manifest:
            await self._safe(self.store.delete(entry["object_key"]))

    async def _storage_call(self, operation: str, factory):
        started = datetime.now(UTC)
        outcome = "success"
        try:
            return await factory()
        except Exception:
            outcome = "failure"
            raise
        finally:
            if self.metrics is not None:
                self.metrics.artifact_storage_operations.labels(
                    operation=operation, outcome=outcome
                ).inc()
                self.metrics.artifact_storage_duration.labels(
                    operation=operation
                ).observe((datetime.now(UTC) - started).total_seconds())

    async def _safe(self, awaitable) -> None:
        try:
            await awaitable
        except Exception:
            logger.warning("artifact_storage_cleanup_failed", exc_info=True)

    async def list(
        self,
        limit: int,
        offset: int,
        *,
        status: str | None = None,
        kind: str | None = None,
        artifact_format: str | None = None,
    ) -> list[ArtifactRead]:
        entries = await self.repo.list(
            limit, offset, status=status, kind=kind, artifact_format=artifact_format
        )
        return [ArtifactRead.model_validate(entry) for entry in entries]

    async def get(self, artifact_id: int) -> ArtifactRead:
        entry = await self.repo.get(artifact_id)
        if entry is None:
            raise ArtifactNotFoundError(artifact_id)
        return ArtifactRead.model_validate(entry)

    async def get_ready(self, artifact_id: int) -> Artifact:
        entry = await self.repo.get(artifact_id)
        if entry is None:
            raise ArtifactNotFoundError(artifact_id)
        if entry.status != "ready":
            raise ArtifactNotReadyError(
                f"artifact {artifact_id} is {entry.status}, not ready"
            )
        return entry

    async def download(self, artifact_id: int) -> ArtifactDownload:
        entry = await self.repo.get(artifact_id)
        if entry is None:
            raise ArtifactNotFoundError(artifact_id)
        if entry.status != "ready":
            raise ArtifactNotReadyError(f"artifact is {entry.status}, not ready")
        expires = self.settings.artifact_presign_ttl_seconds
        files = []
        for item in entry.manifest:
            url = await self._storage_call(
                "presign_get",
                lambda item=item: self.store.presign_get(
                    item["object_key"], expires, PurePosixPath(item["path"]).name
                ),
            )
            files.append({"path": item["path"], "url": url})
        return ArtifactDownload(artifact_id=entry.id, expires_in=expires, files=files)

    async def worker_download(self, artifact_id: int) -> ArtifactDownload:
        entry = await self.repo.get(artifact_id)
        if entry is None:
            raise ArtifactNotFoundError(artifact_id)
        if entry.status != "ready":
            raise ArtifactNotReadyError(f"artifact is {entry.status}, not ready")
        expires = self.settings.artifact_presign_ttl_seconds
        files = []
        for item in entry.manifest:
            url = await self._storage_call(
                "presign_worker_get",
                lambda item=item: self.store.presign_worker_get(
                    item["object_key"], expires, PurePosixPath(item["path"]).name
                ),
            )
            files.append(
                {
                    "path": item["path"],
                    "url": url,
                    "size_bytes": item["size_bytes"],
                    "sha256": item["sha256"],
                }
            )
        return ArtifactDownload(artifact_id=entry.id, expires_in=expires, files=files)

    async def delete(self, artifact_id: int) -> None:
        entry = await self.repo.get(artifact_id)
        if entry is None:
            raise ArtifactNotFoundError(artifact_id)
        if await self.repo.referenced_versions(artifact_id):
            raise ArtifactConflictError("artifact is referenced by a model version")
        entry.status = "deleting"
        await self.repo.save(entry)
        for item in entry.manifest:
            await self._storage_call(
                "delete", lambda key=item["object_key"]: self.store.delete(key)
            )
        await self.repo.delete(entry)
        self._metric("artifact_deleted", {"kind": entry.kind})

    async def cleanup_expired(self) -> int:
        expired = await self.repo.expired_uploads()
        for upload in expired:
            artifact = await self.repo.get(upload.artifact_id)
            if artifact is None:
                continue
            upload.status = "expired"
            if artifact.status != "ready":
                artifact.status = "failed"
                artifact.failure_reason = "upload session expired"
            await self.repo.save(upload)
            await self.repo.save(artifact)
            await self._abort_storage(artifact, upload)
            self._metric("artifact_upload_failures", {"reason": "expired"})
        return len(expired)

    async def recover_interrupted(self) -> int:
        """Fail artifacts left verifying by a previous control-plane process."""
        entries = await self.repo.list(1000, 0, status="verifying")
        for artifact in entries:
            artifact.status = "failed"
            artifact.failure_reason = "control plane restarted during verification"
        await self.session.commit()
        return len(entries)
