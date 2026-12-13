import datetime as dt
from urllib.parse import parse_qs

import httpx
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.modules.avito.models import AvitoChat, AvitoMessage, AvitoProfile
from app.modules.avito.provider import AvitoAPI, ProviderUnavailable
from app.modules.avito.schemas import RemoteChat, RemoteMessage
from app.modules.avito.service import ingest_chat, utc
from app.modules.avito.worker import AvitoWorker
from app.modules.mechanics.models import Mechanic
from app.modules.organizations.models import Organization
from app.modules.schedule.models import ScheduleSlot
from app.modules.users.models import User
from app.shared.enums import LegalForm, OrganizationStatus, TaxSystem, UserRole
from tests.conftest import API

BASE = f"{API}/avito"
PROFILE = {"name": "Проверка Авито", "branches": ["Центральный"]}


def inbound(identifier, text, *, at=None):
    return RemoteMessage(
        id=identifier, text=text, at=at or dt.datetime.now(dt.UTC), direction="incoming"
    )


def remote(identifier, *messages):
    return RemoteChat(
        id=identifier,
        participant_id="visitor-01",
        participant_name="Покупатель",
        item_id="listing-01",
        item_title="Диагностика",
        messages=list(messages),
    )


async def new_profile(client, **options):
    saved = await client.post(f"{BASE}/profiles", json={**PROFILE, **options})
    assert saved.status_code == 200, saved.text
    return saved.json()


async def import_chats(client, profile_id, *chats):
    response = await client.post(
        f"{BASE}/profiles/{profile_id}/import",
        json={"chats": [chat.model_dump(mode="json") for chat in chats]},
    )
    assert response.status_code == 200, response.text
    return response.json()["chat_ids"]


async def test_history_deduplication_search_and_manual_simulation(auth_client):
    profile = await new_profile(auth_client, bot_enabled=True, templates={"address": "Тест"})
    fixture = remote("archive", inbound("inbound-01", "Подскажите адрес автосервиса"))
    (chat_id,) = await import_chats(auth_client, profile["id"], fixture)
    assert await import_chats(auth_client, profile["id"], fixture) == [chat_id]

    url = f"{BASE}/chats/{chat_id}"
    detail = (await auth_client.get(url)).json()
    assert not detail["unread"] and detail["item_title"] == "Диагностика"
    assert [row["status"] for row in detail["messages"]] == ["received"]

    for term in ("Покупатель", "Диагностика", "автосервиса"):
        filtered = await auth_client.get(f"{BASE}/chats", params={"query": term})
        assert [row["id"] for row in filtered.json()["items"]] == [chat_id]

    body = {"text": "Тестовый ответ", "operation_key": "test-key-001"}
    response = await auth_client.post(f"{url}/messages", json=body)
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "simulated"
    assert response.json()["author"] == "Админ"
    assert (await auth_client.post(f"{url}/messages", json=body)).json() == response.json()
    assert (
        await auth_client.post(f"{url}/messages", json={**body, "text": "Изменённый текст"})
    ).status_code == 409


