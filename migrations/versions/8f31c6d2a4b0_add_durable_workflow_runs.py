"""add durable workflow runs

Revision ID: 8f31c6d2a4b0
Revises: d85c3f2a91b7
Create Date: 2026-11-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "8f31c6d2a4b0"
down_revision: str | Sequence[str] | None = "d85c3f2a91b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    status = postgresql.ENUM(
        "pending",
        "running",
        "paused",
        "cancel_requested",
        "cancelled",
        "succeeded",
        "timed_out",
        "dead_letter",
        name="workflow_run_status",
        create_type=False,
    )
    status.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "workflow_runs",
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column(
            "actor_role", postgresql.ENUM(name="user_role", create_type=False), nullable=False
        ),
        sa.Column("thread_id", sa.String(length=80), nullable=False),
        sa.Column("status", status, nullable=False),
        sa.Column("payment_id", sa.Uuid(), nullable=False),
        sa.Column("scenario_run_id", sa.Uuid(), nullable=True),
        sa.Column("current_node", sa.String(length=100), nullable=True),
        sa.Column(
            "next_nodes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("checkpoint_id", sa.String(length=100), nullable=True),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="3", nullable=False),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_owner", sa.String(length=100), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_code", sa.String(length=100), nullable=True),
        sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replay_count", sa.Integer(), server_default="0", nullable=False),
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
        sa.CheckConstraint("attempt_count >= 0", name="ck_workflow_runs_attempt_count_nonnegative"),
        sa.CheckConstraint("max_attempts > 0", name="ck_workflow_runs_max_attempts_positive"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "actor_id"],
            ["users.tenant_id", "users.id"],
            name="fk_workflow_runs_tenant_id_actor_id_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "incident_id"],
            ["incidents.tenant_id", "incidents.id"],
            name="fk_workflow_runs_tenant_id_incident_id_incidents",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_workflow_runs_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_workflow_runs"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_workflow_runs_tenant_id_id"),
        sa.UniqueConstraint(
            "tenant_id", "incident_id", name="uq_workflow_runs_tenant_id_incident_id"
        ),
        sa.UniqueConstraint("thread_id", name="uq_workflow_runs_thread_id"),
    )
    op.create_index("ix_workflow_runs_tenant_status", "workflow_runs", ["tenant_id", "status"])
    op.execute("ALTER TABLE workflow_runs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE workflow_runs FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON workflow_runs "
        "USING (tenant_id = nullif(current_setting('app.current_tenant_id', true), '')::uuid) "
        "WITH CHECK (tenant_id = nullif(current_setting('app.current_tenant_id', true), '')::uuid)"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON workflow_runs TO resolveai_app")


def downgrade() -> None:
    op.drop_index("ix_workflow_runs_tenant_status", table_name="workflow_runs")
    op.drop_table("workflow_runs")
    op.execute("DROP TYPE IF EXISTS workflow_run_status")
