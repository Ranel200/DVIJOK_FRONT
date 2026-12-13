"""Project each engagement from exact links, without matching clients by name or phone."""

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import case as sql_case
from sqlalchemy import func, select
from sqlalchemy.orm import lazyload

from app.core.config import settings
from app.core.exceptions import NotFoundError
from app.modules.avito.models import AvitoChat, AvitoMessage
from app.modules.call_center.models import Call, CallRecording
from app.modules.clients.models import Client, ClientPhone
from app.modules.dashboard.models import JourneyLink, OrderMilestone, OrderStatusEvent
from app.modules.dashboard.scope import Period, Scope, utc
from app.modules.orders.models import Order
from app.modules.schedule.models import ScheduleSlot
from app.modules.tasks.models import Task
from app.modules.users.models import User
from app.modules.vehicles.models import Vehicle
from app.shared.enums import OrderStatus, TaskStatus

APPROVAL = {OrderStatus.APPROVAL, OrderStatus.AGREEMENT}
STAGES = ("contact", "booking", "arrived", "working", "handed_over")
STATUS_NAMES = {
    "new": "Новое обращение",
    "primary": "Первичная запись",
    "diagnostics": "Диагностика",
    "approval": "На согласовании",
    "agreement": "На согласовании",
    "secondary": "Вторичная запись",
    "waiting": "Ожидает",
    "in_progress": "В работе",
    "done": "Готов к выдаче",
    "cancelled": "Отменён",
}
ACTION_NAMES = {
    "callback": "Перезвонить",
    "confirm": "Подтвердить визит",
    "offer": "Предложить время",
    "ready": "Сообщить о готовности",
    "followup": "Связаться с клиентом",
}


@dataclass
class Entry:
    key: str
    branch: str
    first_at: dt.datetime
    last_at: dt.datetime
    name: str
    client_id: int | None = None
    order_id: int | None = None
    phone: str = ""
    source: object = None
    vehicle: str = ""
    plate: str = ""
    milestone: OrderMilestone | None = None
    unanswered_at: dt.datetime | None = None


@dataclass
class Journey:
    key: str
    entries: list[Entry] = field(default_factory=list)
    tasks: list[Task] = field(default_factory=list)
    slots: list[ScheduleSlot] = field(default_factory=list)
    worked: bool = False

    @property
    def order_entry(self):
        return next((entry for entry in self.entries if entry.key.startswith("order:")), None)

    @property
    def order(self) -> Order | None:
        return self.order_entry.source if self.order_entry else None

    @property
    def milestone(self):
        return self.order_entry.milestone if self.order_entry else None

    @property
    def branch(self):
        return (self.order_entry or self.entries[0]).branch

    @property
    def contact_at(self):
        return min(entry.first_at for entry in self.entries)

    @property
    def last_at(self):
        return max(entry.last_at for entry in self.entries)

    @property
    def client_id(self):
        primary = self.order_entry.client_id if self.order_entry else None
        return primary or next((entry.client_id for entry in self.entries if entry.client_id), None)

    @property
    def stages(self):
        steps = ["contact"]
        if self.slots or (self.order and self.order.scheduled_at):
            steps.append("booking")
        if self.milestone and self.milestone.arrived_at:
            steps.append("arrived")
        if self.order and (
            self.worked or self.order.started_at or self.order.status == OrderStatus.IN_PROGRESS
        ):
            steps.append("working")
        if self.milestone and self.milestone.handed_over_at:
            steps.append("handed_over")
        return steps

    @property
    def open(self):
        return not (
            (self.milestone and self.milestone.handed_over_at)
            or (self.order and self.order.status == OrderStatus.CANCELLED)
            or (
                not self.order
                and all(
                    entry.key.startswith("avito:") and entry.source.status == "closed"
                    for entry in self.entries
                )
            )
        )

    @property
    def action(self):
        def urgency(task):
            due = task.action_due_at or task.callback_due_at
            return (utc(due).timestamp() if due else float("inf"), task.id)

        return min(self.tasks, key=urgency, default=None)

    def needs_action(self, now):
        milestones = self.milestone
        has_visit = (
            self.order
            and not (milestones and milestones.arrived_at)
            and (
                any(utc(slot.end_time) >= now for slot in self.slots)
                or (self.order.scheduled_at and utc(self.order.scheduled_at) >= now)
            )
        )
        return self.open and not self.tasks and not has_visit

    def late_delivery(self, now):
        return (
            self.open
            and self.milestone
            and self.milestone.promised_at
            and (utc(self.milestone.promised_at) < now)
        )


