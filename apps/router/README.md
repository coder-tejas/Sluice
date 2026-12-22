# sluice-router

OpenAI-compatible gateway for Sluice. Proxies `/v1/models` and
`/v1/chat/completions` (including SSE streaming) to a `llama-server` worker.
All `/v1` endpoints require `Authorization: Bearer sk-sluice-...`; keys are
created in the control plane (`POST /v1/api-keys`).

Configuration:

| Variable | Default | Purpose |
|---|---|---|
| `SLUICE_WORKER_URL` | `http://llama-server:8080` | llama.cpp server base URL |
| `SLUICE_MODEL_ID` | `qwen2.5-0.5b-instruct` | public model id |
| `SLUICE_UPSTREAM_TIMEOUT` | `300` | upstream read timeout (seconds) |
| `SLUICE_CONTROL_PLANE_URL` | `http://api:8000` | control plane used for key verification |
| `SLUICE_AUTH_CACHE_TTL` | `30` | seconds a key verification result is cached |
| `SLUICE_AUTH_TIMEOUT` | `2` | control-plane request timeout (seconds) |

Run locally (from the repo root, so the workspace venv is synced fully):

```bash
uv sync --all-packages --all-extras
cd apps/router
uv run uvicorn sluice_router.main:app --port 8001
uv run pytest -q
```

Create a key and call the gateway:

```bash
KEY=$(curl -s -X POST localhost:8000/v1/api-keys \
  -H 'Content-Type: application/json' -d '{"name":"demo"}' \
  | python3 -c 'import json,sys;print(json.load(sys.stdin)["key"])')

curl -s localhost:8001/v1/models -H "Authorization: Bearer $KEY"
```
