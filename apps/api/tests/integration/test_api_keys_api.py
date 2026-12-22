from app.main import app  # noqa: F401  (ensures routes registered)


def test_api_key_lifecycle(client):
    created = client.post("/v1/api-keys", json={"name": "route-test"})
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["key"].startswith("sk-sluice-")
    assert "key_hash" not in body

    listed = client.get("/v1/api-keys")
    assert listed.status_code == 200
    assert any(item["id"] == body["id"] for item in listed.json())
    assert all("key" not in item for item in listed.json())

    verified = client.post("/v1/auth/verify", json={"key": body["key"]})
    assert verified.status_code == 200
    assert verified.json() == {
        "valid": True,
        "key_id": body["id"],
        "key_prefix": body["key_prefix"],
    }

    revoked = client.delete(f"/v1/api-keys/{body['id']}")
    assert revoked.status_code == 204

    verified = client.post("/v1/auth/verify", json={"key": body["key"]})
    assert verified.status_code == 200
    assert verified.json()["valid"] is False


def test_verify_unknown_key(client):
    response = client.post("/v1/auth/verify", json={"key": "sk-sluice-nope"})
    assert response.status_code == 200
    assert response.json()["valid"] is False


def test_revoke_missing_key_is_404(client):
    response = client.delete("/v1/api-keys/999999")
    assert response.status_code == 404
