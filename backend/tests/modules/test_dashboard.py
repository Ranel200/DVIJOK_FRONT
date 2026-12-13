import datetime as dt
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.modules.avito.models import AvitoChat, AvitoMessage, AvitoProfile
from app.modules.call_center.models import Call, CallRecording
from app.modules.clients.models import Client, ClientPhone
from app.modules.mechanics.models import Mechanic
from app.modules.orders.models import Order
from app.modules.organizations.models import Organization
from app.modules.schedule.models import ScheduleSlot
from app.modules.tasks.models import Task
from app.modules.users.models import User
from app.shared.enums import LegalForm, OrderStatus, OrganizationStatus, TaxSystem, UserRole
from tests.conftest import API

BASE = f"{API}/dashboard"
TZ = ZoneInfo(settings.SCHEDULE_TIMEZONE)


def local_day(day, hours=0):
    return dt.datetime.combine(day, dt.time(hours), TZ)


async def test_journey_counts_grouped_sources_and_separate_visits(
    auth_client, organization, session_factory
):
    day = dt.datetime.now(TZ).date()
    at = local_day(day) + dt.timedelta(minutes=4)
    filters = {"start": str(day), "end": str(day), "branch": "Центральный"}
    async with session_factory.begin() as session:
        client = Client(
            organization_id=organization, full_name="Никита Тестовый", phone="+70000012345"
        )
        mechanic = Mechanic(organization_id=organization, full_name="Мастер филиала")
        session.add_all([client, mechanic])
        await session.flush()
        session.add(
            ClientPhone(
                client_id=client.id,
                phone="+7 000 321-00-01",
                normalized_phone="+70003210001",
                label="Рабочий",
            )
        )
        profile = AvitoProfile(
            organization_id=organization,
            name="Филиалы",
            account_id=653322,
            branches=["Центральный", "Северный"],
            branch_mechanics={"Центральный": [mechanic.id]},
        )
        order = Order(
            organization_id=organization,
            number="48",
            client_id=client.id,
            mechanic_id=mechanic.id,
            status=OrderStatus.PRIMARY,
            scheduled_at=local_day(day, 11),
            created_at=at,
        )
        other_visit = Order(
            organization_id=organization,
            number="49",
            client_id=client.id,
            mechanic_id=mechanic.id,
            status=OrderStatus.NEW,
            created_at=at,
        )
        session.add_all([profile, order, other_visit])
        await session.flush()
        chat = AvitoChat(
            profile_id=profile.id,
            external_id="thread",
            participant_name=client.full_name,
            client_id=client.id,
            branch="Центральный",
            status="needs_operator",
            last_at=at,
        )
        call = Call(
            organization_id=organization,
            external_id="call",
            source="fixture",
            client_id=client.id,
            branch="Центральный",
            phone="+70003210001",
            normalized_phone="+70003210001",
            direction="incoming",
            status="missed",
            started_at=at,
            event_at=at,
        )
        session.add_all(
            [
                chat,
                call,
                ScheduleSlot(
                    organization_id=organization,
                    mechanic_id=mechanic.id,
                    order_id=order.id,
                    start_time=local_day(day, 11),
                    end_time=local_day(day, 12),
                ),
            ]
        )
        await session.flush()
        session.add(
            AvitoMessage(
                chat_id=chat.id,
                external_id="message",
                author="Клиент",
                origin="provider",
                direction="incoming",
                text="Подскажите, когда можно приехать?",
                status="received",
                sent_at=at,
            )
        )
        order_id, other_id, call_id, chat_id = order.id, other_visit.id, call.id, chat.id

    key = f"order:{order_id}"
    url = f"{BASE}/journeys/{key}"
    for source in (f"call:{call_id}", f"avito:{chat_id}", f"call:{call_id}"):
        merged = await auth_client.post(f"{url}/merge", params=filters, json={"source": source})
        assert merged.status_code == 200 and merged.json()["key"] == key, merged.text

    summary = await auth_client.get(f"{BASE}/summary", params=filters)
    assert summary.status_code == 200, summary.text
    result = summary.json()
    assert result["funnel"]["contact"] == 2 and result["funnel"]["booking"] == 1
    assert result["totals"]["visits"] == 1 and result["attention"]["callbacks"] == 1
    assert result["attention"]["avito"] == 1
    assert result["sources"]["payments"]["status"] == "disconnected"
    visit_rows = await auth_client.get(f"{BASE}/metrics/visits", params=filters)
    assert visit_rows.json()["items"][0]["order_id"] == order_id
    matched = await auth_client.get(
        f"{BASE}/journeys", params={**filters, "query": "8 (000) 321-00-01"}
    )
    assert matched.json()["total"] == 2
    card = (await auth_client.get(url, params=filters)).json()
    assert {event["type"] for event in card["history"]} == {"call", "avito", "order", "booking"}
    assert card["callback_phone"] == "+70000012345"
    picked_call = (await auth_client.get(url, params={**filters, "call_id": call_id})).json()
    assert picked_call["callback_phone"] == "+70003210001"
    assert card["contacts"][-1]["label"] == "Рабочий"

    for _ in range(2):
        result = await auth_client.put(f"{url}/milestone", params=filters, json={"kind": "arrival"})
        assert result.status_code == 200, result.text
    generated = await auth_client.post(f"{API}/orders/{order_id}/document/generate")
    assert generated.status_code == 201, generated.text
    for status in ("approval", "in_progress", "done"):
        changed = await auth_client.patch(
            f"{API}/crm/orders/{order_id}/status", json={"status": status}
        )
        assert changed.status_code == 200, changed.text
    handed = await auth_client.put(f"{url}/milestone", params=filters, json={"kind": "handover"})
    assert handed.status_code == 200, handed.text
    card = (await auth_client.get(url, params=filters)).json()
    assert card["stage"] == "handed_over" and card["history"]
    assert sum(event["title"] == "Клиент приехал" for event in card["history"]) == 1
    assert any(event["title"] == "На согласовании" for event in card["history"])
    other = (await auth_client.get(f"{BASE}/journeys/order:{other_id}", params=filters)).json()
    assert other["stage"] == "contact"


