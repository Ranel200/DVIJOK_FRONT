"""Tenant-scoped call operations for operators and the telephony adapter."""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from collections import defaultdict
from zoneinfo import ZoneInfo

from sqlalchemy import exists, func, or_, select, union
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.modules.call_center.models import Call, CallRecording
from app.modules.call_center.schemas import TAGS, CallEvent, PhoneInput
from app.modules.clients.models import Client, ClientPhone
from app.modules.clients.repository import ClientRepository
from app.modules.clients.schemas import ClientCreate
from app.modules.clients.service import ClientService
from app.modules.orders.models import Order
from app.modules.schedule.models import ScheduleSlot
from app.modules.tasks.models import Task
from app.modules.users.models import User
from app.shared.enums import OrderStatus, TaskStatus
from app.shared.identifiers import normalize_phone


def utc(value: dt.datetime) -> dt.datetime:
    return value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value.astimezone(dt.UTC)


def effective_tags(call: Call) -> list[dict]:
    manual = set(call.added_tags)
    automatic = set(call.ai_tags) - set(call.removed_tags) - manual
    return [
        {"label": tag, "automatic": tag in automatic}
        for tag in TAGS
        if tag in manual or tag in automatic
    ]


def search_phone(value: str) -> str:
    if not re.fullmatch(r"[+0-9\s().-]+", value):
        return ""
    return normalize_phone(value) or re.sub(r"[^0-9]", "", value)


def client_option(client: Client) -> dict:
    return {"id": client.id, "name": client.full_name, "phone": client.phone}


