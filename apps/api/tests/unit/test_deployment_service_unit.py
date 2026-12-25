"""Deployment lifecycle logic with mocked repositories and a fake runtime."""

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.artifact import Artifact
from app.models.deployment import Deployment
from app.models.model import Model
from app.models.model_version import ModelVersion
from app.runtime import RuntimeRegistry, WorkerHealth
from app.schemas.deployment import DeploymentCreate
from app.services.deployment import (
    DeploymentNotFoundError,
    DeploymentService,
    DeploymentVersionNotFoundError,
    DuplicateDeploymentError,
    InvalidTransitionError,
    RuntimeStartFailedError,
)
from tests.fakes import FakeManagedRuntime, FakeRuntime


def run(coro):
    return asyncio.run(coro)


def _deployment(**kwargs) -> Deployment:
    now = datetime.now(UTC)
    defaults = {
        "id": 1,
        "name": "fraud-prod",
        "model_version_id": 1,
        "runtime": "llama_cpp_external",
        "desired_state": "stopped",
        "observed_state": "pending",
        "worker_endpoint": "http://worker:8080",
        "runtime_config": {},
        "failure_reason": None,
        "last_health_check_at": None,
        "created_at": now,
        "updated_at": now,
    }
    defaults.update(kwargs)
    return Deployment(**defaults)


def _service(health: WorkerHealth | None = None):
    session = AsyncMock()
    runtime = FakeRuntime(health)
    service = DeploymentService(session, RuntimeRegistry([runtime]))
    service.repo = AsyncMock()
    service.versions = AsyncMock()
    session.get.return_value = Model(
        id=1,
        name="Demo",
        slug="demo",
        description=None,
        model_type="llm",
        task="text-generation",
        metadata_json={},
    )
    return session, service, runtime


def _create_payload(**kwargs) -> DeploymentCreate:
    payload = {
        "name": "fraud-prod",
        "model_version_id": 1,
        "runtime": "llama_cpp_external",
        "worker_endpoint": "http://worker:8080",
    }
    payload.update(kwargs)
    return DeploymentCreate(**payload)


def test_create_delegates_and_normalises_endpoint():
    _, service, _ = _service()
    service.versions.get_by_id.return_value = ModelVersion(
        id=1,
        model_id=1,
        version="1.0.0",
        runtime="vllm",
        artifact_uri="s3://bucket/model.gguf",
        artifact_format="gguf",
        runtime_config={},
        metadata_json={},
    )
    service.repo.get_by_name.return_value = None
    service.repo.create.return_value = _deployment(worker_endpoint="http://worker:8080")

    result = run(service.create(_create_payload(worker_endpoint="http://worker:8080/")))

    service.repo.create.assert_awaited_once_with(
        name="fraud-prod",
        model_version_id=1,
        runtime="llama_cpp_external",
        worker_endpoint="http://worker:8080",
        runtime_config={},
    )
    assert result.observed_state == "pending"


def test_create_rejects_blank_name():
    _, service, _ = _service()

    with pytest.raises(ValueError):
        run(service.create(_create_payload(name="   ")))

    service.repo.create.assert_not_called()


@pytest.mark.parametrize(
    "endpoint",
    ["worker:8080", "ftp://worker", "http://user:pass@worker", "http://worker?x=1"],
)
def test_create_rejects_bad_endpoint(endpoint):
    _, service, _ = _service()

    with pytest.raises(ValueError):
        run(service.create(_create_payload(worker_endpoint=endpoint)))

    service.repo.create.assert_not_called()


def test_create_unknown_version_is_not_found():
    _, service, _ = _service()
    service.versions.get_by_id.return_value = None

    with pytest.raises(DeploymentVersionNotFoundError):
        run(service.create(_create_payload()))


def test_create_duplicate_name_conflicts():
    _, service, _ = _service()
    service.versions.get_by_id.return_value = ModelVersion(
        id=1,
        model_id=1,
        version="1.0.0",
        runtime="vllm",
        artifact_uri="s3://bucket/model.gguf",
        artifact_format="gguf",
        runtime_config={},
        metadata_json={},
    )
    service.repo.get_by_name.return_value = _deployment()

    with pytest.raises(DuplicateDeploymentError):
        run(service.create(_create_payload()))