async def test_task_action_and_settlement_import_are_scoped(
    auth_client, organization, session_factory
):
    day = dt.datetime.now(TZ).date()
    now = dt.datetime.now(dt.UTC)
    filters = {"start": str(day), "end": str(day), "branch": "Основной филиал"}
    async with session_factory.begin() as session:
        owner = await session.scalar(select(User).where(User.organization_id == organization))
        order = Order(organization_id=organization, number="10", created_at=now, total_amount=1000)
        session.add(order)
        foreign = Organization(
            name="Чужой сервис",
            inn="9876543210",
            tax_system=TaxSystem.USN,
            legal_form=LegalForm.OOO,
            legal_address="Тест",
            phone="+70000000001",
            status=OrganizationStatus.ACTIVE,
        )
        session.add(foreign)
        await session.flush()
        stranger = User(
            organization_id=foreign.id,
            full_name="Другой владелец",
            role=UserRole.ADMIN,
            is_owner=True,
            hashed_password=hash_password("test-only-password"),
        )
        session.add(stranger)
        await session.flush()
        outsider = {"Authorization": f"Bearer {create_access_token(stranger.id)}"}
        owner_id, order_id = owner.id, order.id

    key = f"order:{order_id}"
    url = f"{BASE}/journeys/{key}"
    no_action = {**filters, "queue": "no_action"}
    assert (await auth_client.get(f"{BASE}/journeys", params=no_action)).json()["total"] == 1
    action = {
        "kind": "offer",
        "assignee_id": owner_id,
        "due_at": (now + dt.timedelta(hours=3)).isoformat(),
        "operation_key": "test-action-once",
    }
    one = await auth_client.post(f"{url}/actions", params=filters, json=action)
    same = await auth_client.post(f"{url}/actions", params=filters, json=action)
    assert one.status_code == 200 and one.json() == same.json(), one.text
    assert (await auth_client.get(f"{BASE}/journeys", params=no_action)).json()["total"] == 0
    assert (await auth_client.get(url, params=filters)).json()["responsible_id"] == owner_id
    assert (await auth_client.get(url, headers=outsider)).status_code == 404
    async with session_factory() as session:
        task = await session.get(Task, one.json()["id"])
        assert task.journey_key == key and task.action_due_at is not None

    period = {
        "covered_from": local_day(day).isoformat(),
        "covered_to": local_day(day + dt.timedelta(days=1)).isoformat(),
    }
    rows = [
        {"external_id": "payment-1", "branch": filters["branch"], "amount": "1250.00"},
        {"external_id": "refund-1", "branch": filters["branch"], "amount": "-250.00"},
    ]
    batch = {
        **period,
        "payments": [{**row, "order_id": order_id, "occurred_at": now.isoformat()} for row in rows],
    }
    for _ in range(2):
        imported = await auth_client.post(f"{BASE}/accounting/import", json=batch)
        assert imported.status_code == 200, imported.text
    other = {
        "covered_from": local_day(day - dt.timedelta(days=31)).isoformat(),
        "covered_to": local_day(day - dt.timedelta(days=30)).isoformat(),
        "payments": [],
    }
    imported = await auth_client.post(f"{BASE}/accounting/import", json=other)
    assert imported.status_code == 200, imported.text
    summary = (await auth_client.get(f"{BASE}/summary", params=filters)).json()
    assert float(summary["totals"]["paid"]) == 1000
    assert summary["sources"]["payments"]["updated_at"]
    assert (await auth_client.get(f"{BASE}/metrics/payments", params=filters)).json()["total"] == 2
    assert (
        await auth_client.post(f"{BASE}/accounting/import", headers=outsider, json=batch)
    ).status_code == 404


