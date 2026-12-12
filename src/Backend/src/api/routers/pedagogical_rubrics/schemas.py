"""Pydantic v1 schemas for pedagogical rubrics and platform language settings."""

from __future__ import annotations

import datetime
import re
import typing

import pydantic

from api import models
from api.domain.pedagogical_rubrics import PedagogicalRubricData, SupportedLanguage
from api.helpers import prompt_safety

_MAX_RAW_RUBRIC_FIELD_LENGTH = 4000
_SINGLE_LINE_FIELDS: frozenset[str] = frozenset(
    {"curriculum_reference", "age_range", "reading_stage"}
)


def _validate_clean_text(value: object, *, single_line: bool = False) -> str:
    if not isinstance(value, str):
        raise ValueError("Value must be a string.")
    if len(value) > _MAX_RAW_RUBRIC_FIELD_LENGTH:
        raise ValueError("Field exceeds maximum allowed length.")
    cleaned = prompt_safety.strip_control_and_invisible(value).strip()
    if single_line:
        cleaned = re.sub(r"[\r\n]+", " ", cleaned).strip()
    if not cleaned:
        raise ValueError("Field cannot be empty or whitespace-only.")
    if prompt_safety.contains_dangerous_markup(cleaned):
        raise ValueError("Field contains forbidden HTML or script markup.")
    if prompt_safety.detect_prompt_injection(cleaned):
        raise ValueError("Field contains forbidden prompt-override instructions.")
    return cleaned


class PlatformLanguageGet(pydantic.BaseModel):
    """Response schema for global platform language."""

    default_language: SupportedLanguage
    updated_at: datetime.datetime | None = None


class PlatformLanguageUpdate(pydantic.BaseModel):
    """Request schema to update global platform language."""

    default_language: SupportedLanguage

    class Config:
        extra = pydantic.Extra.forbid


class PedagogicalRubricUpsert(pydantic.BaseModel):
    """Request schema for creating/updating a custom (grade, language) rubric."""

    language: SupportedLanguage
    curriculum_reference: str = pydantic.Field(..., min_length=1, max_length=300)
    age_range: str = pydantic.Field(..., min_length=1, max_length=50)
    reading_stage: str = pydantic.Field(..., min_length=1, max_length=150)
    words_guidelines: str = pydantic.Field(..., min_length=1, max_length=1500)
    complex_words_guidelines: str = pydantic.Field(..., min_length=1, max_length=1500)
    text_guidelines: str = pydantic.Field(..., min_length=1, max_length=1500)
    target_text_word_count_min: int = pydantic.Field(..., ge=20, le=1000)
    target_text_word_count_max: int = pydantic.Field(..., ge=20, le=1000)
    question_guidelines: str = pydantic.Field(..., min_length=1, max_length=2000)
    evaluation_and_feedback_guidelines: str = pydantic.Field(
        ..., min_length=1, max_length=1500
    )

    class Config:
        extra = pydantic.Extra.forbid

    @pydantic.validator(
        "curriculum_reference",
        "age_range",
        "reading_stage",
        "words_guidelines",
        "complex_words_guidelines",
        "text_guidelines",
        "question_guidelines",
        "evaluation_and_feedback_guidelines",
        pre=True,
    )
    @classmethod
    def sanitize_text_fields(
        cls,
        value: object,
        field: pydantic.fields.ModelField,
    ) -> str:
        return _validate_clean_text(
            value, single_line=field.name in _SINGLE_LINE_FIELDS
        )

    # Source: https://docs.pydantic.dev/1.10/usage/validators/#root-validators
    @pydantic.root_validator
    @classmethod
    def validate_word_count_bounds(
        cls,
        values: dict[str, typing.Any],
    ) -> dict[str, typing.Any]:
        word_min = values.get("target_text_word_count_min")
        word_max = values.get("target_text_word_count_max")
        if (
            isinstance(word_min, int)
            and isinstance(word_max, int)
            and word_min > word_max
        ):
            raise ValueError(
                "target_text_word_count_min must be <= target_text_word_count_max."
            )
        return values


class PedagogicalRubricGet(pydantic.BaseModel):
    """Response schema for a single effective pedagogical rubric."""

    grade: models.Grades
    language: SupportedLanguage
    curriculum_reference: str
    age_range: str
    reading_stage: str
    words_guidelines: str
    complex_words_guidelines: str
    text_guidelines: str
    target_text_word_count_min: int
    target_text_word_count_max: int
    question_guidelines: str
    evaluation_and_feedback_guidelines: str
    is_customized: bool
    updated_at: datetime.datetime | None = None

    class Config:
        orm_mode = True

    @classmethod
    def from_domain(cls, data: PedagogicalRubricData) -> PedagogicalRubricGet:
        return cls.from_orm(data)


class PedagogicalRubricList(pydantic.BaseModel):
    """Response schema for listing all 12 grades' rubrics for a language."""

    language: SupportedLanguage
    default_language: SupportedLanguage
    items: list[PedagogicalRubricGet]
