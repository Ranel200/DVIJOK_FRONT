"""Management dashboard and actions scoped to one organization and its branches."""

import datetime as dt
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_owner
from app.core.exceptions import BusinessRuleError, ConflictError, ForbiddenError, NotFoundError
from app.modules.dashboard.journey import ACTION_NAMES, DashboardData
from app.modules.dashboard.models import (
    AccountingSync,
    JourneyLink,
    OrderMilestone,
    PaymentCoverage,
    Settlement,
)
from app.modules.dashboard.overview import (
    avito_events,
    call_entries,
    payments,
    repair_cases,
    summary,
    visit_rows,
)
from app.modules.dashboard.schemas import (
    AccountingImport,
    ActionInput,
    DashboardFilters,
    Key,
    MergeInput,
    Metric,
    MilestoneInput,
    Queue,
)
from app.modules.dashboard.scope import Period, Scope, utc
from app.modules.orders.models import Order
from app.modules.organizations.models import Organization
from app.modules.tasks.models import Task
from app.modules.tasks.schemas import TaskCreate, TaskEmployee
from app.modules.tasks.service import TaskService
from app.modules.users.models import User
from app.shared.enums import OrderStatus, UserRole
from app.shared.identifiers import normalize_phone

router = APIRouter(prefix="/dashboard", tags=["dashboard"])
Db = Annotated[AsyncSession, Depends(get_db, scope="function")]
Actor = Annotated[User, Depends(get_current_user)]
Filters = Annotated[DashboardFilters, Depends()]
Stage = Literal["", "contact", "booking", "arrived", "working", "handed_over"]
Mode = Literal["all", "attention", "no_action"]


async def scope_for(db: Db, actor: Actor):
    if not actor.is_owner and (
        actor.role not in {UserRole.ADMIN, UserRole.MANAGER}
        or not (actor.ui_permissions or {}).get("dashboard")
    ):
        raise ForbiddenError("Доступ к дашборду закрыт владельцем")
    return await Scope.load(db, actor)


Allowed = Annotated[Scope, Depends(scope_for)]


async def project(db: Db, scope: Allowed, filters: Filters, request: Request = None):
    scope.allow_branch(filters.branch)
    now = dt.datetime.now(dt.UTC)
    return await DashboardData(
        db, scope, Period.from_filters(filters, now), filters.branch, now
    ).load(summary_only=request is not None and request.url.path.endswith("/summary"))


Data = Annotated[DashboardData, Depends(project)]


@router.get("/summary")
async def overview(data: Data):
    return await summary(data)


def paginate(rows, offset, limit):
    return {"items": rows[offset : offset + limit], "total": len(rows)}


@router.get("/journeys")
async def journeys(
    data: Data,
    stage: Stage = "",
    mode: Mode = "all",
    queue: Queue | None = None,
    query: Annotated[str, Query(max_length=120)] = "",
    link_to: Key | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
):
    people = await data.people()
    needle = " ".join(query.casefold().split())
    digits = "".join(character for character in needle if character.isdigit())
    contacts = {}
    if digits and all(character.isdigit() or character in "+()- .№" for character in needle):
        from app.modules.clients.models import Client, ClientPhone

        full_phone = normalize_phone(needle)
        if full_phone:
            digits = "".join(character for character in full_phone if character.isdigit())

        for client_id, normalized in (
            await data.db.execute(
                select(Client.id, ClientPhone.normalized_phone)
                .join(ClientPhone, ClientPhone.client_id == Client.id)
                .where(Client.organization_id == data.org)
            )
        ).all():
            contacts.setdefault(client_id, []).append(normalized)
    if link_to and not data.scope.user.is_owner:
        raise ForbiddenError("Привязка доступна владельцу")
    target = data.get(link_to) if link_to else None
    rows = []
    for case in sorted(data.journeys.values(), key=lambda case: case.last_at, reverse=True):
        if target:
            different_clients = (
                target.client_id and case.client_id and target.client_id != case.client_id
            )
            if (
                case.key == target.key
                or case.branch != target.branch
                or (target.order and case.order)
                or different_clients
            ):
                continue
        elif queue:
            if not data.queue(case, queue):
                continue
        elif not data.period.includes(case.contact_at):
            continue
        if stage and stage not in case.stages:
            continue
        if mode == "attention" and not case.open:
            continue
        if mode == "no_action" and not case.needs_action(data.now):
            continue
        row = data.row(case, people)
        if mode == "attention" and not (
            row["overdue"]
            or any(
                data.queue(case, kind) for kind in ("callbacks", "avito", "no_action", "delivery")
            )
        ):
            continue
        if needle:
            searchable = " ".join(
                [
                    row["client"],
                    row["vehicle"],
                    row["plate"],
                    row["order_number"] or "",
                    f"№{row['order_number']}" if row["order_number"] else "",
                ]
                + [entry.name for entry in case.entries]
            ).casefold()
            phone_matches = digits and any(
                digits in "".join(character for character in phone if character.isdigit())
                for phone in [entry.phone for entry in case.entries]
                + contacts.get(case.client_id, [])
            )
            if needle not in searchable and not phone_matches:
                continue
        entries = (
            [entry for entry in case.entries if data.callback_needed(entry)]
            if queue == "callbacks"
            else [entry for entry in case.entries if data.avito_waiting(entry)]
            if queue == "avito"
            else []
        )
        if entries:
            rows.extend(
                {
                    **row,
                    "item_key": entry.key,
                    "source_ref": entry.source.id,
                    "source_type": entry.key.split(":")[0],
                    "last_at": entry.unanswered_at or entry.last_at,
                }
                for entry in entries
            )
        else:
            rows.append(row)
    return paginate(rows, offset, limit)


