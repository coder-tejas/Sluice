"""Routing snapshot endpoint authentication and shape."""

TOKEN = {"X-Internal-Token": "test-internal-token"}


def test_snapshot_requires_internal_token(client):
    assert client.get("/v1/routing/snapshot").status_code == 401
    assert (
        client.get(
            "/v1/routing/snapshot", headers={"X-Internal-Token": "wrong"}
        ).status_code
        == 401
    )


def test_snapshot_shape_is_internal_contract(client):
    response = client.get("/v1/routing/snapshot", headers=TOKEN)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"revision", "generated_at", "models", "deployments"}
    assert isinstance(body["models"], list)
    assert isinstance(body["deployments"], list)
    assert len(body["revision"]) == 16
