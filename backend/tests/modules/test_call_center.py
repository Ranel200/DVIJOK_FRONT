import datetime as dt

from sqlalchemy import select

from app.core.security import create_access_token, hash_password
from app.modules.call_center.analysis import Analysis, CallAnalysisWorker
from app.modules.clients.models import Client
from app.modules.mechanics.models import Mechanic
from app.modules.organizations.models import Organization
from app.modules.schedule.models import ScheduleSlot
from app.modules.users.models import User
from app.shared.enums import LegalForm, OrganizationStatus, TaxSystem, UserRole
from tests.conftest import API

BASE = f"{API}/call-center"


def event(external_id, phone, status="missed", **fields):
    return {
        "external_id": external_id,
        "phone": phone,
        "status": status,
        "direction": "incoming",
        "started_at": "2026-12-07T10:27:00+03:00",
        "branch": "Основной филиал",
        **fields,
    }


async def imported(client, *events):
    response = await client.post(f"{BASE}/import", json={"calls": events})
    assert response.status_code == 200, response.text
    return response.json()["call_ids"]


async def test_phone_lookup_preserves_primary_and_disambiguates(auth_client):
    call_id, same_id = await imported(
        auth_client,
        event("test-call", "+7 000 000-00-01"),
        event("test-call", "+70000000001"),
    )
    assert call_id == same_id
    url = f"{BASE}/calls/{call_id}"
    assert (await auth_client.get(url)).json()["client"] is None
    created = await auth_client.post(f"{url}/client", json={"name": "Никита Мельников"})
    assert created.status_code == 200, created.text
    first = created.json()["client"]["id"]
    assert created.json()["phones"][0]["primary"]

    phones = f"{BASE}/clients/{first}/phones"
    for phone, name, label, primary in [
        ("+7 000 000-00-02", "Анна", "супруга", False),
        ("8 000 000-00-03", "Никита", "рабочий", True),
    ]:
        response = await auth_client.post(
            phones, json={"phone": phone, "name": name, "label": label, "primary": primary}
        )
        assert response.status_code == 200, response.text
    all_phones = response.json()
    assert len(all_phones) == 3 and sum(phone["primary"] for phone in all_phones) == 1
    assert all_phones[0]["normalized_phone"] == "+70000000003"
    assert (await auth_client.get(f"{API}/clients/{first}")).json()["phone"] == "8 000 000-00-03"
    (match,) = await imported(auth_client, event("extra", "8 (000) 000-00-02"))
    record = (await auth_client.get(f"{BASE}/calls/{match}")).json()
    assert record["client"]["id"] == first
    assert record["contact"]["label"] == "супруга"
    assert record["normalized_phone"] == "+70000000002"
    result = await auth_client.get(f"{BASE}/calls", params={"query": "супруга"})
    assert result.status_code == 200, result.text
    assert {row["id"] for row in result.json()["items"]} == {call_id, match}

    other = await auth_client.post(
        f"{API}/clients", json={"full_name": "Другой клиент", "phone": "+70000000004"}
    )
    second = other.json()["id"]
    assert (
        await auth_client.post(f"{BASE}/clients/{second}/phones", json={"phone": "+70000000002"})
    ).status_code == 200
    record = (await auth_client.get(f"{BASE}/calls/{match}")).json()
    assert record["ambiguous"] and record["client"] is None
    assert {row["id"] for row in record["candidates"]} == {first, second}
    linked = await auth_client.put(f"{BASE}/calls/{match}/client", json={"client_id": first})
    assert linked.json()["client"]["id"] == first
    assert len(linked.json()["phones"]) == 3


async def test_callback_queue_and_task_history(auth_client):
    first, second = await imported(
        auth_client, event("one", "+70000000001"), event("two", "+70000000002")
    )
    staff = (await auth_client.get(f"{BASE}/meta")).json()["employees"][0]
    now = dt.datetime.now(dt.UTC)
    for call, due in [(first, now + dt.timedelta(days=1)), (second, now - dt.timedelta(days=1))]:
        response = await auth_client.put(
            f"{BASE}/calls/{call}/callback",
            json={"assignee_id": staff["id"], "due_at": due.isoformat()},
        )
        assert response.status_code == 200, response.text
    task_id = response.json()["callback"]["id"]
    duplicate = await auth_client.put(
        f"{BASE}/calls/{second}/callback",
        json={"assignee_id": staff["id"], "due_at": (now - dt.timedelta(hours=1)).isoformat()},
    )
    assert duplicate.json()["callback"]["id"] == task_id
    queue = (await auth_client.get(f"{BASE}/calls", params={"tab": "callbacks"})).json()["items"]
    assert [row["id"] for row in queue] == [second, first]
    assert queue[0]["callback"]["overdue"]
    tasks = (await auth_client.get(f"{API}/tasks")).json()
    assert any(task["callId"] == second for task in tasks)
    delayed = await auth_client.post(
        f"{BASE}/calls/{second}/callback/result",
        json={"outcome": "unreachable", "due_at": (now + dt.timedelta(days=2)).isoformat()},
    )
    assert delayed.status_code == 200, delayed.text
    assert delayed.json()["callbacks"][0]["outcome"] == "unreachable"
    done = await auth_client.post(
        f"{BASE}/calls/{second}/callback/result", json={"outcome": "declined"}
    )
    assert done.json()["callback"] is None
    assert len(done.json()["callbacks"]) == 2
    assert [
        row["id"] for row in (await auth_client.get(f"{BASE}/calls?tab=callbacks")).json()["items"]
    ] == [first]


