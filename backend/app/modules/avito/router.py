"""Operator inbox, CRM linking, and owner-only Avito onboarding."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_feature, require_owner
from app.core.exceptions import (
    BusinessRuleError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ServiceUnavailableError,
)
from app.modules.avito.models import AvitoMessage
from app.modules.avito.provider import AvitoAPI, ProviderRejected, ProviderUnavailable
from app.modules.avito.schemas import (
    ChatAction,
    ImportHistory,
    LinkClient,
    LinkOrder,
    NewClient,
    ProfileInput,
    PullHistory,
    SelectBranch,
    SendMessage,
)
from app.modules.avito.service import (
    AvitoService,
    ingest_chat,
    message_read,
    profile_read,
    queue_message,
)
from app.modules.avito.worker import pull_history
from app.modules.clients.models import Client
from app.modules.crm.schemas import CrmOrderWrite
from app.modules.crm.service import CrmService
from app.modules.mechanics.models import Mechanic
from app.modules.orders.models import Order
from app.modules.orders.repository import OrderRepository
from app.modules.users.models import User
from app.shared.enums import OrderSource, UserRole

operators = require_feature("avito", UserRole.ADMIN, UserRole.MANAGER)
crm_access = require_feature("crm", UserRole.ADMIN, UserRole.MANAGER)
schedule_access = require_feature("schedule", UserRole.ADMIN, UserRole.MANAGER)
router = APIRouter(prefix="/avito", tags=["avito"], dependencies=[Depends(operators)])
Actor = Annotated[User, Depends(get_current_user)]
DB = Annotated[AsyncSession, Depends(get_db, scope="function")]


def service(session: DB, actor: Actor):
    return AvitoService(session, actor)


Svc = Annotated[AvitoService, Depends(service)]


@router.get("/profiles")
async def profiles(svc: Svc):
    return [
        profile_read(row, owner=svc.actor.is_owner, branches=svc.branches(row))
        for row in await svc.profiles()
        if svc.branches(row)
    ]


@router.get("/mechanics", dependencies=[Depends(require_owner)])
async def mechanics(svc: Svc):
    rows = (
        await svc.db.execute(
            select(Mechanic.id, Mechanic.full_name)
            .where(
                Mechanic.organization_id == svc.organization_id,
                Mechanic.is_active.is_(True),
            )
            .order_by(Mechanic.full_name)
        )
    ).all()
    return [{"id": mechanic_id, "name": name} for mechanic_id, name in rows]


@router.get("/employees", dependencies=[Depends(require_owner)])
async def employees(svc: Svc):
    rows = (
        await svc.db.execute(
            select(User.id, User.full_name)
            .where(
                User.organization_id == svc.organization_id,
                User.is_active.is_(True),
                User.role.in_([UserRole.ADMIN, UserRole.MANAGER]),
                User.is_owner.is_(False),
            )
            .order_by(User.full_name)
        )
    ).all()
    return [{"id": user_id, "name": name} for user_id, name in rows]


async def save_profile(request: Request, svc: AvitoService, profile_id: int | None):
    # Avoid exposing credential inputs in FastAPI's validation responses.
    try:
        data = ProfileInput.model_validate(await request.json())
    except (ValueError, TypeError) as exc:
        raise BusinessRuleError("Проверьте поля профиля и список филиалов") from exc
    for secret in (data.client_id, data.client_secret):
        if secret is not None and not 1 <= len(secret.get_secret_value().strip()) <= 500:
            raise BusinessRuleError("Проверьте ключи профиля")
    try:
        async with svc.db.begin_nested():
            return await svc.save_profile(data, profile_id)
    except IntegrityError as exc:
        raise ConflictError("Этот аккаунт уже используется") from exc


@router.post("/profiles", dependencies=[Depends(require_owner)])
async def create_profile(request: Request, svc: Svc):
    return await save_profile(request, svc, None)


@router.put("/profiles/{profile_id}", dependencies=[Depends(require_owner)])
async def update_profile(profile_id: int, request: Request, svc: Svc):
    return await save_profile(request, svc, profile_id)


@router.post("/profiles/{profile_id}/connect", dependencies=[Depends(require_owner)])
async def connect(profile_id: int, svc: Svc):
    profile = await svc.profile(profile_id, lock=True)
    if profile.demo or not profile.account_id or not profile.encrypted_credentials:
        raise BusinessRuleError("Заполните данные рабочего профиля")
    try:
        await AvitoAPI(profile.account_id, profile.encrypted_credentials).chats(limit=1)
    except (ProviderRejected, ProviderUnavailable) as exc:
        raise ServiceUnavailableError("Авито не подтвердил доступ к чатам профиля") from exc
    profile.connected = True
    profile.sync_error = False
    return profile_read(profile, owner=True)


@router.post("/profiles/{profile_id}/pull", dependencies=[Depends(require_owner)])
async def pull(profile_id: int, data: PullHistory, svc: Svc):
    profile = await svc.profile(profile_id, lock=True)
    if not profile.connected or profile.demo:
        raise BusinessRuleError("Подключите профиль Авито")
    if data.start >= data.end:
        raise BusinessRuleError("Выберите корректный период импорта")
    try:
        return await pull_history(svc.db, profile, data)
    except (ProviderRejected, ProviderUnavailable, KeyError, TypeError, ValueError) as exc:
        raise ServiceUnavailableError("Не удалось получить историю профиля") from exc


@router.post("/profiles/{profile_id}/import", dependencies=[Depends(require_owner)])
async def import_history(profile_id: int, data: ImportHistory, svc: Svc):
    profile = await svc.profile(profile_id, lock=True)
    items = [await ingest_chat(svc.db, profile, chat) for chat in data.chats]
    return {"chat_ids": [chat.id for chat in items]}


@router.get("/chats")
async def chats(
    svc: Svc,
    tab: Literal["all", "unread", "operator"] = "all",
    profile_id: int | None = None,
    branch: Annotated[str, Query(max_length=120)] = "",
    status: Literal["", "bot", "operator", "needs_operator", "closed"] = "",
    query: Annotated[str, Query(max_length=120)] = "",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=60)] = 30,
):
    return await svc.list(
        tab=tab,
        profile_id=profile_id,
        branch=branch,
        status=status,
        query=query.strip(),
        offset=offset,
        limit=limit,
    )


@router.get("/chats/{chat_id}")
async def detail(chat_id: int, svc: Svc, before: int | None = None):
    return await svc.detail(chat_id, before)


@router.put("/chats/{chat_id}/state")
async def change_state(chat_id: int, data: ChatAction, svc: Svc):
    chat, profile = await svc.chat(chat_id, lock=True)
    await svc.action(chat, profile, data.action)
    return await svc.detail(chat_id)


@router.put("/chats/{chat_id}/branch")
async def change_branch(chat_id: int, data: SelectBranch, svc: Svc):
    chat, profile = await svc.chat(chat_id, lock=True)
    if data.branch not in svc.branches(profile):
        raise ForbiddenError("Нет доступа к этому филиалу")
    if chat.order_id and chat.branch != data.branch:
        raise ConflictError("К диалогу уже привязан заказ этого филиала")
    chat.branch = data.branch
    return await svc.detail(chat_id)


@router.post("/chats/{chat_id}/messages", status_code=202)
async def send(chat_id: int, data: SendMessage, svc: Svc):
    chat, profile = await svc.chat(chat_id, lock=True)
    if not profile.connected and not profile.demo:
        raise BusinessRuleError("Профиль ещё не подключён к Авито")
    if chat.operator_id not in {None, svc.actor.id} and not svc.actor.is_owner:
        raise ConflictError("Сначала возьмите диалог")
    if chat.status != "operator" or chat.operator_id != svc.actor.id:
        await svc.action(chat, profile, "take")
    message = await queue_message(
        svc.db,
        chat,
        profile,
        data.text,
        svc.actor.full_name,
        f"operator:{data.operation_key}",
        "operator",
    )
    return message_read(message)


@router.post("/chats/{chat_id}/messages/{message_id}/retry")
async def retry(chat_id: int, message_id: int, svc: Svc):
    chat, profile = await svc.chat(chat_id, lock=True)
    if not profile.connected:
        raise BusinessRuleError("Профиль ещё не подключён к Авито")
    if chat.operator_id != svc.actor.id and not svc.actor.is_owner:
        raise ConflictError("Сначала возьмите диалог")
    message = await svc.db.scalar(
        select(AvitoMessage)
        .where(
            AvitoMessage.chat_id == chat.id,
            AvitoMessage.id == message_id,
        )
        .with_for_update()
    )
    if not message or message.status != "failed" or message.origin != "operator":
        raise ConflictError("Повтор доступен после подтверждённого отказа Авито")
    message.status, message.attempt_at = "queued", None
    return message_read(message)


@router.get("/clients", dependencies=[Depends(crm_access)])
async def clients(svc: Svc, query: Annotated[str, Query(max_length=120)] = ""):
    return await svc.search_clients(query)


@router.put("/chats/{chat_id}/client", dependencies=[Depends(crm_access)])
async def link_client(chat_id: int, data: LinkClient, svc: Svc):
    chat, _ = await svc.chat(chat_id, lock=True)
    await svc.link_client(chat, data.client_id)
    return await svc.detail(chat_id)


@router.post("/chats/{chat_id}/client", dependencies=[Depends(crm_access)])
async def create_client(chat_id: int, data: NewClient, svc: Svc):
    chat, _ = await svc.chat(chat_id, lock=True)
    await svc.new_client(chat, data.name, data.phone)
    return await svc.detail(chat_id)


@router.put("/chats/{chat_id}/order", dependencies=[Depends(crm_access)])
async def link_order(chat_id: int, data: LinkOrder, svc: Svc):
    chat, profile = await svc.chat(chat_id, lock=True)
    order = (
        await svc.db.scalar(
            select(Order).where(
                Order.id == data.order_id,
                Order.organization_id == svc.organization_id,
                Order.client_id == chat.client_id,
            )
        )
        if chat.client_id
        else None
    )
    if order is None:
        raise NotFoundError("Заказ клиента не найден")
    if not chat.branch:
        raise BusinessRuleError("Выберите филиал")
    mechanic_ids = profile.branch_mechanics.get(chat.branch)
    if mechanic_ids and order.mechanic_id and order.mechanic_id not in mechanic_ids:
        raise ConflictError("Заказ записан к мастеру другого филиала")
    if chat.order_id and chat.order_id != order.id:
        from sqlalchemy import update

        await svc.db.execute(
            update(AvitoMessage)
            .where(AvitoMessage.chat_id == chat.id, AvitoMessage.order_id.is_(None))
            .values(order_id=chat.order_id)
        )
    chat.order_id = order.id
    return await svc.detail(chat_id)


@router.post("/chats/{chat_id}/order", dependencies=[Depends(crm_access), Depends(schedule_access)])
async def book(chat_id: int, data: CrmOrderWrite, svc: Svc):
    chat, profile = await svc.chat(chat_id, lock=True)
    if not chat.branch:
        raise BusinessRuleError("Выберите филиал")
    if chat.order_id and chat.order_id != data.previous_order_id:
        return {"id": chat.order_id}
    if not data.reserve_slot or not data.date or not data.time:
        raise BusinessRuleError("Выберите дату и время записи")
    client = (
        await svc.db.scalar(
            select(Client).where(
                Client.id == chat.client_id,
                Client.organization_id == svc.organization_id,
            )
        )
        if chat.client_id
        else None
    )
    if client is None:
        raise BusinessRuleError("Привяжите клиента")
    mechanic_ids = profile.branch_mechanics.get(chat.branch)
    if not mechanic_ids and len(profile.branches) > 1:
        raise BusinessRuleError("В настройках профиля назначьте мастеров филиалу")
    crm = CrmService(OrderRepository(svc.db, svc.organization_id), svc.actor)
    svc.db.info["booking_branch"] = chat.branch
    order = await crm.create(
        data.model_copy(update={"source": OrderSource.AVITO}),
        selected_client=client,
        allowed_mechanic_ids=set(mechanic_ids) if mechanic_ids else None,
    )
    if chat.order_id and chat.order_id != order.id:
        from sqlalchemy import update

        await svc.db.execute(
            update(AvitoMessage)
            .where(AvitoMessage.chat_id == chat.id, AvitoMessage.order_id.is_(None))
            .values(order_id=chat.order_id)
        )
    chat.order_id = order.id
    saved = await svc.db.get(Order, order.id)
    saved.branch = chat.branch
    await svc.action(chat, profile, "take")
    if profile.connected or profile.demo:
        await queue_message(
            svc.db,
            chat,
            profile,
            f"Запись подтверждена: {order.date} в {order.time}. "
            f"Филиал: {chat.branch}. Заказ №{order.number}.",
            svc.actor.full_name,
            f"booking:{order.id}",
            "operator",
        )
    return {"id": order.id, "number": order.number}


@router.get("/history/clients/{client_id}", dependencies=[Depends(crm_access)])
async def client_history(client_id: int, svc: Svc):
    return await svc.history(client_id=client_id)


@router.get("/history/orders/{order_id}", dependencies=[Depends(crm_access)])
async def order_history(order_id: int, svc: Svc):
    return await svc.history(order_id=order_id)
