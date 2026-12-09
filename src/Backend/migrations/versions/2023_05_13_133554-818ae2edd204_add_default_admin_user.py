"""add default admin user (hardcoded seed removed)

Revision ID: 818ae2edd204
Revises: 23190f5d61ae
Create Date: 2023-05-13 13:35:54.531789+00:00

Hardcoded default admin credentials were removed (CWE-798). Existing rows using
the legacy migration password hash are removed in revision c9f4e2a1b7d3, which
also supports opt-in admin provisioning via _INITIAL_ADMIN_EMAIL and
_INITIAL_ADMIN_PASSWORD.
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
