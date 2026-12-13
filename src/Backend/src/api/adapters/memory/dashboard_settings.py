"""In-memory adapter for DashboardSettingsRepository."""

from __future__ import annotations

import dataclasses
import datetime

from api import errors, ports
from api.domain.dashboard import DashboardKpiConfig, default_kpi_config
from api.helpers import time_now


class DashboardSettingsRepository(ports.DashboardSettingsRepository):
    """In-memory singleton repository used by memory.UnitOfWorkBuilder."""

    def __init__(self, initial: DashboardKpiConfig | None = None) -> None:
        self._config: DashboardKpiConfig = initial or default_kpi_config()

    async def update_thresholds(
        self,
        *,
        fluency_target_pct: int,
        fluency_intervention_pct: int,
        comprehension_target_pct: int,
        comprehension_intervention_pct: int,
        intervention_reading_levels: list[str],
    ) -> DashboardKpiConfig:
        self._config = dataclasses.replace(
            self._config,
            fluency_target_pct=fluency_target_pct,
            fluency_intervention_pct=fluency_intervention_pct,
            comprehension_target_pct=comprehension_target_pct,
            comprehension_intervention_pct=comprehension_intervention_pct,
            intervention_reading_levels=tuple(intervention_reading_levels),
            updated_at=time_now(),
        )
        return self._config

    async def reset_defaults(self) -> DashboardKpiConfig:
        defaults = default_kpi_config()
        self._config = dataclasses.replace(
            self._config,
            fluency_target_pct=defaults.fluency_target_pct,
            fluency_intervention_pct=defaults.fluency_intervention_pct,
            comprehension_target_pct=defaults.comprehension_target_pct,
            comprehension_intervention_pct=defaults.comprehension_intervention_pct,
            intervention_reading_levels=defaults.intervention_reading_levels,
            updated_at=time_now(),
        )
        return self._config

    async def acquire_sync_lock(
        self,
        *,
        now: datetime.datetime,
        cooldown_seconds: int,
        stale_lock_seconds: int,
    ) -> None:
        if (
            self._config.last_sync_status == "running"
            and self._config.last_sync_started_at is not None
            and (now - self._config.last_sync_started_at).total_seconds()
            < stale_lock_seconds
        ):
            raise errors.DashboardSyncInProgress()
        if (
            self._config.last_sync_status == "completed"
            and self._config.last_sync_at is not None
            and (now - self._config.last_sync_at).total_seconds() < cooldown_seconds
        ):
            raise errors.DashboardSyncCooldown()
        self._config = dataclasses.replace(
            self._config,
            last_sync_status="running",
            last_sync_started_at=now,
            last_sync_error=None,
        )

    async def record_sync_result(
        self,
        *,
        status: str,
        synced_rows: int,
        finished_at: datetime.datetime,
        error_message: str | None = None,
    ) -> DashboardKpiConfig:
        self._config = dataclasses.replace(
            self._config,
            last_sync_status=status,
            last_sync_rows=synced_rows,
            last_sync_at=finished_at,
            last_sync_error=error_message,
        )
        return self._config
