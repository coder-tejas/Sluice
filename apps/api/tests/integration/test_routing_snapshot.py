"""Routing snapshot eligibility, resolution, and revision stability."""

import asyncio
import uuid

from app.models.deployment import Deployment
from app.models.model import Model
from app.models.model_version import ModelVersion
from app.services.routing import RoutingSnapshotService
from tests.integration.conftest import make_session_factory


def run(coro):
    return asyncio.run(coro)


def _name(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _seed(url: str) -> dict:
    engine, factory = make_session_factory(url)
    slug = _name("route")
    empty_slug = _name("empty")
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
                runtime="llama_cpp_external",
                artifact_uri="s3://sluice/test/1.0.0/model.gguf",
                artifact_format="gguf",
                runtime_config={"upstream_model": "version-alias"},
                metadata_json={},
            )
            empty_model = Model(
                name=empty_slug,
                slug=empty_slug,
                model_type="llm",
                task="text-generation",
                metadata_json={},
            )
            session.add_all([version, empty_model])
            await session.flush()

            ready_one = Deployment(
                name=_name("dep"),
                model_version_id=version.id,
                runtime="llama_cpp_external",
                desired_state="ready",
                observed_state="ready",
                worker_endpoint="http://worker1:8080/",
                runtime_config={},
            )
            ready_two = Deployment(
                name=_name("dep"),
                model_version_id=version.id,
                runtime="llama_cpp_external",
                desired_state="ready",
                observed_state="ready",
                worker_endpoint="http://worker2:8080",
                runtime_config={
                    "upstream_model": "deployment-alias",
                    "capabilities": ["chat", "embeddings"],
                },
            )
            pending = Deployment(
                name=_name("dep"),
                model_version_id=version.id,
                runtime="llama_cpp_external",
                desired_state="ready",
                observed_state="pending",
                worker_endpoint="http://worker3:8080",
                runtime_config={},
            )
            stopped = Deployment(
                name=_name("dep"),
                model_version_id=version.id,
                runtime="llama_cpp_external",
                desired_state="stopped",
                observed_state="stopped",
                worker_endpoint="http://worker4:8080",
                runtime_config={},
            )
            unsupported = Deployment(
                name=_name("dep"),
                model_version_id=version.id,
                runtime="tensorrt",
                desired_state="ready",
                observed_state="ready",
                worker_endpoint="http://worker5:8080",
                runtime_config={},
            )
            invalid = Deployment(
                name=_name("dep"),
                model_version_id=version.id,
                runtime="llama_cpp_external",
                desired_state="ready",
                observed_state="ready",
                worker_endpoint="http://user:pass@worker6:8080",
                runtime_config={},
            )
            session.add_all(
                [ready_one, ready_two, pending, stopped, unsupported, invalid]
            )
            await session.commit()
            return {
                "slug": slug,
                "empty_slug": empty_slug,
                "model_id": model.id,
                "version_id": version.id,
                "ready_ids": [ready_one.id, ready_two.id],
            }
    finally:
        await engine.dispose()


def test_snapshot_includes_only_ready_supported_deployments(container_db_url):
    seeded = run(_seed(container_db_url))

    async def scenario():
        engine, factory = make_session_factory(container_db_url)
        try:
            async with factory() as session:
                return await RoutingSnapshotService(session).build()
        finally:
            await engine.dispose()

    snapshot = run(scenario())
    model = next(item for item in snapshot.models if item.id == seeded["slug"])
    assert [version.version_id for version in model.versions] == [seeded["version_id"]]
    assert model.versions[0].ready is True

    empty = next(item for item in snapshot.models if item.id == seeded["empty_slug"])
    assert empty.versions == []

    deployments = [
        item for item in snapshot.deployments if item.model_id == seeded["model_id"]
    ]
    assert [item.deployment_id for item in deployments] == seeded["ready_ids"]
    assert deployments[0].worker_endpoint == "http://worker1:8080"
    assert deployments[0].upstream_model == "version-alias"
    assert deployments[1].upstream_model == "deployment-alias"
    assert deployments[1].capabilities == ["chat", "embeddings"]
    assert deployments[0].capabilities == ["chat"]


def test_revision_is_stable_and_generated_at_moves(container_db_url):
    run(_seed(container_db_url))

    async def scenario():
        engine, factory = make_session_factory(container_db_url)
        try:
            async with factory() as session:
                service = RoutingSnapshotService(session)
                first = await service.build()
                second = await service.build()
                return first, second
        finally:
            await engine.dispose()

    first, second = run(scenario())
    assert first.revision == second.revision
    assert second.generated_at >= first.generated_at


def test_malformed_upstream_alias_falls_back_to_version(container_db_url):
    seeded = run(_seed(container_db_url))

    async def scenario():
        engine, factory = make_session_factory(container_db_url)
        try:
            async with factory() as session:
                deployment = await session.get(Deployment, seeded["ready_ids"][1])
                deployment.runtime_config = {"upstream_model": 123}
                await session.commit()
                return await RoutingSnapshotService(session).build()
        finally:
            await engine.dispose()

    snapshot = run(scenario())
    deployment = next(
        item
        for item in snapshot.deployments
        if item.deployment_id == seeded["ready_ids"][1]
    )
    assert deployment.upstream_model == "version-alias"


def test_version_not_ready_when_no_usable_deployment(container_db_url):
    seeded = run(_seed(container_db_url))

    async def scenario():
        engine, factory = make_session_factory(container_db_url)
        try:
            async with factory() as session:
                for deployment_id in seeded["ready_ids"]:
                    deployment = await session.get(Deployment, deployment_id)
                    deployment.observed_state = "failed"
                await session.commit()
                return await RoutingSnapshotService(session).build()
        finally:
            await engine.dispose()

    snapshot = run(scenario())
    model = next(item for item in snapshot.models if item.id == seeded["slug"])
    assert model.versions[0].ready is False
    assert all(
        item.deployment_id not in seeded["ready_ids"] for item in snapshot.deployments
    )
