"""Call journal and per-workshop telephony configuration."""

import datetime as dt

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.base_model import Base, IntPKMixin, TimestampMixin


class TelephonySettings(Base):
    __tablename__ = "call_center_telephony"

    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    sip_domain: Mapped[str] = mapped_column(String(253), default="")
    webhook_digest: Mapped[str | None] = mapped_column(String(64))


class Call(Base, IntPKMixin, TimestampMixin):
    __tablename__ = "call_center_calls"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "source", "external_id", name="uq_call_center_external"
        ),
        Index("ix_call_center_journal", "organization_id", "started_at", "id"),
    )

    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    external_id: Mapped[str] = mapped_column(String(120))
    source: Mapped[str] = mapped_column(String(50))
    branch: Mapped[str] = mapped_column(String(120), default="")
    phone: Mapped[str] = mapped_column(String(48))
    normalized_phone: Mapped[str] = mapped_column(String(20), index=True)
    started_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    event_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    direction: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(12))
    client_id: Mapped[int | None] = mapped_column(
        ForeignKey("clients.id", ondelete="SET NULL"), index=True
    )
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("orders.id", ondelete="SET NULL"), index=True
    )
    recording_ref: Mapped[str | None] = mapped_column(String(250))
    analysis_status: Mapped[str] = mapped_column(String(15), default="unavailable", index=True)
    analysis_claim: Mapped[str | None] = mapped_column(String(36))
    analysis_started_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    summary: Mapped[str | None] = mapped_column(Text)
    ai_tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    added_tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    removed_tags: Mapped[list[str]] = mapped_column(JSON, default=list)


class CallRecording(Base):
    __tablename__ = "call_center_recordings"

    call_id: Mapped[int] = mapped_column(
        ForeignKey("call_center_calls.id", ondelete="CASCADE"), primary_key=True
    )
    content_type: Mapped[str] = mapped_column(String(30))
    digest: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary)
