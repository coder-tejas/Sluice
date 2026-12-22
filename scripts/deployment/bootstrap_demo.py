#!/usr/bin/env python3
"""Register the demo model and worker deployments, then mint an API key.

Idempotent: an existing model, version, or deployment with the same identity is
reused. Run after `docker compose up -d postgres api llama-server` and after
Alembic has migrated the control-plane database.

    python scripts/deployment/bootstrap_demo.py \
        --worker-endpoint http://llama-server:8080

The router polls the control plane for the resulting routing snapshot, so no
router restart is needed after registering or removing deployments.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request

DEFAULT_MODEL = "qwen2-5-0-5b-instruct"
DEFAULT_UPSTREAM = "qwen2.5-0.5b-instruct"
DEFAULT_VERSION = "1.0.0"
DEFAULT_ARTIFACT = "file:///models/qwen2.5-0.5b-instruct-q4_k_m.gguf"


def request(method: str, url: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw) if raw else {}
        except ValueError:
            payload = {"detail": raw.decode(errors="replace")}
        return exc.code, payload


def wait_for_api(base: str, timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            status, _ = request("GET", f"{base}/v1/health")
        except OSError:
            status = 0
        if status == 200:
            return
        time.sleep(1)
    raise SystemExit(f"control plane at {base} did not become healthy")


def ensure_model(base: str, slug: str) -> dict:
    status, body = request(
        "POST",
        f"{base}/v1/models",
        {"name": slug, "slug": slug, "model_type": "llm"},
    )
    if status == 201:
        return body
    if status != 409:
        raise SystemExit(f"model create failed: {status} {body}")
    status, body = request("GET", f"{base}/v1/models/{slug}")
    if status != 200:
        raise SystemExit(f"model lookup failed: {status} {body}")
    return body


def ensure_version(
    base: str, slug: str, version: str, artifact: str, upstream: str
) -> dict:
    status, body = request(
        "POST",
        f"{base}/v1/models/{slug}/versions",
        {
            "version": version,
            "runtime": "vllm",
            "artifact_uri": artifact,
            "runtime_config": {"upstream_model": upstream},
        },
    )
    if status == 201:
        return body
    if status != 409:
        raise SystemExit(f"version create failed: {status} {body}")
    status, versions = request("GET", f"{base}/v1/models/{slug}/versions")
    if status != 200:
        raise SystemExit(f"version listing failed: {status} {versions}")
    for item in versions:
        if item["version"] == version:
            return item
    raise SystemExit(f"version {version} exists but was not listed")


def deployment_name(slug: str, index: int) -> str:
    return f"{slug}-worker-{index}"


def ensure_deployment(
    base: str, version_id: int, slug: str, index: int, endpoint: str, upstream: str
) -> dict:
    name = deployment_name(slug, index)
    status, body = request(
        "POST",
        f"{base}/v1/deployments",
        {
            "name": name,
            "model_version_id": version_id,
            "runtime": "llama_cpp_external",
            "worker_endpoint": endpoint,
            "runtime_config": {
                "upstream_model": upstream,
                "capabilities": ["chat", "embeddings"],
            },
        },
    )
    if status == 201:
        deployment = body
    elif status == 409:
        status, deployments = request(
            "GET", f"{base}/v1/deployments?model_version_id={version_id}"
        )
        if status != 200:
            raise SystemExit(f"deployment listing failed: {status} {deployments}")
        deployment = next((item for item in deployments if item["name"] == name), None)
        if deployment is None:
            raise SystemExit(f"deployment {name} conflicts but was not listed")
    else:
        raise SystemExit(f"deployment create failed: {status} {body}")

    if deployment["desired_state"] == "ready":
        return deployment

    status, body = request("POST", f"{base}/v1/deployments/{deployment['id']}/start")
    if status not in (200, 202):
        raise SystemExit(f"deployment {name} did not become ready: {status} {body}")
    return body


def create_key(base: str, name: str) -> str:
    status, body = request("POST", f"{base}/v1/api-keys", {"name": name})
    if status != 201:
        raise SystemExit(f"API key creation failed: {status} {body}")
    return body["key"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", default="http://localhost:8000")
    parser.add_argument("--slug", default=DEFAULT_MODEL)
    parser.add_argument("--upstream-model", default=DEFAULT_UPSTREAM)
    parser.add_argument("--version", default=DEFAULT_VERSION)
    parser.add_argument("--artifact-uri", default=DEFAULT_ARTIFACT)
    parser.add_argument(
        "--worker-endpoint",
        action="append",
        dest="worker_endpoints",
        help="repeatable; one deployment is created per endpoint",
    )
    parser.add_argument("--key-name", default="demo")
    parser.add_argument("--no-key", action="store_true", help="skip key creation")
    args = parser.parse_args()

    base = args.api_url.rstrip("/")
    endpoints = args.worker_endpoints or ["http://llama-server:8080"]
    wait_for_api(base)

    model = ensure_model(base, args.slug)
    version = ensure_version(
        base, args.slug, args.version, args.artifact_uri, args.upstream_model
    )
    deployments = [
        ensure_deployment(
            base, version["id"], args.slug, index, endpoint, args.upstream_model
        )
        for index, endpoint in enumerate(endpoints, start=1)
    ]

    print(f"model: {model['slug']} (id {model['id']})")
    print(f"version: {version['version']} (id {version['id']})")
    for deployment in deployments:
        print(
            "deployment: "
            f"{deployment['name']} (id {deployment['id']}, "
            f"{deployment['observed_state']})"
        )
    if not args.no_key:
        print(f"api key: {create_key(base, args.key_name)}")


if __name__ == "__main__":
    sys.exit(main())
