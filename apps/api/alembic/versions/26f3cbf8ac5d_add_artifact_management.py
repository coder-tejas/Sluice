"""add artifact management

Revision ID: 26f3cbf8ac5d
Revises: a0c74d71829e
Create Date: 2026-12-22 13:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "26f3cbf8ac5d"
down_revision: str | None = "a0c74d71829e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "artifacts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("artifact_format", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("sha256", sa.String(length=71), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("object_prefix", sa.String(length=512), nullable=False),
        sa.Column("backend", sa.String(length=32), nullable=False),
        sa.Column(
            "manifest",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending','uploading','verifying','ready','failed','deleting')",
            name="ck_artifacts_status",
        ),
        sa.CheckConstraint("kind IN ('single','bundle')", name="ck_artifacts_kind"),
        sa.UniqueConstraint("object_prefix"),
    )
    op.create_index("ix_artifacts_status", "artifacts", ["status"])
    op.create_index("ix_artifacts_sha256", "artifacts", ["sha256"])

    op.create_table(
        "artifact_uploads",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "artifact_id",
            sa.Integer(),
            sa.ForeignKey("artifacts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("storage_upload_id", sa.String(length=512), nullable=True),
        sa.Column(
            "parts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('active','completed','expired','aborted')",
            name="ck_artifact_uploads_status",
        ),
    )
    op.create_index(
        "ix_artifact_uploads_artifact_id", "artifact_uploads", ["artifact_id"]
    )
    op.create_index("ix_artifact_uploads_status", "artifact_uploads", ["status"])
    op.create_index(
        "ix_artifact_uploads_expires_at", "artifact_uploads", ["expires_at"]
    )

    op.add_column(
        "model_versions", sa.Column("artifact_id", sa.Integer(), nullable=True)
    )
    op.create_foreign_key(
        "fk_model_versions_artifact_id",
        "model_versions",
        "artifacts",
        ["artifact_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_model_versions_artifact_id", "model_versions", ["artifact_id"])


def downgrade() -> None:
    op.drop_index("ix_model_versions_artifact_id", table_name="model_versions")
    op.drop_constraint(
        "fk_model_versions_artifact_id", "model_versions", type_="foreignkey"
    )
    op.drop_column("model_versions", "artifact_id")
    op.drop_index("ix_artifact_uploads_expires_at", table_name="artifact_uploads")
    op.drop_index("ix_artifact_uploads_status", table_name="artifact_uploads")
    op.drop_index("ix_artifact_uploads_artifact_id", table_name="artifact_uploads")
    op.drop_table("artifact_uploads")
    op.drop_index("ix_artifacts_sha256", table_name="artifacts")
    op.drop_index("ix_artifacts_status", table_name="artifacts")
    op.drop_table("artifacts")