async def test_pbx_recording_analysis_and_manual_tags(auth_client, organization, session_factory):
    assert (
        await auth_client.put(f"{BASE}/telephony", json={"sip_domain": "pbx.example.test"})
    ).status_code == 200
    assert (await auth_client.get(f"{BASE}/meta")).json()["sip_domain"] == "pbx.example.test"
    key = (await auth_client.post(f"{BASE}/telephony/key")).json()["token"]
    webhook = f"{BASE}/webhook/{organization}"
    headers = {"Authorization": f"Bearer {key}"}
    ringing = await auth_client.post(
        f"{webhook}/events", json=event("audio", "+70000000001", "ringing"), headers=headers
    )
    assert ringing.status_code == 200, ringing.text
    call_id = ringing.json()["id"]
    audio_url = f"{webhook}/recordings/pbx/audio"
    audio = await auth_client.put(
        audio_url, content=b"test audio", headers={**headers, "Content-Type": "audio/wav"}
    )
    assert audio.status_code == 204, audio.text
    finished = await auth_client.post(
        f"{webhook}/events",
        json=event(
            "audio",
            "+70000000001",
            "completed",
            event_at="2026-12-07T10:30:00+03:00",
            recording_ref="rec-1",
        ),
        headers=headers,
    )
    assert finished.json()["id"] == call_id
    await auth_client.post(
        f"{webhook}/events", json=event("audio", "+70000000001", "ringing"), headers=headers
    )
    detail = f"{BASE}/calls/{call_id}"
    before = (await auth_client.get(detail)).json()
    assert before["analysis_status"] == "pending" and before["status"] == "completed", before

    async def analyzer(content, mime):
        assert content == b"test audio" and mime == "audio/wav"
        return Analysis(
            summary="Уточнил цену и попросил перезвонить.", tags=["Уточнял цену", "Нужен перезвон"]
        )

    worker = CallAnalysisWorker(session_factory, analyzer)
    assert await worker.process_once()
    ready = (await auth_client.get(detail)).json()
    assert ready["analysis_status"] == "ready" and ready["tags"][0]["automatic"]
    assert (await auth_client.get(f"{detail}/recording")).content == b"test audio"
    assert (
        await auth_client.put(f"{detail}/tags", json={"tags": ["Нужен перезвон", "Отказался"]})
    ).status_code == 200
    assert (await auth_client.post(f"{detail}/reanalyze")).status_code == 200
    assert await worker.process_once()
    after = (await auth_client.get(detail)).json()
    assert after["tags"] == [
        {"label": "Нужен перезвон", "automatic": True},
        {"label": "Отказался", "automatic": False},
    ]
    filtered = await auth_client.get(
        f"{BASE}/calls",
        params=[("tags", "Нужен перезвон"), ("tags", "Отказался"), ("branch", "Основной филиал")],
    )
    assert [row["id"] for row in filtered.json()["items"]] == [call_id]
    assert not (await auth_client.get(f"{BASE}/calls", params={"tags": "Уточнял цену"})).json()[
        "items"
    ]

    replacement = (await auth_client.post(f"{BASE}/telephony/key")).json()["token"]
    assert replacement != key
    assert (
        await auth_client.post(
            f"{webhook}/events", json=event("old-key", "+70000000001"), headers=headers
        )
    ).status_code == 401


async def test_booking_creates_slot_and_tenant_cannot_read_or_link(
    auth_client, organization, session_factory
):
    async with session_factory() as session:
        client = Client(
            organization_id=organization, full_name="Никита Мельников", phone="+70000000001"
        )
        mechanic = Mechanic(organization_id=organization, full_name="Мастер Колл-центра")
        other = Organization(
            name="Другая организация",
            inn="9876543210",
            tax_system=TaxSystem.USN,
            legal_form=LegalForm.OOO,
            legal_address="Тест",
            phone="+70000000009",
            status=OrganizationStatus.ACTIVE,
        )
        session.add_all([client, mechanic, other])
        await session.flush()
        employee = User(
            organization_id=other.id,
            full_name="Оператор",
            role=UserRole.ADMIN,
            hashed_password=hash_password("test-only-password"),
        )
        session.add(employee)
        await session.commit()
        other_token = create_access_token(employee.id)
        client_id = client.id
    (call_id,) = await imported(auth_client, event("booking", "+70000000001"))
    url = f"{BASE}/calls/{call_id}"
    day = dt.date.today() + dt.timedelta(days=1)
    while day.weekday() >= 5:
        day += dt.timedelta(days=1)
    draft = {
        "status": "primary",
        "date": day.isoformat(),
        "time": "11:00",
        "reserveSlot": True,
        "source": "call",
        "lines": [],
    }
    booked = await auth_client.post(f"{url}/order", json=draft)
    assert booked.status_code == 200, booked.text
    order_id = booked.json()["id"]
    async with session_factory() as session:
        assert await session.scalar(
            select(ScheduleSlot.id).where(ScheduleSlot.order_id == order_id)
        )
    assert (await auth_client.post(f"{url}/order", json=draft)).json()["id"] == order_id
    assert (await auth_client.get(f"{BASE}/meta")).json()["booked_count"] == 1
    assert (await auth_client.get(url)).json()["order"]["id"] == order_id

    headers = {"Authorization": f"Bearer {other_token}"}
    assert (await auth_client.get(url, headers=headers)).status_code == 404
    assert (await auth_client.get(f"{url}/recording", headers=headers)).status_code == 404
    assert not (await auth_client.get(f"{BASE}/calls", headers=headers)).json()["items"]
    assert (
        await auth_client.post(
            f"{BASE}/clients/{client_id}/phones", json={"phone": "+70000000002"}, headers=headers
        )
    ).status_code == 404
