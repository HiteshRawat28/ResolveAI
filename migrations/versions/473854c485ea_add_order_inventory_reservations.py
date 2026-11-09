"""add order inventory reservations

Revision ID: 473854c485ea
Revises: a46258ad91bd
Create Date: 2026-11-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "473854c485ea"
down_revision: str | None = "a46258ad91bd"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        op.f("uq_simulated_inventory_items_tenant_id_id"),
        "simulated_inventory_items",
        ["tenant_id", "id"],
    )
    op.create_unique_constraint(
        op.f("uq_simulated_orders_tenant_id_id"),
        "simulated_orders",
        ["tenant_id", "id"],
    )
    op.create_table(
        "simulated_inventory_reservations",
        sa.Column("inventory_item_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("active", "released", name="simulated_reservation_status"),
            nullable=False,
        ),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "quantity >= 0",
            name=op.f("ck_simulated_inventory_reservations_quantity_nonnegative"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "inventory_item_id"],
            ["simulated_inventory_items.tenant_id", "simulated_inventory_items.id"],
            name=op.f(
                "fk_simulated_inventory_reservations_tenant_id_inventory_item_id_"
                "simulated_inventory_items"
            ),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["simulated_orders.tenant_id", "simulated_orders.id"],
            name=op.f("fk_simulated_inventory_reservations_tenant_id_order_id_simulated_orders"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_simulated_inventory_reservations")),
        sa.UniqueConstraint(
            "tenant_id",
            "id",
            name=op.f("uq_simulated_inventory_reservations_tenant_id_id"),
        ),
    )
    op.create_index(
        "ix_simulated_reservations_tenant_order_status",
        "simulated_inventory_reservations",
        ["tenant_id", "order_id", "status"],
        unique=False,
    )
    op.execute(sa.text("ALTER TABLE simulated_inventory_reservations ENABLE ROW LEVEL SECURITY"))
    op.execute(sa.text("ALTER TABLE simulated_inventory_reservations FORCE ROW LEVEL SECURITY"))
    op.execute(
        sa.text(
            "CREATE POLICY tenant_isolation ON simulated_inventory_reservations "
            "USING (tenant_id = nullif(current_setting('app.current_tenant_id', true), '')::uuid) "
            "WITH CHECK (tenant_id = nullif("
            "current_setting('app.current_tenant_id', true), '')::uuid)"
        )
    )
    op.execute(
        sa.text("GRANT SELECT, INSERT, UPDATE ON simulated_inventory_reservations TO resolveai_app")
    )


def downgrade() -> None:
    op.drop_index(
        "ix_simulated_reservations_tenant_order_status",
        table_name="simulated_inventory_reservations",
    )
    op.drop_table("simulated_inventory_reservations")
    op.drop_constraint(
        op.f("uq_simulated_orders_tenant_id_id"),
        "simulated_orders",
        type_="unique",
    )
    op.drop_constraint(
        op.f("uq_simulated_inventory_items_tenant_id_id"),
        "simulated_inventory_items",
        type_="unique",
    )
    op.execute(sa.text("DROP TYPE IF EXISTS simulated_reservation_status"))
