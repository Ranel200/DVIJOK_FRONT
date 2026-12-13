"""Engagement membership, explicit visit milestones and imported settlements."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Index, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.base_model import Base, IntPKMixin


class JourneyLink(Base, IntPKMixin):
    __tablename__ = "dashboard_journey_links"
    __table_args__ = (
        UniqueConstraint("organization_id", "source_key", name="uq_journey_source"),
        Index("ix_journey_group", "organization_id", "journey_key"),
    )

    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    source_key: Mapped[str] = mapped_column(String(48))
    journey_key: Mapped[str] = mapped_column(String(48))


class OrderMilestone(Base):
    __tablename__ = "dashboard_order_milestones"

    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True
    )
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    promised_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    handed_over_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OrderStatusEvent(Base, IntPKMixin):
    __tablename__ = "dashboard_order_status_events"
    actor_id: Mapped[int | None]
    reason: Mapped[str | None] = mapped_column(String(400))

    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(24))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PaymentCoverage(Base, IntPKMixin):
    __tablename__ = "payment_coverage"

    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    covered_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    covered_to: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AccountingSync(Base):
    __tablename__ = "dashboard_accounting_sync"

    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    covered_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    covered_to: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Settlement(Base, IntPKMixin):
    __tablename__ = "dashboard_settlements"
    __table_args__ = (
        UniqueConstraint("organization_id", "external_id", name="uq_dashboard_settlement"),
        Index("ix_dashboard_settlement_period", "organization_id", "branch", "occurred_at"),
    )

    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    external_id: Mapped[str] = mapped_column(String(120))
    branch: Mapped[str] = mapped_column(String(120))
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
