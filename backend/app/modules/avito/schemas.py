from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, SecretStr, StringConstraints, field_validator

from app.shared.base_schema import StrictModel
from app.shared.identifiers import normalize_phone

Branch = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class Templates(StrictModel):
    address: str = Field(default="", max_length=1000)
    hours: str = Field(default="", max_length=1000)
    booking: str = Field(default="", max_length=1000)
    price_enabled: bool = False


class ProfileInput(StrictModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    account_id: int | None = Field(default=None, gt=0, le=9_223_372_036_854_775_807)
    client_id: SecretStr | None = None
    client_secret: SecretStr | None = None
    branches: list[Branch] = Field(min_length=1, max_length=12)
    branch_mechanics: dict[Branch, list[Annotated[int, Field(gt=0)]]] = Field(
        default_factory=dict, max_length=12
    )
    grants: dict[str, list[Branch]] = Field(default_factory=dict, max_length=120)
    templates: Templates = Field(default_factory=Templates)
    bot_enabled: bool = False
    external_bot_disabled: bool = False


class RemoteMessage(StrictModel):
    id: str = Field(min_length=1, max_length=150)
    text: str = Field(default="", max_length=10000)
    at: AwareDatetime
    direction: Literal["incoming", "outgoing"]
    author_id: str | None = Field(default=None, max_length=100)
    author: str = Field(default="", max_length=255)


class RemoteChat(StrictModel):
    id: str = Field(min_length=1, max_length=150)
    participant_id: str | None = Field(default=None, max_length=100)
    participant_name: str = Field(min_length=1, max_length=255)
    item_id: str | None = Field(default=None, max_length=80)
    item_title: str = Field(default="", max_length=255)
    messages: list[RemoteMessage] = Field(default_factory=list, max_length=1100)


class ImportHistory(StrictModel):
    chats: list[RemoteChat] = Field(min_length=1, max_length=50)


class SendMessage(StrictModel):
    text: Text
    operation_key: str = Field(min_length=8, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")


class ChatAction(StrictModel):
    action: Literal["take", "resume", "operator", "close", "read"]


class SelectBranch(StrictModel):
    branch: Branch


class LinkClient(StrictModel):
    client_id: int = Field(gt=0)


class NewClient(StrictModel):
    name: Name
    phone: str = Field(default="", max_length=48)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        value = value.strip()
        if value and not normalize_phone(value):
            raise ValueError("Укажите телефон с кодом страны")
        return value


class LinkOrder(StrictModel):
    order_id: int = Field(gt=0)


class PullHistory(StrictModel):
    start: AwareDatetime
    end: AwareDatetime
    chat_offset: int = Field(default=0, ge=0, le=1000)
    message_offset: int = Field(default=0, ge=0, le=1000, multiple_of=50)
