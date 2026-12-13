"""SQLAlchemy models for persisted Pedagogical Intervention Plans and KB chunks."""

from __future__ import annotations

import datetime
import typing
import uuid

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as psql
from sqlalchemy.orm import Mapped, mapped_column

from api import db
from api.helpers import time_now


class StudentInterventionPlan(db.Base):
    """Persisted per-student, scope-isolated CAED & KB-grounded intervention plan."""

    __tablename__ = "student_intervention_plans"
    __table_args__ = (
        sa.CheckConstraint(
            "status IN ('generating', 'completed', 'failed')",
            name="ck_student_intervention_plans_status",
        ),
        sa.CheckConstraint(
            "kb_grounding_status IN ('grounded', 'partial', 'ungrounded_fallback')",
            name="ck_student_intervention_plans_grounding_status",
        ),
        sa.Index(
            "ix_student_intervention_plans_student_scope_created",
            "student_id",
            "scope_key",
            sa.text("created_at DESC"),
            postgresql_where=sa.text("status = 'completed'"),
        ),
        sa.Index(
            "uq_student_intervention_plans_active",
            "student_id",
            "scope_key",
            unique=True,
            postgresql_where=sa.text("status = 'generating'"),
        ),
    )

    # Required non-default fields first (MappedAsDataclass rule)
    student_id: Mapped[uuid.UUID] = mapped_column(
        psql.UUID(as_uuid=True), nullable=False, index=True
    )
    scope_key: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    status: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    language: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    kb_grounding_status: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    model_name: Mapped[str] = mapped_column(sa.String(128), nullable=False)

    # Defaulted and init=False fields next
    id: Mapped[uuid.UUID] = mapped_column(
        psql.UUID(as_uuid=True),
        primary_key=True,
        init=False,
        default_factory=uuid.uuid4,
    )
    generated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        psql.UUID(as_uuid=True),
        sa.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    filter_snapshot: Mapped[dict[str, typing.Any]] = mapped_column(
        psql.JSONB,
        nullable=False,
        default_factory=dict,
        server_default=sa.text("'{}'::jsonb"),
    )
    deficit_snapshot: Mapped[dict[str, typing.Any]] = mapped_column(
        psql.JSONB,
        nullable=False,
        default_factory=dict,
        server_default=sa.text("'{}'::jsonb"),
    )
    plan_payload: Mapped[dict[str, typing.Any]] = mapped_column(
        psql.JSONB,
        nullable=False,
        default_factory=dict,
        server_default=sa.text("'{}'::jsonb"),
    )
    cited_kb_file_ids: Mapped[list[str]] = mapped_column(
        psql.JSONB,
        nullable=False,
        default_factory=list,
        server_default=sa.text("'[]'::jsonb"),
    )
    error_code: Mapped[str | None] = mapped_column(
        sa.String(64), nullable=True, default=None
    )
    started_at: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        default_factory=time_now,
        server_default=sa.func.now(),
    )
    completed_at: Mapped[datetime.datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True, default=None
    )
    created_at: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        default_factory=time_now,
        server_default=sa.func.now(),
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        default_factory=time_now,
        onupdate=time_now,
        server_default=sa.func.now(),
    )


class KnowledgeBaseChunk(db.Base):
    """Durable PostgreSQL chunk + full-text + optional embedding for KB files."""

    __tablename__ = "knowledge_base_chunks"
    __table_args__ = (
        sa.UniqueConstraint(
            "kb_file_id", "chunk_index", name="uq_kb_chunks_file_idx"
        ),
        sa.Index(
            "ix_kb_chunks_search_gin",
            "search_vector",
            postgresql_using="gin",
        ),
    )

    # Required non-default fields first
    kb_file_id: Mapped[uuid.UUID] = mapped_column(
        psql.UUID(as_uuid=True),
        sa.ForeignKey("knowledge_base_files.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_index: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    excerpt_locator: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    content: Mapped[str] = mapped_column(sa.Text, nullable=False)

    # Defaulted and init=False fields next
    id: Mapped[uuid.UUID] = mapped_column(
        psql.UUID(as_uuid=True),
        primary_key=True,
        init=False,
        default_factory=uuid.uuid4,
    )
    page_number: Mapped[int | None] = mapped_column(
        sa.Integer, nullable=True, default=None
    )
    embedding: Mapped[list[float] | None] = mapped_column(
        psql.JSONB, nullable=True, default=None
    )
    embedding_model: Mapped[str | None] = mapped_column(
        sa.String(128), nullable=True, default=None
    )
    search_vector: Mapped[typing.Any] = mapped_column(
        psql.TSVECTOR,
        sa.Computed("to_tsvector('simple', coalesce(content, ''))", persisted=True),
        nullable=False,
        init=False,
    )
    created_at: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        default_factory=time_now,
        server_default=sa.func.now(),
    )
