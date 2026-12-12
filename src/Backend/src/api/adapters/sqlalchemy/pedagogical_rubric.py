"""SQLAlchemy adapters for pedagogical rubric overrides and platform settings."""

from __future__ import annotations

import datetime
import uuid

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as psql
from sqlalchemy.ext import asyncio as sqlalchemy_aio

from api import models, ports, typings
from api.domain.pedagogical_rubrics import (
    PedagogicalRubricData,
    SupportedLanguage,
    get_default_rubric,
)
from api.helpers import time_now


def _row_to_rubric_data(row: models.PedagogicalRubric) -> PedagogicalRubricData:
    return PedagogicalRubricData(
        grade=row.grade,
        language=SupportedLanguage(row.language),
        curriculum_reference=row.curriculum_reference,
        age_range=row.age_range,
        reading_stage=row.reading_stage,
        words_guidelines=row.words_guidelines,
        complex_words_guidelines=row.complex_words_guidelines,
        text_guidelines=row.text_guidelines,
        target_text_word_count_min=row.target_text_word_count_min,
        target_text_word_count_max=row.target_text_word_count_max,
        question_guidelines=row.question_guidelines,
        evaluation_and_feedback_guidelines=row.evaluation_and_feedback_guidelines,
        is_customized=True,
        updated_at=row.updated_at,
    )


class GetPlatformLanguage(ports.GetPlatformLanguage):
    """Read singleton platform_settings.default_language (defaults to pt-BR)."""

    def __init__(self, session_factory: typings.SessionFactory) -> None:
        self._session_factory = session_factory

    async def get_with_metadata(
        self,
    ) -> tuple[SupportedLanguage, datetime.datetime | None]:
        stmt = sa.select(models.PlatformSetting).where(models.PlatformSetting.id == 1)
        async with self._session_factory() as session:
            row = (await session.execute(stmt)).scalars().one_or_none()
        if row is None:
            return SupportedLanguage.PT_BR, None
        return SupportedLanguage(row.default_language), row.updated_at

    async def __call__(self) -> SupportedLanguage:
        language, _ = await self.get_with_metadata()
        return language


class GetPedagogicalRubric(ports.GetPedagogicalRubric):
    """Resolve effective rubric for (grade, language): DB override or built-in."""

    def __init__(self, session_factory: typings.SessionFactory) -> None:
        self._session_factory = session_factory

    async def __call__(
        self,
        grade: models.Grades,
        language: SupportedLanguage,
    ) -> PedagogicalRubricData:
        stmt = sa.select(models.PedagogicalRubric).where(
            models.PedagogicalRubric.grade == grade,
            models.PedagogicalRubric.language == language.value,
        )
        async with self._session_factory() as session:
            row = (await session.execute(stmt)).scalars().one_or_none()
        if row is None:
            return get_default_rubric(grade, language)
        return _row_to_rubric_data(row)


class ListPedagogicalRubrics(ports.ListPedagogicalRubrics):
    """List all 12 canonical grades merged with any DB overrides for a language."""

    def __init__(self, session_factory: typings.SessionFactory) -> None:
        self._session_factory = session_factory

    async def __call__(
        self,
        language: SupportedLanguage,
    ) -> list[PedagogicalRubricData]:
        stmt = sa.select(models.PedagogicalRubric).where(
            models.PedagogicalRubric.language == language.value
        )
        async with self._session_factory() as session:
            rows = list((await session.execute(stmt)).scalars().all())
        by_grade = {row.grade: _row_to_rubric_data(row) for row in rows}
        return [
            by_grade.get(grade, get_default_rubric(grade, language))
            for grade in models.Grades
        ]


class PedagogicalRubricRepository(ports.PedagogicalRubricRepository):
    """Write repository for pedagogical_rubrics using PostgreSQL ON CONFLICT upsert."""

    def __init__(self, session: sqlalchemy_aio.AsyncSession) -> None:
        self._session = session

    async def upsert(
        self,
        rubric: PedagogicalRubricData,
    ) -> PedagogicalRubricData:
        # Source: https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#insert-on-conflict-upsert
        # Explicitly pass id/created_at/updated_at since DefaultColumns uses dataclass
        # default_factory rather than SQLAlchemy column defaults.
        now = time_now()
        mutable_fields = {
            "curriculum_reference": rubric.curriculum_reference,
            "age_range": rubric.age_range,
            "reading_stage": rubric.reading_stage,
            "words_guidelines": rubric.words_guidelines,
            "complex_words_guidelines": rubric.complex_words_guidelines,
            "text_guidelines": rubric.text_guidelines,
            "target_text_word_count_min": rubric.target_text_word_count_min,
            "target_text_word_count_max": rubric.target_text_word_count_max,
            "question_guidelines": rubric.question_guidelines,
            "evaluation_and_feedback_guidelines": (
                rubric.evaluation_and_feedback_guidelines
            ),
        }
        stmt = psql.insert(models.PedagogicalRubric).values(
            id=uuid.uuid4(),
            grade=rubric.grade,
            language=rubric.language.value,
            created_at=now,
            updated_at=now,
            **mutable_fields,
        )
        upsert_stmt = stmt.on_conflict_do_update(
            index_elements=[
                models.PedagogicalRubric.grade,
                models.PedagogicalRubric.language,
            ],
            set_={
                **{k: getattr(stmt.excluded, k) for k in mutable_fields},
                "updated_at": now,
            },
        )
        await self._session.execute(upsert_stmt)
        await self._session.flush()
        return PedagogicalRubricData(
            grade=rubric.grade,
            language=rubric.language,
            curriculum_reference=rubric.curriculum_reference,
            age_range=rubric.age_range,
            reading_stage=rubric.reading_stage,
            words_guidelines=rubric.words_guidelines,
            complex_words_guidelines=rubric.complex_words_guidelines,
            text_guidelines=rubric.text_guidelines,
            target_text_word_count_min=rubric.target_text_word_count_min,
            target_text_word_count_max=rubric.target_text_word_count_max,
            question_guidelines=rubric.question_guidelines,
            evaluation_and_feedback_guidelines=(
                rubric.evaluation_and_feedback_guidelines
            ),
            is_customized=True,
            updated_at=now,
        )

    async def delete(
        self,
        grade: models.Grades,
        language: SupportedLanguage,
    ) -> bool:
        stmt = sa.delete(models.PedagogicalRubric).where(
            models.PedagogicalRubric.grade == grade,
            models.PedagogicalRubric.language == language.value,
        )
        result = await self._session.execute(stmt)
        await self._session.flush()
        return bool(result.rowcount)


class PlatformSettingsRepository(ports.PlatformSettingsRepository):
    """Write repository for singleton platform_settings row (id = 1)."""

    def __init__(self, session: sqlalchemy_aio.AsyncSession) -> None:
        self._session = session

    async def set_default_language(
        self,
        language: SupportedLanguage,
    ) -> tuple[SupportedLanguage, datetime.datetime]:
        now = time_now()
        stmt = psql.insert(models.PlatformSetting).values(
            id=1,
            default_language=language.value,
            updated_at=now,
        )
        upsert_stmt = stmt.on_conflict_do_update(
            index_elements=[models.PlatformSetting.id],
            set_={
                "default_language": stmt.excluded.default_language,
                "updated_at": now,
            },
        )
        await self._session.execute(upsert_stmt)
        await self._session.flush()
        return language, now
