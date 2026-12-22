from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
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

ARTIFACT_STATUSES = (
    "pending",
    "uploading",
    "verifying",
    "ready",
    "failed",
    "deleting",
)
UPLOAD_STATUSES = ("active", "completed", "expired", "aborted")


class Artifact(Base):
    __tablename__ = "artifacts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','uploading','verifying','ready','failed','deleting')",
            name="ck_artifacts_status",
        ),
        CheckConstraint("kind IN ('single','bundle')", name="ck_artifacts_kind"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    artifact_format: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", index=True
    )
    sha256: Mapped[str | None] = mapped_column(String(71), nullable=True, index=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    object_prefix: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    backend: Mapped[str] = mapped_column(String(32), nullable=False)
    manifest: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    uploads: Mapped[list["ArtifactUpload"]] = relationship(
        back_populates="artifact", cascade="all, delete-orphan"
    )


class ArtifactUpload(Base):
    __tablename__ = "artifact_uploads"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active','completed','expired','aborted')",
            name="ck_artifact_uploads_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    artifact_id: Mapped[int] = mapped_column(
        ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active", index=True
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    storage_upload_id: Mapped[str | None] = mapped_column(String(512), nullable=True)
    parts: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    artifact: Mapped[Artifact] = relationship(back_populates="uploads")
