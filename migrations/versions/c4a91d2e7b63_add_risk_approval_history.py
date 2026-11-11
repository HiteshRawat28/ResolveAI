"""add risk approval history

Revision ID: c4a91d2e7b63
Revises: 8f31c6d2a4b0
Create Date: 2026-11-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c4a91d2e7b63"
down_revision: str | Sequence[str] | None = "8f31c6d2a4b0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TYPE approval_status ADD VALUE IF NOT EXISTS 'request_changes'")
    op.add_column("approval_requests", sa.Column("plan_hash", sa.String(length=64), nullable=True))
    op.add_column(
        "approval_requests",
        sa.Column(
            "risk_reasons",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.execute(
        "UPDATE approval_requests AS approval SET plan_hash = plan.plan_hash "
        "FROM resolution_plans AS plan "
        "WHERE plan.tenant_id = approval.tenant_id "
        "AND plan.id = approval.resolution_plan_id"
    )
    op.alter_column("approval_requests", "plan_hash", nullable=False)
    op.create_table(
        "approval_audit_events",
        sa.Column("approval_request_id", sa.Uuid(), nullable=False),
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column("plan_hash", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=50), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("from_status", sa.String(length=50), nullable=True),
        sa.Column("to_status", sa.String(length=50), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "actor_id"],
            ["users.tenant_id", "users.id"],
            name="fk_approval_audit_actor",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "approval_request_id"],
            ["approval_requests.tenant_id", "approval_requests.id"],
            name="fk_approval_audit_request",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "incident_id"],
            ["incidents.tenant_id", "incidents.id"],
            name="fk_approval_audit_incident",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_approval_audit_tenant", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_approval_audit_events"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_approval_audit_events_tenant_id_id"),
    )
    op.create_index(
        "ix_approval_audit_tenant_request",
        "approval_audit_events",
        ["tenant_id", "approval_request_id"],
    )
    op.execute("ALTER TABLE approval_audit_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE approval_audit_events FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON approval_audit_events "
        "USING (tenant_id = nullif(current_setting('app.current_tenant_id', true), '')::uuid) "
        "WITH CHECK (tenant_id = nullif(current_setting('app.current_tenant_id', true), '')::uuid)"
    )
    op.execute("GRANT SELECT, INSERT ON approval_audit_events TO resolveai_app")
    op.execute(
        "CREATE FUNCTION prevent_approval_audit_mutation() RETURNS trigger "
        "LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'approval audit is append-only'; END; $$"
    )
    op.execute(
        "CREATE TRIGGER approval_audit_immutable BEFORE UPDATE OR DELETE ON approval_audit_events "
        "FOR EACH ROW EXECUTE FUNCTION prevent_approval_audit_mutation()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS approval_audit_immutable ON approval_audit_events")
    op.execute("DROP FUNCTION IF EXISTS prevent_approval_audit_mutation()")
    op.drop_index("ix_approval_audit_tenant_request", table_name="approval_audit_events")
    op.drop_table("approval_audit_events")
    op.drop_column("approval_requests", "risk_reasons")
    op.drop_column("approval_requests", "plan_hash")
