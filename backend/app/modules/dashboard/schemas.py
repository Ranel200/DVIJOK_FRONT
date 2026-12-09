from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from app.shared.base_schema import StrictModel

Key = Annotated[str, StringConstraints(pattern=r"^(order|call|avito):[1-9][0-9]{0,15}$")]
ActionKind = Literal["callback", "confirm", "offer", "ready", "followup"]
Queue = Literal["callbacks", "avito", "no_action", "delivery", "approval", "overdue_tasks"]
Metric = Literal["payments", "visits", "working", "delivery", "approval", "ready", "calls", "avito"]


class DashboardFilters(StrictModel):
    start: date | None = None
    end: date | None = None
    branch: str = Field(default="", max_length=120)


class ActionInput(StrictModel):
    kind: ActionKind
    assignee_id: int = Field(gt=0)
    due_at: AwareDatetime
    operation_key: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,70}$")


class MergeInput(StrictModel):
    source: Key


class MilestoneInput(StrictModel):
    kind: Literal["arrival", "promise", "handover"]
    promised_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def check_deadline(self):
        if self.kind == "promise" and self.promised_at is None:
            raise ValueError("Укажите обещанное время выдачи")
        return self


class SettlementInput(StrictModel):
    external_id: str = Field(min_length=1, max_length=120)
    branch: str = Field(min_length=1, max_length=120)
    order_id: int | None = Field(default=None, gt=0)
    occurred_at: AwareDatetime
    amount: Decimal = Field(max_digits=14, decimal_places=2)


class AccountingImport(StrictModel):
    covered_from: AwareDatetime
    covered_to: AwareDatetime
    payments: list[SettlementInput] = Field(max_length=1000)

    @model_validator(mode="after")
    def check_period(self):
        if self.covered_from >= self.covered_to:
            raise ValueError("Укажите корректный период выгрузки")
        if any(not self.covered_from <= row.occurred_at < self.covered_to for row in self.payments):
            raise ValueError("Оплаты должны входить в период выгрузки")
        ids = [row.external_id for row in self.payments]
        if len(set(ids)) != len(ids):
            raise ValueError("В выгрузке повторяются внешние ID оплат")
        return self
