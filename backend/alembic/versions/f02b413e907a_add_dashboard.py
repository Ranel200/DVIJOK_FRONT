"""Store dashboard engagement links, milestones and confirmed settlements."""

import sqlalchemy as sa

from alembic import op

revision = "f02b413e907a"
down_revision = "d24ae8a5125c"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "dashboard_journey_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Integer(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_key", sa.String(48), nullable=False),
        sa.Column("journey_key", sa.String(48), nullable=False),
        sa.UniqueConstraint("organization_id", "source_key", name="uq_journey_source"),
    )
    op.create_index(
        "ix_journey_group", "dashboard_journey_links", ["organization_id", "journey_key"]
    )
    op.create_table(
        "dashboard_order_milestones",
        sa.Column(
            "order_id",
            sa.Integer(),
            sa.ForeignKey("orders.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("arrived_at", sa.DateTime(timezone=True)),
        sa.Column("promised_at", sa.DateTime(timezone=True)),
        sa.Column("handed_over_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "dashboard_order_status_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "order_id", sa.Integer(), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_dashboard_order_status_events_order_id", "dashboard_order_status_events", ["order_id"]
    )
    op.create_table(
        "dashboard_accounting_sync",
        sa.Column(
            "organization_id",
            sa.Integer(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("covered_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("covered_to", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "dashboard_settlements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Integer(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("external_id", sa.String(120), nullable=False),
        sa.Column("branch", sa.String(120), nullable=False),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id", ondelete="SET NULL")),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.UniqueConstraint("organization_id", "external_id", name="uq_dashboard_settlement"),
    )
    op.create_index(
        "ix_dashboard_settlement_period",
        "dashboard_settlements",
        ["organization_id", "branch", "occurred_at"],
    )
    op.add_column("tasks", sa.Column("journey_key", sa.String(48)))
    op.add_column("tasks", sa.Column("action_due_at", sa.DateTime(timezone=True)))
    op.add_column("tasks", sa.Column("action_key", sa.String(70)))
    op.create_index("ix_tasks_journey", "tasks", ["organization_id", "journey_key"])
    op.create_index(
        "uq_tasks_journey_action", "tasks", ["organization_id", "action_key"], unique=True
    )


def downgrade():
    op.drop_index("uq_tasks_journey_action", table_name="tasks")
    op.drop_index("ix_tasks_journey", table_name="tasks")
    for column in ("action_key", "action_due_at", "journey_key"):
        op.drop_column("tasks", column)
    op.drop_table("dashboard_settlements")
    op.drop_table("dashboard_accounting_sync")
    op.drop_table("dashboard_order_status_events")
    op.drop_table("dashboard_order_milestones")
    op.drop_table("dashboard_journey_links")
