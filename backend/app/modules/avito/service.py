"""Conversation permissions, linking, ingestion and bot decisions."""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter

from sqlalchemy import and_, exists, or_, select, update

from app.core.config import settings
from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.modules.avito.models import AvitoChat, AvitoMessage, AvitoProfile
from app.modules.avito.provider import protect_credentials
from app.modules.avito.schemas import ProfileInput, RemoteChat
from app.modules.clients.models import Client, ClientPhone
from app.modules.mechanics.models import Mechanic
from app.modules.orders.models import Order
from app.modules.services.models import Service
from app.modules.users.models import User
from app.shared.enums import ServicePriceType
from app.shared.identifiers import normalize_phone


def utc(value: dt.datetime) -> dt.datetime:
    return value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value.astimezone(dt.UTC)


def plain(value: str) -> str:
    return " ".join(re.findall(r"\w+", value.casefold()))


def profile_read(profile: AvitoProfile, *, owner=False, branches=None) -> dict:
    public = {
        "id": profile.id,
        "name": profile.name,
        "branches": branches if branches is not None else profile.branches,
        "demo": profile.demo,
        "connected": profile.connected,
        "bot_enabled": profile.bot_enabled,
        "sync_error": profile.sync_error,
    }
    if owner:
        public.update(
            account_id=str(profile.account_id) if profile.account_id is not None else None,
            has_credentials=bool(profile.encrypted_credentials),
            grants=profile.grants,
            branch_mechanics=profile.branch_mechanics,
            templates=profile.templates,
        )
    return public


def message_read(message: AvitoMessage) -> dict:
    return {
        "id": message.id,
        "text": message.text,
        "author": message.author,
        "direction": message.direction,
        "origin": message.origin,
        "status": message.status,
        "sent_at": utc(message.sent_at),
    }


