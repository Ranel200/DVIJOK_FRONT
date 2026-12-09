"""ORM-модель задачи сотрудника или всей команды."""

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Enum, ForeignKey, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.shared.base_model import Base, IntPKMixin, TimestampMixin
from app.shared.enums import TaskStatus


class Task(Base, IntPKMixin, TimestampMixin):
    __tablename__ = "tasks"
    __table_args__ = (
        Index("ix_tasks_journey", "organization_id", "journey_key"),
        Index("uq_tasks_journey_action", "organization_id", "action_key", unique=True),
        Index(
            "uq_tasks_open_callback",
            "call_id",
            unique=True,
            postgresql_where=text("call_id IS NOT NULL AND status <> 'DONE'"),
            sqlite_where=text("call_id IS NOT NULL AND status <> 'DONE'"),
        ),
    )

    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[TaskStatus] = mapped_column(
        Enum(TaskStatus, native_enum=False, length=20),
        default=TaskStatus.NEW,
        index=True,
    )
    deadline: Mapped[date | None] = mapped_column(Date, index=True)
    assignee_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    call_id: Mapped[int | None] = mapped_column(
        ForeignKey("call_center_calls.id", ondelete="SET NULL"), index=True
    )
    callback_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    callback_outcome: Mapped[str | None] = mapped_column(String(16))

    journey_key: Mapped[str | None] = mapped_column(String(48))
    action_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    action_key: Mapped[str | None] = mapped_column(String(70))

    assignee = relationship("User", foreign_keys=[assignee_id])