class DashboardData:
    def __init__(self, session, scope: Scope, period: Period, branch: str, now: dt.datetime):
        self.db = session
        self.scope = scope
        self.period = period
        self.branch = branch
        self.now = now
        self.org = scope.user.organization_id
        self.journeys: dict[str, Journey] = {}
        self.entries: dict[str, Entry] = {}
        self.membership: dict[str, str] = {}
        self.tasks: list[Task] = []
        self.slots: list[ScheduleSlot] = []
        self.capacity_slots: list[ScheduleSlot] = []
        self.completed_callbacks: set[int] = set()
        self.order_locations: dict[int, str] = {}
        self.order_status: dict[int, OrderStatus] = {}

    def add(self, entry, group):
        self.entries[entry.key] = entry
        self.membership[entry.key] = group
        self.journeys.setdefault(group, Journey(group)).entries.append(entry)

    def get(self, key: str) -> Journey:
        case = self.journeys.get(self.membership.get(key, key))
        if case is None:
            raise NotFoundError("Обращение не найдено")
        return case

    async def load(self, *, summary_only=False):
        org = self.org
        links = {
            row.source_key: row.journey_key
            for row in (
                await self.db.scalars(select(JourneyLink).where(JourneyLink.organization_id == org))
            ).all()
        }
        query = (
            select(Call, Client.full_name)
            .outerjoin(Client, (Client.id == Call.client_id) & (Client.organization_id == org))
            .where(Call.organization_id == org)
        )
        if summary_only:
            linked_ids = [
                int(key[5:]) for key in (*links, *links.values()) if key.startswith("call:")
            ]
            query = query.where(
                (Call.started_at >= self.period.start)
                | Call.order_id.is_not(None)
                | Call.id.in_(linked_ids)
                | Call.id.in_(
                    select(Task.call_id).where(
                        Task.organization_id == org, Task.call_id.is_not(None)
                    )
                )
            )
        calls = (await self.db.execute(query)).all()
        chats = (
            await self.db.execute(
                select(AvitoChat, Client.full_name, Client.phone)
                .outerjoin(
                    Client, (Client.id == AvitoChat.client_id) & (Client.organization_id == org)
                )
                .where(AvitoChat.profile_id.in_(self.scope.profiles))
            )
        ).all()
        order_locations = defaultdict(set)
        for call, _ in calls:
            if call.branch:
                if call.order_id:
                    order_locations[call.order_id].add(call.branch)
                linked = links.get(f"call:{call.id}", "")
                if linked.startswith("order:"):
                    order_locations[int(linked.split(":")[1])].add(call.branch)
        for chat, _, _ in chats:
            if chat.branch:
                if chat.order_id:
                    order_locations[chat.order_id].add(chat.branch)
                linked = links.get(f"avito:{chat.id}", "")
                if linked.startswith("order:"):
                    order_locations[int(linked.split(":")[1])].add(chat.branch)

        orders = (
            await self.db.execute(
                select(Order, Client.full_name, Client.phone, Vehicle, OrderMilestone)
                .options(lazyload(Order.items), lazyload(Order.documents))
                .outerjoin(Client, (Client.id == Order.client_id) & (Client.organization_id == org))
                .outerjoin(
                    Vehicle, (Vehicle.id == Order.vehicle_id) & (Vehicle.organization_id == org)
                )
                .outerjoin(OrderMilestone, OrderMilestone.order_id == Order.id)
                .where(Order.organization_id == org)
            )
        ).all()
        for order, name, phone, vehicle, milestone in orders:
            known = order_locations[order.id] | self.scope.mechanic_branches.get(
                order.mechanic_id, set()
            )
            branch = order.branch or (
                next(iter(known)) if len(known) == 1 else self.scope.mechanic_branch(None)
            )
            self.order_locations[order.id] = branch
            self.order_status[order.id] = order.status
            if not self.scope.has("crm") or not self.scope.include(branch, self.branch):
                continue
            key = f"order:{order.id}"
            self.add(
                Entry(
                    key,
                    branch,
                    utc(order.created_at),
                    utc(order.updated_at),
                    name or "Клиент не указан",
                    order.client_id,
                    order.id,
                    phone or "",
                    order,
                    vehicle=f"{vehicle.make} {vehicle.model}".strip() if vehicle else "",
                    plate=vehicle.license_plate or "" if vehicle else "",
                    milestone=milestone,
                ),
                links.get(key, key),
            )

        for call, name in calls:
            branch = call.branch or self.order_locations.get(
                call.order_id, self.scope.default_branch
            )
            if not self.scope.has("call-center") or not self.scope.include(branch, self.branch):
                continue
            key = f"call:{call.id}"
            order_key = f"order:{call.order_id}"
            group = links.get(key) or self.membership.get(order_key, key)
            if group in self.journeys and self.journeys[group].branch != branch:
                group = key
            self.add(
                Entry(
                    key,
                    branch,
                    utc(call.started_at),
                    utc(call.event_at),
                    name or call.phone,
                    call.client_id,
                    call.order_id,
                    call.phone,
                    call,
                ),
                group,
            )

        if self.scope.has("avito") and chats:
            incoming = sql_case((AvitoMessage.direction == "incoming", AvitoMessage.sent_at))
            human_reply = sql_case(
                (
                    (AvitoMessage.origin == "operator")
                    & AvitoMessage.status.in_({"sent", "simulated"}),
                    AvitoMessage.sent_at,
                )
            )
            times = {
                chat_id: (first, last, answered)
                for chat_id, first, last, answered in (
                    await self.db.execute(
                        select(
                            AvitoMessage.chat_id,
                            func.min(incoming),
                            func.max(incoming),
                            func.max(human_reply),
                        )
                        .where(AvitoMessage.chat_id.in_([chat.id for chat, _, _ in chats]))
                        .group_by(AvitoMessage.chat_id)
                    )
                ).all()
                if first
            }
            for chat, name, phone in chats:
                profile = self.scope.profiles[chat.profile_id]
                branch = chat.branch or self.order_locations.get(
                    chat.order_id, self.scope.default_branch
                )
                if (profile.demo and settings.is_production) or chat.id not in times:
                    continue
                if not self.scope.avito_visible(profile, chat.branch) or not self.scope.include(
                    branch, self.branch
                ):
                    continue
                key = f"avito:{chat.id}"
                group = links.get(key) or self.membership.get(f"order:{chat.order_id}", key)
                if group in self.journeys and self.journeys[group].branch != branch:
                    group = key
                first, last, answered = times[chat.id]
                waiting = chat.status in {"needs_operator", "operator"} and (
                    not answered or utc(answered) <= utc(last)
                )
                self.add(
                    Entry(
                        key,
                        branch,
                        utc(first),
                        utc(chat.last_at or last),
                        name or chat.participant_name,
                        chat.client_id,
                        chat.order_id,
                        phone or "",
                        chat,
                        unanswered_at=utc(last) if waiting else None,
                    ),
                    group,
                )

        await self.load_schedule()
        await self.load_tasks()
        working_ids = set(
            await self.db.scalars(
                select(OrderStatusEvent.order_id)
                .distinct()
                .where(
                    OrderStatusEvent.order_id.in_(
                        [journey.order.id for journey in self.journeys.values() if journey.order]
                    ),
                    OrderStatusEvent.status == OrderStatus.IN_PROGRESS.value,
                )
            )
        )
        for journey in self.journeys.values():
            journey.worked = journey.order is not None and journey.order.id in working_ids
        return self

    async def load_schedule(self):
        if not self.scope.has("schedule"):
            return
        orders = {item.order.id: item for item in self.journeys.values() if item.order}
        slots = (
            await self.db.scalars(
                select(ScheduleSlot)
                .where(
                    ScheduleSlot.organization_id == self.org,
                    (ScheduleSlot.order_id.in_(orders))
                    | (
                        (ScheduleSlot.start_time < self.period.end)
                        & (ScheduleSlot.end_time > self.period.start)
                    ),
                )
                .order_by(ScheduleSlot.start_time)
            )
        ).all()
        for slot in slots:
            if self.order_status.get(slot.order_id) == OrderStatus.CANCELLED:
                continue
            overlap = (
                utc(slot.start_time) < self.period.end and utc(slot.end_time) > self.period.start
            )
            if overlap:
                self.capacity_slots.append(slot)
            branch = self.order_locations.get(
                slot.order_id, self.scope.mechanic_branch(slot.mechanic_id)
            )
            if not self.scope.include(branch, self.branch):
                continue
            if slot.order_id in orders:
                orders[slot.order_id].slots.append(slot)
            if overlap:
                self.slots.append(slot)

    async def load_tasks(self):
        if not (self.scope.has("tasks") or self.scope.has("call-center")):
            return
        call_ids = [
            entry.source.id for entry in self.entries.values() if isinstance(entry.source, Call)
        ]
        rows = (
            await self.db.scalars(
                select(Task)
                .options(lazyload(Task.assignee))
                .where(
                    Task.organization_id == self.org,
                    (Task.status != TaskStatus.DONE) | Task.call_id.in_(call_ids),
                )
            )
        ).all()
        for task in rows:
            group = task.journey_key or self.membership.get(f"call:{task.call_id}")
            group = self.membership.get(group, group)
            case = self.journeys.get(group)
            if task.status == TaskStatus.DONE:
                if task.call_id and task.callback_outcome in {"booked", "declined", "other"}:
                    self.completed_callbacks.add(task.call_id)
                continue
            if case and task.assignee_id:
                case.tasks.append(task)
            if self.scope.has("tasks") and (
                case
                or (
                    not group
                    and self.scope.user.is_owner
                    and self.scope.include(self.scope.default_branch, self.branch)
                )
            ):
                self.tasks.append(task)

    async def phones(self, case):
        if not case.client_id:
            return []
        client = await self.db.scalar(
            select(Client).where(Client.id == case.client_id, Client.organization_id == self.org)
        )
        if client is None:
            return []
        contacts = (
            await self.db.scalars(
                select(ClientPhone)
                .where(ClientPhone.client_id == client.id)
                .order_by(ClientPhone.id)
            )
        ).all()
        result = [
            {
                "phone": row.phone,
                "name": row.name,
                "label": row.label,
                "primary": row.normalized_phone == client.normalized_phone,
            }
            for row in contacts
        ]
        if client.phone and not any(row["primary"] for row in result):
            result.insert(0, {"phone": client.phone, "name": "", "label": "", "primary": True})
        return result

    async def people(self):
        return dict(
            (
                await self.db.execute(
                    select(User.id, User.full_name).where(User.organization_id == self.org)
                )
            ).all()
        )

    def row(self, case, people):
        anchor = case.order_entry or case.entries[0]
        if anchor.key.startswith("order:") and not anchor.client_id:
            anchor = next((entry for entry in case.entries if entry.client_id), anchor)
        order = case.order
        milestone = case.milestone
        action = case.action
        operator_id = next(
            (
                entry.source.operator_id
                for entry in case.entries
                if isinstance(entry.source, AvitoChat) and entry.source.operator_id
            ),
            None,
        )
        assignee = (
            action.assignee_id
            if action
            else operator_id or (order.created_by_id if order else None)
        )
        due_at = (action.action_due_at or action.callback_due_at) if action else None
        status = (
            "handed_over"
            if milestone and milestone.handed_over_at
            else (order.status.value if order else None)
        )
        return {
            "key": case.key,
            "client": anchor.name,
            "branch": case.branch,
            "phone": anchor.phone,
            "vehicle": case.order_entry.vehicle if case.order_entry else "",
            "plate": case.order_entry.plate if case.order_entry else "",
            "order_id": order.id if order else None,
            "order_number": order.number if order else None,
            "stage": case.stages[-1],
            "reached": case.stages,
            "status": "Выдано" if status == "handed_over" else STATUS_NAMES.get(status),
            "open": case.open,
            "contact_at": case.contact_at,
            "last_at": case.last_at,
            "responsible": people.get(assignee),
            "responsible_id": assignee,
            "action": action.title if action else None,
            "action_id": action.id if action else None,
            "due_at": utc(due_at) if due_at else None,
            "overdue": (
                bool(due_at and utc(due_at) < self.now)
                if due_at
                else bool(action and action.deadline and action.deadline < self.period.today)
            ),
        }

    def callback_needed(self, entry):
        call = entry.source
        return (
            isinstance(call, Call)
            and call.status == "missed"
            and call.id not in self.completed_callbacks
            and self.period.includes(call.started_at)
        )

    def avito_waiting(self, entry):
        return self.period.includes(entry.unanswered_at)

    def queue(self, case, kind):
        if kind == "callbacks":
            return any(self.callback_needed(entry) for entry in case.entries)
        if kind == "avito":
            return any(self.avito_waiting(entry) for entry in case.entries)
        if kind == "delivery":
            return bool(case.late_delivery(self.now))
        if kind == "approval":
            return bool(case.open and case.order and case.order.status in APPROVAL)
        if kind == "overdue_tasks":
            return any(
                (utc(task.action_due_at or task.callback_due_at) < self.now)
                if task.action_due_at or task.callback_due_at
                else bool(task.deadline and task.deadline < self.period.today)
                for task in case.tasks
            )
        return self.period.includes(case.contact_at) and case.needs_action(self.now)

    async def detail(self, case, selected_call_id=None):
        result = self.row(case, await self.people())
        history = []
        orders = []
        contacts = await self.phones(case)
        selected_call = next(
            (
                entry.source
                for entry in case.entries
                if isinstance(entry.source, Call) and entry.source.id == selected_call_id
            ),
            None,
        )
        if selected_call_id and selected_call is None:
            raise NotFoundError("Звонок этого обращения не найден")
        result["callback_phone"] = (
            selected_call.phone
            if selected_call
            else next((row["phone"] for row in contacts if row["primary"]), "")
        )
        for entry in case.entries:
            channel, _, identifier = entry.key.partition(":")
            entry_id = int(identifier)
            if channel == "call":
                call = entry.source
                history.append(
                    {
                        "id": entry.key,
                        "type": channel,
                        "at": entry.first_at,
                        "ref": entry_id,
                        "title": {
                            "incoming": "Входящий звонок",
                            "outgoing": "Исходящий звонок",
                        }.get(call.direction),
                        "text": call.summary,
                        "recording": await self.db.scalar(
                            select(CallRecording.call_id).where(CallRecording.call_id == entry_id)
                        )
                        is not None,
                        "tags": [
                            tag
                            for tag in dict.fromkeys((call.ai_tags or []) + (call.added_tags or []))
                            if tag not in (call.removed_tags or [])
                        ],
                        "phone": call.phone,
                    }
                )
            elif channel == "avito":
                messages = (
                    await self.db.scalars(
                        select(AvitoMessage)
                        .where(
                            AvitoMessage.chat_id == entry_id,
                            AvitoMessage.status.in_({"received", "sent", "simulated"}),
                        )
                        .order_by(AvitoMessage.sent_at.desc(), AvitoMessage.id.desc())
                        .limit(25)
                    )
                ).all()
                history += [
                    {
                        "id": f"message:{message.id}",
                        "type": "avito",
                        "at": utc(message.sent_at),
                        "ref": entry_id,
                        "title": f"Авито · {message.author}",
                        "text": message.text,
                    }
                    for message in messages
                ]
            else:
                orders.append(
                    {"id": entry_id, "number": entry.source.number, "status": result["status"]}
                )
                history.append(
                    {
                        "id": f"created:{entry_id}",
                        "type": "order",
                        "at": entry.first_at,
                        "ref": entry_id,
                        "title": f"Создан заказ №{entry.source.number}",
                    }
                )
                milestones = entry.milestone
                if milestones:
                    for field_name, label in (
                        ("arrived_at", "Клиент приехал"),
                        ("handed_over_at", "Автомобиль выдан"),
                    ):
                        when = getattr(milestones, field_name)
                        if when:
                            history.append(
                                {
                                    "id": f"{field_name}:{entry_id}",
                                    "type": "order",
                                    "at": utc(when),
                                    "ref": entry_id,
                                    "title": label,
                                }
                            )
                statuses = (
                    await self.db.scalars(
                        select(OrderStatusEvent)
                        .where(OrderStatusEvent.order_id == entry_id)
                        .order_by(OrderStatusEvent.occurred_at.desc())
                        .limit(50)
                    )
                ).all()
                history += [
                    {
                        "id": f"status:{event.id}",
                        "type": "order",
                        "at": utc(event.occurred_at),
                        "ref": entry_id,
                        "title": STATUS_NAMES.get(event.status, event.status),
                    }
                    for event in statuses
                ]
        for slot in case.slots:
            history.append(
                {
                    "id": f"booking:{slot.id}",
                    "type": "booking",
                    "at": utc(slot.created_at),
                    "ref": slot.order_id,
                    "title": "Запись к мастеру",
                    "scheduled_at": utc(slot.start_time),
                }
            )
        result.update(
            history=sorted(history, key=lambda item: (item["at"], item["id"])),
            orders=orders,
            contacts=contacts,
            sources=[entry.key for entry in case.entries],
            arrived_at=case.milestone.arrived_at if case.milestone else None,
            promised_at=case.milestone.promised_at if case.milestone else None,
            handed_over_at=case.milestone.handed_over_at if case.milestone else None,
        )
        return result
