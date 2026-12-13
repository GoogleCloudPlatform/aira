"""SQLAlchemy adapters for Pedagogical Intervention Plans and KB chunks."""

from __future__ import annotations

import datetime
import typing
import uuid

import sqlalchemy as sa
from sqlalchemy.ext import asyncio as sqlalchemy_aio

from api import models, ports
from api.helpers import time_now
from api.typings import SessionFactory


class InterventionPlanRepository(ports.InterventionPlanRepository):
    """Async SQLAlchemy repository for StudentInterventionPlan mutations."""

    def __init__(self, session: sqlalchemy_aio.AsyncSession) -> None:
        self._session = session

    async def create(
        self, plan: models.StudentInterventionPlan
    ) -> models.StudentInterventionPlan:
        self._session.add(plan)
        await self._session.flush()
        return plan

    async def get(
        self, plan_id: uuid.UUID
    ) -> models.StudentInterventionPlan | None:
        stmt = sa.select(models.StudentInterventionPlan).where(
            models.StudentInterventionPlan.id == plan_id
        )
        result = await self._session.execute(stmt)
        return result.scalars().one_or_none()

    async def recover_stale_locks(
        self,
        *,
        student_id: uuid.UUID,
        scope_key: str,
        stale_before: datetime.datetime,
    ) -> int:
        stmt = (
            sa.update(models.StudentInterventionPlan)
            .where(
                models.StudentInterventionPlan.student_id == student_id,
                models.StudentInterventionPlan.scope_key == scope_key,
                models.StudentInterventionPlan.status == "generating",
                models.StudentInterventionPlan.started_at < stale_before,
            )
            .values(
                status="failed",
                error_code="stale_lock_recovered",
                updated_at=time_now(),
            )
        )
        result = await self._session.execute(stmt)
        return int(result.rowcount or 0)

    async def get_latest_completed_at(
        self,
        *,
        student_id: uuid.UUID,
        scope_key: str,
    ) -> datetime.datetime | None:
        stmt = sa.select(
            sa.func.max(models.StudentInterventionPlan.completed_at)
        ).where(
            models.StudentInterventionPlan.student_id == student_id,
            models.StudentInterventionPlan.scope_key == scope_key,
            models.StudentInterventionPlan.status == "completed",
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def complete_if_generating(
        self,
        *,
        plan_id: uuid.UUID,
        completed_at: datetime.datetime,
        kb_grounding_status: str,
        model_name: str,
        filter_snapshot: dict[str, typing.Any],
        deficit_snapshot: dict[str, typing.Any],
        plan_payload: dict[str, typing.Any],
        cited_kb_file_ids: list[str],
    ) -> models.StudentInterventionPlan | None:
        stmt = (
            sa.update(models.StudentInterventionPlan)
            .where(
                models.StudentInterventionPlan.id == plan_id,
                models.StudentInterventionPlan.status == "generating",
            )
            .values(
                status="completed",
                completed_at=completed_at,
                kb_grounding_status=kb_grounding_status,
                model_name=model_name,
                filter_snapshot=filter_snapshot,
                deficit_snapshot=deficit_snapshot,
                plan_payload=plan_payload,
                cited_kb_file_ids=cited_kb_file_ids,
                error_code=None,
                updated_at=completed_at,
            )
            .returning(models.StudentInterventionPlan)
        )
        result = await self._session.execute(stmt)
        return result.scalars().one_or_none()

    async def mark_failed_if_generating(
        self,
        *,
        plan_id: uuid.UUID,
        error_code: str,
    ) -> None:
        stmt = (
            sa.update(models.StudentInterventionPlan)
            .where(
                models.StudentInterventionPlan.id == plan_id,
                models.StudentInterventionPlan.status == "generating",
            )
            .values(
                status="failed",
                error_code=error_code[:64],
                updated_at=time_now(),
            )
        )
        await self._session.execute(stmt)


class GetLatestInterventionPlan(ports.GetLatestInterventionPlan):
    """Query adapter fetching latest completed plan for (student_id, scope_key)."""

    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    async def __call__(
        self,
        *,
        student_id: uuid.UUID,
        scope_key: str,
    ) -> models.StudentInterventionPlan | None:
        stmt = (
            sa.select(models.StudentInterventionPlan)
            .where(
                models.StudentInterventionPlan.student_id == student_id,
                models.StudentInterventionPlan.scope_key == scope_key,
                models.StudentInterventionPlan.status == "completed",
            )
            .order_by(models.StudentInterventionPlan.created_at.desc())
            .limit(1)
        )
        async with self._session_factory() as session:
            result = await session.execute(stmt)
            return result.scalars().one_or_none()


class GetInterventionPlanById(ports.GetInterventionPlanById):
    """Query adapter fetching specific completed plan for (plan_id, student, scope)."""

    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    async def __call__(
        self,
        *,
        plan_id: uuid.UUID,
        student_id: uuid.UUID,
        scope_key: str,
    ) -> models.StudentInterventionPlan | None:
        stmt = sa.select(models.StudentInterventionPlan).where(
            models.StudentInterventionPlan.id == plan_id,
            models.StudentInterventionPlan.student_id == student_id,
            models.StudentInterventionPlan.scope_key == scope_key,
            models.StudentInterventionPlan.status == "completed",
        )
        async with self._session_factory() as session:
            result = await session.execute(stmt)
            return result.scalars().one_or_none()


class ListInterventionPlans(ports.ListInterventionPlans):
    """Query adapter listing completed plans newest-first for (student, scope)."""

    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    async def __call__(
        self,
        *,
        student_id: uuid.UUID,
        scope_key: str,
        limit: int = 10,
    ) -> list[models.StudentInterventionPlan]:
        safe_limit = max(1, min(int(limit), 25))
        stmt = (
            sa.select(models.StudentInterventionPlan)
            .where(
                models.StudentInterventionPlan.student_id == student_id,
                models.StudentInterventionPlan.scope_key == scope_key,
                models.StudentInterventionPlan.status == "completed",
            )
            .order_by(models.StudentInterventionPlan.created_at.desc())
            .limit(safe_limit)
        )
        async with self._session_factory() as session:
            result = await session.execute(stmt)
            return list(result.scalars().all())


class KnowledgeBaseChunkRepository(ports.KnowledgeBaseChunkRepository):
    """Async SQLAlchemy repository for KnowledgeBaseChunk mutations."""

    def __init__(self, session: sqlalchemy_aio.AsyncSession) -> None:
        self._session = session

    async def delete_by_file_id(self, kb_file_id: uuid.UUID) -> None:
        stmt = sa.delete(models.KnowledgeBaseChunk).where(
            models.KnowledgeBaseChunk.kb_file_id == kb_file_id
        )
        await self._session.execute(stmt)

    async def create_many(
        self, chunks: typing.Sequence[models.KnowledgeBaseChunk]
    ) -> None:
        if not chunks:
            return
        self._session.add_all(list(chunks))
        await self._session.flush()


class SearchKnowledgeBaseChunks(ports.SearchKnowledgeBaseChunks):
    """PostgreSQL 14 lexical FTS search over durable KB chunks + legacy fallback."""

    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    async def search_chunks(
        self,
        *,
        or_tsquery: str,
        limit: int = 30,
    ) -> list[ports.KbChunkSearchHit]:
        if not or_tsquery.strip():
            return []
        safe_limit = max(1, min(int(limit), 50))
        tsq = sa.func.to_tsquery("simple", or_tsquery)
        rank_expr = sa.func.ts_rank_cd(
            models.KnowledgeBaseChunk.search_vector, tsq
        ).label("lexical_rank")

        stmt = (
            sa.select(
                models.KnowledgeBaseChunk.kb_file_id,
                models.KnowledgeBaseFile.filename,
                models.KnowledgeBaseFile.content_type,
                models.KnowledgeBaseChunk.page_number,
                models.KnowledgeBaseChunk.excerpt_locator,
                models.KnowledgeBaseChunk.content,
                models.KnowledgeBaseChunk.embedding,
                models.KnowledgeBaseChunk.embedding_model,
                rank_expr,
            )
            .join(
                models.KnowledgeBaseFile,
                models.KnowledgeBaseFile.id == models.KnowledgeBaseChunk.kb_file_id,
            )
            .where(
                models.KnowledgeBaseFile.status == "completed",
                models.KnowledgeBaseChunk.search_vector.op("@@")(tsq),
            )
            .order_by(rank_expr.desc())
            .limit(safe_limit)
        )
        async with self._session_factory() as session:
            rows = (await session.execute(stmt)).all()

        return [
            ports.KbChunkSearchHit(
                kb_file_id=row.kb_file_id,
                filename=row.filename,
                content_type=row.content_type,
                page_number=row.page_number,
                excerpt_locator=row.excerpt_locator,
                content=row.content,
                embedding=row.embedding,
                embedding_model=row.embedding_model,
                lexical_rank=float(row.lexical_rank or 0.0),
            )
            for row in rows
        ]

    async def list_unchunked_completed_files(
        self,
        *,
        limit: int = 10,
    ) -> list[models.KnowledgeBaseFile]:
        safe_limit = max(1, min(int(limit), 20))
        chunk_exists = (
            sa.select(models.KnowledgeBaseChunk.id)
            .where(
                models.KnowledgeBaseChunk.kb_file_id == models.KnowledgeBaseFile.id
            )
            .exists()
        )
        stmt = (
            sa.select(models.KnowledgeBaseFile)
            .where(
                models.KnowledgeBaseFile.status == "completed",
                models.KnowledgeBaseFile.transcription.is_not(None),
                models.KnowledgeBaseFile.transcription != "",
                ~chunk_exists,
            )
            .order_by(models.KnowledgeBaseFile.created_at.desc())
            .limit(safe_limit)
        )
        async with self._session_factory() as session:
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def list_completed_files_by_paths(
        self,
        *,
        file_paths: typing.Sequence[str],
    ) -> list[models.KnowledgeBaseFile]:
        cleaned = [p.strip() for p in file_paths if p and p.strip()]
        if not cleaned:
            return []
        stmt = sa.select(models.KnowledgeBaseFile).where(
            models.KnowledgeBaseFile.status == "completed",
            models.KnowledgeBaseFile.file_path.in_(cleaned),
        )
        async with self._session_factory() as session:
            result = await session.execute(stmt)
            return list(result.scalars().all())
