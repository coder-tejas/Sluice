from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.model_version import ModelVersion

DESIRED_STATES = ("ready", "stopped")
OBSERVED_STATES = ("pending", "starting", "ready", "stopping", "stopped", "failed")


class Deployment(Base):
    __tablename__ = "deployments"
    __table_args__ = (
        CheckConstraint(
            "desired_state IN ('ready', 'stopped')",
            name="ck_deployments_desired_state",
        ),
        CheckConstraint(
            "observed_state IN "
            "('pending', 'starting', 'ready', 'stopping', 'stopped', 'failed')",
            name="ck_deployments_observed_state",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(
        String(128), unique=True, nullable=False, index=True
    )
    # RESTRICT: a deployed version cannot be deleted (O4). The registry
    # cascade therefore cannot take a deployed version with its model.
    model_version_id: Mapped[int] = mapped_column(
        ForeignKey("model_versions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    runtime: Mapped[str] = mapped_column(String(32), nullable=False)
    desired_state: Mapped[str] = mapped_column(
        String(16), nullable=False, default="stopped", server_default="stopped"
    )
    observed_state: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="pending",
        server_default="pending",
        index=True,
    )
    worker_endpoint: Mapped[str] = mapped_column(String(512), nullable=False)
    runtime_config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_health_check_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    model_version: Mapped["ModelVersion"] = relationship()