class CallCenterService:
    def __init__(self, session, organization_id: int):
        self.db = session
        self.organization_id = organization_id
        self.clients = ClientRepository(session, organization_id)

    allowed_branches: set[str] | None = None

    def visibility(self):
        org = Call.organization_id == self.organization_id
        if self.allowed_branches is None:
            return org
        return org & Call.branch.in_(self.allowed_branches)

    async def call(self, call_id: int, *, lock: bool = False) -> Call:
        stmt = select(Call).where(Call.id == call_id, self.visibility())
        call = await self.db.scalar(stmt.with_for_update() if lock else stmt)
        if call is None:
            raise NotFoundError("Звонок не найден")
        return call

    def _associated_clients(self):
        return (
            select(Client.id)
            .where(
                Client.organization_id == Call.organization_id,
                Client.is_active.is_(True),
                or_(
                    Client.id == Call.client_id,
                    Call.client_id.is_(None)
                    & or_(
                        Client.normalized_phone == Call.normalized_phone,
                        exists(
                            select(ClientPhone.id)
                            .where(
                                ClientPhone.client_id == Client.id,
                                ClientPhone.normalized_phone == Call.normalized_phone,
                            )
                            .correlate(Client, Call)
                        ),
                    ),
                ),
            )
            .correlate(Call)
        )

    def _client_search(self, text: str):
        digits = search_phone(text)
        fields = [
            ClientPhone.name.icontains(text, autoescape=True),
            ClientPhone.label.icontains(text, autoescape=True),
        ]
        if digits:
            fields.append(ClientPhone.normalized_phone.contains(digits, autoescape=True))
        terms = [
            Client.full_name.icontains(text, autoescape=True),
            exists(select(ClientPhone.id).where(ClientPhone.client_id == Client.id, or_(*fields))),
        ]
        if digits:
            terms.append(Client.normalized_phone.contains(digits, autoescape=True))
        return or_(*terms)

    async def list(self, *, tab, query, start, end, branch, direction, tags, offset, limit):
        opened = (
            (Task.call_id == Call.id)
            & (Task.organization_id == Call.organization_id)
            & (Task.status != TaskStatus.DONE)
        )
        stmt = select(Call, Task).options(selectinload(Task.assignee)).outerjoin(Task, opened)
        conditions = [self.visibility()]
        if tab == "missed":
            conditions.append(Call.status == "missed")
        if tab == "callbacks":
            conditions.append(Task.id.is_not(None))
            stmt = stmt.order_by(Task.callback_due_at.asc().nulls_last(), Call.id.desc())
        else:
            stmt = stmt.order_by(Call.started_at.desc(), Call.id.desc())
        if start:
            conditions.append(Call.started_at >= start)
        if end:
            conditions.append(Call.started_at < end)
        if branch:
            conditions.append(Call.branch == branch)
        if direction == "missed":
            conditions.append(Call.status == "missed")
        elif direction:
            conditions.append(Call.direction == direction)
        if query:
            digits = search_phone(query)
            terms = [self._associated_clients().where(self._client_search(query)).exists()]
            if digits:
                terms.append(Call.normalized_phone.contains(digits, autoescape=True))
            conditions.append(or_(*terms))
        stmt = stmt.where(*conditions)
        if tags:
            # SQLite in tests and PostgreSQL use different JSON containment operators.
            from sqlalchemy import literal

            if self.db.bind.dialect.name == "postgresql":
                from sqlalchemy.dialects.postgresql import JSONB

                def contains(column, tag):
                    return column.cast(JSONB).contains([tag])
            else:

                def contains(column, tag):
                    values = func.json_each(column).table_valued("value")
                    return exists(
                        select(literal(1)).select_from(values).where(values.c.value == tag)
                    )

            for tag in tags:
                conditions_for_tag = or_(
                    contains(Call.added_tags, tag),
                    contains(Call.ai_tags, tag) & ~contains(Call.removed_tags, tag),
                )
                stmt = stmt.where(conditions_for_tag)
        rows = (await self.db.execute(stmt.offset(offset).limit(limit + 1))).all()
        names = await self._matches([call for call, _ in rows[:limit]])
        return {
            "items": [self.present(call, names[call.id], task) for call, task in rows[:limit]],
            "has_more": len(rows) > limit,
        }

    async def _matches(self, calls: list[Call]) -> dict[int, list[Client]]:
        if not calls:
            return {}
        call_ids = [call.id for call in calls]
        direct = (
            select(Call.id.label("call_id"), Client.id.label("client_id"))
            .join(Client, Client.id == Call.client_id)
            .where(
                Call.id.in_(call_ids),
                Client.organization_id == self.organization_id,
            )
        )
        primary = (
            select(Call.id, Client.id)
            .join(Client, Client.normalized_phone == Call.normalized_phone)
            .where(
                Call.id.in_(call_ids),
                Call.client_id.is_(None),
                Client.organization_id == self.organization_id,
                Client.is_active.is_(True),
            )
        )
        extra = (
            select(Call.id, Client.id)
            .join(ClientPhone, ClientPhone.normalized_phone == Call.normalized_phone)
            .join(
                Client,
                Client.id == ClientPhone.client_id,
            )
            .where(
                Call.id.in_(call_ids),
                Call.client_id.is_(None),
                Client.organization_id == self.organization_id,
                Client.is_active.is_(True),
            )
        )
        matches = union(direct, primary, extra).subquery()
        clients = defaultdict(list)
        for call_id, client in (
            await self.db.execute(
                select(matches.c.call_id, Client)
                .join(Client, Client.id == matches.c.client_id)
                .order_by(Client.full_name, Client.id)
            )
        ).all():
            clients[call_id].append(client)
        return clients

    @staticmethod
    def callback(task: Task) -> dict:
        return {
            "id": task.id,
            "assignee_id": task.assignee_id,
            "assignee": task.assignee.full_name if task.assignee else "Без ответственного",
            "due_at": utc(task.callback_due_at) if task.callback_due_at else None,
            "completed_at": utc(task.completed_at) if task.completed_at else None,
            "outcome": task.callback_outcome,
            "overdue": task.status != TaskStatus.DONE
            and task.callback_due_at is not None
            and utc(task.callback_due_at) < dt.datetime.now(dt.UTC),
        }

    def present(self, call: Call, matches: list[Client], task: Task | None) -> dict:
        client = matches[0] if len(matches) == 1 else None
        return {
            "id": call.id,
            "phone": call.phone,
            "normalized_phone": call.normalized_phone,
            "started_at": utc(call.started_at),
            "direction": call.direction,
            "status": call.status,
            "branch": call.branch,
            "source": call.source,
            "client": client_option(client) if client is not None else None,
            "ambiguous": len(matches) > 1,
            "tags": effective_tags(call),
            "callback": self.callback(task) if task else None,
            "analysis_status": call.analysis_status,
        }

    async def detail(self, call_id: int):
        call = await self.call(call_id)
        matches = (await self._matches([call]))[call.id]
        tasks = (
            await self.db.scalars(
                select(Task)
                .options(selectinload(Task.assignee))
                .where(
                    Task.call_id == call.id,
                    Task.organization_id == self.organization_id,
                )
                .order_by(Task.id.desc())
            )
        ).all()
        client = matches[0] if len(matches) == 1 else None
        phones = await self.phones(client) if client else []
        contact = next(
            (phone for phone in phones if phone["normalized_phone"] == call.normalized_phone), None
        )
        order_stmt = select(Order.id, Order.number, Order.source).where(
            Order.organization_id == self.organization_id
        )
        order = (
            (await self.db.execute(order_stmt.where(Order.id == call.order_id)))
            .mappings()
            .one_or_none()
        )
        orders = (
            (
                await self.db.execute(
                    order_stmt.where(Order.client_id == client.id)
                    .order_by(Order.id.desc())
                    .limit(50)
                )
            )
            .mappings()
            .all()
            if client
            else []
        )
        recording = await self.db.scalar(
            select(CallRecording.call_id).where(CallRecording.call_id == call.id)
        )
        return {
            **self.present(
                call,
                matches,
                next((task for task in tasks if task.status != TaskStatus.DONE), None),
            ),
            "candidates": [client_option(item) for item in matches] if len(matches) > 1 else [],
            "phones": phones,
            "contact": contact,
            "order": dict(order) if order else None,
            "orders": [dict(row) for row in orders],
            "callbacks": [self.callback(task) for task in tasks if task.status == TaskStatus.DONE],
            "recording_available": recording is not None,
            "summary": call.summary,
        }

    async def search_clients(self, query: str):
        stmt = select(Client).where(
            Client.organization_id == self.organization_id, Client.is_active.is_(True)
        )
        if query:
            stmt = stmt.where(self._client_search(query))
        return [
            client_option(client)
            for client in (await self.db.scalars(stmt.order_by(Client.full_name).limit(30))).all()
        ]

    async def phones(self, client: Client) -> list[dict]:
        rows = (
            await self.db.scalars(
                select(ClientPhone)
                .where(ClientPhone.client_id == client.id)
                .order_by(ClientPhone.id)
            )
        ).all()
        result = [
            {
                "id": phone.id,
                "phone": phone.phone,
                "normalized_phone": phone.normalized_phone,
                "name": phone.name,
                "label": phone.label,
                "primary": phone.normalized_phone == client.normalized_phone,
            }
            for phone in rows
        ]
        if client.phone and not any(phone["primary"] for phone in result):
            result.insert(
                0,
                {
                    "id": 0,
                    "phone": client.phone,
                    "normalized_phone": client.normalized_phone,
                    "name": "",
                    "label": "",
                    "primary": True,
                },
            )
        return sorted(result, key=lambda phone: not phone["primary"])

    async def save_phone(self, client_id: int, phone_id: int | None, data: PhoneInput):
        client = await self.clients.lock(client_id)
        if client is None:
            raise NotFoundError("Клиент не найден")
        normalized = normalize_phone(data.phone)
        phone = (
            await self.db.scalar(
                select(ClientPhone).where(
                    ClientPhone.id == phone_id, ClientPhone.client_id == client_id
                )
            )
            if phone_id
            else None
        )
        if phone_id and phone is None:
            raise NotFoundError("Номер не найден")
        primary = (
            data.primary
            or not client.phone
            or phone_id == 0
            or (phone is not None and phone.normalized_phone == client.normalized_phone)
        )
        duplicate = await self.db.scalar(
            select(ClientPhone).where(
                ClientPhone.client_id == client_id, ClientPhone.normalized_phone == normalized
            )
        )
        if (duplicate and duplicate is not phone) or (
            phone_id is None and client.normalized_phone == normalized
        ):
            raise ConflictError("Этот номер уже указан у клиента")
        if primary and normalized != client.normalized_phone:
            same_primary = await self.db.scalar(
                select(Client.id)
                .where(
                    Client.organization_id == self.organization_id,
                    Client.id != client_id,
                    Client.normalized_phone == normalized,
                )
                .limit(1)
            )
            if same_primary is not None:
                raise ConflictError("Этот номер уже основной у другого клиента")
        if (
            primary
            and phone_id != 0
            and client.normalized_phone
            and not await self.db.scalar(
                select(ClientPhone.id).where(
                    ClientPhone.client_id == client_id,
                    ClientPhone.normalized_phone == client.normalized_phone,
                )
            )
        ):
            self.db.add(
                ClientPhone(
                    client_id=client_id,
                    phone=client.phone,
                    normalized_phone=client.normalized_phone,
                )
            )
        if phone is None:
            phone = ClientPhone(client_id=client_id)
            self.db.add(phone)
        phone.phone, phone.normalized_phone = data.phone, normalized
        phone.name, phone.label = data.name.strip(), data.label.strip()
        if primary:
            client.phone = data.phone if len(data.phone) <= 20 else normalized
        await self.db.flush()
        return await self.phones(client)

    async def link_client(self, call_id: int, client_id: int):
        call = await self.call(call_id, lock=True)
        client = await ClientService(self.clients).get(client_id)
        if call.order_id is not None:
            existing = await self.db.get(Order, call.order_id)
            if existing and existing.client_id != client_id:
                raise ConflictError("К звонку уже привязан заказ другого клиента")
        call.client_id = client.id
        await self.db.flush()

    async def create_client(self, call_id: int, name: str):
        call = await self.call(call_id, lock=True)
        if (await self._matches([call]))[call.id]:
            raise ConflictError("Номер уже найден в CRM. Выберите карточку клиента.")
        client = await ClientService(self.clients).create(
            ClientCreate(
                full_name=name.strip(),
                phone=call.normalized_phone,
            )
        )
        call.client_id = client.id
        await self.db.flush()

    async def selected_client(self, call: Call) -> Client:
        matches = (await self._matches([call]))[call.id]
        if len(matches) != 1:
            raise BusinessRuleError("Сначала выберите клиента")
        return matches[0]

    async def link_order(self, call_id, order_id):
        call = await self.call(call_id, lock=True)
        client = await self.selected_client(call)
        order = await self.db.scalar(
            select(Order).where(
                Order.id == order_id,
                Order.organization_id == self.organization_id,
                Order.client_id == client.id,
            )
        )
        if order is None:
            raise NotFoundError("Заказ клиента не найден")
        call.order_id, call.client_id = order.id, client.id

    async def booked_count(self) -> int:
        return (
            await self.db.scalar(
                select(func.count(func.distinct(Call.order_id)))
                .join(Order, Order.id == Call.order_id)
                .join(
                    ScheduleSlot,
                    ScheduleSlot.order_id == Order.id,
                )
                .where(
                    self.visibility(),
                    Order.organization_id == self.organization_id,
                    Order.status != OrderStatus.CANCELLED,
                )
            )
            or 0
        )

    async def open_task(self, call: Call) -> Task | None:
        return (
            await self.db.scalars(
                select(Task)
                .options(selectinload(Task.assignee))
                .where(
                    Task.call_id == call.id,
                    Task.organization_id == self.organization_id,
                    Task.status != TaskStatus.DONE,
                )
                .with_for_update()
            )
        ).one_or_none()

    async def assign_callback(self, call_id: int, data, actor: User):
        call = await self.call(call_id, lock=True)
        user = await self.db.scalar(
            select(User).where(
                User.id == data.assignee_id,
                User.organization_id == self.organization_id,
                User.is_active.is_(True),
            )
        )
        if user is None:
            raise NotFoundError("Сотрудник не найден")
        task = await self.open_task(call)
        if task is None:
            task = Task(
                call_id=call.id,
                organization_id=self.organization_id,
                title=f"Перезвонить {call.phone}",
                description="Перезвон из колл-центра",
                created_by_id=actor.id,
            )
            self.db.add(task)
        task.assignee = user
        task.callback_due_at = utc(data.due_at)
        task.deadline = data.due_at.astimezone(ZoneInfo(settings.SCHEDULE_TIMEZONE)).date()
        await self.db.flush()

    async def finish_callback(self, call_id: int, data):
        call = await self.call(call_id, lock=True)
        task = await self.open_task(call)
        if task is None:
            raise NotFoundError("Открытая задача не найдена")
        if data.due_at is not None and data.outcome != "unreachable":
            raise BusinessRuleError("Новый срок можно указать, если не дозвонились")
        now = dt.datetime.now(dt.UTC)
        if data.due_at is not None and utc(data.due_at) <= now:
            raise BusinessRuleError("Выберите будущий срок перезвона")
        task.callback_outcome = data.outcome
        task.status, task.completed_at = TaskStatus.DONE, now
        await self.db.flush()
        if data.due_at is not None:
            self.db.add(
                Task(
                    organization_id=self.organization_id,
                    call_id=call.id,
                    title=task.title,
                    description=task.description,
                    created_by_id=task.created_by_id,
                    assignee_id=task.assignee_id,
                    callback_due_at=utc(data.due_at),
                    deadline=data.due_at.astimezone(ZoneInfo(settings.SCHEDULE_TIMEZONE)).date(),
                )
            )
            await self.db.flush()

    async def update_tags(self, call_id: int, tags: list[str]):
        call = await self.call(call_id, lock=True)
        chosen, old = set(tags), {tag["label"] for tag in effective_tags(call)}
        call.added_tags = sorted((set(call.added_tags) | (chosen - old)) - (old - chosen))
        call.removed_tags = sorted((set(call.removed_tags) | (old - chosen)) - (chosen - old))

    async def event(self, data: CallEvent) -> Call:
        stmt = (
            select(Call)
            .where(
                Call.organization_id == self.organization_id,
                Call.source == data.source,
                Call.external_id == data.external_id,
            )
            .with_for_update()
        )
        call = await self.db.scalar(stmt)
        timestamp = utc(data.event_at or data.started_at)
        if call is None:
            try:
                async with self.db.begin_nested():
                    call = Call(
                        organization_id=self.organization_id,
                        source=data.source,
                        external_id=data.external_id,
                        started_at=utc(data.started_at),
                        event_at=timestamp,
                        phone=data.phone,
                        normalized_phone=normalize_phone(data.phone),
                        direction=data.direction,
                        status=data.status,
                        branch=data.branch,
                    )
                    self.db.add(call)
                    await self.db.flush()
            except IntegrityError:
                call = (await self.db.scalars(stmt)).one()
        if utc(timestamp) >= utc(call.event_at) and not (
            call.status != "ringing" and data.status == "ringing"
        ):
            call.phone, call.normalized_phone = data.phone, normalize_phone(data.phone)
            call.started_at, call.event_at = utc(data.started_at), timestamp
            call.direction, call.status, call.branch = (
                data.direction,
                data.status,
                data.branch or call.branch,
            )
        if data.recording_ref and not call.recording_ref:
            call.recording_ref = data.recording_ref
        if call.status == "completed" and call.analysis_status == "unavailable":
            if await self.db.scalar(
                select(CallRecording.call_id).where(CallRecording.call_id == call.id)
            ):
                call.analysis_status = "pending"
        return call

    async def upload(self, source: str, external_id: str, content_type: str, content: bytes):
        call = (
            await self.db.scalars(
                select(Call)
                .where(
                    Call.organization_id == self.organization_id,
                    Call.source == source,
                    Call.external_id == external_id,
                )
                .with_for_update()
            )
        ).one_or_none()
        if call is None:
            raise NotFoundError("Сначала передайте событие звонка")
        digest = hashlib.sha256(content).hexdigest()
        recording = await self.db.get(CallRecording, call.id)
        if recording is None:
            recording = CallRecording(
                call_id=call.id, digest=digest, content=content, content_type=content_type
            )
            self.db.add(recording)
        elif recording.digest == digest:
            return
        else:
            recording.digest, recording.content, recording.content_type = (
                digest,
                content,
                content_type,
            )
        call.analysis_status = "pending" if call.status == "completed" else "unavailable"
        call.analysis_claim = None
        call.analysis_started_at = None
        call.summary, call.ai_tags = None, []
