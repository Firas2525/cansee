from __future__ import annotations

import sqlite3
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.types import Chat, Message, Update, User

from bot.config import settings
from bot.main import build_dispatcher, register_webhook_route
from bot.relay import relay
from bot.storage import db


class MockTelegramSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, dict]] = []

    async def make_request(self, bot, method, payload=None, timeout=None):
        self.calls.append((method.__class__.__name__, method.model_dump(exclude_none=True)))
        return {"ok": True, "result": True}

    async def stream_content(self, url, headers=None, timeout=None, chunk_size=65536, raise_for_status=True):
        raise NotImplementedError

    async def close(self) -> None:
        pass


def make_update(text: str, user_id: int = 4242) -> Update:
    return Update(
        update_id=1,
        message=Message(
            message_id=1,
            date=datetime.now(timezone.utc),
            chat=Chat(id=user_id, type="private"),
            from_user=User(id=user_id, is_bot=False, first_name="Tester"),
            text=text,
        ),
    )


class HandlerDispatchTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp = TemporaryDirectory()
        db._conn.close()
        db.path = Path(self.tmp.name) / "handlers.db"
        db._conn = sqlite3.connect(str(db.path), check_same_thread=False)
        db._conn.row_factory = sqlite3.Row
        await db.init()
        settings.maintenance = False
        self.session = MockTelegramSession()
        self.bot = Bot(token="123456:TESTTOKEN", session=self.session)  # type: ignore[arg-type]
        self.dp: Dispatcher = await build_dispatcher()

    async def asyncTearDown(self) -> None:
        await relay.close()
        await self.dp.storage.close()
        await self.bot.session.close()
        db._conn.close()
        self.tmp.cleanup()

    async def test_identical_interface_for_every_user(self) -> None:
        await self.dp.feed_update(self.bot, make_update("/start", 4242))
        _, first = self.session.calls[-1]
        self.assertIn("iChancy", first["text"])
        await self.dp.feed_update(self.bot, make_update("/start", 9999))
        _, second = self.session.calls[-1]
        self.assertEqual(first["reply_markup"], second["reply_markup"])
        self.assertEqual(first["text"], second["text"])
        labels = [b["text"] for row in first["reply_markup"]["inline_keyboard"] for b in row]
        self.assertIn("💰 الرصيد", labels)
        self.assertFalse(any("مدير" in t or "إدارة" in t or "مالك" in t for t in labels))

        self.session.calls.clear()
        await self.dp.feed_update(self.bot, make_update("/help"))
        help_text = self.session.calls[-1][1]["text"]
        self.assertIn("/register", help_text)
        self.assertNotIn("مدير", help_text)
        self.assertNotIn("مالك", help_text)

    async def test_no_admin_or_secret_commands_exist(self) -> None:
        commands = [
            "/admin", "/signin", "/egress", "/setwebhook",
            "/setkey TEST", "/setagent user pass", "/setadmin 123",
            "/reconcile op deposit completed 200 telegram:1",
        ]
        for cmd in commands:
            self.session.calls.clear()
            await self.dp.feed_update(self.bot, make_update(cmd))
            self.assertEqual(self.session.calls, [], f"Unexpected reply for {cmd}")

    async def test_maintenance_blocks_everyone(self) -> None:
        settings.maintenance = True
        self.session.calls.clear()
        await self.dp.feed_update(self.bot, make_update("/balance", 4242))
        self.assertIn("الصيانة", self.session.calls[-1][1]["text"])
        self.session.calls.clear()
        await self.dp.feed_update(self.bot, make_update("/start", 4242))
        self.assertIn("iChancy", self.session.calls[-1][1]["text"])

    async def test_operation_is_private(self) -> None:
        await db.add_operation("op-private", 4242, "telegram:4242", "deposit", 100, "777")
        self.session.calls.clear()
        await self.dp.feed_update(self.bot, make_update("/operation op-private", 9999))
        self.assertIn("لم أجد هذه العملية", self.session.calls[-1][1]["text"])

    async def test_webhook_route_registers(self) -> None:
        app = web.Application()
        register_webhook_route(app, self.bot, self.dp)
        routes = [(r.method, r.resource.canonical) for r in app.router.routes()]
        self.assertIn(("POST", settings.webhook_path), routes)

    async def test_balance_without_relay_key(self) -> None:
        old_key = relay._relay_key
        old_settings_key = settings.relay_key
        relay.configure(relay_key="")
        try:
            await self.dp.feed_update(self.bot, make_update("/balance"))
            self.assertIn("RELAY_KEY", self.session.calls[-1][1]["text"])
        finally:
            relay.configure(relay_key=old_key)
            settings.relay_key = old_settings_key


if __name__ == "__main__":
    unittest.main()