async def test_live_credentials_bot_handoff_and_reconciliation(
    auth_client, session_factory, monkeypatch
):
    monkeypatch.setattr(settings, "AVITO_CREDENTIAL_KEY", SecretStr(Fernet.generate_key().decode()))
    credentials = {"account_id": 1212, "client_id": "id-tests", "client_secret": "secret-tests"}
    invalid = await auth_client.post(f"{BASE}/profiles", json={**credentials, "branches": []})
    assert invalid.status_code == 422
    assert credentials["client_secret"] not in invalid.text
    profile = await new_profile(auth_client, **credentials)
    profile_id = profile["id"]
    assert profile["has_credentials"]
    assert credentials["client_secret"] not in str(profile)

    async def verify_access(api, *, limit):
        assert api.account_id == credentials["account_id"] and limit == 1
        return []

    monkeypatch.setattr(AvitoAPI, "chats", verify_access)
    connected = await auth_client.post(f"{BASE}/profiles/{profile_id}/connect")
    assert connected.status_code == 200, connected.text
    saved = await auth_client.put(
        f"{BASE}/profiles/{profile_id}",
        json={
            **PROFILE,
            "account_id": credentials["account_id"],
            "bot_enabled": True,
            "external_bot_disabled": True,
            "templates": {"address": "Адрес тестового филиала"},
        },
    )
    assert saved.status_code == 200, saved.text

    calls = []

    class Unavailable:
        def __init__(self, account, encrypted):
            assert account == credentials["account_id"]
            assert credentials["client_secret"] not in encrypted

        async def send(self, external_chat, text):
            calls.append((external_chat, text))
            raise ProviderUnavailable

    worker = AvitoWorker(session_factory, Unavailable)
    async with session_factory.begin() as session:
        config = await session.get(AvitoProfile, profile_id)
        now = dt.datetime.now(dt.UTC)
        chat = await ingest_chat(
            session,
            config,
            remote("live-chat", inbound("live-01", "Какой у вас адрес?", at=now)),
            fresh_after=now - dt.timedelta(minutes=1),
        )
        chat_id = chat.id

    url = f"{BASE}/chats/{chat_id}"
    unread = await auth_client.get(f"{BASE}/chats", params={"tab": "unread"})
    assert [item["id"] for item in unread.json()["items"]] == [chat_id]
    detail = (await auth_client.get(url)).json()
    assert detail["messages"][-1]["status"] == "queued"
    taken = await auth_client.put(f"{url}/state", json={"action": "take"})
    assert taken.json()["messages"][-1]["status"] == "cancelled"
    assert not await worker.deliver_once()
    assert not calls

    assert (await auth_client.put(f"{url}/state", json={"action": "resume"})).status_code == 200
    async with session_factory.begin() as session:
        config = await session.get(AvitoProfile, profile_id)
        now = dt.datetime.now(dt.UTC)
        await ingest_chat(
            session,
            config,
            remote("live-chat", inbound("live-02", "Соедините с оператором", at=now)),
            fresh_after=now - dt.timedelta(minutes=1),
        )
    needs_operator = await auth_client.get(f"{BASE}/chats", params={"tab": "operator"})
    assert [item["id"] for item in needs_operator.json()["items"]] == [chat_id]
    payload = {"text": "Здравствуйте, я оператор", "operation_key": "manual-send-01"}
    sent = await auth_client.post(f"{url}/messages", json=payload)
    assert sent.status_code == 202, sent.text
    assert await worker.deliver_once()
    assert not await worker.deliver_once()
    assert len(calls) == 1

    message_id = sent.json()["id"]
    detail = (await auth_client.get(url)).json()
    assert detail["messages"][-1]["status"] == "uncertain"
    assert (await auth_client.post(f"{url}/messages/{message_id}/retry")).status_code == 409

    async with session_factory.begin() as session:
        config = await session.get(AvitoProfile, profile_id)
        candidate = await session.get(AvitoMessage, message_id)
        confirmed = RemoteMessage(
            id="out-01",
            text=payload["text"],
            at=utc(candidate.attempt_at),
            author_id=str(credentials["account_id"]),
            direction="outgoing",
        )
        await ingest_chat(session, config, remote("live-chat", confirmed))
    detail = (await auth_client.get(url)).json()
    outgoing = [item for item in detail["messages"] if item["text"] == payload["text"]]
    assert [(item["id"], item["status"]) for item in outgoing] == [(message_id, "sent")]


