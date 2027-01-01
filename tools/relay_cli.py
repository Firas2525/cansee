"""أداة تحكم من الخادم فقط (لا تمر عبر Telegram ولا تُظهر أي هوية مالك).

الاستخدام:
  python -m tools.relay_cli health
  python -m tools.relay_cli egress
  python -m tools.relay_cli signin
  python -m tools.relay_cli balance telegram:123456
  python -m tools.relay_cli operation <operationId> telegram:123456
  python -m tools.relay_cli reconcile <operationId> <deposit|withdraw> <completed|failed> <upstreamStatus> telegram:123456 [reason]
  python -m tools.relay_cli setwebhook https://your-service.onrender.com/webhook
"""

from __future__ import annotations

import asyncio
import json
import sys

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

from aiogram import Bot

from bot.config import settings
from bot.main import setup_logging
from bot.relay import relay


def print_json(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, default=str))


async def run(argv: list[str]) -> int:
    setup_logging()
    if not argv:
        print(__doc__)
        return 1
    cmd, *args = argv
    try:
        if cmd == "health":
            print_json(await relay.health())
        elif cmd == "egress":
            print_json(await relay.egress())
        elif cmd == "signin":
            await relay.signin()
            print_json({"signed_in": True, "token_status": relay.token_status})
        elif cmd == "balance":
            if len(args) != 1:
                raise ValueError("الاستخدام: balance <accountId>")
            print_json(await relay.get_account(args[0]))
        elif cmd == "operation":
            if len(args) != 2:
                raise ValueError("الاستخدام: operation <operationId> <accountId>")
            print_json(await relay.get_operation(args[0], args[1]))
        elif cmd == "reconcile":
            if len(args) < 6:
                raise ValueError("الاستخدام: reconcile <id> <direction> <outcome> <upstreamStatus> <accountId> [reason]")
            op_id, direction, outcome, upstream, account, *rest = args
            if direction not in {"deposit", "withdraw"} or outcome not in {"completed", "failed"}:
                raise ValueError("direction يجب أن يكون deposit أو withdraw، و outcome completed أو failed")
            print_json(
                await relay.reconcile_operation(
                    operation_id=op_id,
                    direction=direction,
                    outcome=outcome,
                    upstream_status=int(upstream),
                    upstream_body='{"status":true,"manualVerification":true}',
                    bot_account_id=account,
                    reason=" ".join(rest) or "manual verification",
                )
            )
        elif cmd == "setwebhook":
            if len(args) != 1:
                raise ValueError("الاستخدام: setwebhook <full_webhook_url>")
            bot = Bot(token=settings.bot_token)
            try:
                await bot.set_webhook(
                    url=args[0],
                    secret_token=settings.webhook_secret,
                    drop_pending_updates=True,
                )
                print_json({"webhook": args[0], "ok": True})
            finally:
                await bot.session.close()
        else:
            print(f"أمر غير معروف: {cmd}")
            print(__doc__)
            return 1
        return 0
    finally:
        await relay.close()


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(run(sys.argv[1:])))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
