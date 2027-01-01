from __future__ import annotations

import sqlite3
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.types import Chat, Message, Update, User

from bot.main import build_dispatcher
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
        from bot.config import settings

        settings.admin_ids.clear()
        self.session = MockTelegramSession()
        self.bot = Bot(token="123456:TESTTOKEN", session=self.session)  # type: ignore[arg-type]
        self.dp: Dispatcher = await build_dispatcher()

    async def asyncTearDown(self) -> None:
        from bot.relay import relay

        await relay.close()
        await self.dp.storage.close()
        await self.bot.session.close()
        db._conn.close()
        self.tmp.cleanup()

    async def test_start_and_help(self) -> None:
        await self.dp.feed_update(self.bot, make_update("/start"))
        self.assertTrue(self.session.calls)
        method, payload = self.session.calls[-1]
        self.assertEqual(method, "SendMessage")
        self.assertIn("iChancy", payload["text"])
        self.assertIn("inline_keyboard", payload["reply_markup"])
        texts = [b["text"] for row in payload["reply_markup"]["inline_keyboard"] for b in row]
        self.assertIn("💰 الرصيد", texts)
        self.assertIn("⚙️ لوحة الإدارة", texts)  # أول مستخدم يصبح مالكاً

        self.session.calls.clear()
        await self.dp.feed_update(self.bot, make_update("/help"))
        self.assertIn("/register", self.session.calls[-1][1]["text"])

    async def test_balance_without_relay_key(self) -> None:
        from bot.config import settings
        from bot.relay import relay

        old_key = relay._relay_key
        relay.configure(relay_key="")
        try:
            await self.dp.feed_update(self.bot, make_update("/start"))  # لإنشاء المستخدم
            self.session.calls.clear()
            await self.dp.feed_update(self.bot, make_update("/balance"))
            text = self.session.calls[-1][1]["text"]
            self.assertIn("RELAY_KEY", text)
        finally:
            relay.configure(relay_key=old_key)
            settings.relay_key = old_key


if __name__ == "__main__":
    unittest.main()
