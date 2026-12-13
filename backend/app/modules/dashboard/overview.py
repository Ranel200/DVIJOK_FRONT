"""Counts and their drill-downs share one calculation."""

import datetime as dt
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import func, select

from app.modules.avito.models import AvitoChat, AvitoMessage
from app.modules.call_center.models import Call, TelephonySettings
from app.modules.dashboard.journey import APPROVAL, STAGES
from app.modules.dashboard.models import AccountingSync, PaymentCoverage, Settlement
from app.modules.dashboard.scope import utc
from app.modules.mechanics.models import Mechanic
from app.modules.schedule.models import MechanicBlock
from app.modules.schedule.repository import ScheduleRepository
from app.modules.schedule.service import ScheduleService
from app.shared.enums import OrderStatus

QUEUES = ("callbacks", "avito", "no_action", "delivery", "approval", "overdue_tasks")


def length(intervals):
    spans = []
    for left, right in sorted((left, right) for left, right in intervals if left < right):
        if spans and left <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(right, spans[-1][1]))
        else:
            spans.append((left, right))
    return sum((right - left).total_seconds() for left, right in spans) / 60


def clipped(intervals, start, end):
    return [
        (max(left, start), min(right, end))
        for left, right in intervals
        if left < end and right > start
    ]


async def capacity(data):
    if not data.scope.has("schedule"):
        return None, []
    timezone = data.period.timezone
    people = (
        await data.db.scalars(
            select(Mechanic).where(
                Mechanic.organization_id == data.org, Mechanic.is_active.is_(True)
            )
        )
    ).all()
    people = [
        person
        for person in people
        if data.scope.include(data.scope.mechanic_branch(person.id), data.branch)
    ]
    mechanic_ids = [person.id for person in people]
    if not mechanic_ids:
        return [], []
    blocks = (
        await data.db.scalars(
            select(MechanicBlock).where(
                MechanicBlock.organization_id == data.org,
                MechanicBlock.mechanic_id.in_(mechanic_ids),
                MechanicBlock.start_time < data.period.end,
                MechanicBlock.end_time > data.period.start,
            )
        )
    ).all()
    outages = defaultdict(list)
    bookings = defaultdict(list)
    for block in blocks:
        outages[block.mechanic_id].append((utc(block.start_time), utc(block.end_time)))
    for slot in data.capacity_slots:
        bookings[slot.mechanic_id].append((utc(slot.start_time), utc(slot.end_time)))
    # Capacity describes the roster, independently from the visit's attributed branch.
    schedule = ScheduleService(ScheduleRepository(data.db, data.org))
    accum = defaultdict(lambda: {"busy_minutes": 0.0, "free_minutes": 0.0})
    one_day = data.period.first == data.period.last
    for person in people:
        working = await schedule.working_hours(person.id)
        for offset in range((data.period.last - data.period.first).days + 1):
            day = data.period.first + dt.timedelta(days=offset)
            breaks = []
            for item in person.schedule_breaks or []:
                try:
                    breaks.append(
                        tuple(
                            dt.datetime.combine(day, dt.time.fromisoformat(item[key]), timezone)
                            for key in ("start", "end")
                        )
                    )
                except (KeyError, TypeError, ValueError):
                    continue
            unavailable = outages[person.id] + breaks
            for window in (item for item in working.intervals if item.weekday == day.weekday()):
                start = dt.datetime.combine(day, window.start_time, timezone)
                end = dt.datetime.combine(day, window.end_time, timezone)
                cursor = start.replace(minute=0, second=0, microsecond=0) if one_day else start
                while cursor < end:
                    left = max(cursor, start)
                    right = min(end, cursor + dt.timedelta(hours=1)) if one_day else end
                    key = cursor.strftime("%H:%M" if one_day else "%d.%m")
                    block = clipped(unavailable, left, right)
                    busy = clipped(bookings[person.id], left, right)
                    working_minutes = (right - left).total_seconds() / 60
                    occupied = length(block + busy) - length(block)
                    accum[key]["busy_minutes"] += max(0, occupied)
                    accum[key]["free_minutes"] += max(0, working_minutes - length(block + busy))
                    cursor = right
    bars = [
        {"label": label, **accum[label]}
        for label in sorted(accum, key=lambda x: x if one_day else x[3:] + x[:2])
    ]
    return bars, mechanic_ids


