"""In-memory adapters for Pedagogical Intervention Plans and KB chunks."""

from __future__ import annotations

import datetime
import typing
import uuid

from api import models, ports
from api.helpers import time_now


class InterventionPlanRepository(ports.InterventionPlanRepository):
    """In-memory repository keeping memory.UnitOfWorkBuilder in sync."""

    def __init__(self) -> None:
        self.items: dict[uuid.UUID, models.StudentInterventionPlan] = {}

    async def create(
        self, plan: models.StudentInterventionPlan
    ) -> models.StudentInterventionPlan:
        self.items[plan.id] = plan
        return plan

    async def get(
        self, plan_id: uuid.UUID
    ) -> models.StudentInterventionPlan | None:
        return self.items.get(plan_id)

    async def recover_stale_locks(
        self,
        *,
        student_id: uuid.UUID,
        scope_key: str,
        stale_before: datetime.datetime,
    ) -> int:
        count = 0
        for plan in self.items.values():
            if (
                plan.student_id == student_id
                and plan.scope_key == scope_key
                and plan.status == "generating"
                and plan.started_at < stale_before
            ):
                plan.status = "failed"
                plan.error_code = "stale_lock_recovered"
                plan.updated_at = time_now()
                count += 1
        return count

    async def get_latest_completed_at(
        self,
        *,
        student_id: uuid.UUID,
        scope_key: str,
    ) -> datetime.datetime | None:
        times = [
            p.completed_at
            for p in self.items.values()
            if p.student_id == student_id
            and p.scope_key == scope_key
            and p.status == "completed"
            and p.completed_at is not None
        ]
        return max(times) if times else None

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
        plan = self.items.get(plan_id)
        if not plan or plan.status != "generating":
            return None
        plan.status = "completed"
        plan.completed_at = completed_at
        plan.kb_grounding_status = kb_grounding_status
        plan.model_name = model_name
        plan.filter_snapshot = filter_snapshot
        plan.deficit_snapshot = deficit_snapshot
        plan.plan_payload = plan_payload
        plan.cited_kb_file_ids = cited_kb_file_ids
        plan.error_code = None
        plan.updated_at = completed_at
        return plan

    async def mark_failed_if_generating(
        self,
        *,
        plan_id: uuid.UUID,
        error_code: str,
    ) -> None:
        plan = self.items.get(plan_id)
        if plan and plan.status == "generating":
            plan.status = "failed"
            plan.error_code = error_code[:64]
            plan.updated_at = time_now()


class KnowledgeBaseChunkRepository(ports.KnowledgeBaseChunkRepository):
    """In-memory KB chunk repository keeping memory.UnitOfWorkBuilder in sync."""

    def __init__(self) -> None:
        self.items: list[models.KnowledgeBaseChunk] = []

    async def delete_by_file_id(self, kb_file_id: uuid.UUID) -> None:
        self.items = [c for c in self.items if c.kb_file_id != kb_file_id]

    async def create_many(
        self, chunks: typing.Sequence[models.KnowledgeBaseChunk]
    ) -> None:
        self.items.extend(chunks)
