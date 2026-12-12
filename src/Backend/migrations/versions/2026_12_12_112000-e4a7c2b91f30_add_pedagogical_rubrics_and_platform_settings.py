"""add pedagogical_rubrics and platform_settings tables

Revision ID: e4a7c2b91f30
Revises: c9f4e2a1b7d3
Create Date: 2026-12-12 11:20:00.000000+00:00

"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as psql

# revision identifiers, used by Alembic.
revision: str = "e4a7c2b91f30"
down_revision: str = "c9f4e2a1b7d3"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None

_GRADES_ENUM = psql.ENUM(
    "FIRST_FUND",
    "SECOND_FUND",
    "THIRD_FUND",
    "FOURTH_FUND",
    "FIFTH_FUND",
    "SIXTH_FUND",
    "SEVENTH_FUND",
    "EIGHTH_FUND",
    "NINETH_FUND",
    "FIRST_HS",
    "SECOND_HS",
    "THIRD_HS",
    name="grades",
    create_type=False,
)


def upgrade() -> None:
    op.create_table(
        "platform_settings",
        sa.Column("id", sa.SmallInteger(), nullable=False),
        sa.Column("default_language", sa.String(length=10), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id = 1", name="ck_platform_settings_singleton"),
        sa.CheckConstraint(
            "default_language IN ('pt-BR', 'en-US', 'es-ES')",
            name="ck_platform_settings_language",
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "pedagogical_rubrics",
        sa.Column("id", psql.UUID(as_uuid=True), nullable=False),
        sa.Column("grade", _GRADES_ENUM, nullable=False),
        sa.Column("language", sa.String(length=10), nullable=False),
        sa.Column("curriculum_reference", sa.String(length=300), nullable=False),
        sa.Column("age_range", sa.String(length=50), nullable=False),
        sa.Column("reading_stage", sa.String(length=150), nullable=False),
        sa.Column("words_guidelines", sa.Text(), nullable=False),
        sa.Column("complex_words_guidelines", sa.Text(), nullable=False),
        sa.Column("text_guidelines", sa.Text(), nullable=False),
        sa.Column("target_text_word_count_min", sa.SmallInteger(), nullable=False),
        sa.Column("target_text_word_count_max", sa.SmallInteger(), nullable=False),
        sa.Column("question_guidelines", sa.Text(), nullable=False),
        sa.Column("evaluation_and_feedback_guidelines", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "language IN ('pt-BR', 'en-US', 'es-ES')",
            name="ck_pedagogical_rubrics_language",
        ),
        sa.CheckConstraint(
            "target_text_word_count_min >= 20 "
            "AND target_text_word_count_max <= 1000 "
            "AND target_text_word_count_min <= target_text_word_count_max",
            name="ck_pedagogical_rubrics_word_count_range",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "grade",
            "language",
            name="uq_pedagogical_rubric_grade_language",
        ),
    )


def downgrade() -> None:
    op.drop_table("pedagogical_rubrics")
    op.drop_table("platform_settings")
    # Never drop the shared PostgreSQL "grades" ENUM type (still used by exams.grade).
