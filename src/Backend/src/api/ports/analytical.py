"""
Module related to analytical stuff.
"""

from __future__ import annotations

import abc
import typing
from datetime import datetime

from api.domain.dashboard import (
    DashboardAccessScope,
    DashboardFilters,
    DashboardKpiConfig,
)
from api.helpers.schemas import AnalyticalResult as Result


class AnalyticalResult(abc.ABC):
    """
    Result data to analytical database.
    """

    @abc.abstractmethod
    async def save(self, result: Result) -> typing.Sequence[dict[str, typing.Any]]:
        """
        Save result data to analytical database.
        """

    @abc.abstractmethod
    async def ensure_schema(self) -> None:
        """Idempotently add any new nullable analytical columns in-place."""

    @abc.abstractmethod
    async def save_batch(self, results: typing.Sequence[Result]) -> int:
        """Append a batch of analytical rows via batch load and return rows loaded."""

    @abc.abstractmethod
    async def get_existing_sync_fingerprints(
        self,
    ) -> dict[tuple[str, str, str], tuple[typing.Any, ...]]:
        """Return deduplicated fingerprints keyed by (student, exam, question)."""

    @abc.abstractmethod
    async def get_student_results(
        self,
        school_region: str | None = None,
        school_city: str | None = None,
        exam_name: str | None = None,
        school_name: str | None = None,
        class_name: str | None = None,
        exam_start_date: datetime | None = None,
        exam_end_date: datetime | None = None,
        organizations: list[str] | None = None,
        groups: list[str] | None = None,
        student_uuid: str | None = None,
    ) -> typing.Sequence[dict[str, typing.Any]]:
        """
        Get student results from database.
        """

    @abc.abstractmethod
    async def get_dashboard_overview(
        self,
        scope: DashboardAccessScope,
        filters: DashboardFilters,
        kpi_config: DashboardKpiConfig,
    ) -> dict[str, typing.Any]:
        """Compute overview KPIs, distributions, skills, timeline, alerts & options."""

    @abc.abstractmethod
    async def list_dashboard_students(
        self,
        scope: DashboardAccessScope,
        filters: DashboardFilters,
        kpi_config: DashboardKpiConfig,
        *,
        page: int,
        page_size: int,
        sort_by: str,
        sort_dir: str,
    ) -> dict[str, typing.Any]:
        """Return paginated, sorted student performance rows."""

    @abc.abstractmethod
    async def get_dashboard_student_detail(
        self,
        scope: DashboardAccessScope,
        student_uuid: str,
        filters: DashboardFilters,
        kpi_config: DashboardKpiConfig,
    ) -> dict[str, typing.Any]:
        """Return on-demand student drill-down (profile, skills, exam timeline)."""

    @abc.abstractmethod
    async def get_dashboard_student_deficit_detail(
        self,
        scope: DashboardAccessScope,
        student_uuid: str,
        filters: DashboardFilters,
        kpi_config: DashboardKpiConfig,
    ) -> dict[str, typing.Any]:
        """Return internal student detail including question_words & response_words."""

    @abc.abstractmethod
    async def get_dashboard_exams_cohorts(
        self,
        scope: DashboardAccessScope,
        filters: DashboardFilters,
    ) -> dict[str, typing.Any]:
        """Return exam, class, and school comparison metrics under active filters."""

    @abc.abstractmethod
    async def list_dashboard_export_rows(
        self,
        scope: DashboardAccessScope,
        filters: DashboardFilters,
        kpi_config: DashboardKpiConfig,
        *,
        max_rows: int,
    ) -> list[dict[str, typing.Any]]:
        """Return capped student performance rows for CSV export."""
