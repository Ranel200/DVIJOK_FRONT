"""Normalized provider events and administrative inputs."""

from typing import Literal

from pydantic import AwareDatetime, Field, field_validator

from app.shared.base_schema import StrictModel
from app.shared.identifiers import normalize_phone

TAGS = ("Уточнял цену", "Записался", "Нужен перезвон", "Отказался")
Tag = Literal["Уточнял цену", "Записался", "Нужен перезвон", "Отказался"]
Direction = Literal["incoming", "outgoing"]
CallStatus = Literal["ringing", "completed", "missed", "failed"]
Outcome = Literal["booked", "unreachable", "declined", "other"]


class CallEvent(StrictModel):
    external_id: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9._:-]+$")
    source: str = Field(default="pbx", pattern=r"^[A-Za-z0-9_-]{1,50}$")
    phone: str = Field(min_length=8, max_length=48)
    started_at: AwareDatetime
    event_at: AwareDatetime | None = None
    branch: str = Field(default="", max_length=120)
    direction: Direction
    status: CallStatus
    recording_ref: str | None = Field(default=None, min_length=1, max_length=250)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        if not normalize_phone(value):
            raise ValueError("Укажите телефон с кодом страны")
        return value.strip()


class ImportCalls(StrictModel):
    calls: list[CallEvent] = Field(min_length=1, max_length=100)


class PhoneInput(StrictModel):
    phone: str = Field(min_length=1, max_length=48)
    name: str = Field(default="", max_length=120)
    label: str = Field(default="", max_length=120)
    primary: bool = False

    _validate_phone = field_validator("phone")(CallEvent.validate_phone.__func__)


class CallbackInput(StrictModel):
    assignee_id: int = Field(gt=0)
    due_at: AwareDatetime


class CallbackResult(StrictModel):
    outcome: Outcome
    due_at: AwareDatetime | None = None


class TagsInput(StrictModel):
    tags: list[Tag] = Field(max_length=4)


class LinkClient(StrictModel):
    client_id: int = Field(gt=0)


class LinkOrder(StrictModel):
    order_id: int = Field(gt=0)


class NewClient(StrictModel):
    name: str = Field(min_length=1, max_length=255, pattern=r"\S")


class SipInput(StrictModel):
    sip_domain: str = Field(
        default="",
        max_length=253,
        pattern=r"^(?:[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*(?::[0-9]{1,5})?)?$",
    )

    @field_validator("sip_domain")
    @classmethod
    def validate_port(cls, value: str) -> str:
        if ":" in value and not 1 <= int(value.rsplit(":", 1)[1]) <= 65535:
            raise ValueError("Порт должен быть от 1 до 65535")
        return value
