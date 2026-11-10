"""add supervisor agent role

Revision ID: d85c3f2a91b7
Revises: 473854c485ea
Create Date: 2026-11-10
"""

from collections.abc import Sequence

from alembic import op

revision: str = "d85c3f2a91b7"
down_revision: str | Sequence[str] | None = "473854c485ea"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TYPE agent_role ADD VALUE IF NOT EXISTS 'supervisor' BEFORE 'investigator'")


def downgrade() -> None:
    # PostgreSQL enum-value removal requires recreating the type and every dependent column.
    # Retaining an unused value is safer than a destructive table rewrite.
    pass
