"""Pydantic v1 schemas for /api/v1/admin/reference-materials endpoints."""

from __future__ import annotations

import datetime
import re
import uuid

import pydantic

from api import models
from api.domain import reference_materials as rm_domain
from api.helpers import prompt_safety


def _sanitize_metadata_field(value: str, *, field_name: str) -> str:
    cleaned = prompt_safety.strip_control_and_invisible(value).strip()
    if prompt_safety.contains_dangerous_markup(cleaned):
        raise ValueError(f"{field_name} contains disallowed markup.")
    return cleaned


class ReferenceMaterialListItem(pydantic.BaseModel):
    """Lightweight Reference Material metadata (omits deferred extracted_text)."""

    id: uuid.UUID
    title: str
    description: str | None = None
    source_type: str
    status: str
    original_filename: str | None = None
    content_type: str | None = None
    size_bytes: int | None = None
    error_message: str | None = None
    archived_at: datetime.datetime | None = None
    created_at: datetime.datetime
    updated_at: datetime.datetime
    reference_count: int = 0
    is_content_locked: bool = False

    class Config:
        orm_mode = True


class ReferenceMaterialDetail(ReferenceMaterialListItem):
    """Full Reference Material payload including extracted_text."""

    extracted_text: str | None = None


class ReferenceMaterialListResponse(pydantic.BaseModel):
    """Paginated list envelope for Reference Materials."""

    items: list[ReferenceMaterialListItem]
    total: int
    pages: int
    current_page: int


class _ReferenceMaterialWriteBase(pydantic.BaseModel):
    """Shared input guard: forbid extra fields, strip control chars, reject markup."""

    class Config:
        extra = pydantic.Extra.forbid

    @pydantic.validator("title", check_fields=False)
    @classmethod
    def _clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = _sanitize_metadata_field(value, field_name="Title")
        if not cleaned:
            raise ValueError("Title must not be empty.")
        return cleaned

    @pydantic.validator("description", check_fields=False)
    @classmethod
    def _clean_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _sanitize_metadata_field(value, field_name="Description") or None


def _clean_extracted_text_field(value: str) -> str:
    cleaned = rm_domain.sanitize_extracted_text(
        prompt_safety.strip_control_and_invisible(value)
    )
    if len(re.sub(r"\s+", "", cleaned)) < rm_domain.MIN_NON_WS_TEXT_CHARS:
        raise ValueError(
            f"Text content must have at least {rm_domain.MIN_NON_WS_TEXT_CHARS} "
            "non-whitespace characters."
        )
    return cleaned


class ReferenceMaterialTextCreate(_ReferenceMaterialWriteBase):
    """Request body for creating a Reference Material from pasted plain text."""

    title: str = pydantic.Field(..., min_length=1, max_length=255)
    description: str | None = pydantic.Field(default=None, max_length=1000)
    extracted_text: str = pydantic.Field(
        ..., min_length=1, max_length=rm_domain.MAX_MANUAL_TEXT_LENGTH
    )

    @pydantic.validator("extracted_text")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        return _clean_extracted_text_field(value)


class ReferenceMaterialRegisterUpload(_ReferenceMaterialWriteBase):
    """Request body for registering a GCS V4 signed PUT upload."""

    title: str = pydantic.Field(..., min_length=1, max_length=255)
    description: str | None = pydantic.Field(default=None, max_length=1000)
    filename: str = pydantic.Field(..., min_length=1, max_length=255)
    content_type: str = pydantic.Field(default="", max_length=150)
    size_bytes: int = pydantic.Field(..., gt=0)

    @pydantic.validator("filename")
    @classmethod
    def _clean_filename(cls, value: str) -> str:
        cleaned = prompt_safety.strip_control_and_invisible(value).strip()
        if not cleaned:
            raise ValueError("Filename must not be empty.")
        return cleaned


class ReferenceMaterialRegisterUploadResponse(pydantic.BaseModel):
    """Signed PUT URL and canonical Content-Type for direct browser GCS upload."""

    id: uuid.UUID
    title: str
    content_type: str
    signed_url: str
    status: str


class ReferenceMaterialPatch(_ReferenceMaterialWriteBase):
    """Request body for updating Reference Material metadata or extracted text."""

    title: str | None = pydantic.Field(default=None, min_length=1, max_length=255)
    description: str | None = pydantic.Field(default=None, max_length=1000)
    extracted_text: str | None = pydantic.Field(
        default=None, max_length=rm_domain.MAX_STORED_EXTRACTED_TEXT_LENGTH
    )

    @pydantic.validator("extracted_text")
    @classmethod
    def _clean_text(cls, value: str | None) -> str | None:
        return None if value is None else _clean_extracted_text_field(value)


class ReferenceMaterialViewUrlResponse(pydantic.BaseModel):
    """Admin-only signed GET URL response."""

    url: str


def to_list_item(
    material: models.ReferenceMaterial,
    *,
    reference_count: int,
    is_content_locked: bool,
) -> ReferenceMaterialListItem:
    return ReferenceMaterialListItem(
        id=material.id,
        title=material.title,
        description=material.description,
        source_type=material.source_type,
        status=material.status,
        original_filename=material.original_filename,
        content_type=material.content_type,
        size_bytes=material.size_bytes,
        error_message=material.error_message,
        archived_at=material.archived_at,
        created_at=material.created_at,
        updated_at=material.updated_at,
        reference_count=reference_count,
        is_content_locked=is_content_locked,
    )


def to_detail(
    material: models.ReferenceMaterial,
    *,
    reference_count: int,
    is_content_locked: bool,
) -> ReferenceMaterialDetail:
    return ReferenceMaterialDetail(
        id=material.id,
        title=material.title,
        description=material.description,
        source_type=material.source_type,
        status=material.status,
        original_filename=material.original_filename,
        content_type=material.content_type,
        size_bytes=material.size_bytes,
        error_message=material.error_message,
        archived_at=material.archived_at,
        created_at=material.created_at,
        updated_at=material.updated_at,
        reference_count=reference_count,
        is_content_locked=is_content_locked,
        extracted_text=material.extracted_text,
    )
