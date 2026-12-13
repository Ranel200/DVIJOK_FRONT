"""Administrative endpoints and a normalized, tenant-keyed PBX webhook."""

import hashlib
import hmac
import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import AwareDatetime
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import get_current_user, require_feature, require_owner
from app.core.exceptions import BusinessRuleError, UnauthorizedError
from app.modules.call_center.models import Call, CallRecording, TelephonySettings
from app.modules.call_center.schemas import (
    TAGS,
    CallbackInput,
    CallbackResult,
    CallEvent,
    ImportCalls,
    LinkClient,
    LinkOrder,
    NewClient,
    PhoneInput,
    SipInput,
    Tag,
    TagsInput,
)
from app.modules.call_center.service import CallCenterService
from app.modules.crm.schemas import CrmOrderRead, CrmOrderWrite
from app.modules.crm.service import CrmService
from app.modules.orders.models import Order
from app.modules.orders.repository import OrderRepository
from app.modules.organizations.models import Organization
from app.modules.tasks.service import TaskService
from app.modules.users.models import User
from app.shared.enums import UserRole

operator = require_feature("call-center", UserRole.ADMIN, UserRole.MANAGER)
crm_access = require_feature("crm", UserRole.ADMIN, UserRole.MANAGER)
tasks_access = require_feature("tasks", UserRole.ADMIN, UserRole.MANAGER)
router = APIRouter(prefix="/call-center", tags=["call-center"], dependencies=[Depends(operator)])
webhook_router = APIRouter(prefix="/call-center/webhook", tags=["call-center-webhook"])
Db = Annotated[AsyncSession, Depends(get_db, scope="function")]
Actor = Annotated[User, Depends(get_current_user)]


async def service(db: Db, actor: Actor) -> CallCenterService:
    from app.modules.dashboard.scope import Scope

    scope = await Scope.load(db, actor)
    svc = CallCenterService(db, actor.organization_id)
    if not actor.is_owner and (
        scope.has_directory or scope.profiles or scope.named_branches - {"Основной филиал"}
    ):
        svc.allowed_branches = scope.branches
    return svc


Service = Annotated[CallCenterService, Depends(service)]