def visit_rows(data):
    by_order = {case.order.id: case for case in data.journeys.values() if case.order}
    rows = []
    seen = set()
    for slot in data.slots:
        if not data.period.includes(slot.start_time):
            continue
        case = by_order.get(slot.order_id)
        branch = data.order_locations.get(
            slot.order_id, data.scope.mechanic_branch(slot.mechanic_id)
        )
        rows.append(
            {
                "id": f"slot:{slot.id}",
                "case": case.key if case else None,
                "branch": branch,
                "title": case.order_entry.name if case else slot.title or "Запись к мастеру",
                "at": utc(slot.start_time),
                "arrived": bool(case and case.milestone and case.milestone.arrived_at),
                "order_id": slot.order_id if data.scope.has("crm") else None,
                "mechanic_id": slot.mechanic_id,
            }
        )
        if slot.order_id:
            seen.add(slot.order_id)
    for case in by_order.values():
        order = case.order
        if (
            order.id in seen
            or order.status == OrderStatus.CANCELLED
            or not data.period.includes(order.scheduled_at)
        ):
            continue
        rows.append(
            {
                "id": f"order:{order.id}",
                "case": case.key,
                "branch": case.branch,
                "title": case.order_entry.name,
                "at": utc(order.scheduled_at),
                "order_id": order.id,
                "arrived": bool(case.milestone and case.milestone.arrived_at),
                "mechanic_id": order.mechanic_id,
            }
        )
    return sorted(rows, key=lambda row: row["at"])


async def payments(data):
    config = await data.db.get(AccountingSync, data.org)
    if config is None:
        return None, {"status": "disconnected"}
    updated = utc(config.synced_at)
    source = {
        "status": "available",
        "updated_at": updated,
        "stale": data.now - updated > dt.timedelta(hours=24),
    }
    coverage = await data.db.scalar(
        select(PaymentCoverage.id)
        .where(
            PaymentCoverage.organization_id == data.org,
            PaymentCoverage.covered_from <= data.period.start,
            PaymentCoverage.covered_to >= min(data.now, data.period.end),
        )
        .limit(1)
    )
    if coverage is None:
        return None, {**source, "status": "partial"}
    rows = (
        await data.db.scalars(
            select(Settlement)
            .where(
                Settlement.organization_id == data.org,
                Settlement.branch.in_([data.branch] if data.branch else data.scope.branches),
                Settlement.occurred_at >= data.period.start,
                Settlement.occurred_at < data.period.end,
            )
            .order_by(Settlement.occurred_at.desc(), Settlement.id.desc())
        )
    ).all()
    return rows, source


async def source_info(data):
    info = {}
    if data.scope.has("call-center"):
        config = await data.db.get(TelephonySettings, data.org)
        stamp = await data.db.scalar(
            select(func.max(Call.event_at)).where(
                Call.organization_id == data.org,
                Call.branch.in_([data.branch] if data.branch else data.scope.branches)
                | (
                    (Call.branch == "") & data.scope.include(data.scope.default_branch, data.branch)
                ),
            )
        )
        info["calls"] = {
            "status": "available"
            if config and config.sip_domain and config.webhook_digest
            else "imported"
            if stamp
            else "disconnected",
            "updated_at": utc(stamp) if stamp else None,
            "stale": bool(stamp and data.now - utc(stamp) > dt.timedelta(hours=24)),
        }
    if data.scope.has("avito"):
        profiles = [
            profile
            for profile in data.scope.profiles.values()
            if set(profile.branches).intersection(data.scope.branches)
            and (not data.branch or data.branch in profile.branches)
        ]
        connected = [profile for profile in profiles if profile.connected and not profile.demo]
        updates = [utc(profile.synced_at) for profile in connected if profile.synced_at]
        imported = any(isinstance(entry.source, AvitoChat) for entry in data.entries.values())
        info["avito"] = {
            "status": "available"
            if updates
            else "pending"
            if connected
            else "imported"
            if imported
            else "disconnected",
            "updated_at": min(updates, default=None),
            "stale": bool(
                updates
                and (
                    any(profile.sync_error for profile in connected)
                    or data.now - min(updates) > dt.timedelta(minutes=5)
                )
            ),
        }
    for key in ("calls", "avito"):
        info.setdefault(key, {"status": "forbidden"})
    return info


