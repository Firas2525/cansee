from __future__ import annotations

import asyncio
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from bot.formatting import account_text, fmt_amount, help_text, parse_amount, welcome_text
from bot.relay import RelayClient, RelayError, _upstream_ok
from bot.storage import Database


class FakeResponse:
    def __init__(self, status: int, payload: dict | list | str, headers: dict[str, str] | None = None):
        self.status = status
        self._text = payload if isinstance(payload, str) else json.dumps(payload)
        self.headers = headers or {}

    async def text(self) -> str:
        return self._text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None


class FakeSession:
    def __init__(self, responses: list[FakeResponse]):
        self.responses = list(responses)
        self.calls: list[dict] = []
        self.closed = False

    def request(self, method, url, *, json=None, headers=None):
        self.calls.append({"method": method, "url": url, "json": json, "headers": headers or {}})
        return self.responses.pop(0)

    def post(self, url, *, json=None, headers=None):
        return self.request("POST", url, json=json, headers=headers)

    @property
    def closed(self):
        return self._closed

    @closed.setter
    def closed(self, value):
        self._closed = value


class RelayTests(unittest.IsolatedAsyncioTestCase):
    def make_client(self, responses: list[FakeResponse]) -> tuple[RelayClient, FakeSession]:
        session = FakeSession(responses)
        client = RelayClient(session=session)  # type: ignore[arg-type]
        client.configure(relay_key="TEST_RELAY_KEY", agent_username="agent", agent_password="secret")
        return client, session

    def test_upstream_success_rules(self):
        path = "/api/deposit-to-player"
        self.assertTrue(_upstream_ok(path, {"status": True, "result": {"balance": 1}}))
        self.assertTrue(_upstream_ok(path, {"status": True, "result": 1}))
        self.assertFalse(_upstream_ok(path, {"status": True, "result": False}))
        self.assertFalse(_upstream_ok(path, {"status": True, "result": []}))
        self.assertFalse(_upstream_ok(path, {"status": True, "result": {}, "notification": [{"status": "error", "content": "bad"}]}))
        self.assertTrue(_upstream_ok("/api/account", {"accountId": "telegram:1", "botBalance": "0"}))

    async def test_health_and_egress(self):
        client, session = self.make_client([
            FakeResponse(200, {"status": "ok", "region": "yul1", "ledger": {"mongoConfigured": True}}),
            FakeResponse(200, {"ip": "16.52.32.46", "country": "CA"}),
        ])
        health = await client.health()
        egress = await client.egress()
        self.assertEqual(health["region"], "yul1")
        self.assertEqual(egress["country"], "CA")
        self.assertEqual(session.calls[1]["headers"]["X-Relay-Key"], "TEST_RELAY_KEY")
        # /api/health عام ولا يتطلب مفتاحاً
        anon, anon_session = self.make_client([FakeResponse(200, {"status": "ok"})])
        anon.configure(relay_key="")
        await anon.health()
        self.assertEqual(anon_session.calls[0]["url"], "https://youchancy.vercel.app/api/health")

    async def test_signin_and_deposit_headers_body(self):
        client, session = self.make_client([
            FakeResponse(200, {"status": True, "result": {"accessToken": "tok123", "refreshToken": "ref123"}}),
            FakeResponse(200, {"status": True, "result": {"balance": 50000}}),
            FakeResponse(200, {"accountId": "telegram:42", "botBalance": "30000", "ichancyBalance": "50000"}),
        ])
        await client.signin()
        result = await client.deposit_to_player(
            amount=20000,
            player_id="98765",
            comment="tg-42-deposit-abc",
            bot_account_id="telegram:42",
        )
        self.assertEqual(result["result"]["balance"], 50000)
        headers = session.calls[1]["headers"]
        body = session.calls[1]["json"]
        self.assertEqual(headers["Authorization"], "Bearer tok123")
        self.assertEqual(headers["X-Bot-Account-Id"], "telegram:42")
        self.assertEqual(headers["Idempotency-Key"], "tg-42-deposit-abc")
        self.assertEqual(body, {
            "amount": 20000,
            "comment": "tg-42-deposit-abc",
            "playerId": "98765",
            "currencyCode": "NPS",
            "currency": "NPS",
            "moneyStatus": 5,
        })
        account = await client.get_account("telegram:42")
        self.assertEqual(account["botBalance"], "30000")

    async def test_withdraw_negative_amount(self):
        client, session = self.make_client([
            FakeResponse(200, {"status": True, "result": {"accessToken": "tok"}}),
            FakeResponse(200, {"status": True, "result": [{"balance": 100}]}),
        ])
        await client.signin()
        await client.withdraw_from_player(
            amount=20000, player_id="98765", comment="tg-42-withdraw-1", bot_account_id="telegram:42"
        )
        self.assertEqual(session.calls[1]["json"]["amount"], -20000)

    async def test_register_player_parent_id(self):
        client, session = self.make_client([
            FakeResponse(200, {"status": True, "result": {"accessToken": "tok"}}),
            FakeResponse(200, {"status": True, "result": 1}),
        ])
        await client.signin()
        result = await client.register_player(
            login="ic42_abc123", email="ic42_abc123@players.ichancy.bot",
            password="Pass123!", bot_account_id="telegram:42"
        )
        self.assertEqual(result["result"], 1)
        player = session.calls[1]["json"]["player"]
        self.assertEqual(player["parentId"], 2930767)
        self.assertEqual(player["botAccountId"], "telegram:42")
        self.assertEqual(session.calls[1]["headers"]["Authorization"], "Bearer tok")

    async def test_error_classification_no_retry_financial(self):
        client, session = self.make_client([
            FakeResponse(200, {"status": True, "result": {"accessToken": "tok"}}),
            FakeResponse(503, {"error": "reconciliation required", "operationId": "tg-1-deposit-x"}),
        ])
        await client.signin()
        with self.assertRaises(RelayError) as ctx:
            await client.deposit_to_player(amount=100, player_id="1", comment="tg-1-deposit-x", bot_account_id="telegram:1")
        self.assertEqual(ctx.exception.kind, "pending")
        self.assertEqual(ctx.exception.operation_id, "tg-1-deposit-x")
        self.assertEqual(len(session.calls), 2)  # لا توجد إعادة إرسال

    async def test_upstream_rejected_despite_http_200(self):
        client, session = self.make_client([
            FakeResponse(200, {"status": True, "result": {"accessToken": "tok"}}),
            FakeResponse(200, {"status": True, "result": False, "notification": [{"status": "error", "content": "Wrong arguments"}]}, {"X-Upstream-Status": "422"}),
        ])
        await client.signin()
        with self.assertRaises(RelayError) as ctx:
            await client.deposit_to_player(amount=100, player_id="1", comment="c1", bot_account_id="telegram:1")
        self.assertEqual(ctx.exception.upstream_status, 422)
        self.assertIn("Wrong arguments", ctx.exception.details)

    async def test_signin_auto_retry_on_401_once(self):
        client, session = self.make_client([
            FakeResponse(200, {"status": True, "result": {"accessToken": "old"}}),
            FakeResponse(401, {"status": True, "result": "ex"}, {"X-Upstream-Status": "401"}),
            FakeResponse(200, {"status": True, "result": {"accessToken": "new"}}),
            FakeResponse(200, {"status": True, "result": {"balance": 1}}),
        ])
        await client.signin()
        await client.deposit_to_player(amount=10, player_id="1", comment="c2", bot_account_id="telegram:1")
        self.assertEqual(session.calls[2]["headers"]["X-Relay-Key"], "TEST_RELAY_KEY")
        self.assertEqual(session.calls[3]["headers"]["Authorization"], "Bearer new")


