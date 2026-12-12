"""
Module for all user related sqlalchemy queries.
"""

import logging
import uuid

import sqlalchemy as sa
from fastapi_pagination import Params
from fastapi_pagination.ext.sqlalchemy import paginate
from sqlalchemy import exc, orm
from sqlalchemy.ext import asyncio as sqlalchemy_aio

from api import errors, models, ports, typings

logger = logging.getLogger(__name__)


class GroupRepository(ports.GroupRepository):
    """
    Group repository implementation that returns group data.
    """

    def __init__(self, session: sqlalchemy_aio.AsyncSession) -> None:
        self._session = session

    async def get(self, group_id: uuid.UUID) -> models.Group:
        """
        Get group by params.

        :param group_id: group id on database.
        """
        stmt = (
            sa.select(models.Group)
            .options(
                orm.joinedload(models.Group.organization),
                orm.joinedload(models.Group.series),
                orm.joinedload(models.Group.work_shift),
            )
            .where(models.Group.id == group_id)
        )

        result = await self._session.execute(stmt)
        if not (group := result.scalars().one_or_none()):
            raise errors.NotFound("group")
        return group

    async def create(self, group_model: models.Group) -> models.Group:
        """
        Method to create a group.

        :param group_model: the group model parameter.

        :returns: group model.

        :raises errors.AlreadyExists: if the entity is duplicated.
        """
        self._session.add(group_model)

        try:
            await self._session.flush()
        except exc.IntegrityError as exception:
            raise errors.AlreadyExists() from exception

        await self._session.refresh(
            group_model, ["organization", "series", "work_shift"]
        )
        return group_model

    async def delete(self, group_model: models.Group) -> None:
        """
        Method to delete a group.

        :param group_model: the group model parameter.
        """
        await self._session.delete(group_model)

    async def has_groups_for_grade(self, grade: models.Grades) -> bool:
        """
        Return True if at least one group is associated with the given grade.
        """
        # Source: https://docs.sqlalchemy.org/en/20/core/selectable.html#sqlalchemy.sql.expression.exists
        stmt = sa.select(
            sa.exists(
                sa.select(1)
                .select_from(models.Group)
                .join(models.Series, models.Group.series_id == models.Series.id)
                .where(models.Series.name == grade.value)
            )
        )
        result = await self._session.execute(stmt)
        return bool(result.scalar_one())

    async def create_or_update(
        self,
        sync_group: typings.CreateOrUpdateGroup,
        org_customer_id: str,
        updated_orgs: dict[str, models.Organization],
        cached_groups: list[models.Group],
    ) -> models.Group | None:
        organization = updated_orgs.get(org_customer_id)
        if not organization:
            org_stmt = sa.select(models.Organization).where(
                models.Organization.customer_id == org_customer_id
            )
            org_result = await self._session.execute(org_stmt)

            organization = org_result.scalars().one_or_none()
            if not organization:
                return None
        org_id = organization.id

        series_stmt = sa.select(models.Series).where(
            models.Series.name == sync_group.grade
        )
        series_result = await self._session.execute(series_stmt)
        series = series_result.unique().scalar_one_or_none()
        if not series:
            logger.warning(f"Series not found for grade: {sync_group.grade}")
            return None

        shift_stmt = sa.select(models.WorkShift).where(
            models.WorkShift.code == sync_group.shift
        )
        shift_result = await self._session.execute(shift_stmt)
        shift = shift_result.unique().scalar_one_or_none()
        if not shift:
            logger.warning(f"WorkShift not found for shift: {sync_group.shift}")
            return None

        group = next(
            (g for g in cached_groups if g.customer_id == sync_group.customer_id), None
        )
        if group:
            group.name = sync_group.name
            group.series_id = series.id
            group.shift_id = shift.id
            group.organization_id = org_id
        else:
            group = models.Group(
                name=sync_group.name,
                customer_id=sync_group.customer_id,
                organization_id=org_id,
                series_id=series.id,
                shift_id=shift.id,
            )
            group.organization = organization
            group.series = series
            group.work_shift = shift
            self._session.add(group)

        return group

    async def list(
        self,
        group_ids: list[uuid.UUID] | None = None,
        customer_ids: list[str] | None = None,
    ) -> list[models.Group]:
        """
        Method to list groups.

        :param group_ids: parameter with array of ids.
        """
        stmt = sa.select(models.Group)
        if group_ids:
            stmt = stmt.where(models.Group.id.in_(group_ids))
        if customer_ids:
            stmt = stmt.where(models.Group.customer_id.in_(customer_ids))
        result = await self._session.execute(stmt)
        groups = list(result.scalars().unique())
        return groups