def test_create_maps_insert_race_to_version_not_found():
    session, service, _ = _service()
    service.versions.get_by_id.return_value = ModelVersion(
        id=1,
        model_id=1,
        version="1.0.0",
        runtime="vllm",
        artifact_uri="s3://bucket/model.gguf",
        artifact_format="gguf",
        runtime_config={},
        metadata_json={},
    )
    service.repo.get_by_name.side_effect = [None, None]
    service.repo.create.side_effect = IntegrityError("INSERT", {}, Exception("fk"))

    with pytest.raises(DeploymentVersionNotFoundError):
        run(service.create(_create_payload()))

    session.rollback.assert_awaited_once()


def test_start_pending_becomes_ready_only_when_healthy():
    _, service, runtime = _service()
    entry = _deployment()
    service.repo.get_for_update.side_effect = [entry, entry]

    result = run(service.start(1))

    assert result.deployment.observed_state == "ready"
    assert result.deployment.desired_state == "ready"
    assert result.deployment.last_health_check_at is not None
    assert runtime.starts == [("http://worker:8080", {})]


def test_start_unhealthy_becomes_failed():
    _, service, _ = _service(WorkerHealth(False, "worker is still loading the model"))
    entry = _deployment()
    service.repo.get_for_update.side_effect = [entry, entry]

    with pytest.raises(RuntimeStartFailedError):
        run(service.start(1))

    assert entry.observed_state == "failed"
    assert entry.failure_reason == "worker is still loading the model"


def test_start_recovers_failed_deployment():
    _, service, _ = _service()
    entry = _deployment(
        observed_state="failed", desired_state="ready", failure_reason="old failure"
    )
    service.repo.get_for_update.side_effect = [entry, entry]

    result = run(service.start(1))

    assert result.deployment.observed_state == "ready"
    assert result.deployment.failure_reason is None


def test_start_while_starting_is_accepted_in_progress():
    _, service, runtime = _service()
    service.repo.get_for_update.return_value = _deployment(observed_state="starting")

    result = run(service.start(1))

    assert result.in_progress is True
    assert runtime.starts == []


def test_start_while_stopping_is_invalid():
    _, service, _ = _service()
    service.repo.get_for_update.return_value = _deployment(observed_state="stopping")

    with pytest.raises(InvalidTransitionError):
        run(service.start(1))


def test_repeated_start_on_ready_rechecks_health():
    _, service, runtime = _service()
    service.repo.get_for_update.return_value = _deployment(
        observed_state="ready", desired_state="ready"
    )

    result = run(service.start(1))

    assert result.deployment.observed_state == "ready"
    assert runtime.starts == []


def test_repeated_start_on_ready_detects_unhealthy_worker():
    _, service, _ = _service(WorkerHealth(False, "worker unreachable"))
    service.repo.get_for_update.return_value = _deployment(
        observed_state="ready", desired_state="ready"
    )

    with pytest.raises(RuntimeStartFailedError):
        run(service.start(1))


def test_stop_ready_becomes_stopped():
    _, service, runtime = _service()
    entry = _deployment(observed_state="ready", desired_state="ready")
    service.repo.get_for_update.side_effect = [entry, entry]

    result = run(service.stop(1))

    assert result.deployment.observed_state == "stopped"
    assert result.deployment.desired_state == "stopped"
    assert runtime.stops == ["http://worker:8080"]


def test_repeated_stop_is_idempotent():
    _, service, runtime = _service()
    service.repo.get_for_update.return_value = _deployment(
        observed_state="stopped", desired_state="stopped"
    )

    result = run(service.stop(1))

    assert result.deployment.observed_state == "stopped"
    assert runtime.stops == []


def test_stop_from_pending_is_invalid():
    _, service, _ = _service()
    service.repo.get_for_update.return_value = _deployment()

    with pytest.raises(InvalidTransitionError):
        run(service.stop(1))


def test_delete_requires_a_stopped_deployment():
    _, service, _ = _service()
    service.repo.get_for_update.return_value = _deployment(observed_state="ready")

    with pytest.raises(InvalidTransitionError):
        run(service.delete(1))

    service.repo.delete.assert_not_called()


def test_delete_stopped_deployment():
    _, service, _ = _service()
    service.repo.get_for_update.return_value = _deployment(observed_state="stopped")

    run(service.delete(1))

    service.repo.delete.assert_awaited_once()