class AvitoService:
    def __init__(self, session, actor: User):
        self.db = session
        self.actor = actor
        self.organization_id = actor.organization_id

    async def profiles(self) -> list[AvitoProfile]:
        return list(
            (
                await self.db.scalars(
                    select(AvitoProfile)
                    .where(
                        AvitoProfile.organization_id == self.organization_id,
                    )
                    .order_by(AvitoProfile.name, AvitoProfile.id)
                )
            ).all()
        )

    def branches(self, profile: AvitoProfile) -> list[str]:
        if self.actor.is_owner:
            return profile.branches
        granted = profile.grants.get(str(self.actor.id), [])
        scope = self.db.info.get("branch_scope")
        if scope and scope.has_directory:
            granted = set(granted) & scope.branches
        return [branch for branch in profile.branches if branch in granted]

    def _visible(self, profile: AvitoProfile):
        branches = self.branches(profile)
        if not branches:
            return None
        if set(branches) == set(profile.branches):
            branches = [*branches, ""]
        return and_(AvitoChat.profile_id == profile.id, AvitoChat.branch.in_(branches))

    async def profile(self, profile_id: int, *, lock=False) -> AvitoProfile:
        stmt = select(AvitoProfile).where(
            AvitoProfile.id == profile_id,
            AvitoProfile.organization_id == self.organization_id,
        )
        profile = await self.db.scalar(stmt.with_for_update() if lock else stmt)
        if profile is None or not self.branches(profile):
            raise NotFoundError("Профиль Авито не найден")
        return profile

    async def chat(self, chat_id: int, *, lock=False) -> tuple[AvitoChat, AvitoProfile]:
        stmt = select(AvitoChat, AvitoProfile).join(
            AvitoProfile, AvitoProfile.id == AvitoChat.profile_id
        )
        stmt = stmt.where(
            AvitoChat.id == chat_id, AvitoProfile.organization_id == self.organization_id
        )
        if lock:
            stmt = stmt.with_for_update(of=AvitoChat)
        result = (await self.db.execute(stmt)).one_or_none()
        if result is None:
            raise NotFoundError("Диалог не найден")
        chat, profile = result
        allowed = self.branches(profile)
        if not allowed or (
            chat.branch not in allowed and (chat.branch or set(allowed) != set(profile.branches))
        ):
            raise NotFoundError("Диалог не найден")
        return chat, profile

    async def save_profile(self, data: ProfileInput, profile_id: int | None):
        profile = await self.profile(profile_id, lock=True) if profile_id is not None else None
        branches = list(dict.fromkeys(data.branches))
        users = set(
            (
                await self.db.scalars(
                    select(User.id).where(
                        User.organization_id == self.organization_id,
                        User.is_active.is_(True),
                    )
                )
            ).all()
        )
        if any(
            not key.isdigit() or int(key) not in users or not set(value) <= set(branches)
            for key, value in data.grants.items()
        ):
            raise BusinessRuleError("Выберите сотрудников и филиалы этой организации")
        branch_mechanics = {
            branch: sorted(set(ids)) for branch, ids in data.branch_mechanics.items() if ids
        }
        mechanic_ids = {mechanic_id for ids in branch_mechanics.values() for mechanic_id in ids}
        if mechanic_ids:
            available = set(
                await self.db.scalars(
                    select(Mechanic.id).where(
                        Mechanic.organization_id == self.organization_id,
                        Mechanic.is_active.is_(True),
                        Mechanic.id.in_(mechanic_ids),
                    )
                )
            )
            if available != mechanic_ids or not set(branch_mechanics) <= set(branches):
                raise BusinessRuleError("Выберите мастеров и филиалы этой организации")
        account_id = profile.account_id if profile else data.account_id
        demo = profile.demo if profile else account_id is None and not settings.is_production
        if not demo and not account_id:
            raise BusinessRuleError("Укажите ID аккаунта Авито")
        if profile and data.account_id != profile.account_id:
            raise BusinessRuleError("Для другого аккаунта добавьте отдельный профиль")
        if account_id is not None:
            present = await self.db.scalar(
                select(AvitoProfile.id).where(AvitoProfile.account_id == account_id)
            )
            if present is not None and (profile is None or present != profile.id):
                raise ConflictError("Этот аккаунт уже используется")
        credentials_updated = bool(data.client_id or data.client_secret)
        if credentials_updated and (demo or not data.client_id or not data.client_secret):
            raise BusinessRuleError("Укажите Client ID и Client Secret для рабочего профиля")
        encrypted = (
            protect_credentials(
                data.client_id.get_secret_value(), data.client_secret.get_secret_value()
            )
            if credentials_updated
            else None
        )
        connected = bool(profile and profile.connected and not credentials_updated)
        if not demo and profile is None and not encrypted:
            raise BusinessRuleError("Укажите Client ID и Client Secret")
        if data.bot_enabled and not demo and (not connected or not data.external_bot_disabled):
            raise BusinessRuleError("Проверьте доступ к Авито и отключите прежнего автоответчика")
        if profile is None:
            profile = AvitoProfile(
                organization_id=self.organization_id,
                name=data.name,
                account_id=account_id,
                demo=demo,
            )
            self.db.add(profile)
        else:
            removed = set(profile.branches) - set(branches)
            if (
                removed
                and await self.db.scalar(
                    select(AvitoChat.id)
                    .where(
                        AvitoChat.profile_id == profile.id,
                        AvitoChat.branch.in_(removed),
                    )
                    .limit(1)
                )
                is not None
            ):
                raise ConflictError("В удаляемом филиале есть диалоги. Сначала перенесите их.")
        if encrypted:
            profile.encrypted_credentials = encrypted
            profile.connected = False
        profile.name, profile.branches, profile.grants = data.name, branches, data.grants
        profile.branch_mechanics = branch_mechanics
        if data.bot_enabled and not profile.bot_enabled:
            profile.bot_since = dt.datetime.now(dt.UTC)
        profile.bot_enabled, profile.templates = data.bot_enabled, data.templates.model_dump()
        await self.db.flush()
        return profile_read(profile, owner=True)

    @staticmethod
    def overview(chat: AvitoChat, profile: AvitoProfile) -> dict:
        return {
            "id": chat.id,
            "profile_id": profile.id,
            "profile_name": profile.name,
            "participant": chat.participant_name,
            "item_title": chat.item_title,
            "branch": chat.branch,
            "status": chat.status,
            "unread": chat.unread,
            "last_text": chat.last_text,
            "last_at": utc(chat.last_at) if chat.last_at else None,
            "operator_id": chat.operator_id,
            "bot_enabled": profile.bot_enabled,
            "demo": profile.demo,
        }

    async def list(self, *, tab, profile_id, branch, status, query, offset, limit):
        rules = [
            rule
            for profile in await self.profiles()
            if (rule := self._visible(profile)) is not None
        ]
        if not rules:
            return {"items": [], "has_more": False}
        stmt = (
            select(AvitoChat, AvitoProfile)
            .join(AvitoProfile, AvitoProfile.id == AvitoChat.profile_id)
            .where(
                AvitoProfile.organization_id == self.organization_id,
                or_(*rules),
            )
        )
        if profile_id:
            stmt = stmt.where(AvitoProfile.id == profile_id)
        if branch:
            stmt = stmt.where(AvitoChat.branch == branch)
        if status:
            stmt = stmt.where(AvitoChat.status == status)
        if tab == "unread":
            stmt = stmt.where(AvitoChat.unread.is_(True))
        if tab == "operator":
            stmt = stmt.where(AvitoChat.status == "needs_operator")
        if query:
            stmt = stmt.where(
                or_(
                    AvitoChat.participant_name.icontains(query, autoescape=True),
                    AvitoChat.item_title.icontains(query, autoescape=True),
                    exists(
                        select(AvitoMessage.id).where(
                            AvitoMessage.chat_id == AvitoChat.id,
                            AvitoMessage.text.icontains(query, autoescape=True),
                        )
                    ),
                )
            )
        rows = (
            await self.db.execute(
                stmt.order_by(AvitoChat.last_at.desc().nulls_last(), AvitoChat.id.desc())
                .offset(offset)
                .limit(limit + 1)
            )
        ).all()
        return {
            "items": [self.overview(chat, profile) for chat, profile in rows[:limit]],
            "has_more": len(rows) > limit,
        }

    async def detail(self, chat_id: int, before_id: int | None = None):
        chat, profile = await self.chat(chat_id)
        stmt = select(AvitoMessage).where(AvitoMessage.chat_id == chat.id)
        if before_id is not None:
            before = await self.db.scalar(stmt.where(AvitoMessage.id == before_id))
            if before is None:
                raise NotFoundError("Сообщение не найдено")
            stmt = stmt.where(
                or_(
                    AvitoMessage.sent_at < before.sent_at,
                    and_(AvitoMessage.sent_at == before.sent_at, AvitoMessage.id < before.id),
                )
            )
        messages = list(
            (
                await self.db.scalars(
                    stmt.order_by(AvitoMessage.sent_at.desc(), AvitoMessage.id.desc()).limit(61)
                )
            ).all()
        )
        permissions = self.actor.ui_permissions or {}
        can_crm = self.actor.is_owner or not permissions or permissions.get("crm", False)
        client = await self.db.get(Client, chat.client_id) if can_crm and chat.client_id else None
        order = await self.db.get(Order, chat.order_id) if can_crm and chat.order_id else None
        operator = await self.db.get(User, chat.operator_id) if chat.operator_id else None
        mechanic_ids = (
            profile.branch_mechanics.get(chat.branch, [] if len(profile.branches) > 1 else None)
            if chat.branch
            else []
        )
        master_user_ids = None
        if mechanic_ids is not None:
            master_user_ids = (
                list(
                    await self.db.scalars(
                        select(Mechanic.user_id).where(
                            Mechanic.organization_id == self.organization_id,
                            Mechanic.is_active.is_(True),
                            Mechanic.user_id.is_not(None),
                            Mechanic.id.in_(mechanic_ids),
                        )
                    )
                )
                if mechanic_ids
                else []
            )
        orders = (
            list(
                (
                    await self.db.execute(
                        select(Order.id, Order.number)
                        .where(
                            Order.organization_id == self.organization_id,
                            Order.client_id == chat.client_id,
                        )
                        .order_by(Order.id.desc())
                        .limit(50)
                    )
                )
                .mappings()
                .all()
            )
            if client
            else []
        )
        return {
            **self.overview(chat, profile),
            "branches": self.branches(profile),
            "booking_mechanic_ids": mechanic_ids,
            "booking_master_user_ids": master_user_ids,
            "order_linked": chat.order_id is not None,
            "connected": profile.connected or profile.demo,
            "operator": operator.full_name if operator else None,
            "client": {"id": client.id, "name": client.full_name, "phone": client.phone}
            if client
            else None,
            "order": {"id": order.id, "number": order.number} if order else None,
            "orders": [dict(row) for row in orders],
            "messages": [message_read(message) for message in reversed(messages[:60])],
            "has_older": len(messages) > 60,
        }

    async def search_clients(self, query: str):
        clean = query.strip()
        stmt = select(Client).where(
            Client.organization_id == self.organization_id, Client.is_active.is_(True)
        )
        if clean:
            terms = [
                Client.full_name.icontains(clean, autoescape=True),
                Client.phone.contains(clean, autoescape=True),
            ]
            if re.fullmatch(r"[+0-9\s().-]+", clean):
                digits = normalize_phone(clean) or re.sub(r"\D", "", clean)
                if digits:
                    terms += [
                        Client.normalized_phone.contains(digits, autoescape=True),
                        exists(
                            select(ClientPhone.id).where(
                                ClientPhone.client_id == Client.id,
                                ClientPhone.normalized_phone.contains(digits, autoescape=True),
                            )
                        ),
                    ]
            stmt = stmt.where(or_(*terms))
        return [
            {"id": row.id, "name": row.full_name, "phone": row.phone}
            for row in (await self.db.scalars(stmt.order_by(Client.full_name).limit(30))).all()
        ]

    async def link_client(self, chat: AvitoChat, client_id: int):
        client = await self.db.scalar(
            select(Client).where(
                Client.id == client_id,
                Client.organization_id == self.organization_id,
                Client.is_active.is_(True),
            )
        )
        if client is None:
            raise NotFoundError("Клиент не найден")
        if chat.order_id:
            order = await self.db.get(Order, chat.order_id)
            if order is not None and order.client_id != client.id:
                raise ConflictError("Диалог связан с заказом другого клиента")
        chat.client_id = client.id

    async def new_client(self, chat: AvitoChat, name: str, phone: str):
        if chat.client_id:
            raise ConflictError("Клиент уже привязан")
        if (
            phone
            and await self.db.scalar(
                select(Client.id)
                .where(
                    Client.organization_id == self.organization_id,
                    or_(
                        Client.normalized_phone == normalize_phone(phone),
                        exists(
                            select(ClientPhone.id).where(
                                ClientPhone.client_id == Client.id,
                                ClientPhone.normalized_phone == normalize_phone(phone),
                            )
                        ),
                    ),
                )
                .limit(1)
            )
            is not None
        ):
            raise ConflictError("Номер уже указан в CRM. Выберите карточку клиента.")
        if len(phone) > 20:
            phone = normalize_phone(phone)
        client = Client(
            organization_id=self.organization_id,
            full_name=name,
            phone=phone,
            branch=chat.branch or None,
        )
        self.db.add(client)
        await self.db.flush()
        chat.client_id = client.id

    async def action(self, chat: AvitoChat, profile: AvitoProfile, action: str):
        if action == "read":
            chat.unread = False
            return
        if action == "resume" and not profile.bot_enabled:
            raise BusinessRuleError("Автоответы отключены для профиля")
        status = {
            "take": "operator",
            "resume": "bot",
            "operator": "needs_operator",
            "close": "closed",
        }
        previous_status = chat.status
        chat.status = status[action]
        if action == "take":
            chat.operator_id = self.actor.id
        elif action == "resume":
            if chat.status != previous_status:
                chat.bot_resumed_at = dt.datetime.now(dt.UTC)
            chat.operator_id = None
        if action != "resume":
            await self.db.execute(
                update(AvitoMessage)
                .where(
                    AvitoMessage.chat_id == chat.id,
                    AvitoMessage.origin == "bot",
                    AvitoMessage.status == "queued",
                )
                .values(status="cancelled")
            )

    async def history(self, *, client_id: int | None = None, order_id: int | None = None):
        rules = [
            rule
            for profile in await self.profiles()
            if (rule := self._visible(profile)) is not None
        ]
        if not rules:
            return []
        rows = (
            await self.db.execute(
                select(AvitoChat.id, AvitoMessage)
                .join(AvitoMessage, AvitoMessage.chat_id == AvitoChat.id)
                .where(
                    or_(*rules),
                    AvitoChat.client_id == client_id
                    if client_id
                    else or_(
                        AvitoMessage.order_id == order_id,
                        (AvitoMessage.order_id.is_(None)) & (AvitoChat.order_id == order_id),
                    ),
                    AvitoMessage.status.in_({"received", "sent", "simulated"}),
                )
                .order_by(AvitoMessage.sent_at.desc(), AvitoMessage.id.desc())
                .limit(30)
            )
        ).all()
        return [{"chat_id": chat_id, **message_read(message)} for chat_id, message in rows]


