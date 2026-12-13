"""pilot_fixes

Revision ID: ab484d2abbc3
Revises: f02b413e907a
Create Date: 2026-12-12 22:42:24.496611
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "ab484d2abbc3"
down_revision: str | None = "f02b413e907a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "payment_coverage",
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("covered_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("covered_to", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_payment_coverage_organization_id"),
        "payment_coverage",
        ["organization_id"],
        unique=False,
    )
    op.execute(
        "INSERT INTO payment_coverage (organization_id, covered_from, covered_to) "
        "SELECT organization_id, covered_from, covered_to FROM dashboard_accounting_sync"
    )
    op.execute(
        "DELETE FROM schedule_slots WHERE order_id IN "
        "(SELECT id FROM orders WHERE status='CANCELLED')"
    )
    op.add_column("avito_messages", sa.Column("order_id", sa.Integer(), nullable=True))
    op.create_index(
        op.f("ix_avito_messages_order_id"), "avito_messages", ["order_id"], unique=False
    )
    op.create_foreign_key(
        "fk_avito_message_order",
        "avito_messages",
        "orders",
        ["order_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column(
        "avito_profiles", sa.Column("poll_offset", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column("client_accounts", sa.Column("email", sa.String(length=320), nullable=True))
    op.add_column("orders", sa.Column("branch", sa.String(length=120), nullable=True))
    op.add_column("orders", sa.Column("operation_key", sa.String(length=96), nullable=True))
    op.add_column("orders", sa.Column("operation_hash", sa.String(length=64), nullable=True))
    op.create_index(op.f("ix_orders_branch"), "orders", ["branch"], unique=False)
    op.create_unique_constraint(
        "uq_order_operation", "orders", ["organization_id", "operation_key"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_order_operation", "orders", type_="unique")
    op.drop_index(op.f("ix_orders_branch"), table_name="orders")
    op.drop_column("orders", "operation_hash")
    op.drop_column("orders", "operation_key")
    op.drop_column("orders", "branch")
    op.drop_column("client_accounts", "email")
    op.drop_column("avito_profiles", "poll_offset")
    op.drop_constraint("fk_avito_message_order", "avito_messages", type_="foreignkey")
    op.drop_index(op.f("ix_avito_messages_order_id"), table_name="avito_messages")
    op.drop_column("avito_messages", "order_id")
    op.drop_index(op.f("ix_payment_coverage_organization_id"), table_name="payment_coverage")
    op.drop_table("payment_coverage")
