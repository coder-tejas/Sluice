import asyncio

import httpx

from sluice_router.auth import (
    AuthUnavailableError,
    KeyInfo,
    KeyVerifier,
    StaticVerifier,
)
from sluice_router.main import create_app
from tests.routing_helpers import static_routing

VALID_KEY = "sk-sluice-right"
VALID_INFO = KeyInfo(key_id=1, key_prefix="sk-sluice-r")


class BrokenVerifier(KeyVerifier):
    async def verify(self, key: str) -> KeyInfo | None:
        raise AuthUnavailableError("control plane down")


def run(coro):
    return asyncio.run(coro)


async def _get(verifier, headers=None):
    router = create_app(verifier=verifier, routing=static_routing())
    async with (
        router.router.lifespan_context(router),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=router), base_url="http://router"
        ) as http,
    ):
        return await http.get("/v1/models", headers=headers)


def test_missing_key_is_401():
    resp = run(_get(StaticVerifier({VALID_KEY: VALID_INFO})))

    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == "Bearer"
    assert resp.json()["error"]["type"] == "authentication_error"
    assert resp.json()["error"]["code"] == "invalid_api_key"


def test_wrong_key_is_401():
    resp = run(
        _get(
            StaticVerifier({VALID_KEY: VALID_INFO}),
            {"Authorization": "Bearer sk-sluice-wrong"},
        )
    )

    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "invalid_api_key"


def test_valid_key_passes():
    resp = run(
        _get(
            StaticVerifier({VALID_KEY: VALID_INFO}),
            {"Authorization": f"Bearer {VALID_KEY}"},
        )
    )

    assert resp.status_code == 200
    assert resp.json()["data"][0]["id"] == "qwen2.5-0.5b-instruct"


def test_control_plane_down_is_503():
    resp = run(_get(BrokenVerifier(), {"Authorization": "Bearer sk-sluice-anything"}))

    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "auth_service_unavailable"


def test_non_bearer_header_is_401():
    resp = run(
        _get(
            StaticVerifier({VALID_KEY: VALID_INFO}),
            {"Authorization": f"Basic {VALID_KEY}"},
        )
    )

    assert resp.status_code == 401
