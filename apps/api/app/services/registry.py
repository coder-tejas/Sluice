"""Application logic for the model registry.

Owns slug derivation, validation and conflict mapping. The API layer deals in
schemas and domain errors, never in SQLAlchemy objects.
"""

import re

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.artifact import Artifact
from app.models.model import Model
from app.models.model_version import ModelVersion
from app.repositories.deployment import DeploymentRepository
from app.repositories.model import ModelRepository, ModelVersionRepository
from app.schemas.model import (
    ModelCreate,
    ModelRead,
    ModelUpdate,
    ModelVersionCreate,
    ModelVersionRead,
    derive_task,
)
from app.services.artifacts import derive_artifact_format

MODEL_TYPES = frozenset(
    {
        "llm",
        "slm",
        "embedding",
        "reranking",
        "vision",
        "object_detection",
        "segmentation",
        "image_generation",
        "audio_generation",
        "speech_recognition",
        "text_to_speech",
        "multimodal",
        "time_series",
        "classification",
        "regression",
        "recommendation",
        "traditional_ml",
        "custom",
    }
)
RUNTIMES = frozenset({"sklearn", "vllm"})
MAX_SLUG_LENGTH = 128
_UNSAFE_SLUG = re.compile(r"[^a-z0-9]+")


class ModelNotFoundError(Exception):
    def __init__(self, slug: str):
        super().__init__(f"model not found: {slug}")
        self.slug = slug


class VersionNotFoundError(Exception):
    def __init__(self, slug: str, version: str):
        super().__init__(f"model version not found: {slug}@{version}")
        self.slug = slug
        self.version = version


class DuplicateModelError(Exception):
    def __init__(self, slug: str):
        super().__init__(f"model already exists: {slug}")
        self.slug = slug


class ModelInUseError(Exception):
    def __init__(self, slug: str):
        super().__init__(f"model has deployments and cannot be deleted: {slug}")
        self.slug = slug


class VersionInUseError(Exception):
    def __init__(self, slug: str, version: str):
        super().__init__(
            f"model version has deployments and cannot be deleted: {slug}@{version}"
        )
        self.slug = slug
        self.version = version


class DuplicateVersionError(Exception):
    def __init__(self, slug: str, version: str):
        super().__init__(f"model version already exists: {slug}@{version}")
        self.slug = slug
        self.version = version


def slugify(name: str) -> str:
    slug = _UNSAFE_SLUG.sub("-", name.strip().lower()).strip("-")
    return slug[:MAX_SLUG_LENGTH].strip("-")


