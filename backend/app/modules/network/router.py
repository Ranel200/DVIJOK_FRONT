from datetime import UTC, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_client, require_feature, require_owner
from app.core.exceptions import BusinessRuleError, NotFoundError
from app.modules.client_auth.models import ClientAccount
from app.modules.clients.models import Client, ClientPhone
from app.modules.mechanics.models import Mechanic
from app.modules.network.models import Offer, Workshop
from app.modules.orders.models import Order, OrderChange
from app.modules.organizations.models import Organization
from app.modules.users.models import User
from app.modules.vehicles.models import Vehicle
from app.shared.enums import OrderStatus, UserRole
from app.shared.identifiers import normalize_phone

router = APIRouter(prefix="/network", tags=["Сеть"])
DB = Annotated[AsyncSession, Depends(get_db, scope="function")]
Owner = Annotated[User, Depends(require_owner)]
Staff = Annotated[User, Depends(require_feature("crm", UserRole.ADMIN, UserRole.MANAGER))]
Account = Annotated[ClientAccount, Depends(get_current_client)]


class Branch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_max_length=300)
    name: str = Field(min_length=1, max_length=120)
    city: str = Field(min_length=1)
    address: str = Field(min_length=1)
    phone: str = ""
    timezone: str = "Europe/Moscow"
    hours: str = ""
    holidays: str = ""
    external_id: str = ""
    active: bool = True
    staff: list[int] = []
    mechanics: list[int] = []
    posts: int = Field(default=0, ge=0, le=500)
    lifts: int = Field(default=0, ge=0, le=500)
    version: int = 0


@router.get("/branches")
async def directory(db: DB, user: Owner):
    org = user.organization_id

    async def names(model):
        rows = await db.execute(
            select(model.id, model.full_name)
            .where(model.organization_id == org, model.is_active.is_(True))
            .order_by(model.full_name)
        )
        return [{"id": i, "name": n} for i, n in rows]

    rows = await db.scalars(
        select(Workshop).where(Workshop.organization_id == org).order_by(Workshop.name)
    )
    return {
        "items": [dict(id=r.id, name=r.name, version=r.version, **r.config) for r in rows],
        "staff": await names(User),
        "mechanics": await names(Mechanic),
    }


@router.post("/branches")
async def save_branch(body: Branch, db: DB, user: Owner, branch_id: int | None = None):
    org = user.organization_id
    await db.scalar(select(Organization.id).where(Organization.id == org).with_for_update())
    records = (await db.scalars(select(Workshop).where(Workshop.organization_id == org))).all()
    row = next((x for x in records if x.id == branch_id), None)
    if branch_id is not None and not row:
        raise NotFoundError("Филиал не найден")
    if row and (row.version != body.version or row.name != body.name):
        raise BusinessRuleError("Обновите список. Название закреплено за историей филиала")
    try:
        ZoneInfo(body.timezone)
    except (ValueError, ZoneInfoNotFoundError):
        raise BusinessRuleError("Проверьте часовой пояс") from None
    if body.name == "Без филиала":
        raise BusinessRuleError("Системное название")
    for x in records:
        if x == row:
            continue
        if x.name.casefold() == body.name.casefold() or (
            body.external_id and x.config["external_id"] == body.external_id
        ):
            raise BusinessRuleError("Название или код 1С уже заняты")
        if set(x.config["mechanics"]) & set(body.mechanics):
            raise BusinessRuleError(f"Мастер закреплён за филиалом {x.name}")
    for model, ids in [(User, body.staff), (Mechanic, body.mechanics)]:
        valid = set(
            await db.scalars(
                select(model.id).where(
                    model.organization_id == org, model.is_active.is_(True), model.id.in_(ids)
                )
            )
        )
        if set(ids) != valid:
            raise BusinessRuleError("Проверьте состав сотрудников")
    if row:
        row.version += 1
    else:
        row = Workshop(organization_id=org, name=body.name)
        db.add(row)
    row.config = body.model_dump(exclude={"name", "version"})
    await db.flush()
    return {"id": row.id, "version": row.version}


@router.get("/search")
async def search(
    db: DB,
    user: Staff,
    q: str = Query("", max_length=120),
    offset: int = Query(0, ge=0),
    branch: str = "",
):
    org = user.organization_id
    term = q.strip()
    like = f"%{term}%"
    phone = normalize_phone(term)
    cond = [Order.organization_id == org]
    if branch:
        cond.append(Order.branch == branch)
    if term:
        fields = [
            Client.full_name,
            Client.phone,
            Vehicle.license_plate,
            Vehicle.vin,
            Vehicle.make,
            Vehicle.model,
            Order.number,
        ]
        matches = [f.ilike(like) for f in fields]
        if term.isdecimal() and len(term) < 10:
            matches.append(Order.id == int(term))
        if phone:
            matches.extend(
                [
                    Client.normalized_phone == phone,
                    Client.id.in_(
                        select(ClientPhone.client_id).where(ClientPhone.normalized_phone == phone)
                    ),
                ]
            )
        cond.append(or_(*matches))
    stmt = (
        select(
            Order.id,
            Order.number,
            Order.status,
            Order.branch,
            Order.source,
            Order.scheduled_at,
            Order.total_amount,
            Client.full_name,
            Client.phone,
            Vehicle.make,
            Vehicle.model,
            Vehicle.license_plate,
            Vehicle.vin,
        )
        .outerjoin(Client, Client.id == Order.client_id)
        .outerjoin(Vehicle, Vehicle.id == Order.vehicle_id)
        .where(*cond)
        .order_by(Order.id.desc())
        .offset(offset)
        .limit(31)
    )
    rows = (await db.execute(stmt)).mappings().all()
    return {"items": rows[:30], "more": len(rows) > 30}