class ListGroups(ports.ListGroups):
    """
    Query to get all groups.
    """

    def __init__(self, session_factory: typings.SessionFactory):
        self._session_factory = session_factory

    async def __call__(
        self,
        groups: list[uuid.UUID] | None = None,
        shift: str | None = None,
        grade: models.Grades | None = None,
        organizations: list[uuid.UUID] | None = None,
        page_size: int = 10,
        page: int = 1,
        query: str | None = None,
    ) -> tuple[list[models.Group], typings.PaginationMetadata]:
        """
        Method to list all groups.
        """
        group = models.Group

        stmt = sa.select(group).options(
            orm.joinedload(group.organization),
            orm.joinedload(group.series),
            orm.joinedload(group.work_shift),
        )

        if groups is not None:
            stmt = stmt.where(group.id.in_(groups))

        if shift:
            stmt = stmt.where(group.shift_id == shift)

        if grade:
            stmt = stmt.where(group.series_id == grade)

        if organizations:
            stmt = stmt.where(group.organization_id.in_(organizations))

        if query:
            stmt = stmt.join(models.Organization).where(
                sa.or_(
                    group.name.ilike(f"%{query}%"),
                    models.Organization.name.ilike(f"%{query}%"),
                )
            )

        async with self._session_factory() as session:
            if page_size >= 0:
                params = Params(page=page, size=page_size)
                result: typings.Paginated = await paginate(
                    session, stmt, params=params, unique=True
                )
            else:
                result_all = await session.execute(stmt)
                groups_result = list(result_all.scalars().unique())
                return groups_result, typings.PaginationMetadata(
                    current_page=1,
                    total_pages=1,
                    total_items=len(groups_result),
                    page_size=len(groups_result),
                )

        return result.items, typings.PaginationMetadata(
            current_page=result.page,
            total_pages=result.pages,
            total_items=result.total,
            page_size=result.size,
        )


class GetGroup(ports.GetGroup):
    """
    Query to get a specific group.
    """

    def __init__(self, session_factory: typings.SessionFactory):
        self._session_factory = session_factory

    async def __call__(self, group_id: uuid.UUID) -> models.Group:
        """
        Method to get a specific group.

        :param group_id: the group identifier.
        """

        stmt = (
            sa.select(models.Group)
            .options(
                orm.joinedload(models.Group.organization),
                orm.joinedload(models.Group.series),
                orm.joinedload(models.Group.work_shift),
            )
            .where(models.Group.id == group_id)
        )
        async with self._session_factory() as session:
            result = await session.execute(stmt)

        if not (group := result.scalars().one_or_none()):
            raise errors.NotFound("group")

        return group


class ListGroupsWithoutOrg(ports.ListGroupsWithoutOrg):
    """
    Query to get all groups.
    """

    def __init__(self, session_factory: typings.SessionFactory):
        self._session_factory = session_factory

    async def __call__(
        self,
        groups: list[uuid.UUID] | None = None,
        shift: str | None = None,
        grade: str | None = None,
        name: str | None = None,
    ) -> list[models.Group]:
        """
        Method to list all groups.
        """

        stmt = sa.select(models.Group).options(
            orm.joinedload(models.Group.series),
            orm.joinedload(models.Group.work_shift),
            orm.joinedload(models.Group.organization),
        )

        if groups is not None:
            stmt = stmt.where(models.Group.id.in_(groups))

        if shift:
            try:
                shift_uuid = uuid.UUID(shift)
                stmt = stmt.where(models.Group.shift_id == shift_uuid)
            except ValueError:
                stmt = stmt.join(models.WorkShift).where(models.WorkShift.code == shift)

        if name:
            stmt = stmt.where(models.Group.name == name)

        if grade:
            try:
                grade_uuid = uuid.UUID(grade)
                stmt = stmt.where(models.Group.series_id == grade_uuid)
            except ValueError:
                stmt = stmt.join(models.Series).where(models.Series.name == grade)

        async with self._session_factory() as session:
            result = await session.execute(stmt)

        group_result = list(result.scalars().unique())

        return group_result


class CheckGroupOnOrg(ports.CheckGroupOnOrg):
    """
    Query to check if any group is on an org.
    """

    def __init__(self, session_factory: typings.SessionFactory):
        self._session_factory = session_factory

    async def __call__(self, organization_id: uuid.UUID) -> bool:
        """
        Method to check if group is on any org.

        :param organization_id: the org identifier.
        """

        stmt = (
            sa.select(models.Group.id)
            .where(models.Group.organization_id == organization_id)
            .limit(1)
        )

        async with self._session_factory() as session:
            result = await session.scalars(stmt)

        if not result.first():
            return False
        return True
