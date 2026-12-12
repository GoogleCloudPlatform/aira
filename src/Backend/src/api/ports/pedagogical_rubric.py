"""Ports for pedagogical rubric overrides and platform language settings."""

from __future__ import annotations

import abc
import datetime

from api import models
from api.domain.pedagogical_rubrics import PedagogicalRubricData, SupportedLanguage


class GetPlatformLanguage(abc.ABC):
    """Query port returning the active platform language and last update time."""

    @abc.abstractmethod
    async def __call__(self) -> SupportedLanguage: ...

    @abc.abstractmethod
    async def get_with_metadata(
        self,
    ) -> tuple[SupportedLanguage, datetime.datetime | None]: ...


class GetPedagogicalRubric(abc.ABC):
    """Query port resolving the effective rubric for (grade, language)."""

    @abc.abstractmethod
    async def __call__(
        self,
        grade: models.Grades,
        language: SupportedLanguage,
    ) -> PedagogicalRubricData: ...


class ListPedagogicalRubrics(abc.ABC):
    """Query port listing all 12 grades merged with any DB overrides for a language."""

    @abc.abstractmethod
    async def __call__(
        self,
        language: SupportedLanguage,
    ) -> list[PedagogicalRubricData]: ...


class PedagogicalRubricRepository(abc.ABC):
    """Repository port for creating/updating/deleting rubric overrides."""

    @abc.abstractmethod
    async def upsert(
        self,
        rubric: PedagogicalRubricData,
    ) -> PedagogicalRubricData: ...

    @abc.abstractmethod
    async def delete(
        self,
        grade: models.Grades,
        language: SupportedLanguage,
    ) -> bool: ...


class PlatformSettingsRepository(abc.ABC):
    """Repository port for updating singleton platform settings."""

    @abc.abstractmethod
    async def set_default_language(
        self,
        language: SupportedLanguage,
    ) -> tuple[SupportedLanguage, datetime.datetime]: ...
