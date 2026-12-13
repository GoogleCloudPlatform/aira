"""SQLAlchemy model for singleton platform-wide dashboard KPI & sync settings."""

from __future__ import annotations

import datetime

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as psql
from sqlalchemy.orm import Mapped, mapped_column

from api import db
from api.helpers import time_now

_DEFAULT_FLUENCY_TARGET_PCT = 70
_DEFAULT_FLUENCY_INTERVENTION_PCT = 50
_DEFAULT_COMPREHENSION_TARGET_PCT = 70
_DEFAULT_COMPREHENSION_INTERVENTION_PCT = 50
_DEFAULT_INTERVENTION_READING_LEVELS: tuple[str, ...] = (
    "Pré-leitor 1",
    "Pré-leitor 2",
    "Pré-leitor 3",
    "Pré-leitor 4",
)

_DEFAULT_LEVELS_JSONB = (
    """'["Pré-leitor 1", "Pré-leitor 2", "Pré-leitor 3", "Pré-leitor 4"]'::jsonb"""
)


def _default_intervention_levels() -> list[str]:
    return list(_DEFAULT_INTERVENTION_READING_LEVELS)


class DashboardSetting(db.Base):
    """Singleton platform-wide dashboard KPI thresholds and sync metadata (id = 1)."""

    __tablename__ = "dashboard_settings"
    __table_args__ = (
        sa.CheckConstraint("id = 1", name="ck_dashboard_settings_singleton"),
        sa.CheckConstraint(
            "fluency_intervention_pct >= 0 "
            "AND fluency_intervention_pct < fluency_target_pct "
            "AND fluency_target_pct <= 100",
            name="ck_dashboard_settings_fluency_range",
        ),
        sa.CheckConstraint(
            "comprehension_intervention_pct >= 0 "
            "AND comprehension_intervention_pct < comprehension_target_pct "
            "AND comprehension_target_pct <= 100",
            name="ck_dashboard_settings_comprehension_range",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(intervention_reading_levels) = 'array'",
            name="ck_dashboard_settings_levels_array",
        ),
    )

    id: Mapped[int] = mapped_column(sa.SmallInteger, primary_key=True, default=1)
    fluency_target_pct: Mapped[int] = mapped_column(
        sa.SmallInteger,
        nullable=False,
        default=_DEFAULT_FLUENCY_TARGET_PCT,
        server_default=sa.text(str(_DEFAULT_FLUENCY_TARGET_PCT)),
    )
    fluency_intervention_pct: Mapped[int] = mapped_column(
        sa.SmallInteger,
        nullable=False,
        default=_DEFAULT_FLUENCY_INTERVENTION_PCT,
        server_default=sa.text(str(_DEFAULT_FLUENCY_INTERVENTION_PCT)),
    )
    comprehension_target_pct: Mapped[int] = mapped_column(
        sa.SmallInteger,
        nullable=False,
        default=_DEFAULT_COMPREHENSION_TARGET_PCT,
        server_default=sa.text(str(_DEFAULT_COMPREHENSION_TARGET_PCT)),
    )
    comprehension_intervention_pct: Mapped[int] = mapped_column(
        sa.SmallInteger,
        nullable=False,
        default=_DEFAULT_COMPREHENSION_INTERVENTION_PCT,
        server_default=sa.text(str(_DEFAULT_COMPREHENSION_INTERVENTION_PCT)),
    )
    intervention_reading_levels: Mapped[list[str]] = mapped_column(
        psql.JSONB,
        nullable=False,
        default_factory=_default_intervention_levels,
        server_default=sa.text(_DEFAULT_LEVELS_JSONB),
    )
    last_sync_started_at: Mapped[datetime.datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True, default=None
    )
    last_sync_at: Mapped[datetime.datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True, default=None
    )
    last_sync_status: Mapped[str | None] = mapped_column(
        sa.String(32), nullable=True, default=None
    )
    last_sync_rows: Mapped[int | None] = mapped_column(
        sa.Integer, nullable=True, default=None
    )
    last_sync_error: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True, default=None
    )
    updated_at: Mapped[db.DateTime] = mapped_column(
        init=False,
        default_factory=time_now,
        onupdate=time_now,
        server_default=sa.func.now(),
    )
