"""
Module with the implementation of sqlalchemy's sessions.
"""

from __future__ import annotations

import typing

from sqlalchemy.ext import asyncio as sqlalchemy_aio

from api import db, ports
from api.typings import SessionFactory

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


class UnitOfWorkBuilder(ports.UnitOfWorkBuilder):
    """
    Session builder related stuff.
    """

    def __init__(
        self,
        session_factory: SessionFactory,
    ) -> None:
        self._session_factory = session_factory

    async def _create(self) -> ports.UnitOfWork:
        session = self._session_factory()

        return UnitOfWork(
            session=session,
        )


# pylint: disable=too-many-instance-attributes
class UnitOfWork(ports.UnitOfWork):
    """
    Implementation of sqlalchemy's session.
    """

    def __init__(self, session: sqlalchemy_aio.AsyncSession) -> None:
        self._session = session
        self.closed = False
        self.user_repository = user.UserRepository(
            session=session,
        )
        self.session_repository = session_query.SessionRepository(
            session=session,
        )
        self.group_repository = group.GroupRepository(
            session=session,
        )
        self.organization_repository = organization.OrganizationRepository(
            session=session,
        )
        self.country_repository = location.CountryRepository(
            session=session,
        )
        self.state_repository = location.StateRepository(
            session=session,
        )
        self.city_repository = location.CityRepository(
            session=session,
        )
        self.role_repository = role.RoleRepository(
            session=session,
        )
        self.exam_repository = exam.ExamRepository(
            session=session,
        )
        self.question_repository = exam.QuestionRepository(
            session=session,
        )
        self.result_repository = result.ResultRepository(
            session=session,
        )
        self.exam_user_repository = exam.ExamUserRepository(
            session=session,
        )
        self.euq_repository = exam.ExamUserQuestionRepository(
            session=session,
        )
        self.series_repository = series.SeriesRepository(
            session=session,
        )
        self.shift_repository = shifts.WorkShiftRepository(
            session=session,
        )
        self.tutorial_repository = tutorial.TutorialRepository(
            session=session,
        )
        self.knowledge_base_repository = knowledge_base.KnowledgeBaseRepository(
            session=session,
        )
        self.pedagogical_rubric_repository = (
            pedagogical_rubric.PedagogicalRubricRepository(
                session=session,
            )
        )
        self.platform_settings_repository = (
            pedagogical_rubric.PlatformSettingsRepository(
                session=session,
            )
        )
        self.reference_material_repository = (
            reference_material.ReferenceMaterialRepository(
                session=session,
            )
        )
        self.dashboard_settings_repository = (
            dashboard_settings.DashboardSettingsRepository(
                session=session,
            )
        )
        self.intervention_plan_repository = (
            intervention_plan.InterventionPlanRepository(
                session=session,
            )
        )
        self.kb_chunk_repository = intervention_plan.KnowledgeBaseChunkRepository(
            session=session,
        )


    async def close(self) -> None:
        if not self.closed:
            await self._session.close()
            self.closed = True

    async def merge(self, obj: typing.Any) -> typing.Any:
        return await self._session.merge(obj)

    async def add_all(self, objs: typing.Sequence[db.Base]) -> None:
        """
        Add multiple models to session
        """
        self._session.add_all(objs)

    async def commit(self) -> None:
        if not self.closed:
            await self._session.commit()
            self.committed = True

    async def flush(self) -> None:
        await self._session.flush()

    async def rollback(self) -> None:
        if self.closed or (
            self._session.is_active
            and not (self._session.dirty or self._session.new or self._session.deleted)
        ):
            return
        await self._session.rollback()