async def queue_message(
    session, chat: AvitoChat, profile: AvitoProfile, text: str, author: str, key: str, origin: str
):
    existing = await session.scalar(
        select(AvitoMessage).where(
            AvitoMessage.chat_id == chat.id, AvitoMessage.operation_key == key
        )
    )
    if existing is not None:
        if existing.text != text:
            raise ConflictError("Изменившийся текст нужно отправить отдельным сообщением")
        return existing
    now = dt.datetime.now(dt.UTC)
    message = AvitoMessage(
        chat_id=chat.id,
        text=text,
        author=author,
        operation_key=key,
        origin=origin,
        direction="outgoing",
        status="simulated" if profile.demo else "queued",
        sent_at=now,
    )
    session.add(message)
    chat.last_text, chat.last_at = text, now
    await session.flush()
    return message


async def bot_answer(session, profile: AvitoProfile, text: str) -> str | None:
    query = plain(text)
    if any(word in query for word in ("менеджер", "оператор", "консультац", "перезвон", "жалоб")):
        return None
    if any(word in query for word in ("адрес", "где вы", "как доеха")):
        return profile.templates.get("address") or None
    if any(
        word in query for word in ("часы работы", "режим работы", "до скольки", "когда работает")
    ):
        return profile.templates.get("hours") or None
    if any(word in query for word in ("запис", "свободное время")):
        return profile.templates.get("booking") or None
    if profile.templates.get("price_enabled") and any(
        word in query for word in ("сколько", "цен", "стоимост")
    ):
        rows = (
            await session.scalars(
                select(Service).where(
                    Service.organization_id == profile.organization_id,
                    Service.is_active.is_(True),
                    Service.base_price.is_not(None),
                )
            )
        ).all()
        matches = [
            row for row in rows if plain(row.name) and f" {plain(row.name)} " in f" {query} "
        ]
        if len(matches) == 1:
            service = matches[0]
            if service.price_type == ServicePriceType.NEGOTIABLE:
                return None
            price = f"{service.base_price.normalize():f}"
            if service.price_type == ServicePriceType.RANGE:
                if service.price_to is not None and service.price_to > service.base_price:
                    price = f"{price}–{service.price_to.normalize():f}"
                else:
                    price = f"от {price}"
            return f"{service.name} — {price} ₽ по действующему прайсу."
    return None


