"""Deployment capability validation shared by deployments and routing."""

CAPABILITIES = frozenset({"chat", "embeddings"})
DEFAULT_CAPABILITIES = ("chat",)


def deployment_capabilities(config) -> tuple[str, ...]:
    """Return normalized capabilities from deployment runtime_config.

    Legacy deployments with no `capabilities` key are chat-only. An explicit
    empty or unknown list is invalid rather than silently widened.
    """
    if not isinstance(config, dict):
        return DEFAULT_CAPABILITIES
    raw = config.get("capabilities")
    if raw is None:
        return DEFAULT_CAPABILITIES
    if not isinstance(raw, list) or not raw:
        raise ValueError("runtime_config.capabilities must be a non-empty list")
    normalized: list[str] = []
    for value in raw:
        if not isinstance(value, str) or value not in CAPABILITIES:
            raise ValueError(
                "runtime_config.capabilities entries must be one of: "
                + ", ".join(sorted(CAPABILITIES))
            )
        if value not in normalized:
            normalized.append(value)
    return tuple(normalized)
