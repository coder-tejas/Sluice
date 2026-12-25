from fastapi import APIRouter, Request

from app.runtime import RuntimeRegistry
from app.schemas.runtime import RuntimeRead

router = APIRouter(prefix="/runtimes", tags=["Runtimes"])


@router.get(
    "",
    summary="List execution runtimes and their declared capabilities",
    response_model=list[RuntimeRead],
)
async def list_runtimes(request: Request):
    registry: RuntimeRegistry = request.app.state.runtimes
    return [
        RuntimeRead(
            name=adapter.name,
            manages_processes=adapter.manages_processes,
            tasks=sorted(adapter.capabilities.tasks),
            artifact_formats=sorted(adapter.capabilities.artifact_formats),
            protocols=sorted(adapter.capabilities.protocols),
            hardware=sorted(adapter.capabilities.hardware),
            bundle_artifacts=adapter.capabilities.bundle_artifacts,
            supports_streaming=adapter.capabilities.supports_streaming,
            supports_batch=adapter.capabilities.supports_batch,
            config_schema=adapter.capabilities.config_schema,
        )
        for adapter in registry.adapters.values()
    ]