async def ingest_chat(session, profile: AvitoProfile, remote: RemoteChat, *, fresh_after=None):
    """Callers serialize ingestion for a profile; history has no fresh_after."""
    chat = await session.scalar(
        select(AvitoChat)
        .where(
            AvitoChat.profile_id == profile.id,
            AvitoChat.external_id == remote.id,
        )
        .with_for_update()
    )
    if chat is None:
        chat = AvitoChat(
            profile_id=profile.id,
            external_id=remote.id,
            participant_name=remote.participant_name,
            branch=profile.branches[0] if len(profile.branches) == 1 else "",
        )
        session.add(chat)
        await session.flush()
    chat.participant_name = remote.participant_name
    chat.participant_id = remote.participant_id or chat.participant_id
    chat.item_id = remote.item_id or chat.item_id
    chat.item_title = remote.item_title or chat.item_title
    if not remote.messages:
        return chat

    existing = {
        message.external_id: message
        for message in (
            await session.scalars(
                select(AvitoMessage).where(
                    AvitoMessage.chat_id == chat.id,
                    AvitoMessage.external_id.in_([item.id for item in remote.messages]),
                )
            )
        ).all()
    }
    waiting = list(
        (
            await session.scalars(
                select(AvitoMessage).where(
                    AvitoMessage.chat_id == chat.id,
                    AvitoMessage.status.in_({"uncertain", "sending"}),
                    AvitoMessage.attempt_at.is_not(None),
                )
            )
        ).all()
    )
    batch = sorted(
        {item.id: item for item in remote.messages}.values(), key=lambda item: (item.at, item.id)
    )
    new_outgoing = Counter(
        item.text for item in batch if item.direction == "outgoing" and item.id not in existing
    )
    outbound_status = "simulated" if profile.demo else "sent"
    for item in batch:
        message = existing.get(item.id)
        if message is not None:
            if message.origin == "provider":
                message.text = item.text
            continue
        if (
            item.direction == "outgoing"
            and item.author_id == str(profile.account_id)
            and new_outgoing[item.text] == 1
        ):
            eligible = [
                row
                for row in waiting
                if row.text == item.text
                and utc(row.attempt_at) - dt.timedelta(seconds=2)
                <= item.at
                <= utc(row.attempt_at) + dt.timedelta(seconds=45)
            ]
            if len(eligible) == 1:
                message = eligible[0]
                message.external_id = item.id
                message.external_author_id = item.author_id
                message.status, message.sent_at = "sent", utc(item.at)
                waiting.remove(message)
        if message is None:
            message = AvitoMessage(
                chat_id=chat.id,
                external_id=item.id,
                external_author_id=item.author_id,
                author=item.author
                or (chat.participant_name if item.direction == "incoming" else "Авито"),
                origin="provider",
                direction=item.direction,
                text=item.text,
                sent_at=utc(item.at),
                status=("received" if item.direction == "incoming" else outbound_status),
            )
            session.add(message)
        if chat.last_at is None or item.at >= utc(chat.last_at):
            chat.last_at, chat.last_text = utc(item.at), item.text
        if item.direction != "incoming" or fresh_after is None or item.at <= fresh_after:
            continue
        chat.unread = True
        if chat.status == "closed":
            chat.status = "needs_operator"
        if chat.status != "bot" or (chat.bot_resumed_at and item.at <= utc(chat.bot_resumed_at)):
            continue
        if not profile.bot_enabled or not profile.bot_since or item.at < utc(profile.bot_since):
            chat.status = "needs_operator"
            continue
        answer = await bot_answer(session, profile, item.text)
        if not answer:
            chat.status = "needs_operator"
            continue
        await queue_message(session, chat, profile, answer, "Бот", f"bot:{item.id}", "bot")
    await session.flush()
    return chat