async def test_branch_rights_booking_and_history(auth_client, session_factory, organization):
    async with session_factory.begin() as session:
        other = Organization(
            name="Другая организация",
            inn="9876543210",
            tax_system=TaxSystem.USN,
            legal_form=LegalForm.OOO,
            legal_address="Тест",
            phone="+70000000009",
            status=OrganizationStatus.ACTIVE,
        )
        outside = Mechanic(organization_id=organization, full_name="Мастер другого филиала")
        master_user = User(
            full_name="Мастер другого филиала",
            organization_id=organization,
            role=UserRole.MECHANIC,
            hashed_password=hash_password("test-only-password"),
        )
        master = Mechanic(organization_id=organization, full_name="Мастер Авито")
        outside.user = master_user
        session.add_all([outside, master, other])
        await session.flush()
        employee = User(
            full_name="Оператор",
            hashed_password=hash_password("test-only-password"),
            organization_id=organization,
            role=UserRole.MANAGER,
            ui_permissions={"avito": True, "crm": True, "schedule": True},
        )
        stranger = User(
            full_name="Владелец другой организации",
            hashed_password=hash_password("test-only-password"),
            organization_id=other.id,
            role=UserRole.ADMIN,
            is_owner=True,
        )
        session.add_all([employee, stranger])
        await session.flush()
        staff = {"Authorization": f"Bearer {create_access_token(employee.id)}"}
        outsider = {"Authorization": f"Bearer {create_access_token(stranger.id)}"}
        employee_id, mechanic_id = employee.id, master.id
        outside_user_id = master_user.id

    profile = await new_profile(
        auth_client,
        branches=["Центральный", "Северный"],
        grants={str(employee_id): ["Центральный"]},
        branch_mechanics={"Центральный": [mechanic_id]},
    )
    allowed, denied = await import_chats(
        auth_client,
        profile["id"],
        remote("one", inbound("m-one", "Когда можно записаться?")),
        remote("two", inbound("m-two", "Отдельный диалог")),
    )
    for chat_id, branch in ((allowed, "Центральный"), (denied, "Северный")):
        result = await auth_client.put(f"{BASE}/chats/{chat_id}/branch", json={"branch": branch})
        assert result.status_code == 200, result.text
    url = f"{BASE}/chats/{allowed}"
    assert (await auth_client.get(url, headers=staff)).status_code == 200
    assert (await auth_client.get(url, headers=outsider)).status_code == 404
    assert (await auth_client.get(f"{BASE}/chats/{denied}", headers=staff)).status_code == 404
    result = await auth_client.get(f"{BASE}/chats", params={"query": "Отдельный"}, headers=staff)
    assert not result.json()["items"]
    assert (
        await auth_client.put(f"{url}/branch", json={"branch": "Северный"}, headers=staff)
    ).status_code == 403
    assert (
        await auth_client.post(f"{BASE}/profiles", headers=staff, json=PROFILE)
    ).status_code == 403

    linked = await auth_client.post(f"{url}/client", json={"name": "Тестовый покупатель"})
    assert linked.status_code == 200, linked.text
    client_id = linked.json()["client"]["id"]
    matches = await auth_client.get(f"{BASE}/clients", params={"query": "Тестовый"})
    assert [item["id"] for item in matches.json()] == [client_id]
    day = dt.date.today() + dt.timedelta(days=1)
    while day.weekday() >= 5:
        day += dt.timedelta(days=1)
    draft = {"status": "primary", "date": day.isoformat(), "time": "11:00", "reserveSlot": True}
    wrong = await auth_client.post(
        f"{url}/order", json={**draft, "appointmentMasterId": outside_user_id}
    )
    assert wrong.status_code == 422, wrong.text
    booked = await auth_client.post(f"{url}/order", json=draft)
    assert booked.status_code == 200, booked.text
    order_id = booked.json()["id"]
    assert (await auth_client.post(f"{url}/order", json=draft)).json()["id"] == order_id
    async with session_factory() as session:
        assert (
            await session.scalar(
                select(ScheduleSlot.mechanic_id).where(ScheduleSlot.order_id == order_id)
            )
            == mechanic_id
        )
        assert (
            await session.scalar(select(AvitoChat.branch).where(AvitoChat.id == allowed))
            == "Центральный"
        )
    assert (await auth_client.get(url)).json()["order"]["id"] == order_id
    for target in (f"clients/{client_id}", f"orders/{order_id}"):
        history = await auth_client.get(f"{BASE}/history/{target}", headers=staff)
        assert [item["chat_id"] for item in history.json()] == [allowed, allowed]
        assert (await auth_client.get(f"{BASE}/history/{target}", headers=outsider)).json() == []