class RegistryService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.models = ModelRepository(session)
        self.versions = ModelVersionRepository(session)
        self.deployments = DeploymentRepository(session)

    @staticmethod
    def _validate_model(name: str, model_type: str, slug: str | None = None) -> None:
        if not name or not name.strip():
            raise ValueError("name must not be blank")
        if model_type not in MODEL_TYPES:
            raise ValueError(
                f"model_type must be one of: {', '.join(sorted(MODEL_TYPES))}"
            )
        if slug is not None and not slug:
            raise ValueError("slug must not be blank")

    @staticmethod
    def _validate_version(version: str, runtime: str, artifact_uri: str) -> None:
        if not version or not version.strip():
            raise ValueError("version must not be blank")
        if runtime not in RUNTIMES:
            raise ValueError(f"runtime must be one of: {', '.join(sorted(RUNTIMES))}")
        if not artifact_uri or not artifact_uri.strip():
            raise ValueError("artifact_uri must not be blank")

    async def create_model(self, data: ModelCreate) -> ModelRead:
        self._validate_model(data.name, data.model_type, data.slug)
        slug = data.slug or slugify(data.name)
        if not slug:
            raise ValueError("name must contain at least one alphanumeric character")
        task = data.task or derive_task(data.model_type)
        try:
            entry = await self.models.create(
                name=data.name.strip(),
                slug=slug,
                description=data.description,
                model_type=data.model_type,
                task=task,
                metadata=data.metadata,
            )
        except IntegrityError:
            await self.session.rollback()
            raise DuplicateModelError(slug)
        return ModelRead.model_validate(entry)

    async def list_models(self, limit: int = 100, offset: int = 0) -> list[ModelRead]:
        return [
            ModelRead.model_validate(entry)
            for entry in await self.models.list(limit, offset)
        ]

    async def _get_model(self, slug: str) -> Model:
        entry = await self.models.get_by_slug(slug)
        if entry is None:
            raise ModelNotFoundError(slug)
        return entry

    async def get_model(self, slug: str) -> ModelRead:
        return ModelRead.model_validate(await self._get_model(slug))

    async def update_model(self, slug: str, data: ModelUpdate) -> ModelRead:
        entry = await self._get_model(slug)
        changes = data.model_dump(exclude_unset=True)
        name = changes.get("name", entry.name)
        description = changes.get("description", entry.description)
        self._validate_model(name, entry.model_type)
        entry = await self.models.update(entry, name.strip(), description)
        return ModelRead.model_validate(entry)

    async def delete_model(self, slug: str) -> None:
        entry = await self._get_model(slug)
        if await self.deployments.exists_for_model(entry.id):
            raise ModelInUseError(slug)
        try:
            await self.models.delete(entry)
        except IntegrityError:
            # The database RESTRICT constraint won a race against the check;
            # the transaction is still atomic and the model survives.
            await self.session.rollback()
            raise ModelInUseError(slug)

    async def create_version(
        self, slug: str, data: ModelVersionCreate
    ) -> ModelVersionRead:
        model = await self._get_model(slug)
        artifact_id = data.artifact_id
        if artifact_id is not None:
            artifact = await self.session.get(Artifact, artifact_id)
            if artifact is None:
                raise ValueError(f"artifact not found: {artifact_id}")
            if artifact.status != "ready":
                raise ValueError(
                    f"artifact {artifact_id} is {artifact.status}, not ready"
                )
            if (
                data.artifact_format is not None
                and data.artifact_format != artifact.artifact_format
            ):
                raise ValueError("artifact_format does not match the artifact")
            if (
                data.artifact_checksum is not None
                and data.artifact_checksum != artifact.sha256
            ):
                raise ValueError("artifact_checksum does not match the artifact")
            if (
                data.artifact_size_bytes is not None
                and data.artifact_size_bytes != artifact.size_bytes
            ):
                raise ValueError("artifact_size_bytes does not match the artifact")
            artifact_uri = f"artifact://{artifact.id}"
            artifact_format = artifact.artifact_format
            artifact_checksum = artifact.sha256
            artifact_size_bytes = artifact.size_bytes
        else:
            self._validate_version(data.version, data.runtime, data.artifact_uri)
            artifact_uri = data.artifact_uri.strip()
            artifact_format = data.artifact_format or derive_artifact_format(
                artifact_uri
            )
            artifact_checksum = data.artifact_checksum
            artifact_size_bytes = data.artifact_size_bytes
        try:
            entry = await self.versions.create(
                model_id=model.id,
                version=data.version,
                runtime=data.runtime,
                artifact_uri=artifact_uri,
                artifact_format=artifact_format,
                artifact_checksum=artifact_checksum,
                artifact_size_bytes=artifact_size_bytes,
                artifact_id=artifact_id,
                runtime_config=data.runtime_config,
                metadata=data.metadata,
            )
        except IntegrityError:
            await self.session.rollback()
            raise DuplicateVersionError(slug, data.version)
        return ModelVersionRead.model_validate(entry)

    async def list_versions(
        self, slug: str, limit: int = 100, offset: int = 0
    ) -> list[ModelVersionRead]:
        model = await self._get_model(slug)
        return [
            ModelVersionRead.model_validate(entry)
            for entry in await self.versions.list_for_model(model.id, limit, offset)
        ]

    async def _get_version(self, slug: str, version: str) -> ModelVersion:
        model = await self._get_model(slug)
        entry = await self.versions.get(model.id, version)
        if entry is None:
            raise VersionNotFoundError(slug, version)
        return entry

    async def get_version(self, slug: str, version: str) -> ModelVersionRead:
        return ModelVersionRead.model_validate(await self._get_version(slug, version))

    async def delete_version(self, slug: str, version: str) -> None:
        entry = await self._get_version(slug, version)
        if await self.deployments.exists_for_version(entry.id):
            raise VersionInUseError(slug, version)
        try:
            await self.versions.delete(entry)
        except IntegrityError:
            await self.session.rollback()
            raise VersionInUseError(slug, version)
