"""SQLAlchemy models for pedagogical rubrics and global platform settings."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as psql
from sqlalchemy.orm import Mapped, mapped_column

from api import db
from api.helpers import time_now

from .groups import Grades

# Source: https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#using-enum-with-array
# Reuse existing PostgreSQL ENUM type "grades" (owned by exams.grade)
# with create_type=False to avoid DuplicateObjectError during migrations.
_EXISTING_GRADES_ENUM = psql.ENUM(Grades, name="grades", create_type=False)


class PedagogicalRubric(db.Base, db.DefaultColumns):
    """Per-(grade, language) customized pedagogical rubric override."""

    __tablename__ = "pedagogical_rubrics"
    __table_args__ = (
        sa.UniqueConstraint(
            "grade",
            "language",
            name="uq_pedagogical_rubric_grade_language",
        ),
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
    )

    grade: Mapped[Grades] = mapped_column(_EXISTING_GRADES_ENUM, nullable=False)
    language: Mapped[str] = mapped_column(sa.String(10), nullable=False)
    curriculum_reference: Mapped[str] = mapped_column(sa.String(300), nullable=False)
    age_range: Mapped[str] = mapped_column(sa.String(50), nullable=False)
    reading_stage: Mapped[str] = mapped_column(sa.String(150), nullable=False)
    words_guidelines: Mapped[str] = mapped_column(sa.Text, nullable=False)
    complex_words_guidelines: Mapped[str] = mapped_column(sa.Text, nullable=False)
    text_guidelines: Mapped[str] = mapped_column(sa.Text, nullable=False)
    target_text_word_count_min: Mapped[int] = mapped_column(
        sa.SmallInteger, nullable=False
    )
    target_text_word_count_max: Mapped[int] = mapped_column(
        sa.SmallInteger, nullable=False
    )
    question_guidelines: Mapped[str] = mapped_column(sa.Text, nullable=False)
    evaluation_and_feedback_guidelines: Mapped[str] = mapped_column(
        sa.Text, nullable=False
    )


class PlatformSetting(db.Base):
    """Singleton platform-wide settings row (id = 1)."""

    __tablename__ = "platform_settings"
    __table_args__ = (
        sa.CheckConstraint("id = 1", name="ck_platform_settings_singleton"),
        sa.CheckConstraint(
            "default_language IN ('pt-BR', 'en-US', 'es-ES')",
            name="ck_platform_settings_language",
        ),
    )

    id: Mapped[int] = mapped_column(sa.SmallInteger, primary_key=True, default=1)
    default_language: Mapped[str] = mapped_column(
        sa.String(10), nullable=False, default="pt-BR"
    )
    updated_at: Mapped[db.DateTime] = mapped_column(
        init=False,
        default_factory=time_now,
        onupdate=time_now,
        server_default=sa.func.now(),
    )