async def avito_events(data, *, detail=False):
    by_id = {
        entry.source.id: entry
        for entry in data.entries.values()
        if isinstance(entry.source, AvitoChat)
    }
    query = select(AvitoMessage if detail else AvitoMessage.chat_id).where(
        AvitoMessage.chat_id.in_(by_id),
        AvitoMessage.direction == "incoming",
        AvitoMessage.sent_at >= data.period.start,
        AvitoMessage.sent_at < data.period.end,
    )
    if detail:
        query = query.order_by(AvitoMessage.sent_at.desc(), AvitoMessage.id.desc())
    rows = (await data.db.scalars(query)).all()
    if not detail:
        return rows
    return [
        {
            "id": f"message:{message.id}",
            "case": data.membership[by_id[message.chat_id].key],
            "branch": by_id[message.chat_id].branch,
            "title": by_id[message.chat_id].name,
            "text": message.text,
            "at": utc(message.sent_at),
            "ref": message.chat_id,
            "type": "avito",
        }
        for message in rows
    ]


def call_entries(data):
    return [
        entry
        for entry in data.entries.values()
        if isinstance(entry.source, Call)
        and entry.source.direction == "incoming"
        and data.period.includes(entry.first_at)
    ]


def repair_cases(data, metric):
    def matches(case):
        if metric == "delivery":
            return case.late_delivery(data.now)
        if not case.open or not case.order:
            return False
        return (
            case.order.status
            in {
                "working": {OrderStatus.IN_PROGRESS},
                "ready": {OrderStatus.DONE},
                "approval": APPROVAL,
            }[metric]
        )

    return [case for case in data.journeys.values() if matches(case)]


def attention_counts(data, sources):
    counts = {
        "callbacks": sum(data.callback_needed(entry) for entry in data.entries.values()),
        "avito": sum(data.avito_waiting(entry) for entry in data.entries.values()),
        "no_action": sum(data.queue(case, "no_action") for case in data.journeys.values()),
        "delivery": len(repair_cases(data, "delivery")) if data.scope.has("crm") else None,
        "approval": len(repair_cases(data, "approval")) if data.scope.has("crm") else None,
        "overdue_tasks": sum(
            bool(utc(task.action_due_at or task.callback_due_at) < data.now)
            if task.action_due_at or task.callback_due_at
            else bool(task.deadline and task.deadline < data.period.today)
            for task in data.tasks
        )
        if data.scope.has("tasks")
        else None,
    }
    for key, source in (("callbacks", "calls"), ("avito", "avito")):
        if sources[source]["status"] in {"disconnected", "forbidden", "pending"}:
            counts[key] = None
    return counts


async def summary(data):
    payment_rows, payment_source = await payments(data)
    sources = await source_info(data)
    sources["payments"] = payment_source

    def available(key):
        return sources[key]["status"] in {"available", "imported"}

    visits = visit_rows(data) if data.scope.has("schedule") else None
    avito = await avito_events(data) if available("avito") else None
    calls = call_entries(data) if available("calls") else None
    branches = [data.branch] if data.branch else sorted(data.scope.branches)
    branch_rows = []
    for branch in branches:
        branch_rows.append(
            {
                "branch": branch,
                "visits": sum(row["branch"] == branch for row in visits)
                if visits is not None
                else None,
                "paid": sum(
                    (row.amount for row in payment_rows if row.branch == branch), Decimal(0)
                )
                if payment_rows is not None
                else None,
            }
        )
    cohort = [case for case in data.journeys.values() if data.period.includes(case.contact_at)]
    workload, mechanic_ids = await capacity(data)
    return {
        "now": data.now,
        "today": data.period.today,
        "timezone": str(data.period.timezone),
        "start": data.period.first,
        "end": data.period.last,
        "branches": sorted(data.scope.branches),
        "sources": sources,
        "branch_rows": branch_rows,
        "totals": {
            "visits": len(visits) if visits is not None else None,
            "working": len(repair_cases(data, "working")) if data.scope.has("crm") else None,
            "delivery": len(repair_cases(data, "delivery")) if data.scope.has("crm") else None,
            "approval": len(repair_cases(data, "approval")) if data.scope.has("crm") else None,
            "ready": len(repair_cases(data, "ready")) if data.scope.has("crm") else None,
            "calls": len(calls) if calls is not None else None,
            "avito": len(avito) if avito is not None else None,
            "paid": sum((row.amount for row in payment_rows), Decimal(0))
            if payment_rows is not None
            else None,
            "orders_amount": sum(
                (
                    case.order.total_amount
                    for case in data.journeys.values()
                    if case.order
                    and case.order.status != OrderStatus.CANCELLED
                    and data.period.includes(case.order.created_at)
                ),
                Decimal(0),
            )
            if data.scope.has("crm")
            else None,
        },
        "capacity": workload,
        "mechanic_ids": mechanic_ids,
        "attention": attention_counts(data, sources),
        "funnel": {stage: sum(stage in case.stages for case in cohort) for stage in STAGES},
    }
