"""Registry service logic with mocked repositories: no PostgreSQL."""

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.model import Model
from app.models.model_version import ModelVersion
from app.schemas.model import ModelCreate, ModelUpdate, ModelVersionCreate
from app.services.registry import (
    DuplicateModelError,
    DuplicateVersionError,
    ModelNotFoundError,
    RegistryService,
    VersionNotFoundError,
    slugify,
)


def run(coro):
    return asyncio.run(coro)


def _model(**kwargs) -> Model:
    defaults = {
        "id": 1,
        "name": "Fraud Detector",
        "slug": "fraud-detector",
        "description": None,
        "model_type": "traditional_ml",
        "task": "tabular",
        "metadata_json": {},
        "created_at": datetime.now(UTC),
    }
    defaults.update(kwargs)
    return Model(**defaults)


def _version(**kwargs) -> ModelVersion:
    defaults = {
        "id": 1,
        "model_id": 1,
        "version": "1.0.0",
        "runtime": "sklearn",
        "artifact_uri": "s3://models/fraud/1.0.0/",
        "artifact_format": "unknown",
        "artifact_checksum": None,
        "artifact_size_bytes": None,
        "metadata_json": {},
        "runtime_config": {"n_estimators": 100},
        "created_at": datetime.now(UTC),
    }
    defaults.update(kwargs)
    return ModelVersion(**defaults)


def _service():
    session = AsyncMock()
    service = RegistryService(session)
    service.models = AsyncMock()
    service.versions = AsyncMock()
    return session, service


def test_slugify_flattens_unsafe_characters():
    assert slugify("Fraud Detector v2!") == "fraud-detector-v2"
    assert slugify("  --Already_Slug--  ") == "already-slug"


def test_create_model_derives_slug():
    _, service = _service()
    service.models.create.return_value = _model(slug="fraud-detector-v2")

    result = run(
        service.create_model(
            ModelCreate(name="Fraud Detector v2", model_type="traditional_ml")
        )
    )

    service.models.create.assert_awaited_once_with(
        name="Fraud Detector v2",
        slug="fraud-detector-v2",
        description=None,
        model_type="traditional_ml",
        task="tabular",
        metadata={},
    )
    assert result.slug == "fraud-detector-v2"
    assert result.model_type == "traditional_ml"


def test_explicit_slug_is_kept():
    _, service = _service()
    service.models.create.return_value = _model(slug="custom-slug")

    run(
        service.create_model(
            ModelCreate(name="Fraud Detector", slug="custom-slug", model_type="llm")
        )
    )

    assert service.models.create.await_args.kwargs["slug"] == "custom-slug"


def test_blank_name_never_reaches_repo():
    _, service = _service()

    with pytest.raises(ValueError):
        run(service.create_model(ModelCreate(name="   ", model_type="llm")))

    service.models.create.assert_not_called()


def test_invalid_model_type_rejected_by_service():
    _, service = _service()
    data = ModelCreate.model_construct(
        name="x", slug=None, description=None, model_type="bogus"
    )

    with pytest.raises(ValueError):
        run(service.create_model(data))

    service.models.create.assert_not_called()


def test_duplicate_slug_rolls_back_and_raises_domain_error():
    session, service = _service()
    service.models.create.side_effect = IntegrityError("INSERT", {}, Exception("dup"))

    with pytest.raises(DuplicateModelError):
        run(service.create_model(ModelCreate(name="Dup", model_type="llm")))

    session.rollback.assert_awaited_once()


def test_missing_model_raises_not_found():
    _, service = _service()
    service.models.get_by_slug.return_value = None

    with pytest.raises(ModelNotFoundError):
        run(service.get_model("nope"))


def test_update_applies_only_supplied_fields():
    _, service = _service()
    service.models.get_by_slug.return_value = _model(description="old")
    service.models.update.return_value = _model(description="new")

    result = run(service.update_model("fraud-detector", ModelUpdate(description="new")))

    service.models.update.assert_awaited_once_with(
        service.models.get_by_slug.return_value, "Fraud Detector", "new"
    )
    assert result.description == "new"


def test_create_version_delegates_with_model_id():
    _, service = _service()
    service.models.get_by_slug.return_value = _model(id=7)
    service.versions.create.return_value = _version(model_id=7)

    result = run(
        service.create_version(
            "fraud-detector",
            ModelVersionCreate(
                version="1.0.0",
                runtime="sklearn",
                artifact_uri="s3://models/fraud/1.0.0/",
                runtime_config={"n_estimators": 100},
            ),
        )
    )

    service.versions.create.assert_awaited_once_with(
        model_id=7,
        version="1.0.0",
        runtime="sklearn",
        artifact_uri="s3://models/fraud/1.0.0/",
        artifact_format="unknown",
        artifact_checksum=None,
        artifact_size_bytes=None,
        artifact_id=None,
        runtime_config={"n_estimators": 100},
        metadata={},
    )
    assert result.model_id == 7


def test_invalid_runtime_rejected_by_service():
    _, service = _service()
    service.models.get_by_slug.return_value = _model()
    data = ModelVersionCreate.model_construct(
        version="1.0.0",
        runtime="tensorrt",
        artifact_uri="s3://x/",
        runtime_config={},
    )

    with pytest.raises(ValueError):
        run(service.create_version("fraud-detector", data))

    service.versions.create.assert_not_called()


def test_blank_artifact_uri_never_reaches_repo():
    _, service = _service()
    service.models.get_by_slug.return_value = _model()

    with pytest.raises(ValueError):
        run(
            service.create_version(
                "fraud-detector",
                ModelVersionCreate(
                    version="1.0.0", runtime="sklearn", artifact_uri="   "
                ),
            )
        )

    service.versions.create.assert_not_called()


def test_duplicate_version_rolls_back():
    session, service = _service()
    service.models.get_by_slug.return_value = _model()
    service.versions.create.side_effect = IntegrityError("INSERT", {}, Exception("dup"))

    with pytest.raises(DuplicateVersionError):
        run(
            service.create_version(
                "fraud-detector",
                ModelVersionCreate(
                    version="1.0.0", runtime="sklearn", artifact_uri="s3://x/"
                ),
            )
        )

    session.rollback.assert_awaited_once()


def test_missing_version_raises_not_found():
    _, service = _service()
    service.models.get_by_slug.return_value = _model()
    service.versions.get.return_value = None

    with pytest.raises(VersionNotFoundError):
        run(service.get_version("fraud-detector", "9.9.9"))
