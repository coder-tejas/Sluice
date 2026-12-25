"""Authoritative routing snapshot for the router.

One query returns every registered model with its versions and any READY,
serving deployment. The router receives no secrets and no registry metadata
beyond what routing needs.
"""

import hashlib
import json
from datetime import UTC, datetime

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.deployment import Deployment
from app.models.model import Model
from app.models.model_version import ModelVersion
from app.schemas.routing import (
    RoutingSnapshot,
    SnapshotDeployment,
    SnapshotModel,
    SnapshotVersion,
)
from app.services.capabilities import deployment_capabilities
from app.services.endpoint import validate_worker_endpoint

SUPPORTED_RUNTIMES = frozenset({"llama_cpp_external", "llama_cpp_managed", "vllm"})


def _upstream_alias(config) -> str | None:
    if isinstance(config, dict):
        value = config.get("upstream_model")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


class RoutingSnapshotService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def build(self) -> RoutingSnapshot:
        rows = (
            await self.session.execute(
                select(
                    Model.id,
                    Model.slug,
                    ModelVersion.id,
                    ModelVersion.version,
                    ModelVersion.runtime_config,
                    Deployment.id,
                    Deployment.runtime,
                    Deployment.worker_endpoint,
                    Deployment.runtime_config,
                )
                .select_from(Model)
                .outerjoin(ModelVersion, ModelVersion.model_id == Model.id)
                .outerjoin(
                    Deployment,
                    and_(
                        Deployment.model_version_id == ModelVersion.id,
                        Deployment.observed_state == "ready",
                        Deployment.desired_state == "ready",
                    ),
                )
                .order_by(Model.id, ModelVersion.id, Deployment.id)
            )
        ).all()

        models: dict[str, dict] = {}
        deployments: list[SnapshotDeployment] = []
        seen: set[int] = set()

        for row in rows:
            if row.slug is None or row.id is None:
                continue
            model_key = models.setdefault(
                row.slug,
                {"model_id": row.id, "versions": {}},
            )
            if row[3] is None:  # model has no versions
                continue

            version_state = model_key["versions"].setdefault(row[3], [row[2], False])

            if row[5] is None:
                continue
            if row.runtime not in SUPPORTED_RUNTIMES:
                continue
            try:
                endpoint = validate_worker_endpoint(row.worker_endpoint)
                capabilities = deployment_capabilities(row[8])
            except ValueError:
                continue
            upstream = _upstream_alias(row[8]) or _upstream_alias(row[4])

            version_state[1] = True
            if row[5] in seen:
                continue
            seen.add(row[5])
            deployments.append(
                SnapshotDeployment(
                    deployment_id=row[5],
                    model_id=row.id,
                    version_id=row[2],
                    model=row.slug,
                    model_version=row[3],
                    runtime=row.runtime,
                    worker_endpoint=endpoint,
                    capabilities=list(capabilities),
                    upstream_model=upstream,
                )
            )

        snapshot_models = [
            SnapshotModel(
                id=slug,
                model_id=info["model_id"],
                versions=[
                    SnapshotVersion(
                        version=version,
                        version_id=status[0],
                        ready=status[1],
                    )
                    for version, status in sorted(
                        info["versions"].items(),
                        key=lambda item: item[1][0],
                    )
                ],
            )
            for slug, info in sorted(models.items())
        ]
        deployments.sort(key=lambda item: item.deployment_id)

        canonical = json.dumps(
            {
                "models": [model.model_dump() for model in snapshot_models],
                "deployments": [deployment.model_dump() for deployment in deployments],
            },
            sort_keys=True,
            default=str,
        )
        revision = hashlib.sha256(canonical.encode()).hexdigest()[:16]

        return RoutingSnapshot(
            revision=revision,
            generated_at=datetime.now(UTC),
            models=snapshot_models,
            deployments=deployments,
        )
