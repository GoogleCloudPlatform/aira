"""Ports for reusable Specific Knowledge Reference Materials."""

from __future__ import annotations

import abc
import dataclasses
import uuid

from api import models, typings


@dataclasses.dataclass(frozen=True)
class ReferenceMaterialWithMeta:
    """ReferenceMaterial ORM row paired with computed usage/lock metadata."""

    material: models.ReferenceMaterial
    reference_count: int
    is_content_locked: bool


class ReferenceMaterialRepository(abc.ABC):
    """Write-side repository port for ReferenceMaterial (bound to active UnitOfWork)."""

    @abc.abstractmethod
    async def create(
        self, material: models.ReferenceMaterial
    ) -> models.ReferenceMaterial:
        """Persist a new ReferenceMaterial."""

    @abc.abstractmethod
    async def get(
        self, material_id: uuid.UUID
    ) -> models.ReferenceMaterial | None:
        """Fetch a ReferenceMaterial without loading deferred extracted_text."""

    @abc.abstractmethod
    async def get_with_text(
        self, material_id: uuid.UUID
    ) -> models.ReferenceMaterial | None:
        """Fetch a ReferenceMaterial with deferred extracted_text eagerly loaded."""

    @abc.abstractmethod
    async def get_many_by_ids(
        self, material_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, models.ReferenceMaterial]:
        """Batch fetch lightweight ReferenceMaterial metadata by IDs."""

    @abc.abstractmethod
    async def delete(self, material: models.ReferenceMaterial) -> None:
        """Delete a ReferenceMaterial row."""

    @abc.abstractmethod
    async def count_question_references(self, material_id: uuid.UUID) -> int:
        """Return number of Question rows referencing this material."""

    @abc.abstractmethod
    async def has_started_referencing_exam(self, material_id: uuid.UUID) -> bool:
        """Return True if any Exam referencing this material has start_date <= now."""


class ListReferenceMaterials(abc.ABC):
    """Read-side query port for listing ReferenceMaterial metadata with usage counts."""

    @abc.abstractmethod
    async def __call__(
        self,
        *,
        page_size: int = 10,
        page: int = 1,
        query: str | None = None,
        status: str | None = None,
        include_archived: bool = False,
    ) -> tuple[list[ReferenceMaterialWithMeta], typings.PaginationMetadata]:
        """List ReferenceMaterials without loading deferred extracted_text."""


class GetReferenceMaterial(abc.ABC):
    """Read-side query port fetching full detail including extracted_text."""

    @abc.abstractmethod
    async def __call__(
        self, material_id: uuid.UUID
    ) -> ReferenceMaterialWithMeta | None:
        """Return ReferenceMaterialWithMeta with extracted_text loaded, or None."""
