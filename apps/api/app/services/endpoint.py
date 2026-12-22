"""Worker endpoint validation shared by deployments and routing snapshots."""

from urllib.parse import urlsplit


def validate_worker_endpoint(endpoint: str) -> str:
    value = endpoint.strip()
    if not value:
        raise ValueError("worker_endpoint must not be blank")
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ValueError("worker_endpoint must be an absolute http(s) URL")
    if parts.username or parts.password:
        raise ValueError("worker_endpoint must not contain credentials")
    if parts.query or parts.fragment:
        raise ValueError("worker_endpoint must not contain a query or fragment")
    return value.rstrip("/")
