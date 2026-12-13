"""Avito profiles, their tenant-owned conversations and the message outbox."""

import datetime as dt

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.base_model import Base, IntPKMixin, TimestampMixin


class AvitoProfile(Base, IntPKMixin, TimestampMixin):
    __tablename__ = "avito_profiles"

    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    poll_offset: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    account_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    encrypted_credentials: Mapped[str | None] = mapped_column(Text)
    demo: Mapped[bool] = mapped_column(Boolean, default=False)
    connected: Mapped[bool] = mapped_column(Boolean, default=False)
    sync_error: Mapped[bool] = mapped_column(Boolean, default=False)
    synced_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    branches: Mapped[list[str]] = mapped_column(JSON, default=list)
    branch_mechanics: Mapped[dict[str, list[int]]] = mapped_column(JSON, default=dict)
    grants: Mapped[dict[str, list[str]]] = mapped_column(JSON, default=dict)
    bot_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    bot_since: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    templates: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)


class AvitoChat(Base, IntPKMixin, TimestampMixin):
    __tablename__ = "avito_chats"
    __table_args__ = (
        UniqueConstraint("profile_id", "external_id", name="uq_avito_chat_external"),
        Index("ix_avito_chat_inbox", "profile_id", "last_at", "id"),
    )

    profile_id: Mapped[int] = mapped_column(ForeignKey("avito_profiles.id", ondelete="CASCADE"))
    external_id: Mapped[str] = mapped_column(String(150))
    participant_id: Mapped[str | None] = mapped_column(String(100))
    participant_name: Mapped[str] = mapped_column(String(255))
    item_id: Mapped[str | None] = mapped_column(String(80))
    item_title: Mapped[str] = mapped_column(String(255), default="")
    branch: Mapped[str] = mapped_column(String(120), default="")
    client_id: Mapped[int | None] = mapped_column(
        ForeignKey("clients.id", ondelete="SET NULL"), index=True
    )
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("orders.id", ondelete="SET NULL"), index=True
    )
    operator_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), default="bot")
    unread: Mapped[bool] = mapped_column(Boolean, default=False)
    last_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    last_text: Mapped[str] = mapped_column(Text, default="")
    bot_resumed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    remote_last_id: Mapped[str | None] = mapped_column(String(150))


class AvitoMessage(Base, IntPKMixin, TimestampMixin):
    __tablename__ = "avito_messages"
    __table_args__ = (
        UniqueConstraint("chat_id", "external_id", name="uq_avito_message_external"),
        UniqueConstraint("chat_id", "operation_key", name="uq_avito_message_operation"),
        Index("ix_avito_messages_thread", "chat_id", "sent_at", "id"),
    )

    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("orders.id", ondelete="SET NULL"), index=True
    )
    chat_id: Mapped[int] = mapped_column(ForeignKey("avito_chats.id", ondelete="CASCADE"))
    external_id: Mapped[str | None] = mapped_column(String(150))
    operation_key: Mapped[str | None] = mapped_column(String(160))
    external_author_id: Mapped[str | None] = mapped_column(String(100))
    author: Mapped[str] = mapped_column(String(255))
    origin: Mapped[str] = mapped_column(String(12))
    direction: Mapped[str] = mapped_column(String(12))
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), index=True)
    sent_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    attempt_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
