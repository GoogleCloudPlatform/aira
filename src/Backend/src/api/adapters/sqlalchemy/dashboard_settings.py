"""SQLAlchemy adapters for singleton dashboard KPI thresholds and sync settings."""

from __future__ import annotations

import datetime

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as psql
from sqlalchemy.ext import asyncio as sqlalchemy_aio

from api import errors, models, ports, typings
from api.domain.dashboard import (
    DEFAULT_COMPREHENSION_INTERVENTION_PCT,
    DEFAULT_COMPREHENSION_TARGET_PCT,
    DEFAULT_FLUENCY_INTERVENTION_PCT,
    DEFAULT_FLUENCY_TARGET_PCT,
    DEFAULT_INTERVENTION_READING_LEVELS,
    DashboardKpiConfig,
    default_kpi_config,
)
from api.helpers import time_now


def _row_to_config(row: models.DashboardSetting) -> DashboardKpiConfig:
    levels = tuple(str(item) for item in (row.intervention_reading_levels or []))
    return DashboardKpiConfig(
        fluency_target_pct=int(row.fluency_target_pct),
        fluency_intervention_pct=int(row.fluency_intervention_pct),
        comprehension_target_pct=int(row.comprehension_target_pct),
        comprehension_intervention_pct=int(row.comprehension_intervention_pct),
        intervention_reading_levels=levels,
        updated_at=row.updated_at,
        last_sync_started_at=row.last_sync_started_at,
        last_sync_at=row.last_sync_at,
        last_sync_status=row.last_sync_status,
        last_sync_rows=row.last_sync_rows,
        last_sync_error=row.last_sync_error,
    )


class GetDashboardSettings(ports.GetDashboardSettings):
    """Read singleton dashboard_settings (falls back to defaults if 0 rows exist)."""

    def __init__(self, session_factory: typings.SessionFactory) -> None:
        self._session_factory = session_factory

    async def __call__(self) -> DashboardKpiConfig:
        stmt = sa.select(models.DashboardSetting).where(
            models.DashboardSetting.id == 1
        )
        async with self._session_factory() as session:
            row = (await session.execute(stmt)).scalars().one_or_none()
        if row is None:
            return default_kpi_config()
        return _row_to_config(row)


class DashboardSettingsRepository(ports.DashboardSettingsRepository):
    """Write repository for singleton dashboard_settings row (id = 1)."""

    def __init__(self, session: sqlalchemy_aio.AsyncSession) -> None:
        self._session = session

    async def _lock_or_create_singleton(self) -> models.DashboardSetting:
        insert_stmt = (
            psql.insert(models.DashboardSetting)
            .values(
                id=1,
                fluency_target_pct=DEFAULT_FLUENCY_TARGET_PCT,
                fluency_intervention_pct=DEFAULT_FLUENCY_INTERVENTION_PCT,
                comprehension_target_pct=DEFAULT_COMPREHENSION_TARGET_PCT,
                comprehension_intervention_pct=DEFAULT_COMPREHENSION_INTERVENTION_PCT,
                intervention_reading_levels=list(DEFAULT_INTERVENTION_READING_LEVELS),
                updated_at=time_now(),
            )
            .on_conflict_do_nothing(index_elements=["id"])
        )
        await self._session.execute(insert_stmt)
        lock_stmt = (
            sa.select(models.DashboardSetting)
            .where(models.DashboardSetting.id == 1)
            .with_for_update()
        )
        return (await self._session.execute(lock_stmt)).scalars().one()

    async def update_thresholds(
        self,
        *,
        fluency_target_pct: int,
        fluency_intervention_pct: int,
        comprehension_target_pct: int,
        comprehension_intervention_pct: int,
        intervention_reading_levels: list[str],
    ) -> DashboardKpiConfig:
        row = await self._lock_or_create_singleton()
        row.fluency_target_pct = fluency_target_pct
        row.fluency_intervention_pct = fluency_intervention_pct
        row.comprehension_target_pct = comprehension_target_pct
        row.comprehension_intervention_pct = comprehension_intervention_pct
        row.intervention_reading_levels = list(intervention_reading_levels)
        row.updated_at = time_now()
        await self._session.flush()
        return _row_to_config(row)

    async def reset_defaults(self) -> DashboardKpiConfig:
        return await self.update_thresholds(
            fluency_target_pct=DEFAULT_FLUENCY_TARGET_PCT,
            fluency_intervention_pct=DEFAULT_FLUENCY_INTERVENTION_PCT,
            comprehension_target_pct=DEFAULT_COMPREHENSION_TARGET_PCT,
            comprehension_intervention_pct=DEFAULT_COMPREHENSION_INTERVENTION_PCT,
            intervention_reading_levels=list(DEFAULT_INTERVENTION_READING_LEVELS),
        )

    async def acquire_sync_lock(
        self,
        *,
        now: datetime.datetime,
        cooldown_seconds: int,
        stale_lock_seconds: int,
    ) -> None:
        row = await self._lock_or_create_singleton()

        if row.last_sync_status == "running" and row.last_sync_started_at is not None:
            elapsed = (now - row.last_sync_started_at).total_seconds()
            if elapsed < stale_lock_seconds:
                raise errors.DashboardSyncInProgress()

        if (
            row.last_sync_status == "completed"
            and row.last_sync_at is not None
            and cooldown_seconds > 0
        ):
            since_last = (now - row.last_sync_at).total_seconds()
            if since_last < cooldown_seconds:
                retry_after = max(1, int(cooldown_seconds - since_last))
                raise errors.DashboardSyncCooldown(retry_after_seconds=retry_after)

        row.last_sync_status = "running"
        row.last_sync_started_at = now
        row.last_sync_error = None
        await self._session.flush()

    async def record_sync_result(
        self,
        *,
        status: str,
        synced_rows: int,
        finished_at: datetime.datetime,
        error_message: str | None = None,
    ) -> DashboardKpiConfig:
        row = await self._lock_or_create_singleton()
        row.last_sync_status = status
        row.last_sync_rows = synced_rows
        row.last_sync_at = finished_at
        row.last_sync_error = error_message
        await self._session.flush()
        return _row_to_config(row)
