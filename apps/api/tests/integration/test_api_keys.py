import asyncio

from sqlalchemy import select

from app.models.api_key import ApiKey
from app.schemas.api_key import ApiKeyCreate
from app.services.api_key import ApiKeyService, hash_key
from tests.integration.conftest import make_session_factory


def run(coro):
    return asyncio.run(coro)


def test_create_stores_hash_not_secret(container_db_url):
    async def _test():
        engine, factory = make_session_factory(container_db_url)
        try:
            async with factory() as s:
                created = await ApiKeyService(s).create_key(ApiKeyCreate(name="laptop"))
                assert created.key.startswith("sk-sluice-")
                assert created.key_prefix.startswith("sk-sluice-")

                row = (
                    await s.execute(select(ApiKey).where(ApiKey.id == created.id))
                ).scalar_one()
                assert row.key_hash == hash_key(created.key)
                assert created.key not in row.key_hash
                assert created.key not in row.key_prefix
        finally:
            await engine.dispose()

    run(_test())


def test_revoke_blocks_verification(container_db_url):
    async def _test():
        engine, factory = make_session_factory(container_db_url)
        try:
            async with factory() as s:
                service = ApiKeyService(s)
                created = await service.create_key(ApiKeyCreate(name="revoke-me"))
                assert await service.verify_key(created.key) is not None

                await service.revoke_key(created.id)
                assert await service.verify_key(created.key) is None
        finally:
            await engine.dispose()

    run(_test())


def test_unknown_key_does_not_verify(container_db_url):
    async def _test():
        engine, factory = make_session_factory(container_db_url)
        try:
            async with factory() as s:
                service = ApiKeyService(s)
                assert await service.verify_key("sk-sluice-nope") is None
        finally:
            await engine.dispose()

    run(_test())
