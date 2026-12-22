"""add universal model metadata

Revision ID: a0c74d71829e
Revises: 4ed3a034ecbf
Create Date: 2026-12-22 13:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "a0c74d71829e"
down_revision: str | None = "4ed3a034ecbf"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("models", sa.Column("task", sa.String(length=64), nullable=True))
    op.add_column(
        "models",
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.execute(
        """
        UPDATE models SET task = CASE
            WHEN model_type IN ('llm', 'slm') THEN 'text-generation'
            WHEN model_type = 'embedding' THEN 'embeddings'
            WHEN model_type = 'reranking' THEN 'reranking'
            WHEN model_type = 'classification' THEN 'tabular-classification'
            WHEN model_type = 'regression' THEN 'tabular-regression'
            WHEN model_type = 'traditional_ml' THEN 'tabular'
            ELSE 'custom'
        END
        """
    )
    op.alter_column(
        "models", "task", existing_type=sa.String(length=64), nullable=False
    )

    op.add_column(
        "model_versions",
        sa.Column("artifact_format", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "model_versions",
        sa.Column("artifact_checksum", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "model_versions",
        sa.Column("artifact_size_bytes", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "model_versions",
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.execute(
        """
        UPDATE model_versions SET artifact_format = CASE
            WHEN lower(artifact_uri) LIKE '%.gguf%' THEN 'gguf'
            WHEN lower(artifact_uri) LIKE '%.safetensors%' THEN 'safetensors'
            WHEN lower(artifact_uri) LIKE '%.onnx%' THEN 'onnx'
            WHEN lower(artifact_uri) LIKE '%.pt' OR lower(artifact_uri) LIKE '%.pth'
                THEN 'pytorch'
            WHEN lower(artifact_uri) LIKE '%.pkl' THEN 'pickle'
            WHEN lower(artifact_uri) LIKE '%.joblib' THEN 'joblib'
            WHEN lower(artifact_uri) LIKE '%.tflite' THEN 'tflite'
            WHEN lower(artifact_uri) LIKE '%.engine' OR lower(artifact_uri) LIKE '%.plan'
                THEN 'tensorrt'
            WHEN lower(artifact_uri) LIKE 'oci://%' THEN 'oci'
            ELSE 'unknown'
        END
        """
    )
    op.execute(
        """
        UPDATE model_versions v SET artifact_format = 'gguf'
        FROM deployments d
        WHERE d.model_version_id = v.id AND d.runtime = 'llama_cpp_external'
        """
    )
    op.alter_column(
        "model_versions",
        "artifact_format",
        existing_type=sa.String(length=32),
        nullable=False,
    )


def downgrade() -> None:
    op.drop_column("model_versions", "metadata")
    op.drop_column("model_versions", "artifact_size_bytes")
    op.drop_column("model_versions", "artifact_checksum")
    op.drop_column("model_versions", "artifact_format")
    op.drop_column("models", "metadata")
    op.drop_column("models", "task")
