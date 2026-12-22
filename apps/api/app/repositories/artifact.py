from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.artifact import Artifact, ArtifactUpload
from app.models.model_version import ModelVersion


class ArtifactRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def lock_storage_quota(self) -> None:
        """Serialize quota reservations across concurrent upload sessions."""
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext('sluice_artifact_quota'))")
        )

    async def lock_upload(self, upload_id: str) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": f"artifact-upload:{upload_id}"},
        )

    async def reserved_bytes(self) -> int:
        result = await self.session.execute(
            select(func.coalesce(func.sum(Artifact.size_bytes), 0)).where(
                Artifact.status.in_(("pending", "uploading", "verifying", "ready"))
            )
        )
        return int(result.scalar_one())

    async def active_uploads(self) -> int:
        result = await self.session.execute(
            select(func.count(ArtifactUpload.id)).where(
                ArtifactUpload.status == "active",
                ArtifactUpload.expires_at > datetime.now(UTC),
            )
        )
        return int(result.scalar_one())

    async def create(
        self,
        *,
        name: str,
        kind: str,
        artifact_format: str,
        size_bytes: int,
        sha256: str | None,
        object_prefix: str,
        backend: str,
        manifest: list[dict],
    ) -> Artifact:
        entry = Artifact(
            name=name,
            kind=kind,
            artifact_format=artifact_format,
            status="pending",
            size_bytes=size_bytes,
            sha256=sha256,
            object_prefix=object_prefix,
            backend=backend,
            manifest=manifest,
        )
        self.session.add(entry)
        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def create_upload(
        self,
        *,
        upload_id: str,
        artifact_id: int,
        expires_at: datetime,
        storage_upload_id: str | None,
        parts: list[dict],
    ) -> ArtifactUpload:
        entry = ArtifactUpload(
            id=upload_id,
            artifact_id=artifact_id,
            status="active",
            expires_at=expires_at,
            storage_upload_id=storage_upload_id,
            parts=parts,
        )
        self.session.add(entry)
        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def get(self, artifact_id: int) -> Artifact | None:
        return await self.session.get(Artifact, artifact_id)

    async def get_upload(self, upload_id: str) -> ArtifactUpload | None:
        return await self.session.get(ArtifactUpload, upload_id)

    async def get_upload_for_update(self, upload_id: str) -> ArtifactUpload | None:
        result = await self.session.execute(
            select(ArtifactUpload)
            .where(ArtifactUpload.id == upload_id)
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def list(
        self,
        limit: int,
        offset: int,
        *,
        status: str | None = None,
        kind: str | None = None,
        artifact_format: str | None = None,
    ) -> list[Artifact]:
        query = select(Artifact)
        if status:
            query = query.where(Artifact.status == status)
        if kind:
            query = query.where(Artifact.kind == kind)
        if artifact_format:
            query = query.where(Artifact.artifact_format == artifact_format)
        result = await self.session.execute(
            query.order_by(Artifact.id).limit(limit).offset(offset)
        )
        return list(result.scalars().all())

    async def save(self, entry) -> None:
        await self.session.commit()
        await self.session.refresh(entry)

    async def delete(self, entry: Artifact) -> None:
        await self.session.delete(entry)
        await self.session.commit()

    async def referenced_versions(self, artifact_id: int) -> int:
        result = await self.session.execute(
            select(func.count(ModelVersion.id)).where(
                ModelVersion.artifact_id == artifact_id
            )
        )
        return int(result.scalar_one())

    async def expired_uploads(self) -> list[ArtifactUpload]:
        result = await self.session.execute(
            select(ArtifactUpload).where(
                ArtifactUpload.status == "active",
                ArtifactUpload.expires_at <= datetime.now(UTC),
            )
        )
        return list(result.scalars().all())
