"""Authenticated polling and a durable, deliberately conservative outbox."""

import asyncio
import datetime as dt
import logging
import time

from sqlalchemy import select

from app.core.config import settings
from app.modules.avito.models import AvitoChat, AvitoMessage, AvitoProfile
from app.modules.avito.provider import AvitoAPI, ProviderRejected, ProviderUnavailable
from app.modules.avito.service import ingest_chat, utc

logger = logging.getLogger(__name__)


async def pull_profile(session, profile, *, provider_factory=AvitoAPI):
    provider = provider_factory(profile.account_id, profile.encrypted_credentials)
    prior_sync = utc(profile.synced_at) if profile.synced_at else None
    poll_started = dt.datetime.now(dt.UTC)
    stored = dict(
        (
            await session.execute(
                select(AvitoChat.external_id, AvitoChat.remote_last_id).where(
                    AvitoChat.profile_id == profile.id,
                )
            )
        ).all()
    )
    requests_left = 30
    finished = False
    for offset in range(profile.poll_offset or 0, 1001, 25):
        profile.poll_offset = offset
        if not requests_left:
            break
        requests_left -= 1
        chats = await provider.chats(limit=25, offset=offset)
        for row in chats:
            remote_id = str(row["id"])
            last = row.get("last_message") or {}
            last_id = str(last["id"]) if last.get("id") else None
            previous = stored.get(remote_id)
            if last_id and last_id == previous:
                continue
            if not requests_left:
                break
            messages = []
            scan_complete = False
            for message_offset in range(0, 1001, 50):
                if not requests_left:
                    break
                requests_left -= 1
                batch = await provider.messages(remote_id, offset=message_offset)
                messages.extend(batch)
                if (
                    len(batch) < 50
                    or any(item.id == previous for item in batch)
                    or (not previous and message_offset >= 50)
                ):
                    scan_complete = True
                    break
            else:
                scan_complete = True  # Avito does not allow larger offsets.
            chat = await ingest_chat(
                session, profile, provider.chat(row, messages), fresh_after=prior_sync
            )
            if not scan_complete:
                break
            chat.remote_last_id = last_id
        else:
            if len(chats) < 25:
                finished = True
                break
            profile.poll_offset = offset + 25
            continue
        # The request budget ran out partway through this page. Revisit it
        # next time, skipping the chats whose last IDs are already stored.
        break
    if finished or profile.poll_offset > 1000:
        profile.poll_offset = 0
    if finished or profile.synced_at is None:
        profile.synced_at = poll_started
    profile.sync_error = False


async def pull_history(session, profile, data, *, provider_factory=AvitoAPI):
    provider = provider_factory(profile.account_id, profile.encrypted_credentials)
    chat_page_size = min(10, 1001 - data.chat_offset)
    chats = await provider.chats(limit=chat_page_size, offset=data.chat_offset)
    requests_left, imported = 12, 0
    truncated = False
    for index, row in enumerate(chats):
        chat_offset = data.chat_offset + index
        first_message = data.message_offset if not index else 0
        remote_id = str(row["id"])
        for message_offset in range(first_message, 1001, 50):
            if not requests_left:
                return {
                    "messages": imported,
                    "truncated": truncated,
                    "next": {"chat_offset": chat_offset, "message_offset": message_offset},
                }
            requests_left -= 1
            batch = await provider.messages(remote_id, offset=message_offset)
            selected = [item for item in batch if data.start <= item.at < data.end]
            if selected:
                await ingest_chat(session, profile, provider.chat(row, selected))
                imported += len(selected)
            if len(batch) < 50 or min(item.at for item in batch) < data.start:
                break
        else:
            truncated = True
    next_chat = data.chat_offset + len(chats)
    has_next = len(chats) == chat_page_size and next_chat <= 1000
    return {
        "messages": imported,
        "truncated": truncated or (next_chat > 1000),
        "next": {"chat_offset": next_chat, "message_offset": 0} if has_next else None,
    }


