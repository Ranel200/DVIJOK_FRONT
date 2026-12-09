"""Server-only wrapper for the Avito Messenger API."""

import datetime as dt
import json
import time
from urllib.parse import quote

import httpx
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings
from app.core.exceptions import ServiceUnavailableError
from app.modules.avito.schemas import RemoteChat, RemoteMessage


class ProviderUnavailable(Exception):
    """The provider could not confirm the result."""


class ProviderRejected(Exception):
    """The provider explicitly rejected the request."""


def _cipher() -> Fernet:
    try:
        return Fernet(settings.AVITO_CREDENTIAL_KEY.get_secret_value().encode())
    except ValueError as exc:
        raise ServiceUnavailableError(
            "На сервере не настроен ключ хранения профилей Авито"
        ) from exc


def protect_credentials(client_id: str, secret: str) -> str:
    return _cipher().encrypt(json.dumps([client_id, secret]).encode()).decode()


def unpack_credentials(encrypted: str) -> tuple[str, str]:
    try:
        client_id, secret = json.loads(_cipher().decrypt(encrypted.encode()))
    except (InvalidToken, ValueError, ServiceUnavailableError) as exc:
        raise ProviderRejected("Не удалось открыть ключи профиля") from exc
    return client_id, secret


class AvitoAPI:
    _token_cache: dict[str, tuple[str, float]] = {}

    def __init__(self, account_id: int, credentials: str, transport=None):
        self.account_id = account_id
        self.credentials = credentials
        self.transport = transport

    async def _token(self, client: httpx.AsyncClient) -> str:
        # Keep access tokens in memory only, never attach them to a response or a log record.
        cached = self._token_cache.get(self.credentials)
        if cached and cached[1] > time.monotonic():
            return cached[0]
        client_id, secret = unpack_credentials(self.credentials)
        try:
            response = await client.post(
                "token/",
                data={
                    "grant_type": "client_credentials",
                    "client_id": client_id,
                    "client_secret": secret,
                },
            )
        except httpx.HTTPError as exc:
            raise ProviderUnavailable from exc
        if not response.is_success:
            raise ProviderRejected("Авито отклонил авторизацию профиля")
        try:
            data = response.json()
            token = data["access_token"]
            expiration = time.monotonic() + max(int(data["expires_in"]) - 60, 0)
        except (ValueError, KeyError, TypeError) as exc:
            raise ProviderUnavailable from exc
        if not isinstance(token, str) or not token:
            raise ProviderUnavailable
        self._token_cache[self.credentials] = (token, expiration)
        return token

    async def _request(self, method, path, **kwargs):
        async with httpx.AsyncClient(
            base_url="https://api.avito.ru/",
            timeout=8,
            transport=self.transport,
        ) as client:
            token = await self._token(client)
            try:
                response = await client.request(
                    method, path, headers={"Authorization": f"Bearer {token}"}, **kwargs
                )
            except httpx.HTTPError as exc:
                raise ProviderUnavailable from exc
        if response.status_code == 401:
            self._token_cache.pop(self.credentials, None)
        if 400 <= response.status_code < 500 and response.status_code != 408:
            raise ProviderRejected("Авито отклонил запрос")
        if not response.is_success:
            raise ProviderUnavailable
        try:
            return response.json()
        except ValueError as exc:
            raise ProviderUnavailable from exc

    async def chats(self, *, limit=25, offset=0) -> list:
        data = await self._request(
            "GET",
            f"messenger/v2/accounts/{self.account_id}/chats",
            params={"limit": limit, "offset": offset},
        )
        if not isinstance(data, dict) or not isinstance(data.get("chats"), list):
            raise ProviderUnavailable
        return data["chats"]

    async def messages(self, chat_id: str, *, limit=50, offset=0) -> list[RemoteMessage]:
        path = f"messenger/v3/accounts/{self.account_id}/chats/{quote(chat_id, safe='')}/messages/"
        data = await self._request("GET", path, params={"limit": limit, "offset": offset})
        rows = data.get("messages") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise ProviderUnavailable
        try:
            return [self.message(row) for row in rows]
        except (KeyError, ValueError, TypeError, OverflowError) as exc:
            raise ProviderUnavailable from exc

    async def send(self, chat_id: str, text: str) -> str:
        path = f"messenger/v1/accounts/{self.account_id}/chats/{quote(chat_id, safe='')}/messages"
        data = await self._request("POST", path, json={"type": "text", "message": {"text": text}})
        message = data.get("message", data) if isinstance(data, dict) else {}
        identifier = message.get("id") if isinstance(message, dict) else None
        if not identifier or len(str(identifier)) > 150:
            raise ProviderUnavailable
        return str(identifier)

    def message(self, row) -> RemoteMessage:
        kind = row.get("type", "text")
        text = (row.get("content") or {}).get("text") or ""
        if kind in {"image", "voice", "file", "video", "link"} and not text:
            text = {
                "image": "Фото",
                "voice": "Голосовое сообщение",
                "file": "Файл",
                "video": "Видео",
                "link": "Ссылка",
            }[kind]
        if not text:
            text = "Сообщение в Авито"
        author = row.get("author_id")
        direction = row.get("direction")
        if direction not in {"in", "out"} and author is None:
            raise ValueError("Avito message direction unavailable")
        outgoing = (
            direction == "out"
            if direction in {"in", "out"}
            else str(author) == str(self.account_id)
        )
        return RemoteMessage(
            id=str(row["id"]),
            text=str(text)[:10000],
            at=dt.datetime.fromtimestamp(row["created"], dt.UTC),
            direction="outgoing" if outgoing else "incoming",
            author_id=str(author) if author else None,
        )

    def chat(self, row, messages) -> RemoteChat:
        participant = next(
            (item for item in row.get("users", []) if str(item.get("id")) != str(self.account_id)),
            {},
        )
        context = (row.get("context") or {}).get("value") or {}
        return RemoteChat(
            id=str(row["id"]),
            participant_id=str(participant["id"]) if participant.get("id") else None,
            participant_name=(participant.get("name") or "Собеседник Авито")[:255],
            item_id=str(context["id"]) if context.get("id") else None,
            item_title=(context.get("title") or "")[:255],
            messages=messages,
        )
