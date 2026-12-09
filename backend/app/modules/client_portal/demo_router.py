"""Phone shortcut to the public sample client portal."""

from fastapi import APIRouter
from pydantic import Field, field_validator

from app.core.config import settings
from app.modules.client_auth.phone import normalize_client_phone
from app.shared.base_schema import StrictModel

router = APIRouter(prefix="/client-demo", tags=["client-demo"])


class DemoPreviewRequest(StrictModel):
    phone: str = Field(max_length=32)

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        return normalize_client_phone(value)


@router.post("/match")
async def match_demo_phone(payload: DemoPreviewRequest) -> dict[str, bool]:
    # This route only selects a public, static preview. No account is looked up.
    return {"show_demo": payload.phone == settings.PUBLIC_CLIENT_DEMO_PHONE}
