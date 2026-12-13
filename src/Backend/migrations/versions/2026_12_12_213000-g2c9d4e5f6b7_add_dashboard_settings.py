"""add dashboard_settings singleton table

Revision ID: g2c9d4e5f6b7
Revises: f1b8c3d4e5a6
Create Date: 2026-12-12 21:30:00.000000

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "g2c9d4e5f6b7"
down_revision = "f1b8c3d4e5a6"
branch_labels = None
depends_on = None

_DEFAULT_LEVELS_LITERAL = (
    '\'["Pré-leitor 1", "Pré-leitor 2", "Pré-leitor 3", "Pré-leitor 4"]\'::jsonb'
)


def upgrade() -> None:
    op.create_table(
        "dashboard_settings",
        sa.Column("id", sa.SmallInteger(), primary_key=True),
        sa.Column(
            "fluency_target_pct",
            sa.SmallInteger(),
            nullable=False,
            server_default=sa.text("70"),
        ),
        sa.Column(
            "fluency_intervention_pct",
            sa.SmallInteger(),
            nullable=False,
            server_default=sa.text("50"),
        ),
        sa.Column(
            "comprehension_target_pct",
            sa.SmallInteger(),
            nullable=False,
            server_default=sa.text("70"),
        ),
        sa.Column(
            "comprehension_intervention_pct",
            sa.SmallInteger(),
            nullable=False,
            server_default=sa.text("50"),
        ),
        sa.Column(
            "intervention_reading_levels",
            postgresql.JSONB(),  # type: ignore[no-untyped-call]
            nullable=False,
            server_default=sa.text(_DEFAULT_LEVELS_LITERAL),
        ),
        sa.Column("last_sync_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_status", sa.String(length=32), nullable=True),
        sa.Column("last_sync_rows", sa.Integer(), nullable=True),
        sa.Column("last_sync_error", sa.Text(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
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
    op.execute(
        """
        INSERT INTO dashboard_settings (
            id,
            fluency_target_pct,
            fluency_intervention_pct,
            comprehension_target_pct,
            comprehension_intervention_pct,
            intervention_reading_levels
        )
        VALUES (
            1,
            70,
            50,
            70,
            50,
            '["Pré-leitor 1", "Pré-leitor 2", "Pré-leitor 3", "Pré-leitor 4"]'::jsonb
        )
        ON CONFLICT (id) DO NOTHING
        """
    )


def downgrade() -> None:
    op.drop_table("dashboard_settings")
