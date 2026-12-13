from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.base_model import Base, IntPKMixin


class Workshop(Base, IntPKMixin):
    __tablename__ = "workshops"
    __table_args__ = (UniqueConstraint("organization_id", "name"),)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(120))
    config: Mapped[dict] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(default=1)


class Offer(Base, IntPKMixin):
    __tablename__ = "repair_offers"
    __table_args__ = (UniqueConstraint("order_id", "version"),)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="RESTRICT"))
    account_id: Mapped[int] = mapped_column(ForeignKey("client_accounts.id"))
    version: Mapped[int]
    author: Mapped[int]
    details: Mapped[dict] = mapped_column(JSON)
    state: Mapped[str] = mapped_column(String(20), default="pending")
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    decided: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
