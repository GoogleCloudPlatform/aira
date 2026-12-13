"""add student_intervention_plans and knowledge_base_chunks tables

Revision ID: h3d0e5f6a7c8
Revises: g2c9d4e5f6b7
Create Date: 2026-12-13 16:00:00.000000

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "h3d0e5f6a7c8"
down_revision = "g2c9d4e5f6b7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "student_intervention_plans",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "student_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("scope_key", sa.String(length=64), nullable=False),
        sa.Column(
            "generated_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("kb_grounding_status", sa.String(length=32), nullable=False),
        sa.Column("model_name", sa.String(length=128), nullable=False),
        sa.Column(
            "filter_snapshot",
            postgresql.JSONB(),  # type: ignore[no-untyped-call]
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "deficit_snapshot",
            postgresql.JSONB(),  # type: ignore[no-untyped-call]
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "plan_payload",
            postgresql.JSONB(),  # type: ignore[no-untyped-call]
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "cited_kb_file_ids",
            postgresql.JSONB(),  # type: ignore[no-untyped-call]
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint(
            "status IN ('generating', 'completed', 'failed')",
            name="ck_student_intervention_plans_status",
        ),
        sa.CheckConstraint(
            "kb_grounding_status IN ('grounded', 'partial', 'ungrounded_fallback')",
            name="ck_student_intervention_plans_grounding_status",
        ),
    )
    op.create_index(
        "ix_student_intervention_plans_student_id",
        "student_intervention_plans",
        ["student_id"],
    )
    op.create_index(
        "ix_student_intervention_plans_student_scope_created",
        "student_intervention_plans",
        ["student_id", "scope_key", sa.text("created_at DESC")],
        postgresql_where=sa.text("status = 'completed'"),
    )
    op.create_index(
        "uq_student_intervention_plans_active",
        "student_intervention_plans",
        ["student_id", "scope_key"],
        unique=True,
        postgresql_where=sa.text("status = 'generating'"),
    )

    op.create_table(
        "knowledge_base_chunks",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "kb_file_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("knowledge_base_files.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("excerpt_locator", sa.String(length=128), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "embedding",
            postgresql.JSONB(),  # type: ignore[no-untyped-call]
            nullable=True,
        ),
        sa.Column("embedding_model", sa.String(length=128), nullable=True),
        sa.Column(
            "search_vector",
            postgresql.TSVECTOR(),  # type: ignore[no-untyped-call]
            sa.Computed(
                "to_tsvector('simple', coalesce(content, ''))",
                persisted=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "kb_file_id", "chunk_index", name="uq_kb_chunks_file_idx"
        ),
    )
    op.create_index(
        "ix_knowledge_base_chunks_kb_file_id",
        "knowledge_base_chunks",
        ["kb_file_id"],
    )
    op.create_index(
        "ix_kb_chunks_search_gin",
        "knowledge_base_chunks",
        ["search_vector"],
        postgresql_using="gin",
    )


def downgrade() -> None:
    op.drop_index("ix_kb_chunks_search_gin", table_name="knowledge_base_chunks")
    op.drop_index(
        "ix_knowledge_base_chunks_kb_file_id", table_name="knowledge_base_chunks"
    )
    op.drop_table("knowledge_base_chunks")

    op.drop_index(
        "uq_student_intervention_plans_active",
        table_name="student_intervention_plans",
    )
    op.drop_index(
        "ix_student_intervention_plans_student_scope_created",
        table_name="student_intervention_plans",
    )
    op.drop_index(
        "ix_student_intervention_plans_student_id",
        table_name="student_intervention_plans",
    )
    op.drop_table("student_intervention_plans")
