import pytest

from app.core.config import settings


@pytest.mark.parametrize(
    ("configured", "entered", "expected"),
    [
        ("+70000000001", "+7 000 000-00-01", True),
        ("+70000000001", "+7 000 000-00-02", False),
        ("", "+7 000 000-00-01", False),
    ],
)
async def test_demo_phone_only_selects_public_preview(client, monkeypatch, configured, entered, expected):
    monkeypatch.setattr(settings, "PUBLIC_CLIENT_DEMO_PHONE", configured)

    result = await client.post("/api/v1/client-demo/match", json={"phone": entered})

    assert result.status_code == 200
    assert result.json() == {"show_demo": expected}
    assert "set-cookie" not in result.headers
    assert (await client.get("/api/v1/client-portal/ui/history")).status_code == 401