class AvitoWorker:
    def __init__(self, sessions, provider_factory=AvitoAPI):
        self.sessions = sessions
        self.provider_factory = provider_factory

    async def deliver_once(self) -> bool:
        now = dt.datetime.now(dt.UTC)
        async with self.sessions.begin() as session:
            candidate = (
                await session.execute(
                    select(AvitoMessage.id, AvitoChat.id, AvitoChat.profile_id)
                    .join(AvitoChat, AvitoChat.id == AvitoMessage.chat_id)
                    .join(AvitoProfile, AvitoProfile.id == AvitoChat.profile_id)
                    .where(AvitoMessage.status == "queued", AvitoProfile.connected.is_(True))
                    .order_by(AvitoMessage.id)
                    .limit(1)
                )
            ).one_or_none()
            if candidate is None:
                return False
            message_id, chat_id, profile_id = candidate
            message = await session.scalar(
                select(AvitoMessage)
                .where(
                    AvitoMessage.id == message_id,
                    AvitoMessage.status == "queued",
                )
                .with_for_update(skip_locked=True)
            )
            if message is None:
                return False
            # A crash after this commit is an uncertain delivery, never a new attempt.
            message.status, message.attempt_at = "sending", now

        async with self.sessions.begin() as session:
            profile = await session.scalar(
                select(AvitoProfile).where(AvitoProfile.id == profile_id).with_for_update()
            )
            chat = await session.scalar(
                select(AvitoChat).where(AvitoChat.id == chat_id).with_for_update()
            )
            message = await session.scalar(
                select(AvitoMessage).where(AvitoMessage.id == message_id).with_for_update()
            )
            if not profile or not chat or not message or message.status != "sending":
                return True
            if message.origin == "bot" and (
                chat.status != "bot"
                or not profile.bot_enabled
                or (profile.bot_since and utc(message.sent_at) < utc(profile.bot_since))
                or (chat.bot_resumed_at and utc(message.sent_at) <= utc(chat.bot_resumed_at))
            ):
                message.status = "cancelled"
                return True
            if not profile.connected or not profile.encrypted_credentials:
                message.status = "failed"
                return True
            provider = self.provider_factory(profile.account_id, profile.encrypted_credentials)
            try:
                external_id = await provider.send(chat.external_id, message.text)
            except ProviderRejected:
                message.status = "failed"
            except ProviderUnavailable:
                message.status = "uncertain"
            else:
                message.external_id = external_id
                message.status = "sent"
        return True

    async def poll(self):
        async with self.sessions() as session:
            profiles = (
                await session.scalars(
                    select(AvitoProfile.id).where(
                        AvitoProfile.connected.is_(True),
                        AvitoProfile.demo.is_(False),
                    )
                )
            ).all()
        for profile_id in profiles:
            try:
                async with self.sessions.begin() as session:
                    profile = await session.scalar(
                        select(AvitoProfile)
                        .where(
                            AvitoProfile.id == profile_id,
                            AvitoProfile.connected.is_(True),
                        )
                        .with_for_update(skip_locked=True)
                    )
                    if profile is not None:
                        await pull_profile(session, profile, provider_factory=self.provider_factory)
            except (ProviderUnavailable, ProviderRejected, KeyError, TypeError, ValueError):
                async with self.sessions.begin() as session:
                    profile = await session.get(AvitoProfile, profile_id)
                    if profile is not None:
                        profile.sync_error = True

    async def reconcile_expired(self):
        from sqlalchemy import update

        async with self.sessions.begin() as session:
            await session.execute(
                update(AvitoMessage)
                .where(
                    AvitoMessage.status == "sending",
                    AvitoMessage.attempt_at < dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1),
                )
                .values(status="uncertain")
            )

    async def run(self):
        next_poll = 0.0
        while True:
            try:
                if time.monotonic() >= next_poll:
                    await self.reconcile_expired()
                    await self.poll()
                    next_poll = time.monotonic() + settings.AVITO_POLL_INTERVAL_SECONDS
                for _ in range(8):
                    if not await self.deliver_once():
                        break
            except Exception:
                logger.warning("Не удалось выполнить обработку очереди Авито")
            await asyncio.sleep(2)
