"""SQLAlchemy 2.0 adapters for Specific Knowledge Reference Materials."""

from __future__ import annotations

import datetime
import uuid

import sqlalchemy as sa
from sqlalchemy.ext import asyncio as sqlalchemy_aio
from sqlalchemy.orm import undefer

from api import models, ports, typings

_LIST_UNPAGINATED_CAP = 500


class ReferenceMaterialRepository(ports.ReferenceMaterialRepository):
    """Write-side SQLAlchemy repository bound to the active UnitOfWork session."""

    def __init__(self, session: sqlalchemy_aio.AsyncSession) -> None:
        self._session = session

    async def create(
        self, material: models.ReferenceMaterial
    ) -> models.ReferenceMaterial:
        self._session.add(material)
        await self._session.flush()
        return material

    async def get(
        self, material_id: uuid.UUID
    ) -> models.ReferenceMaterial | None:
        stmt = sa.select(models.ReferenceMaterial).where(
            models.ReferenceMaterial.id == material_id
        )
        result = await self._session.execute(stmt)
        return result.scalars().one_or_none()

    async def get_with_text(
        self, material_id: uuid.UUID
    ) -> models.ReferenceMaterial | None:
        stmt = (
            sa.select(models.ReferenceMaterial)
            .options(undefer(models.ReferenceMaterial.extracted_text))
            .where(models.ReferenceMaterial.id == material_id)
        )
        result = await self._session.execute(stmt)
        return result.scalars().one_or_none()

    async def get_many_by_ids(
        self, material_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, models.ReferenceMaterial]:
        unique_ids = list(dict.fromkeys(material_ids))
        if not unique_ids:
            return {}
        stmt = sa.select(models.ReferenceMaterial).where(
            models.ReferenceMaterial.id.in_(unique_ids)
        )
        result = await self._session.execute(stmt)
        rows = result.scalars().all()
        return {row.id: row for row in rows}

    async def delete(self, material: models.ReferenceMaterial) -> None:
        await self._session.delete(material)

    async def count_question_references(self, material_id: uuid.UUID) -> int:
        stmt = (
            sa.select(sa.func.count(models.Question.id))
            .where(models.Question.reference_material_id == material_id)
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    async def has_started_referencing_exam(self, material_id: uuid.UUID) -> bool:
        now_utc = datetime.datetime.now(tz=datetime.UTC)
        stmt = sa.select(
            sa.exists(
                sa.select(1)
                .select_from(models.Question)
                .join(models.Exam, models.Exam.id == models.Question.exam_id)
                .where(
                    models.Question.reference_material_id == material_id,
                    models.Exam.start_date <= now_utc,
                )
            )
        )
        result = await self._session.execute(stmt)
        return bool(result.scalar_one())


class ListReferenceMaterials(ports.ListReferenceMaterials):
    """Read-side paginated list query omitting deferred extracted_text."""

    def __init__(self, session_factory: typings.SessionFactory) -> None:
        self._session_factory = session_factory

    async def __call__(
        self,
        *,
        page_size: int = 10,
        page: int = 1,
        query: str | None = None,
        status: str | None = None,
        include_archived: bool = False,
    ) -> tuple[list[ports.ReferenceMaterialWithMeta], typings.PaginationMetadata]:
        now_utc = datetime.datetime.now(tz=datetime.UTC)
        ref_count_subq = (
            sa.select(
                models.Question.reference_material_id.label("rm_id"),
                sa.func.count(models.Question.id).label("ref_count"),
            )
            .where(models.Question.reference_material_id.is_not(None))
            .group_by(models.Question.reference_material_id)
            .subquery()
        )
        locked_exists = sa.exists(
            sa.select(1)
            .select_from(models.Question)
            .join(models.Exam, models.Exam.id == models.Question.exam_id)
            .where(
                models.Question.reference_material_id == models.ReferenceMaterial.id,
                models.Exam.start_date <= now_utc,
            )
        )

        filters: list[sa.ColumnElement[bool]] = []
        if not include_archived:
            filters.append(models.ReferenceMaterial.archived_at.is_(None))
        if status:
            filters.append(models.ReferenceMaterial.status == status)
        if query and query.strip():
            escaped = (
                query.strip()
                .replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            pattern = f"%{escaped}%"
            filters.append(
                sa.or_(
                    models.ReferenceMaterial.title.ilike(pattern, escape="\\"),
                    models.ReferenceMaterial.description.ilike(pattern, escape="\\"),
                    models.ReferenceMaterial.original_filename.ilike(
                        pattern, escape="\\"
                    ),
                )
            )

        base_stmt = (
            sa.select(
                models.ReferenceMaterial,
                sa.func.coalesce(ref_count_subq.c.ref_count, 0).label("ref_count"),
                locked_exists.label("is_locked"),
            )
            .outerjoin(
                ref_count_subq,
                ref_count_subq.c.rm_id == models.ReferenceMaterial.id,
            )
            .where(*filters)
            .order_by(models.ReferenceMaterial.created_at.desc())
        )
        count_stmt = sa.select(sa.func.count(models.ReferenceMaterial.id)).where(
            *filters
        )

        async with self._session_factory() as session:
            total_items = int((await session.execute(count_stmt)).scalar_one())
            if page_size < 0:
                stmt = base_stmt.limit(_LIST_UNPAGINATED_CAP)
                rows = (await session.execute(stmt)).all()
                items = [
                    ports.ReferenceMaterialWithMeta(
                        material=row[0],
                        reference_count=int(row[1]),
                        is_content_locked=bool(row[2]),
                    )
                    for row in rows
                ]
                return items, typings.PaginationMetadata(
                    current_page=1,
                    total_pages=1,
                    total_items=len(items),
                    page_size=len(items),
                )

            safe_page_size = max(1, min(page_size, 100))
            safe_page = max(1, page)
            offset = (safe_page - 1) * safe_page_size
            rows = (
                await session.execute(base_stmt.limit(safe_page_size).offset(offset))
            ).all()
            items = [
                ports.ReferenceMaterialWithMeta(
                    material=row[0],
                    reference_count=int(row[1]),
                    is_content_locked=bool(row[2]),
                )
                for row in rows
            ]
            total_pages = max(1, (total_items + safe_page_size - 1) // safe_page_size)
            return items, typings.PaginationMetadata(
                current_page=safe_page,
                total_pages=total_pages,
                total_items=total_items,
                page_size=safe_page_size,
            )


class GetReferenceMaterial(ports.GetReferenceMaterial):
    """Read-side detail query eagerly loading deferred extracted_text + usage meta."""

    def __init__(self, session_factory: typings.SessionFactory) -> None:
        self._session_factory = session_factory

    async def __call__(
        self, material_id: uuid.UUID
    ) -> ports.ReferenceMaterialWithMeta | None:
        now_utc = datetime.datetime.now(tz=datetime.UTC)
        async with self._session_factory() as session:
            stmt = (
                sa.select(models.ReferenceMaterial)
                .options(undefer(models.ReferenceMaterial.extracted_text))
                .where(models.ReferenceMaterial.id == material_id)
            )
            material = (await session.execute(stmt)).scalars().one_or_none()
            if material is None:
                return None

            ref_count = int(
                (
                    await session.execute(
                        sa.select(sa.func.count(models.Question.id)).where(
                            models.Question.reference_material_id == material_id
                        )
                    )
                ).scalar_one()
            )
            is_locked = bool(
                (
                    await session.execute(
                        sa.select(
                            sa.exists(
                                sa.select(1)
                                .select_from(models.Question)
                                .join(
                                    models.Exam,
                                    models.Exam.id == models.Question.exam_id,
                                )
                                .where(
                                    models.Question.reference_material_id
                                    == material_id,
                                    models.Exam.start_date <= now_utc,
                                )
                            )
                        )
                    )
                ).scalar_one()
            )
            return ports.ReferenceMaterialWithMeta(
                material=material,
                reference_count=ref_count,
                is_content_locked=is_locked,
            )
