"""Restrict one staff request's ORM session to the assigned workshops."""

from sqlalchemy import event, or_, select
from sqlalchemy.orm import with_loader_criteria

from app.core.exceptions import ForbiddenError
from app.modules.avito.models import AvitoChat
from app.modules.call_center.models import Call, CallRecording
from app.modules.clients.models import Client, ClientPhone
from app.modules.dashboard.scope import MAIN_BRANCH, Scope
from app.modules.mechanics.models import Mechanic
from app.modules.orders.models import Order, OrderDocument
from app.modules.schedule.models import ScheduleSlot
from app.modules.tasks.models import Task
from app.modules.vehicles.models import Vehicle


async def limit_to_branches(session, user):
    if user.is_owner or "branch_scope" in session.info:
        return
    scope = await Scope.load(session, user)
    session.info["branch_scope"] = scope
    if not scope.has_directory and not scope.profiles and scope.named_branches <= {MAIN_BRANCH}:
        return
    org = user.organization_id
    branches = scope.branches
    mechanics = [
        mid
        for mid, names in scope.mechanic_branches.items()
        if len(names) == 1 and names <= branches
    ]
    # Core aliases avoid correlation against the outer ORM statement.
    orders = Order.__table__.alias()
    calls = Call.__table__.alias()
    chats = AvitoChat.__table__.alias()
    order_filter = or_(
        orders.c.branch.in_(branches),
        orders.c.branch.is_(None) & orders.c.mechanic_id.in_(mechanics),
    )
    visible = select(orders.c.id).where(orders.c.organization_id == org, order_filter)
    call_filter = (calls.c.organization_id == org) & calls.c.branch.in_(branches)
    linked_clients = (
        select(orders.c.client_id)
        .where(orders.c.organization_id == org, order_filter)
        .union_all(
            select(calls.c.client_id).where(call_filter),
            select(chats.c.client_id).where(
                chats.c.profile_id.in_(scope.profiles), chats.c.branch.in_(branches)
            ),
        )
    )
    clients = Client.__table__.alias()
    visible_clients = select(clients.c.id).where(
        clients.c.organization_id == org,
        or_(clients.c.branch.in_(branches), clients.c.id.in_(linked_clients)),
    )
    visible_calls = select(calls.c.id).where(call_filter)
    rules = {
        Call: Call.branch.in_(branches),
        CallRecording: CallRecording.call_id.in_(visible_calls),
        Task: or_(Task.call_id.is_(None), Task.call_id.in_(visible_calls)),
        Order: Order.id.in_(visible),
        OrderDocument: OrderDocument.order_id.in_(visible),
        Client: Client.id.in_(visible_clients),
        ClientPhone: ClientPhone.client_id.in_(visible_clients),
        Vehicle: Vehicle.client_id.in_(visible_clients),
        Mechanic: Mechanic.id.in_(mechanics),
        ScheduleSlot: ScheduleSlot.mechanic_id.in_(mechanics)
        & or_(ScheduleSlot.order_id.is_(None), ScheduleSlot.order_id.in_(visible)),
    }
    options = [
        with_loader_criteria(model, clause, include_aliases=True, propagate_to_loaders=False)
        for model, clause in rules.items()
    ]

    @event.listens_for(session.sync_session, "do_orm_execute")
    def constrain(state):
        if state.is_select or state.is_update or state.is_delete:
            state.statement = state.statement.options(*options)

    @event.listens_for(session.sync_session, "before_flush")
    def assign_branch(db, context, instances):
        for obj in db.new:
            if isinstance(obj, (Order, Client)):
                if not branches:
                    raise ForbiddenError("Нет доступа к филиалу")
                if not obj.branch:
                    obj.branch = db.info.get("booking_branch")
                if not obj.branch and len(branches) == 1:
                    obj.branch = next(iter(branches))
                if obj.branch not in branches:
                    raise ForbiddenError("Укажите филиал из доступных")
