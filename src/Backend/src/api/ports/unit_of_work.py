"""
Module related to the port of any external auth.
"""

from __future__ import annotations

import abc
import collections.abc
import contextlib
import typing

from sqlalchemy.ext import asyncio as sqlalchemy_aio

from api import db

from . import (
    exam,
    group,
    location,
    organization,
    result,
    role,
    series,
    session_query,
    shifts,
    tutorial,
    user,
    knowledge_base,
    pedagogical_rubric,
    reference_material,
    dashboard_settings,
    intervention_plan,
)


# pylint: disable=too-few-public-methods
class UnitOfWorkBuilder(abc.ABC):
    """
    Port related to Session Builder.
    """

    @contextlib.asynccontextmanager
    async def __call__(self) -> collections.abc.AsyncIterator[UnitOfWork]:
        session = await self._create()

        try:
            yield session
        finally:
            await session.rollback()
            await session.close()

    @abc.abstractmethod
    async def _create(self) -> UnitOfWork: ...


class UnitOfWork(abc.ABC):
    """
    Port related to Session.
    """

    exam_repository: exam.ExamRepository
    user_repository: user.UserRepository
    session_repository: session_query.SessionRepository
    group_repository: group.GroupRepository
    organization_repository: organization.OrganizationRepository
    role_repository: role.RoleRepository
    question_repository: exam.QuestionRepository
    result_repository: result.ResultRepository
    exam_user_repository: exam.ExamUserRepository
    euq_repository: exam.ExamUserQuestionRepository
    country_repository: location.CountryRepository
    state_repository: location.StateRepository
    city_repository: location.CityRepository
    series_repository: series.SeriesRepository
    shift_repository: shifts.WorkShiftRepository
    tutorial_repository: tutorial.TutorialRepository
    knowledge_base_repository: knowledge_base.KnowledgeBaseRepository
    pedagogical_rubric_repository: pedagogical_rubric.PedagogicalRubricRepository
    platform_settings_repository: pedagogical_rubric.PlatformSettingsRepository
    reference_material_repository: reference_material.ReferenceMaterialRepository
    dashboard_settings_repository: dashboard_settings.DashboardSettingsRepository
    intervention_plan_repository: intervention_plan.InterventionPlanRepository
    kb_chunk_repository: intervention_plan.KnowledgeBaseChunkRepository

    closed: bool
    _session: sqlalchemy_aio.AsyncSession
    committed: bool

    @abc.abstractmethod
    async def close(self) -> None:
        """
        Close session
        """

    @abc.abstractmethod
    async def commit(self) -> None:
        """
        Commit session
        """

    @abc.abstractmethod
    async def add_all(self, objs: typing.Sequence[db.Base]) -> None:
        """
        Add multiple models to session
        """

    @abc.abstractmethod
    async def merge(self, obj: typing.Any) -> typing.Any:
        """
        Merge session
        """

    @abc.abstractmethod
    async def rollback(self) -> None:
        """
        Rollback session
        """

    @abc.abstractmethod
    async def flush(self) -> None:
        """
        Flush session
        """
