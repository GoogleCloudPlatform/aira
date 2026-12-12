"""In-memory ReferenceMaterialRepository adapter for memory UnitOfWork parity."""

from __future__ import annotations

import uuid

from api import models, ports


class ReferenceMaterialRepository(ports.ReferenceMaterialRepository):
    """In-memory implementation of ports.ReferenceMaterialRepository."""

    def __init__(self, items: list[models.ReferenceMaterial] | None = None) -> None:
        self._items: list[models.ReferenceMaterial] = list(items or [])

    async def create(
        self, material: models.ReferenceMaterial
    ) -> models.ReferenceMaterial:
        if getattr(material, "id", None) is None:
            material.id = uuid.uuid4()
        self._items.append(material)
        return material

    async def get(
        self, material_id: uuid.UUID
    ) -> models.ReferenceMaterial | None:
        return next((item for item in self._items if item.id == material_id), None)

    async def get_with_text(
        self, material_id: uuid.UUID
    ) -> models.ReferenceMaterial | None:
        return await self.get(material_id)

    async def get_many_by_ids(
        self, material_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, models.ReferenceMaterial]:
        id_set = set(material_ids)
        return {item.id: item for item in self._items if item.id in id_set}

    async def delete(self, material: models.ReferenceMaterial) -> None:
        self._items = [item for item in self._items if item.id != material.id]

    async def count_question_references(self, material_id: uuid.UUID) -> int:
        del material_id
        return 0

    async def has_started_referencing_exam(self, material_id: uuid.UUID) -> bool:
        del material_id
        return False