async def test_avito_http_contract(monkeypatch):
    from app.modules.avito.provider import protect_credentials

    monkeypatch.setattr(settings, "AVITO_CREDENTIAL_KEY", SecretStr(Fernet.generate_key().decode()))

    def avito(request):
        assert request.url.host == "api.avito.ru"
        path = request.url.path
        if path == "/token/":
            assert parse_qs(request.content.decode()) == {
                "grant_type": ["client_credentials"],
                "client_id": ["example-id"],
                "client_secret": ["example-secret"],
            }
            return httpx.Response(200, json={"access_token": "fixture-token", "expires_in": 300})
        assert request.headers["Authorization"] == "Bearer fixture-token"
        if path == "/messenger/v2/accounts/23/chats":
            return httpx.Response(200, json={"chats": [{"id": "test"}]})
        if path == "/messenger/v3/accounts/23/chats/test/messages/":
            return httpx.Response(
                200,
                json={
                    "messages": [
                        {
                            "id": "message",
                            "created": 1733733000,
                            "direction": "in",
                            "content": {"text": "Добрый день"},
                        }
                    ]
                },
            )
        assert path == "/messenger/v1/accounts/23/chats/test/messages"
        assert request.method == "POST"
        assert request.content.decode() == '{"type":"text","message":{"text":"Hello"}}'
        return httpx.Response(200, json={"id": "confirmed-send"})

    api = AvitoAPI(
        23, protect_credentials("example-id", "example-secret"), httpx.MockTransport(avito)
    )
    assert await api.chats() == [{"id": "test"}]
    (message,) = await api.messages("test")
    assert message.text == "Добрый день" and message.direction == "incoming"
    assert await api.send("test", "Hello") == "confirmed-send"


async def test_history_pull_resumes_pagination_without_bot(auth_client, session_factory):
    from app.modules.avito.schemas import PullHistory
    from app.modules.avito.worker import pull_history

    profile = await new_profile(auth_client, bot_enabled=True, templates={"address": "Адрес"})
    now = dt.datetime.now(dt.UTC)
    range_data = PullHistory(start=now - dt.timedelta(days=1), end=now + dt.timedelta(days=1))
    seen = []

    class ArchiveProvider:
        def __init__(self, _account, _encrypted):
            pass

        async def chats(self, *, limit, offset):
            assert limit == 10 and offset == 0
            return [{"id": "archive"}]

        async def messages(self, chat_id, *, offset):
            assert chat_id == "archive"
            seen.append(offset)
            return [
                inbound(str(index), "Где ваш адрес?", at=now - dt.timedelta(seconds=index))
                for index in range(offset, min(offset + 50, 602))
            ]

        def chat(self, row, messages):
            return remote(row["id"], *messages)

    async with session_factory.begin() as session:
        config = await session.get(AvitoProfile, profile["id"])
        first = await pull_history(session, config, range_data, provider_factory=ArchiveProvider)
        assert first["messages"] == 600 and first["next"]["message_offset"] == 600
    async with session_factory.begin() as session:
        config = await session.get(AvitoProfile, profile["id"])
        continuation = range_data.model_copy(update=first["next"])
        last = await pull_history(session, config, continuation, provider_factory=ArchiveProvider)
        assert last == {"messages": 2, "truncated": False, "next": None}
        rows = (await session.scalars(select(AvitoMessage))).all()
        assert len(rows) == 602 and all(row.status == "received" for row in rows)
    assert seen == list(range(0, 601, 50))


async def test_poll_resumes_incomplete_page(auth_client, session_factory):
    from app.modules.avito.worker import pull_profile

    profile = await new_profile(auth_client)
    pages = []
    fetched = []

    class Provider:
        def __init__(self, _account, _encrypted):
            pass

        async def chats(self, *, limit, offset):
            pages.append(offset)
            return [
                {"id": str(i), "last_message": {"id": f"m{i}"}}
                for i in range(offset, min(offset + limit, 40))
            ]

        async def messages(self, chat_id, *, offset):
            fetched.append(chat_id)
            return [inbound(f"m{chat_id}", "Здравствуйте")]

        def chat(self, row, messages):
            return remote(row["id"], *messages)

    for expected in [25, 0]:
        async with session_factory.begin() as session:
            config = await session.get(AvitoProfile, profile["id"])
            await pull_profile(session, config, provider_factory=Provider)
            assert config.poll_offset == expected
    assert pages == [0, 25, 25]
    assert fetched == [str(i) for i in range(40)]