def test_missing_deployment_is_not_found():
    _, service, _ = _service()
    service.repo.get_for_update.return_value = None

    with pytest.raises(DeploymentNotFoundError):
        run(service.start(99))


def test_status_reports_live_health_without_changing_stopped_state():
    _, service, _ = _service(WorkerHealth(True))
    entry = _deployment(observed_state="stopped")
    service.repo.get_for_update.return_value = entry

    status = run(service.status(1))
    assert status.worker_healthy is True
    assert status.observed_state == "stopped"
    service.repo.save.assert_not_called()


def test_status_marks_ready_deployment_failed_when_worker_is_down():
    _, service, _ = _service(WorkerHealth(False, "worker unreachable: ConnectError"))
    entry = _deployment(observed_state="ready", desired_state="ready")
    service.repo.get_for_update.return_value = entry

    status = run(service.status(1))

    assert status.observed_state == "failed"
    assert status.worker_healthy is False
    assert entry.failure_reason == "worker unreachable: ConnectError"
    service.repo.save.assert_awaited_once()


def test_recovery_marks_interrupted_transitions():
    _, service, _ = _service()
    service.repo.fail_interrupted.return_value = 2

    assert run(service.recover_interrupted()) == 2
    service.repo.fail_interrupted.assert_awaited_once()


def _managed_service():
    session = AsyncMock()
    runtime = FakeManagedRuntime()
    service = DeploymentService(session, RuntimeRegistry([runtime]))
    service.repo = AsyncMock()
    service.versions = AsyncMock()
    service.repo.get_by_name.return_value = None
    service.repo.get_for_update.return_value = _deployment(
        runtime="llama_cpp_managed", worker_endpoint="http://worker:8090"
    )
    model = Model(
        id=1,
        name="Demo",
        slug="demo",
        description=None,
        model_type="llm",
        task="text-generation",
        metadata_json={},
    )
    version = ModelVersion(
        id=1,
        model_id=1,
        version="1.0.0",
        runtime="llama_cpp_managed",
        artifact_uri="s3://bucket/model.gguf",
        artifact_format="gguf",
        runtime_config={},
        metadata_json={},
        artifact_id=7,
    )
    artifact = Artifact(
        id=7,
        name="model.gguf",
        kind="single",
        artifact_format="gguf",
        status="ready",
        size_bytes=10,
        sha256="a" * 64,
        object_prefix="artifacts/x/",
        backend="s3",
        manifest=[
            {
                "path": "model.gguf",
                "size_bytes": 10,
                "sha256": "sha256:" + "a" * 64,
                "object_key": "artifacts/x/model.gguf",
            }
        ],
    )

    async def get_entity(model_type, ident):
        if model_type is Artifact:
            return artifact
        if model_type is ModelVersion:
            return version
        if model_type is Model:
            return model
        return None

    session.get.side_effect = get_entity
    service.versions.get_by_id.return_value = version
    return session, service, runtime


def test_managed_runtime_requires_ready_artifact():
    _, service, _ = _managed_service()
    service.versions.get_by_id.return_value = ModelVersion(
        id=1,
        model_id=1,
        version="1.0.0",
        runtime="llama_cpp_managed",
        artifact_uri="s3://bucket/model.gguf",
        artifact_format="gguf",
        runtime_config={},
        metadata_json={},
        artifact_id=None,
    )
    with pytest.raises(ValueError, match="ready artifact"):
        run(
            service.create(
                _create_payload(
                    runtime="llama_cpp_managed", worker_endpoint="http://worker:8090"
                )
            )
        )


def test_managed_start_enriches_artifact_contract():
    _, service, runtime = _managed_service()
    result = run(service.start(1))
    assert result.deployment.observed_state == "ready"
    _, config = runtime.starts[0]
    assert config["deployment_id"] == 1
    assert config["artifact_id"] == 7
    assert config["model_name"] == "demo"
    assert config["artifact_manifest"][0]["path"] == "model.gguf"
    assert config["runtime"] == "llama_cpp_managed"


def test_managed_start_rejects_invalid_config_before_insert():
    _, service, _ = _managed_service()
    with pytest.raises(ValueError, match="unsupported"):
        run(
            service.create(
                _create_payload(
                    runtime="llama_cpp_managed",
                    worker_endpoint="http://worker:8090",
                    runtime_config={"command": "rm -rf /"},
                )
            )
        )
    service.repo.create.assert_not_called()
