from app.core.security import create_client_access_token
from app.modules.client_auth.models import ClientAccount
from app.modules.clients.models import Client
from app.modules.orders.models import Order
from tests.conftest import API

ROOT = f"{API}/network"


async def test_branch_versions(auth_client):
    url = ROOT + "/branches"
    payload = {"name": "Центр", "city": "Казань", "address": "Пушкина 1"}
    created = await auth_client.post(url, json=payload)
    assert created.status_code == 200, created.text
    assert (await auth_client.post(url, json=payload)).status_code == 422
    row = (await auth_client.get(url)).json()["items"][0]
    endpoint = url + f"?branch_id={row.pop('id')}"
    assert (await auth_client.post(endpoint, json=row)).status_code == 200
    assert (await auth_client.post(endpoint, json=row)).status_code == 422


async def test_versioned_decision(auth_client, organization, session_factory):
    async with session_factory.begin() as db:
        a = ClientAccount(phone="+79995554433")
        b = ClientAccount(phone="+79995554422")
        db.add_all([a, b])
        await db.flush()
        customer = Client(
            full_name="Тест", phone=a.phone, client_account_id=a.id, organization_id=organization
        )
        db.add(customer)
        await db.flush()
        order = Order(number="55", organization_id=organization, client_id=customer.id)
        db.add(order)
        await db.flush()

    def token(user):
        return {"Authorization": f"Bearer {create_client_access_token(user.id)}"}

    assert (await auth_client.get(ROOT + "/search?q=55")).json()["items"][0]["id"] == order.id
    url = ROOT + f"/orders/{order.id}/offers"
    body = {
        "previous": 0,
        "description": "ТО",
        "deadline": "завтра",
        "lines": [{"name": "Масло", "kopecks": 10000}],
    }
    one = await auth_client.post(url, json=body)
    assert one.status_code == 200, one.text
    assert (await auth_client.post(url, json=body)).status_code == 422
    two = await auth_client.post(url, json={**body, "previous": 1})
    base = ROOT + "/my/offers"
    assert (await auth_client.get(base, headers=token(b))).json() == []
    assert (
        await auth_client.post(base + f"/{one.json()['id']}/accepted", headers=token(a))
    ).status_code == 422
    target = base + f"/{two.json()['id']}"
    assert (await auth_client.post(target + "/accepted", headers=token(b))).status_code == 404
    assert (await auth_client.post(target + "/accepted", headers=token(a))).status_code == 200
    assert (await auth_client.post(target + "/rejected", headers=token(a))).status_code == 422
    assert (await auth_client.get(url[:-7])).json()["offers"][0]["state"] == "accepted"


async def test_staff_access_without_avito(auth_client, organization, session_factory):
    from app.core.security import create_access_token
    from app.modules.users.models import User
    from app.shared.enums import UserRole

    async with session_factory.begin() as db:
        staff = User(
            organization_id=organization,
            full_name="Мастер-приёмщик",
            role=UserRole.MANAGER,
            hashed_password="disabled",
            ui_permissions={"crm": True},
        )
        db.add(staff)
        await db.flush()
        for i, name in enumerate(["Север", "Юг"]):
            db.add(Order(organization_id=organization, number=str(i + 1), branch=name))
    for name in ["Север", "Юг"]:
        r = await auth_client.post(
            ROOT + "/branches",
            json={
                "name": name,
                "city": "Казань",
                "address": "Тест",
                "staff": [staff.id] if name == "Север" else [],
            },
        )
        assert r.status_code == 200, r.text
    headers = {"Authorization": "Bearer " + create_access_token(staff.id)}
    assert (await auth_client.get(ROOT + "/branches", headers=headers)).status_code == 403
    rows = (await auth_client.get(ROOT + "/search", headers=headers)).json()["items"]
    assert [row["branch"] for row in rows] == ["Север"]
    hidden = next(
        x for x in (await auth_client.get(ROOT + "/search")).json()["items"] if x["branch"] == "Юг"
    )
    assert (
        await auth_client.get(ROOT + f"/orders/{hidden['id']}", headers=headers)
    ).status_code == 404