@router.get("/calls")
async def calls(
    svc: Service,
    tab: Literal["all", "missed", "callbacks"] = "all",
    query: Annotated[str, Query(max_length=120)] = "",
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
    branch: Annotated[str, Query(max_length=120)] = "",
    direction: Literal["", "incoming", "outgoing", "missed"] = "",
    tags: Annotated[list[Tag] | None, Query(max_length=4)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
):
    return await svc.list(
        tab=tab,
        query=query.strip(),
        start=start,
        end=end,
        branch=branch,
        direction=direction,
        tags=tags,
        offset=offset,
        limit=limit,
    )


@router.get("/meta")
async def meta(svc: Service, actor: Actor):
    branches = (
        await svc.db.scalars(
            select(Call.branch)
            .where(
                svc.visibility(),
                Call.branch != "",
            )
            .distinct()
            .order_by(Call.branch)
        )
    ).all()
    config = await svc.db.get(TelephonySettings, svc.organization_id)
    return {
        "branches": branches,
        "tags": TAGS,
        "booked_count": await svc.booked_count(),
        "organization": (await svc.db.get(Organization, svc.organization_id)).name,
        "employees": await TaskService(svc.db, actor).employees(),
        "sip_domain": config.sip_domain if config else "",
        "analysis_enabled": bool(settings.CALL_CENTER_AI_KEY),
    }


@router.get("/clients", dependencies=[Depends(crm_access)])
async def search_clients(svc: Service, query: Annotated[str, Query(max_length=120)] = ""):
    return await svc.search_clients(query.strip())


@router.get("/calls/{call_id}")
async def detail(call_id: int, svc: Service):
    return await svc.detail(call_id)


@router.put("/calls/{call_id}/client", dependencies=[Depends(crm_access)])
async def link_client(call_id: int, data: LinkClient, svc: Service):
    await svc.link_client(call_id, data.client_id)
    return await svc.detail(call_id)


@router.post("/calls/{call_id}/client", dependencies=[Depends(crm_access)])
async def create_client(call_id: int, data: NewClient, svc: Service):
    await svc.create_client(call_id, data.name)
    return await svc.detail(call_id)


@router.post("/clients/{client_id}/phones", dependencies=[Depends(crm_access)])
async def create_phone(client_id: int, data: PhoneInput, svc: Service):
    return await svc.save_phone(client_id, None, data)


@router.put("/clients/{client_id}/phones/{phone_id}", dependencies=[Depends(crm_access)])
async def edit_phone(client_id: int, phone_id: int, data: PhoneInput, svc: Service):
    return await svc.save_phone(client_id, phone_id, data)


@router.put("/calls/{call_id}/callback", dependencies=[Depends(tasks_access)])
async def assign_callback(call_id: int, data: CallbackInput, svc: Service, actor: Actor):
    await svc.assign_callback(call_id, data, actor)
    return await svc.detail(call_id)


@router.post("/calls/{call_id}/callback/result", dependencies=[Depends(tasks_access)])
async def finish_callback(call_id: int, data: CallbackResult, svc: Service):
    await svc.finish_callback(call_id, data)
    return await svc.detail(call_id)


@router.put("/calls/{call_id}/tags")
async def update_tags(call_id: int, data: TagsInput, svc: Service):
    await svc.update_tags(call_id, data.tags)
    return await svc.detail(call_id)


@router.put("/calls/{call_id}/order", dependencies=[Depends(crm_access)])
async def link_order(call_id: int, data: LinkOrder, svc: Service):
    await svc.link_order(call_id, data.order_id)
    await svc.db.flush()
    return await svc.detail(call_id)


@router.post(
    "/calls/{call_id}/order", response_model=CrmOrderRead, dependencies=[Depends(crm_access)]
)
async def book(call_id: int, data: CrmOrderWrite, svc: Service, actor: Actor):
    call = await svc.call(call_id, lock=True)
    crm = CrmService(OrderRepository(svc.db, svc.organization_id), actor)
    if call.order_id is not None:
        return await crm.get(call.order_id)
    if not data.reserve_slot or not data.date or not data.time:
        raise BusinessRuleError("Выберите дату и время записи")
    client = await svc.selected_client(call)
    from app.modules.dashboard.scope import Scope

    scope = await Scope.load(svc.db, actor)
    allowed = {
        mid for mid, branches in scope.mechanic_branches.items() if branches == {call.branch}
    }
    if len(scope.named_branches) > 1 and not allowed:
        raise BusinessRuleError("Назначьте мастеров филиалу перед записью")
    svc.db.info["booking_branch"] = call.branch or None
    order = await crm.create(data, selected_client=client, allowed_mechanic_ids=allowed or None)
    if call.branch:
        saved = await svc.db.get(Order, order.id)
        saved.branch = call.branch
    call.order_id, call.client_id = order.id, client.id
    return order


@router.get(
    "/calls/{call_id}/order", response_model=CrmOrderRead, dependencies=[Depends(crm_access)]
)
async def get_order(call_id: int, svc: Service, actor: Actor):
    call = await svc.call(call_id)
    return await CrmService(OrderRepository(svc.db, svc.organization_id), actor).get(call.order_id)


@router.get("/calls/{call_id}/recording")
async def recording(call_id: int, svc: Service):
    await svc.call(call_id)
    audio = await svc.db.get(CallRecording, call_id)
    if audio is None:
        from app.core.exceptions import NotFoundError

        raise NotFoundError("Запись разговора недоступна")
    return Response(
        content=audio.content,
        media_type=audio.content_type,
        headers={"Cache-Control": "private, no-store"},
    )


@router.post("/calls/{call_id}/reanalyze")
async def reanalyze(call_id: int, svc: Service):
    call = await svc.call(call_id, lock=True)
    if call.status != "completed" or not await svc.db.scalar(
        select(CallRecording.call_id).where(CallRecording.call_id == call_id)
    ):
        raise BusinessRuleError("Нет записи завершённого разговора")
    call.analysis_status, call.analysis_claim = "pending", None
    return await svc.detail(call_id)


@router.post("/import", dependencies=[Depends(require_owner)])
async def import_calls(data: ImportCalls, svc: Service):
    events = sorted(
        data.calls,
        key=lambda event: (event.source, event.external_id, event.event_at or event.started_at),
    )
    return {"call_ids": [(await svc.event(event)).id for event in events]}


async def owner_settings(
    db: Db, actor: Annotated[User, Depends(require_owner)]
) -> TelephonySettings:
    await db.scalar(
        select(Organization.id).where(Organization.id == actor.organization_id).with_for_update()
    )
    config = await db.get(TelephonySettings, actor.organization_id)
    if config is None:
        config = TelephonySettings(organization_id=actor.organization_id, sip_domain="")
        db.add(config)
    return config


@router.get("/telephony")
async def get_telephony(db: Db, actor: Annotated[User, Depends(require_owner)]):
    config = await db.get(TelephonySettings, actor.organization_id)
    return {
        "sip_domain": config.sip_domain if config else "",
        "has_key": bool(config and config.webhook_digest),
        "webhook_path": f"{settings.API_V1_PREFIX}/call-center/webhook/{actor.organization_id}",
    }


@router.put("/telephony")
async def set_telephony(
    data: SipInput, config: Annotated[TelephonySettings, Depends(owner_settings)]
):
    config.sip_domain = data.sip_domain.lower()
    return {"sip_domain": config.sip_domain}


@router.post("/telephony/key")
async def new_webhook_key(config: Annotated[TelephonySettings, Depends(owner_settings)]):
    token = secrets.token_urlsafe(32)
    config.webhook_digest = hashlib.sha256(token.encode()).hexdigest()
    return {"token": token}


async def webhook_service(
    organization_id: int,
    db: Db,
    authorization: Annotated[str, Header(max_length=200)] = "",
) -> CallCenterService:
    config = await db.get(TelephonySettings, organization_id)
    scheme, _, token = authorization.partition(" ")
    if (
        not config
        or not config.webhook_digest
        or scheme.lower() != "bearer"
        or not hmac.compare_digest(
            hashlib.sha256(token.encode()).hexdigest(),
            config.webhook_digest,
        )
    ):
        raise UnauthorizedError("Неверный ключ телефонии")
    return CallCenterService(db, organization_id)


Webhook = Annotated[CallCenterService, Depends(webhook_service)]


@webhook_router.post("/{organization_id}/events")
async def ingest(data: CallEvent, svc: Webhook):
    call = await svc.event(data)
    return {"id": call.id}


@webhook_router.put("/{organization_id}/recordings/{source}/{external_id}", status_code=204)
async def upload(source: str, external_id: str, request: Request, svc: Webhook):
    media_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
    if media_type not in {"audio/mpeg", "audio/mp4", "audio/wav", "audio/webm", "audio/ogg"}:
        return Response(status_code=415)
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > min(settings.MAX_REQUEST_BODY_BYTES, 24 * 1024 * 1024):
            return Response(status_code=413)
        content.extend(chunk)
    if not content:
        raise BusinessRuleError("Файл записи пуст")
    await svc.upload(source, external_id, media_type, bytes(content))
    return Response(status_code=204)
