"""add default admin user (hardcoded seed removed)

Revision ID: 818ae2edd204
Revises: 23190f5d61ae
Create Date: 2023-05-13 13:35:54.531789+00:00

Legacy unused copy kept aligned with migrations/versions/ with hardcoded
default admin credentials removed (CWE-798).
"""

from __future__ import annotations

# revision identifiers, used by Alembic.
revision: str = "818ae2edd204"
down_revision: str = "23190f5d61ae"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