@router.get("/metrics/{metric}")
async def drill_down(
    metric: Metric,
    data: Data,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
):
    if metric == "payments":
        settlements, source = await payments(data)
        rows = [
            {
                "id": item.id,
                "title": item.external_id,
                "branch": item.branch,
                "at": item.occurred_at,
                "amount": str(item.amount),
                "order_id": item.order_id if f"order:{item.order_id}" in data.entries else None,
            }
            for item in settlements or []
        ]
        return {**paginate(rows, offset, limit), "source": source}
    if metric == "visits":
        rows = visit_rows(data) if data.scope.has("schedule") else []
    elif metric == "calls":
        rows = [
            {
                "id": entry.key,
                "case": data.membership[entry.key],
                "title": entry.name,
                "branch": entry.branch,
                "at": entry.first_at,
                "ref": entry.source.id,
                "type": "call",
            }
            for entry in sorted(call_entries(data), key=lambda item: item.first_at, reverse=True)
        ]
    elif metric == "avito":
        rows = await avito_events(data, detail=True)
    else:
        people = await data.people()
        rows = [data.row(case, people) for case in repair_cases(data, metric)]
    return paginate(rows, offset, limit)


@router.get("/journeys/{key}")
async def detail(key: Key, data: Data, call_id: Annotated[int | None, Query(gt=0)] = None):
    return await data.detail(data.get(key), selected_call_id=call_id)


@router.get("/staff")
async def staff(data: Data):
    if not data.scope.has("tasks"):
        return []
    actors = await TaskService(data.db, data.scope.user).employees()
    if data.scope.user.is_owner or not data.scope.named_branches:
        return actors
    branch_set = {data.branch} if data.branch else data.scope.branches
    granted = {
        int(employee)
        for profile in data.scope.profiles.values()
        for employee, branches in profile.grants.items()
        if employee.isdigit() and branch_set.intersection(branches)
    }
    return [actor for actor in actors if actor.id in granted]


async def lock_org(db, org):
    if (
        await db.scalar(select(Organization.id).where(Organization.id == org).with_for_update())
        is None
    ):
        raise NotFoundError("Организация не найдена")


@router.post("/journeys/{key}/actions")
async def action(key: Key, body: ActionInput, db: Db, scope: Allowed, filters: Filters):
    if not scope.has("tasks"):
        raise ForbiddenError("Нет доступа к задачнику")
    await lock_org(db, scope.user.organization_id)
    data = await project(db, scope, filters)
    case = data.get(key)
    existing = await db.scalar(
        select(Task).where(Task.organization_id == data.org, Task.action_key == body.operation_key)
    )
    title = ACTION_NAMES[body.kind]
    if existing is not None:
        if (
            existing.journey_key != case.key
            or existing.assignee_id != body.assignee_id
            or existing.title != title
            or utc(existing.action_due_at) != utc(body.due_at)
        ):
            raise ConflictError("Действие уже сохранено с другими параметрами")
        return {"id": existing.id}
    if not case.open or utc(body.due_at) <= data.now:
        raise BusinessRuleError("Выберите открытое обращение и будущий срок")
    branch_data = data
    if data.branch != case.branch:
        branch_data = await project(db, scope, filters.model_copy(update={"branch": case.branch}))
    if body.assignee_id not in {employee.id for employee in await staff(branch_data)}:
        raise NotFoundError("Сотрудник недоступен для этого филиала")
    order = f" · заказ №{case.order.number}" if case.order else ""
    client = (case.order_entry or case.entries[0]).name
    task = await TaskService(db, scope.user).create(
        TaskCreate(
            title=title,
            description=f"{client} · {case.branch}{order}",
            deadline=body.due_at.astimezone(data.period.timezone).date(),
            employee=TaskEmployee(id=body.assignee_id, name="", role=""),
        ),
        journey_key=case.key,
        action_due_at=utc(body.due_at),
        action_key=body.operation_key,
    )
    return {"id": task.id}


