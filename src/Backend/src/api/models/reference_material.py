"""Model for reusable Specific Knowledge Reference Materials."""

from __future__ import annotations

import datetime
import enum

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from api import db


class ReferenceMaterialSourceType(enum.StrEnum):
    """How a reference material was created."""

    TEXT = "text"
    FILE = "file"


class ReferenceMaterialStatus(enum.StrEnum):
    """Ingestion and processing lifecycle status."""

    REGISTERING = "registering"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class ReferenceMaterial(db.Base, db.DefaultColumns):
    """Reusable grounding material attached to Specific Knowledge exam questions."""

    __tablename__ = "reference_materials"

    # Required non-default fields first (MappedAsDataclass rule)
    title: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(sa.String(20), nullable=False)
    status: Mapped[str] = mapped_column(sa.String(30), nullable=False)

    # Defaulted fields after required ones
    description: Mapped[str | None] = mapped_column(
        sa.String(1000), nullable=True, default=None
    )
    bucket_name: Mapped[str | None] = mapped_column(
        sa.String(255), nullable=True, default=None
    )
    file_path: Mapped[str | None] = mapped_column(
        sa.String(512), nullable=True, default=None
    )
    original_filename: Mapped[str | None] = mapped_column(
        sa.String(255), nullable=True, default=None
    )
    content_type: Mapped[str | None] = mapped_column(
        sa.String(120), nullable=True, default=None
    )
    size_bytes: Mapped[int | None] = mapped_column(
        sa.BigInteger, nullable=True, default=None
    )
    error_message: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True, default=None
    )
    extracted_text: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True, default=None, deferred=True
    )
    archived_at: Mapped[datetime.datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True, default=None
    )

    __table_args__ = (
        sa.Index("ix_reference_materials_status_archived", "status", "archived_at"),
        sa.Index("ix_reference_materials_created_at", "created_at"),
    )
