"""Ports for platform-wide dashboard KPI threshold and sync settings."""

from __future__ import annotations

import abc
import datetime

from api.domain.dashboard import DashboardKpiConfig


class GetDashboardSettings(abc.ABC):
    """Read-only query port returning singleton dashboard KPI & sync settings."""

    @abc.abstractmethod
    async def __call__(self) -> DashboardKpiConfig:
        """Return effective KPI settings (falling back to built-in defaults)."""


class DashboardSettingsRepository(abc.ABC):
    """Write repository for singleton dashboard_settings (id = 1)."""

    @abc.abstractmethod
    async def update_thresholds(
        self,
        *,
        fluency_target_pct: int,
        fluency_intervention_pct: int,
        comprehension_target_pct: int,
        comprehension_intervention_pct: int,
        intervention_reading_levels: list[str],
    ) -> DashboardKpiConfig:
        """Upsert and return updated KPI thresholds."""

    @abc.abstractmethod
    async def reset_defaults(self) -> DashboardKpiConfig:
        """Reset KPI thresholds to built-in defaults without erasing sync metadata."""

    @abc.abstractmethod
    async def acquire_sync_lock(
        self,
        *,
        now: datetime.datetime,
        cooldown_seconds: int,
        stale_lock_seconds: int,
    ) -> None:
        """Acquire single-flight sync lock or raise 409/429 error."""

    @abc.abstractmethod
    async def record_sync_result(
        self,
        *,
        status: str,
        synced_rows: int,
        finished_at: datetime.datetime,
        error_message: str | None = None,
    ) -> DashboardKpiConfig:
        """Record completion or failure metadata for the latest sync run."""
