from datetime import UTC, datetime

from sluice_router.routing import RoutingTable

MODEL = "qwen2.5-0.5b-instruct"


def snapshot_payload(**overrides) -> dict:
    payload = {
        "revision": "test-revision",
        "generated_at": datetime.now(UTC).isoformat(),
        "models": [
            {
                "id": MODEL,
                "model_id": 1,
                "versions": [{"version": "1.0.0", "version_id": 1, "ready": True}],
            }
        ],
        "deployments": [
            {
                "deployment_id": 1,
                "model_id": 1,
                "version_id": 1,
                "model": MODEL,
                "model_version": "1.0.0",
                "runtime": "llama_cpp_external",
                "worker_endpoint": "http://worker:8080",
                "upstream_model": None,
            }
        ],
    }
    payload.update(overrides)
    return payload


def static_routing(**overrides) -> RoutingTable:
    payload = snapshot_payload(**overrides)

    async def loader() -> dict:
        return payload

    return RoutingTable(loader)
