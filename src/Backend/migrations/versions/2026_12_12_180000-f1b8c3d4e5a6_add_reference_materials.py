"""add reference_materials table and questions.reference_material_id fk

Revision ID: f1b8c3d4e5a6
Revises: e4a7c2b91f30
Create Date: 2026-12-12 18:00:00.000000

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "f1b8c3d4e5a6"
down_revision = "e4a7c2b91f30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reference_materials",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("source_type", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("description", sa.String(length=1000), nullable=True),
        sa.Column("bucket_name", sa.String(length=255), nullable=True),
        sa.Column("file_path", sa.String(length=512), nullable=True),
        sa.Column("original_filename", sa.String(length=255), nullable=True),
        sa.Column("content_type", sa.String(length=120), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("extracted_text", sa.Text(), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_reference_materials_status_archived",
        "reference_materials",
        ["status", "archived_at"],
    )
    op.create_index(
        "ix_reference_materials_created_at",
        "reference_materials",
        ["created_at"],
    )

    op.add_column(
        "questions",
        sa.Column(
            "reference_material_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_questions_reference_material_id",
        "questions",
        ["reference_material_id"],
    )
    op.create_foreign_key(
        "fk_questions_reference_material_id",
        "questions",
        "reference_materials",
        ["reference_material_id"],
        ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_questions_reference_material_id",
        "questions",
        type_="foreignkey",
    )
    op.drop_index("ix_questions_reference_material_id", table_name="questions")
    op.drop_column("questions", "reference_material_id")
    op.drop_index("ix_reference_materials_created_at", table_name="reference_materials")
    op.drop_index(
        "ix_reference_materials_status_archived", table_name="reference_materials"
    )
    op.drop_table("reference_materials")
