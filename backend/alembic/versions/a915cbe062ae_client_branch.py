"""Client home branch, staff status attribution and cancellation reason."""

import sqlalchemy as sa

from alembic import op

revision = "a915cbe062ae"
down_revision = "ab484d2abbc3"


def upgrade():
    op.create_table(
        "order_changes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Integer(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("actor_id", sa.Integer()),
        sa.Column("action", sa.String(12), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("changes", sa.JSON(), nullable=False),
    )
    op.create_index("ix_order_changes_order_id", "order_changes", ["order_id"])
    op.add_column("clients", sa.Column("branch", sa.String(120)))
    op.add_column("dashboard_order_status_events", sa.Column("actor_id", sa.Integer()))
    op.add_column("dashboard_order_status_events", sa.Column("reason", sa.String(400)))


def downgrade():
    op.drop_table("order_changes")
    op.drop_column("dashboard_order_status_events", "reason")
    op.drop_column("dashboard_order_status_events", "actor_id")
    op.drop_column("clients", "branch")