class Line(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=200)
    kopecks: int = Field(gt=0, le=1000000000, strict=True)


class Proposal(BaseModel):
    description: str = Field(min_length=1, max_length=2000)
    lines: list[Line] = Field(min_length=1, max_length=50)
    deadline: str = Field(max_length=100)
    previous: int = Field(ge=0)


async def locked(db, oid, org=None, account=None):
    stmt = select(Order).where(Order.id == oid)
    if org is not None:
        stmt = stmt.where(Order.organization_id == org)
    if account is not None:
        stmt = stmt.where(
            Order.client_id.in_(select(Client.id).where(Client.client_account_id == account))
        )
    order = await db.scalar(stmt.with_for_update(of=Order))
    if not order:
        raise NotFoundError("Заказ не найден")
    if order.status in {OrderStatus.CANCELLED, OrderStatus.DONE}:
        raise BusinessRuleError("Заказ закрыт")
    return order


@router.get("/orders/{oid}")
async def detail(oid: int, db: DB, user: Staff):
    order = await db.scalar(
        select(Order.id).where(Order.id == oid, Order.organization_id == user.organization_id)
    )
    if not order:
        raise NotFoundError("Заказ не найден")
    events = await db.scalars(
        select(OrderChange)
        .where(OrderChange.organization_id == user.organization_id, OrderChange.order_id == oid)
        .order_by(OrderChange.id.desc())
    )
    offers = await db.scalars(
        select(Offer).where(Offer.order_id == oid).order_by(Offer.version.desc())
    )
    return {"events": events.all(), "offers": offers.all()}


@router.post("/orders/{oid}/offers")
async def propose(oid: int, body: Proposal, db: DB, user: Staff):
    order = await locked(db, oid, org=user.organization_id)
    account = await db.scalar(
        select(Client.client_account_id).where(
            Client.id == order.client_id, Client.organization_id == user.organization_id
        )
    )
    if not account:
        raise BusinessRuleError("У клиента нет привязанного кабинета")
    prior = await db.scalar(
        select(Offer).where(Offer.order_id == oid).order_by(Offer.version.desc()).limit(1)
    )
    if (prior.version if prior else 0) != body.previous:
        raise BusinessRuleError("Обновите карточку. Версия изменилась")
    if prior and prior.state == "pending":
        prior.state = "superseded"
    offer = Offer(
        order_id=oid,
        account_id=account,
        version=body.previous + 1,
        author=user.id,
        details={
            **body.model_dump(exclude={"previous"}),
            "total": sum(x.kopecks for x in body.lines),
        },
    )
    db.add(offer)
    await db.flush()
    return offer


@router.get("/my/offers")
async def mine(db: DB, account: Account):
    rows = await db.execute(
        select(Offer, Order.number, Order.status)
        .join(Order, Order.id == Offer.order_id)
        .join(Client, Client.id == Order.client_id)
        .where(Client.client_account_id == account.id, Offer.account_id == account.id)
        .order_by(Offer.id.desc())
    )
    return [
        {
            "number": n,
            "id": o.id,
            "version": o.version,
            "state": o.state,
            "details": o.details,
            "decided": o.decided,
            "closed": s in {OrderStatus.DONE, OrderStatus.CANCELLED},
        }
        for o, n, s in rows
    ]


@router.post("/my/offers/{offer_id}/{choice}")
async def decide(offer_id: int, choice: Literal["accepted", "rejected"], db: DB, account: Account):
    oid = await db.scalar(
        select(Offer.order_id).where(Offer.id == offer_id, Offer.account_id == account.id)
    )
    await locked(db, oid, account=account.id)
    offer = await db.scalar(select(Offer).where(Offer.id == offer_id).with_for_update())
    if offer.state == choice:
        return {"state": choice}
    if offer.state != "pending":
        raise BusinessRuleError("Предложение уже изменено")
    offer.state = choice
    offer.decided = datetime.now(UTC)
    return {"state": choice}


class Cancellation(BaseModel):
    reason: str = Field(min_length=1, max_length=300)
    model_config = ConfigDict(str_strip_whitespace=True)


@router.post("/my/orders/{oid}/cancel")
async def cancel(oid: int, body: Cancellation, db: DB, account: Account):
    from app.modules.orders.repository import OrderRepository
    from app.modules.orders.service import OrderService

    order = await locked(db, oid, account=account.id)
    service = OrderService(OrderRepository(db, order.organization_id))
    current = await service.get(oid)
    if (
        current.status != OrderStatus.NEW
        or current.documents
        or current.created_by_id
        or not current.scheduled_at
    ):
        raise BusinessRuleError("Для отмены свяжитесь с сервисом")
    db.info["cancellation_reason"] = "Клиент №" + str(account.id) + " · " + body.reason
    await service.change_status(oid, OrderStatus.CANCELLED)
    return {"status": "cancelled"}