@router.post("/journeys/{key}/merge", dependencies=[Depends(require_owner)])
async def merge(key: Key, body: MergeInput, db: Db, scope: Allowed, filters: Filters):
    await lock_org(db, scope.user.organization_id)
    data = await project(db, scope, filters)
    target, candidate = data.get(key), data.get(body.source)
    if target.key == candidate.key:
        return {"key": target.key}
    if target.branch != candidate.branch or (target.order and candidate.order):
        raise ConflictError("Связать можно события одного визита и одного филиала")
    if target.client_id and candidate.client_id and target.client_id != candidate.client_id:
        raise ConflictError("События относятся к разным клиентам")
    entry = target.order_entry or candidate.order_entry
    group = entry.key if entry else target.key
    sources = [entry.key for entry in target.entries + candidate.entries]
    existing = {
        row.source_key: row
        for row in (
            await db.scalars(
                select(JourneyLink).where(
                    JourneyLink.organization_id == data.org, JourneyLink.source_key.in_(sources)
                )
            )
        ).all()
    }
    for source in sources:
        if source in existing:
            existing[source].journey_key = group
        else:
            db.add(JourneyLink(organization_id=data.org, source_key=source, journey_key=group))
    await db.execute(
        update(Task)
        .where(Task.organization_id == data.org, Task.journey_key.in_([target.key, candidate.key]))
        .values(journey_key=group)
    )
    return {"key": group}


@router.put("/journeys/{key}/milestone")
async def milestone(key: Key, body: MilestoneInput, db: Db, scope: Allowed, filters: Filters):
    if not scope.has("crm"):
        raise ForbiddenError("Нет доступа к CRM")
    await lock_org(db, scope.user.organization_id)
    data = await project(db, scope, filters)
    case = data.get(key)
    if not case.order:
        raise BusinessRuleError("Сначала свяжите обращение с заказом")
    order = (
        await db.execute(
            select(Order.id, Order.status)
            .where(Order.id == case.order.id, Order.organization_id == data.org)
            .with_for_update()
        )
    ).one_or_none()
    if order is None or order.status == OrderStatus.CANCELLED:
        raise BusinessRuleError("Заказ отменён или удалён")
    record = await db.get(OrderMilestone, order.id)
    if record is None:
        record = OrderMilestone(order_id=order.id)
        db.add(record)
    if body.kind == "arrival" and not record.arrived_at:
        if record.handed_over_at:
            raise BusinessRuleError("Автомобиль уже выдан")
        record.arrived_at = data.now
    elif body.kind == "promise":
        if record.handed_over_at:
            raise BusinessRuleError("Автомобиль уже выдан")
        record.promised_at = utc(body.promised_at)
    elif body.kind == "handover" and not record.handed_over_at:
        if order.status != OrderStatus.DONE:
            raise BusinessRuleError("Сначала переведите заказ в статус «Готово»")
        record.handed_over_at = data.now
    return {
        "arrived_at": record.arrived_at,
        "promised_at": record.promised_at,
        "handed_over_at": record.handed_over_at,
    }


@router.post("/accounting/import", dependencies=[Depends(require_owner)])
async def import_accounting(body: AccountingImport, db: Db, scope: Allowed):
    org = scope.user.organization_id
    await lock_org(db, org)
    ids = {row.external_id for row in body.payments}
    order_ids = {row.order_id for row in body.payments if row.order_id}
    if order_ids != set(
        await db.scalars(
            select(Order.id).where(Order.organization_id == org, Order.id.in_(order_ids))
        )
    ):
        raise NotFoundError("В выгрузке указан заказ другой организации или удалённый заказ")
    existing = {
        item.external_id: item
        for item in (
            await db.scalars(
                select(Settlement).where(
                    Settlement.organization_id == org, Settlement.external_id.in_(ids)
                )
            )
        ).all()
    }
    for row in body.payments:
        scope.allow_branch(row.branch)
        payment = existing.get(row.external_id)
        if payment is None:
            payment = Settlement(organization_id=org, external_id=row.external_id)
            db.add(payment)
        payment.branch, payment.order_id = row.branch, row.order_id
        payment.occurred_at, payment.amount = utc(row.occurred_at), row.amount
    sync = await db.get(AccountingSync, org)
    start, end = utc(body.covered_from), utc(body.covered_to)
    now = dt.datetime.now(dt.UTC)
    spans = (
        await db.scalars(
            select(PaymentCoverage).where(
                PaymentCoverage.organization_id == org,
                PaymentCoverage.covered_from <= end,
                PaymentCoverage.covered_to >= start,
            )
        )
    ).all()
    for span in spans:
        start, end = min(start, utc(span.covered_from)), max(end, utc(span.covered_to))
        await db.delete(span)
    db.add(PaymentCoverage(organization_id=org, covered_from=start, covered_to=end))
    if sync is None:
        sync = AccountingSync(organization_id=org)
        db.add(sync)
    elif start <= utc(sync.covered_to) and end >= utc(sync.covered_from):
        start, end = min(start, utc(sync.covered_from)), max(end, utc(sync.covered_to))
    sync.synced_at, sync.covered_from, sync.covered_to = now, start, end
    return {"count": len(body.payments), "updated_at": now}