class FormatAndStorageTests(unittest.IsolatedAsyncioTestCase):
    def test_customer_text_hides_internal_configuration(self):
        messages = (
            welcome_text("Tester"),
            help_text(),
            account_text({
                "accountId": "telegram:42",
                "botBalance": "30000",
                "ichancyBalance": "50000",
            }),
        )
        for text in messages:
            self.assertNotIn("NPS", text)
            self.assertNotIn("2930767", text)
            self.assertNotIn("telegram:42", text)
            self.assertNotIn("botBalance", text)
            self.assertNotIn("ichancyBalance", text)

    def test_amount_parsing(self):
        self.assertEqual(parse_amount("20,000"), 20000.0)
        self.assertEqual(parse_amount("150.5 NPS"), 150.5)
        self.assertEqual(fmt_amount(20000), "20,000")
        with self.assertRaises(ValueError):
            parse_amount("-5")
        with self.assertRaises(ValueError):
            parse_amount("abc")

    async def test_storage(self):
        with TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "test.db")
            await db.init()
            user = await db.ensure_user(42, "alice", "Alice")
            self.assertEqual(user["telegram_id"], 42)
            await db.add_player(42, player_id="777", login="ic42", email="a@b.com")
            players = await db.list_players(42)
            self.assertEqual(len(players), 1)
            await db.add_operation("op-1", 42, "telegram:42", "deposit", 100, "777")
            self.assertEqual((await db.get_operation_local("op-1"))["status"], "pending")
            await db.update_operation("op-1", "completed", relay_status=200)
            self.assertEqual((await db.get_operation_local("op-1"))["status"], "completed")
            await db.close()


if __name__ == "__main__":
    unittest.main()
