"""Ports for Pedagogical Intervention Plans and durable KB chunks."""

from __future__ import annotations

import abc
import dataclasses
import datetime
import typing
import uuid

from api import models


@dataclasses.dataclass(frozen=True)
class KbChunkSearchHit:
    """Lexical search candidate joined with authoritative KB file metadata."""

    kb_file_id: uuid.UUID
    filename: str
    content_type: str
    page_number: int | None
    excerpt_locator: str
    content: str
    embedding: list[float] | None
    embedding_model: str | None
    lexical_rank: float


class InterventionPlanRepository(abc.ABC):
    """Repository port for mutating StudentInterventionPlan records inside UoW."""

    @abc.abstractmethod
    async def create(
        self, plan: models.StudentInterventionPlan
    ) -> models.StudentInterventionPlan: ...

    @abc.abstractmethod
    async def get(
        self, plan_id: uuid.UUID
    ) -> models.StudentInterventionPlan | None: ...

    @abc.abstractmethod
    async def recover_stale_locks(
        self,
        *,
        student_id: uuid.UUID,
        scope_key: str,
        stale_before: datetime.datetime,
    ) -> int: ...

    @abc.abstractmethod
    async def get_latest_completed_at(
        self,
        *,
        student_id: uuid.UUID,
        scope_key: str,
    ) -> datetime.datetime | None: ...

    @abc.abstractmethod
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
    ) -> models.StudentInterventionPlan | None: ...

    @abc.abstractmethod
    async def mark_failed_if_generating(
        self,
        *,
        plan_id: uuid.UUID,
        error_code: str,
    ) -> None: ...


class GetLatestInterventionPlan(abc.ABC):
    """Query port returning the latest completed plan for (student_id, scope_key)."""

    @abc.abstractmethod
    async def __call__(
        self,
        *,
        student_id: uuid.UUID,
        scope_key: str,
    ) -> models.StudentInterventionPlan | None: ...


class GetInterventionPlanById(abc.ABC):
    """Query port returning a specific completed plan for (plan_id, student, scope)."""

    @abc.abstractmethod
    async def __call__(
        self,
        *,
        plan_id: uuid.UUID,
        student_id: uuid.UUID,
        scope_key: str,
    ) -> models.StudentInterventionPlan | None: ...


class ListInterventionPlans(abc.ABC):
    """Query port listing completed intervention plans newest-first."""

    @abc.abstractmethod
    async def __call__(
        self,
        *,
        student_id: uuid.UUID,
        scope_key: str,
        limit: int = 10,
    ) -> list[models.StudentInterventionPlan]: ...


class KnowledgeBaseChunkRepository(abc.ABC):
    """Repository port for replacing KnowledgeBaseChunk rows inside UoW."""

    @abc.abstractmethod
    async def delete_by_file_id(self, kb_file_id: uuid.UUID) -> None: ...

    @abc.abstractmethod
    async def create_many(
        self, chunks: typing.Sequence[models.KnowledgeBaseChunk]
    ) -> None: ...


class SearchKnowledgeBaseChunks(abc.ABC):
    """Query port for durable PostgreSQL 14 lexical search + legacy fallback."""

    @abc.abstractmethod
    async def search_chunks(
        self,
        *,
        or_tsquery: str,
        limit: int = 30,
    ) -> list[KbChunkSearchHit]: ...

    @abc.abstractmethod
    async def list_unchunked_completed_files(
        self,
        *,
        limit: int = 10,
    ) -> list[models.KnowledgeBaseFile]: ...

    @abc.abstractmethod
    async def list_completed_files_by_paths(
        self,
        *,
        file_paths: typing.Sequence[str],
    ) -> list[models.KnowledgeBaseFile]: ...