async def test_staff_gates_named_branches(auth_client, organization, session_factory):
    now = dt.datetime.now(dt.UTC)
    async with session_factory.begin() as session:
        staff = User(
            organization_id=organization,
            full_name="Оператор филиала",
            role=UserRole.MANAGER,
            hashed_password=hash_password("test-only-password"),
            ui_permissions={"dashboard": True, "call-center": True, "tasks": True, "crm": True},
        )
        session.add(staff)
        await session.flush()
        session.add(
            AvitoProfile(
                organization_id=organization,
                name="Филиалы",
                account_id=73361,
                branches=["Северный", "Центральный"],
                grants={str(staff.id): ["Северный"]},
            )
        )
        calls = [
            Call(
                organization_id=organization,
                external_id=branch,
                source="fixture",
                branch=branch,
                phone="+70000012345",
                normalized_phone="+70000012345",
                started_at=now,
                event_at=now,
                direction="incoming",
                status="missed",
            )
            for branch in ("Северный", "Центральный")
        ]
        session.add_all(calls)
        await session.flush()
        for call in calls:
            session.add(
                CallRecording(
                    call_id=call.id, content_type="audio/wav", digest="a" * 64, content=b"audio"
                )
            )
        hidden = Client(
            organization_id=organization,
            full_name="Другой клиент",
            phone="+70000012346",
            branch="Центральный",
        )
        session.add(hidden)
        await session.flush()
        hidden_order = Order(
            organization_id=organization, number="100", client_id=hidden.id, branch="Центральный"
        )
        session.add(hidden_order)
        await session.flush()
        own, other = (f"call:{call.id}" for call in calls)
        headers = {"Authorization": f"Bearer {create_access_token(staff.id)}"}

    result = await auth_client.get(f"{BASE}/summary", headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["branches"] == ["Северный"]
    assert result.json()["attention"]["callbacks"] == 1
    journal = f"{API}/call-center/calls"
    rows = (await auth_client.get(journal, headers=headers)).json()["items"]
    assert [row["branch"] for row in rows] == ["Северный"]
    assert (
        await auth_client.get(f"{journal}/{calls[0].id}/recording", headers=headers)
    ).content == b"audio"
    assert (await auth_client.get(f"{API}/clients/{hidden.id}", headers=headers)).status_code in {
        403,
        404,
    }
    assert (
        await auth_client.get(f"{API}/orders/{hidden_order.id}", headers=headers)
    ).status_code in {403, 404}
    for suffix in ("", "/recording"):
        response = await auth_client.get(f"{journal}/{calls[1].id}{suffix}", headers=headers)
        assert response.status_code == 404
    assert (await auth_client.get(f"{BASE}/journeys/{own}", headers=headers)).status_code == 200
    assert (await auth_client.get(f"{BASE}/journeys/{other}", headers=headers)).status_code == 404
    response = await auth_client.get(
        f"{BASE}/summary", params={"branch": "Центральный"}, headers=headers
    )
    assert response.status_code == 404
