"""Add Avito profiles and the message journal."""

import sqlalchemy as sa

from alembic import op

revision = "bc9501a4e7f2"
down_revision = "a6c91e700d31"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "avito_profiles",
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=True),
        sa.Column("encrypted_credentials", sa.Text(), nullable=True),
        sa.Column("demo", sa.Boolean(), nullable=False),
        sa.Column("connected", sa.Boolean(), nullable=False),
        sa.Column("sync_error", sa.Boolean(), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("branches", sa.JSON(), nullable=False),
        sa.Column("grants", sa.JSON(), nullable=False),
        sa.Column("bot_enabled", sa.Boolean(), nullable=False),
        sa.Column("bot_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("templates", sa.JSON(), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id"),
    )
    op.create_index(
        op.f("ix_avito_profiles_organization_id"),
        "avito_profiles",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "avito_chats",
        sa.Column("profile_id", sa.Integer(), nullable=False),
        sa.Column("external_id", sa.String(length=150), nullable=False),
        sa.Column("participant_id", sa.String(length=100), nullable=True),
        sa.Column("participant_name", sa.String(length=255), nullable=False),
        sa.Column("item_id", sa.String(length=80), nullable=True),
        sa.Column("item_title", sa.String(length=255), nullable=False),
        sa.Column("branch", sa.String(length=120), nullable=False),
        sa.Column("client_id", sa.Integer(), nullable=True),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("operator_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("unread", sa.Boolean(), nullable=False),
        sa.Column("last_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_text", sa.Text(), nullable=False),
        sa.Column("bot_resumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("remote_last_id", sa.String(length=150), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["operator_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["profile_id"], ["avito_profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("profile_id", "external_id", name="uq_avito_chat_external"),
    )
    op.create_index(
        "ix_avito_chat_inbox", "avito_chats", ["profile_id", "last_at", "id"], unique=False
    )
    op.create_index(op.f("ix_avito_chats_client_id"), "avito_chats", ["client_id"], unique=False)
    op.create_index(op.f("ix_avito_chats_order_id"), "avito_chats", ["order_id"], unique=False)
    op.create_table(
        "avito_messages",
        sa.Column("chat_id", sa.Integer(), nullable=False),
        sa.Column("external_id", sa.String(length=150), nullable=True),
        sa.Column("operation_key", sa.String(length=160), nullable=True),
        sa.Column("external_author_id", sa.String(length=100), nullable=True),
        sa.Column("author", sa.String(length=255), nullable=False),
        sa.Column("origin", sa.String(length=12), nullable=False),
        sa.Column("direction", sa.String(length=12), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["chat_id"], ["avito_chats.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("chat_id", "external_id", name="uq_avito_message_external"),
        sa.UniqueConstraint("chat_id", "operation_key", name="uq_avito_message_operation"),
    )
    op.create_index(op.f("ix_avito_messages_status"), "avito_messages", ["status"], unique=False)
    op.create_index(
        "ix_avito_messages_thread", "avito_messages", ["chat_id", "sent_at", "id"], unique=False
    )


def downgrade():
    op.drop_index("ix_avito_messages_thread", table_name="avito_messages")
    op.drop_index(op.f("ix_avito_messages_status"), table_name="avito_messages")
    op.drop_table("avito_messages")
    op.drop_index(op.f("ix_avito_chats_order_id"), table_name="avito_chats")
    op.drop_index(op.f("ix_avito_chats_client_id"), table_name="avito_chats")
    op.drop_index("ix_avito_chat_inbox", table_name="avito_chats")
    op.drop_table("avito_chats")
    op.drop_index(op.f("ix_avito_profiles_organization_id"), table_name="avito_profiles")
    op.drop_table("avito_profiles")
