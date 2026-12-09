"""Add the call journal, PBX settings and callback relations."""

import re

import sqlalchemy as sa

from alembic import op

revision = "a6c91e700d31"
down_revision = "fe8a0c2d4b6e"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "call_center_telephony",
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("sip_domain", sa.String(length=253), nullable=False),
        sa.Column("webhook_digest", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("organization_id"),
    )
    op.create_table(
        "call_center_calls",
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("external_id", sa.String(length=120), nullable=False),
        sa.Column("source", sa.String(length=50), nullable=False),
        sa.Column("branch", sa.String(length=120), nullable=False),
        sa.Column("phone", sa.String(length=48), nullable=False),
        sa.Column("normalized_phone", sa.String(length=20), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("direction", sa.String(length=12), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("client_id", sa.Integer(), nullable=True),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("recording_ref", sa.String(length=250), nullable=True),
        sa.Column("analysis_status", sa.String(length=15), nullable=False),
        sa.Column("analysis_claim", sa.String(length=36), nullable=True),
        sa.Column("analysis_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("ai_tags", sa.JSON(), nullable=False),
        sa.Column("added_tags", sa.JSON(), nullable=False),
        sa.Column("removed_tags", sa.JSON(), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id", "source", "external_id", name="uq_call_center_external"
        ),
    )
    op.create_index(
        op.f("ix_call_center_calls_analysis_status"),
        "call_center_calls",
        ["analysis_status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_call_center_calls_client_id"), "call_center_calls", ["client_id"], unique=False
    )
    op.create_index(
        op.f("ix_call_center_calls_normalized_phone"),
        "call_center_calls",
        ["normalized_phone"],
        unique=False,
    )
    op.create_index(
        op.f("ix_call_center_calls_order_id"), "call_center_calls", ["order_id"], unique=False
    )
    op.create_index(
        "ix_call_center_journal",
        "call_center_calls",
        ["organization_id", "started_at", "id"],
        unique=False,
    )
    op.create_table(
        "call_center_recordings",
        sa.Column("call_id", sa.Integer(), nullable=False),
        sa.Column("content_type", sa.String(length=30), nullable=False),
        sa.Column("digest", sa.String(length=64), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(["call_id"], ["call_center_calls.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("call_id"),
    )
    op.create_table(
        "client_phones",
        sa.Column("client_id", sa.Integer(), nullable=False),
        sa.Column("phone", sa.String(length=48), nullable=False),
        sa.Column("normalized_phone", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("client_id", "normalized_phone", name="uq_client_phone_number"),
    )
    op.create_index(
        op.f("ix_client_phones_normalized_phone"),
        "client_phones",
        ["normalized_phone"],
        unique=False,
    )
    op.add_column("clients", sa.Column("normalized_phone", sa.String(length=20), nullable=True))
    op.create_index(
        op.f("ix_clients_normalized_phone"), "clients", ["normalized_phone"], unique=False
    )
    op.add_column("tasks", sa.Column("call_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_tasks_call_id", "tasks", "call_center_calls", ["call_id"], ["id"], ondelete="SET NULL"
    )
    op.add_column("tasks", sa.Column("callback_due_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tasks", sa.Column("callback_outcome", sa.String(length=16), nullable=True))
    op.create_index(op.f("ix_tasks_call_id"), "tasks", ["call_id"], unique=False)
    op.create_index(
        "uq_tasks_open_callback",
        "tasks",
        ["call_id"],
        unique=True,
        postgresql_where=sa.text("call_id IS NOT NULL AND status <> 'DONE'"),
        sqlite_where=sa.text("call_id IS NOT NULL AND status <> 'DONE'"),
    )
    # Backfill the legacy number without changing its original display value.
    connection = op.get_bind()
    if connection.dialect.name == "postgresql":
        op.execute(
            sa.text("""
            UPDATE clients SET normalized_phone = CASE
              WHEN length(digits.number) = 10 THEN '+7' || digits.number
              WHEN length(digits.number) = 11 AND left(digits.number, 1) IN ('7', '8')
                THEN '+7' || substr(digits.number, 2)
              WHEN left(trim(digits.phone), 1) = '+' AND length(digits.number) BETWEEN 8 AND 15
                THEN '+' || digits.number
              ELSE NULL END
            FROM (
              SELECT id, phone, regexp_replace(phone, '[^0-9]', '', 'g') AS number
              FROM clients WHERE trim(phone) ~ '^[+0-9[:space:]().-]+$'
            ) AS digits
            WHERE clients.id = digits.id
        """)
        )
    else:
        for row in connection.execute(sa.text("SELECT id, phone FROM clients")).fetchall():
            raw = row.phone.strip()
            if not re.fullmatch(r"[+\d\s().-]+", raw):
                continue
            digits = re.sub(r"\D+", "", raw)
            if len(digits) == 10:
                phone = "+7" + digits
            elif len(digits) == 11 and digits[0] in "78":
                phone = "+7" + digits[1:]
            elif raw.startswith("+") and 8 <= len(digits) <= 15:
                phone = "+" + digits
            else:
                continue
            connection.execute(
                sa.text("UPDATE clients SET normalized_phone = :phone WHERE id = :id"),
                {"phone": phone, "id": row.id},
            )


def downgrade():
    op.drop_index(
        "uq_tasks_open_callback",
        table_name="tasks",
        postgresql_where=sa.text("call_id IS NOT NULL AND status <> 'DONE'"),
        sqlite_where=sa.text("call_id IS NOT NULL AND status <> 'DONE'"),
    )
    op.drop_index(op.f("ix_tasks_call_id"), table_name="tasks")
    op.drop_column("tasks", "callback_outcome")
    op.drop_column("tasks", "callback_due_at")
    op.drop_constraint("fk_tasks_call_id", "tasks", type_="foreignkey")
    op.drop_column("tasks", "call_id")
    op.drop_index(op.f("ix_clients_normalized_phone"), table_name="clients")
    op.drop_column("clients", "normalized_phone")
    op.drop_index(op.f("ix_client_phones_normalized_phone"), table_name="client_phones")
    op.drop_table("client_phones")
    op.drop_table("call_center_recordings")
    op.drop_index("ix_call_center_journal", table_name="call_center_calls")
    op.drop_index(op.f("ix_call_center_calls_order_id"), table_name="call_center_calls")
    op.drop_index(op.f("ix_call_center_calls_normalized_phone"), table_name="call_center_calls")
    op.drop_index(op.f("ix_call_center_calls_client_id"), table_name="call_center_calls")
    op.drop_index(op.f("ix_call_center_calls_analysis_status"), table_name="call_center_calls")
    op.drop_table("call_center_calls")
    op.drop_table("call_center_telephony")
