"""Deployment lifecycle against real PostgreSQL with a deterministic runtime."""

import asyncio
import uuid

import pytest
from sqlalchemy import text

from app.models.model import Model
from app.models.model_version import ModelVersion
from app.repositories.model import ModelVersionRepository
from app.runtime import RuntimeRegistry, WorkerHealth
from app.schemas.deployment import DeploymentCreate
from app.services.deployment import (
    DeploymentService,
    DeploymentVersionNotFoundError,
    DuplicateDeploymentError,
    InvalidTransitionError,
    RuntimeStartFailedError,
)
from app.services.registry import (
    ModelInUseError,
    RegistryService,
    VersionInUseError,
)
from tests.fakes import FakeRuntime
from tests.integration.conftest import make_session_factory


def run(coro):
    return asyncio.run(coro)


def _name(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _payload(version_id: int, name: str, endpoint: str = "http://worker:8080"):
    return DeploymentCreate(
        name=name,
        model_version_id=version_id,
        runtime="llama_cpp_external",
        worker_endpoint=endpoint,
    )


async def _seed(url: str) -> tuple[int, int, str]:
    """Create a model + version; return (model_id, version_id, slug)."""
    slug = _name("m")
    engine, factory = make_session_factory(url)
    try:
        async with factory() as session:
            model = Model(
                name=slug,
                slug=slug,
                model_type="llm",
                task="text-generation",
                metadata_json={},
            )
            session.add(model)
            await session.flush()
            version = ModelVersion(
                model_id=model.id,
                version="1.0.0",
                runtime="vllm",
                artifact_uri="s3://sluice/test/1.0.0/",
                artifact_format="gguf",
                runtime_config={},
                metadata_json={},
            )
            session.add(version)
            await session.commit()
            return model.id, version.id, slug
    finally:
        await engine.dispose()


def test_create_list_filter_and_delete(container_db_url):
    _, version_id, _ = run(_seed(container_db_url))
    name = _name("dep")

    async def scenario():
        engine, factory = make_session_factory(container_db_url)
        try:
            async with factory() as session:
                service = DeploymentService(session, RuntimeRegistry([FakeRuntime()]))
                created = await service.create(_payload(version_id, name))
                assert created.observed_state == "pending"
                assert created.desired_state == "stopped"

                listed = await service.list(model_version_id=version_id)
                assert [d.id for d in listed] == [created.id]

                filtered = await service.list(observed_state="pending")
                assert created.id in [d.id for d in filtered]

                paged = await service.list(limit=1, offset=0)
                assert len(paged) == 1

                fetched = await service.get(created.id)
                assert fetched.name == name

                await service.delete(created.id)
                assert await service.list(model_version_id=version_id) == []
        finally:
            await engine.dispose()

    run(scenario())


def test_invalid_capabilities_are_rejected_before_insert(container_db_url):
    _, version_id, _ = run(_seed(container_db_url))

    async def scenario():
        engine, factory = make_session_factory(container_db_url)
        try:
            async with factory() as session:
                service = DeploymentService(session, RuntimeRegistry([FakeRuntime()]))
                for capabilities in ([], ["vision"], "chat"):
                    payload = _payload(version_id, _name("cap"))
                    payload.runtime_config = {"capabilities": capabilities}
                    with pytest.raises(ValueError):
                        await service.create(payload)
                assert await service.list(model_version_id=version_id) == []
        finally:
            await engine.dispose()

    run(scenario())


def test_duplicate_name_rolls_back_and_session_recovers(container_db_url):
    _, version_id, _ = run(_seed(container_db_url))
    name = _name("dup")

    async def scenario():
        engine, factory = make_session_factory(container_db_url)
        try:
            async with factory() as session:
                service = DeploymentService(session, RuntimeRegistry([FakeRuntime()]))
                first = await service.create(_payload(version_id, name))
                with pytest.raises(DuplicateDeploymentError):
                    await service.create(_payload(version_id, name))

                # The failed transaction must not poison the session.
                other = await service.create(_payload(version_id, name + "-2"))
                assert other.id != first.id

                await service.delete(first.id)
                await service.delete(other.id)
        finally:
            await engine.dispose()

    run(scenario())


def test_missing_version_is_rejected(container_db_url):
    async def scenario():
        engine, factory = make_session_factory(container_db_url)
        try:
            async with factory() as session:
                service = DeploymentService(session, RuntimeRegistry([FakeRuntime()]))
                with pytest.raises(DeploymentVersionNotFoundError):
                    await service.create(_payload(999_999, _name("missing")))
        finally:
            await engine.dispose()

    run(scenario())


def test_start_and_stop_persist_and_respect_transitions(container_db_url):
    _, version_id, _ = run(_seed(container_db_url))
    name = _name("lifecycle")

    async def scenario():
        engine, factory = make_session_factory(container_db_url)
        runtime = FakeRuntime()
        try:
            async with factory() as session:
                service = DeploymentService(session, RuntimeRegistry([runtime]))
                created = await service.create(_payload(version_id, name))

                with pytest.raises(InvalidTransitionError):
                    await service.stop(created.id)

                started = await service.start(created.id)
                assert started.deployment.observed_state == "ready"
                assert runtime.starts

                reloaded = await service.get(created.id)
                assert reloaded.observed_state == "ready"
                assert reloaded.last_health_check_at is not None

                with pytest.raises(InvalidTransitionError):
                    await service.delete(created.id)

                stopped = await service.stop(created.id)
                assert stopped.deployment.observed_state == "stopped"
                assert runtime.stops

                again = await service.stop(created.id)
                assert again.deployment.observed_state == "stopped"

                await service.delete(created.id)
        finally:
            await engine.dispose()

    run(scenario())


def test_unhealthy_worker_fails_start(container_db_url):
    _, version_id, _ = run(_seed(container_db_url))
    name = _name("unhealthy")

    async def scenario():
        engine, factory = make_session_factory(container_db_url)
        runtime = FakeRuntime(WorkerHealth(False, "worker is still loading the model"))
        try:
            async with factory() as session:
                service = DeploymentService(session, RuntimeRegistry([runtime]))
                created = await service.create(_payload(version_id, name))

                with pytest.raises(RuntimeStartFailedError):
                    await service.start(created.id)

                failed = await service.get(created.id)
                assert failed.observed_state == "failed"
                assert failed.failure_reason == "worker is still loading the model"

                # Recovery is supported from FAILED.
                runtime.health = WorkerHealth(True)
                recovered = await service.start(created.id)
                assert recovered.deployment.observed_state == "ready"

                await service.stop(created.id)
                await service.delete(created.id)
        finally:
            await engine.dispose()

    run(scenario())


def test_health_timeout_fails_start(container_db_url):
    _, version_id, _ = run(_seed(container_db_url))
    name = _name("timeout")

    async def scenario():
        engine, factory = make_session_factory(container_db_url)
        runtime = FakeRuntime(WorkerHealth(False, "health check timed out after 5.0s"))
        try:
            async with factory() as session:
                service = DeploymentService(session, RuntimeRegistry([runtime]))
                created = await service.create(_payload(version_id, name))
                with pytest.raises(RuntimeStartFailedError):
                    await service.start(created.id)
                failed = await service.get(created.id)
                assert "timed out" in (failed.failure_reason or "")
                await service.delete(created.id)
        finally:
            await engine.dispose()

    run(scenario())


def test_concurrent_start_requests_do_not_corrupt_state(container_db_url):
    _, version_id, _ = run(_seed(container_db_url))
    name = _name("race-start")

    async def scenario():
        engine, factory = make_session_factory(container_db_url)
        runtime = FakeRuntime()
        try:
            async with factory() as session:
                setup = DeploymentService(session, RuntimeRegistry([runtime]))
                created = await setup.create(_payload(version_id, name))

            async with factory() as s1, factory() as s2:
                results = await asyncio.gather(
                    DeploymentService(s1, RuntimeRegistry([runtime])).start(created.id),
                    DeploymentService(s2, RuntimeRegistry([runtime])).start(created.id),
                    return_exceptions=True,
                )
            assert not [r for r in results if isinstance(r, Exception)]

            async with factory() as session:
                final = await DeploymentService(
                    session, RuntimeRegistry([runtime])
                ).get(created.id)
                assert final.observed_state == "ready"
                await DeploymentService(session, RuntimeRegistry([runtime])).stop(
                    created.id
                )
                await DeploymentService(session, RuntimeRegistry([runtime])).delete(
                    created.id
                )
        finally:
            await engine.dispose()

    run(scenario())


def test_concurrent_stop_requests_are_idempotent(container_db_url):
    _, version_id, _ = run(_seed(container_db_url))
    name = _name("race-stop")

    async def scenario():
        engine, factory = make_session_factory(container_db_url)
        runtime = FakeRuntime()
        try:
            async with factory() as session:
                setup = DeploymentService(session, RuntimeRegistry([runtime]))
                created = await setup.create(_payload(version_id, name))
                await setup.start(created.id)

            async with factory() as s1, factory() as s2:
                results = await asyncio.gather(
                    DeploymentService(s1, RuntimeRegistry([runtime])).stop(created.id),
                    DeploymentService(s2, RuntimeRegistry([runtime])).stop(created.id),
                    return_exceptions=True,
                )
            assert not [r for r in results if isinstance(r, Exception)]

            async with factory() as session:
                final = await DeploymentService(
                    session, RuntimeRegistry([runtime])
                ).get(created.id)
                assert final.observed_state == "stopped"
                await DeploymentService(session, RuntimeRegistry([runtime])).delete(
                    created.id
                )
        finally:
            await engine.dispose()

    run(scenario())


def test_recovery_marks_abandoned_transitions_failed(container_db_url):
    _, version_id, slug = run(_seed(container_db_url))

    async def scenario():
        engine, factory = make_session_factory(container_db_url)
        try:
            async with factory() as session:
                service = DeploymentService(session, RuntimeRegistry([FakeRuntime()]))
                created = await service.create(_payload(version_id, _name("stale")))

            async with factory() as session:
                await session.execute(
                    text(
                        "UPDATE deployments SET observed_state = 'starting' "
                        "WHERE id = :id"
                    ),
                    {"id": created.id},
                )
                await session.commit()

            async with factory() as session:
                service = DeploymentService(session, RuntimeRegistry([FakeRuntime()]))
                assert await service.recover_interrupted() >= 1
                recovered = await service.get(created.id)
                assert recovered.observed_state == "failed"
                assert "restarted" in (recovered.failure_reason or "")
                await service.delete(created.id)

            async with factory() as session:
                assert await RegistryService(session).delete_model(slug) is None
        finally:
            await engine.dispose()

    run(scenario())


def test_model_and_version_deletion_blocked_by_deployment(container_db_url):
    _, version_id, slug = run(_seed(container_db_url))
    name = _name("inuse")

    async def scenario():
        engine, factory = make_session_factory(container_db_url)
        runtime = FakeRuntime()
        try:
            async with factory() as session:
                service = DeploymentService(session, RuntimeRegistry([runtime]))
                created = await service.create(_payload(version_id, name))

                registry = RegistryService(session)
                with pytest.raises(ModelInUseError):
                    await registry.delete_model(slug)
                with pytest.raises(VersionInUseError):
                    await registry.delete_version(slug, "1.0.0")

                # Rows survived both attempts.
                assert await registry.get_model(slug)
                assert await ModelVersionRepository(session).get_by_id(version_id)

                await service.delete(created.id)

                await registry.delete_model(slug)
                assert (
                    await ModelVersionRepository(session).get_by_id(version_id) is None
                )
        finally:
            await engine.dispose()

    run(scenario())


def test_concurrent_deployment_creation_and_model_deletion(container_db_url):
    _, version_id, slug = run(_seed(container_db_url))
    name = _name("race-delete")

    async def scenario():
        engine, factory = make_session_factory(container_db_url)
        runtime = FakeRuntime()
        try:
            async with factory() as s1, factory() as s2:
                create_result, delete_result = await asyncio.gather(
                    DeploymentService(s1, RuntimeRegistry([runtime])).create(
                        _payload(version_id, name)
                    ),
                    RegistryService(s2).delete_model(slug),
                    return_exceptions=True,
                )
            # The FK RESTRICT constraint decides the outcome; either the
            # deployment exists and deletion failed, or deletion won and the
            # deployment was never created. Never both.
            if isinstance(create_result, Exception):
                assert isinstance(create_result, DeploymentVersionNotFoundError)
                assert delete_result is None
            else:
                assert isinstance(delete_result, ModelInUseError)
                async with factory() as session:
                    await DeploymentService(session, RuntimeRegistry([runtime])).delete(
                        create_result.id
                    )
                    await RegistryService(session).delete_model(slug)
        finally:
            await engine.dispose()

    run(scenario())
