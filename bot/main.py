from __future__ import annotations

import asyncio
import logging
import sys
from typing import Any

from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.webhook.aiohttp_server import SimpleRequestHandler

from .config import RELAY_BASE_URL, settings
from .handlers import get_routers
from .middlewares import AccessMiddleware
from .relay import relay
from .storage import db


class SecretRedactingFilter(logging.Filter):
    """يمنع تسريب أي مفتاح أو توكن في سجلات الخادم."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        secrets = [
            settings.bot_token,
            settings.relay_key,
            settings.agent_password,
            settings.webhook_secret,
        ]
        for secret in secrets:
            if secret and len(secret) >= 6:
                msg = msg.replace(secret, "[REDACTED]")
        record.msg = msg
        record.args = ()
        return True


def setup_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"))
    handler.addFilter(SecretRedactingFilter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)


async def build_dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    dp.message.outer_middleware(AccessMiddleware())
    dp.callback_query.outer_middleware(AccessMiddleware())
    for router in get_routers():
        # السماح ببناء Dispatcher أكثر من مرة (مثل الاختبارات)
        router._parent_router = None
        dp.include_router(router)
    return dp


async def install_webhook(bot: Bot) -> str:
    base = settings.public_base_url
    if not base:
        raise RuntimeError(
            "PUBLIC_BASE_URL غير مضبوط. على Render يُؤخذ تلقائياً من RENDER_EXTERNAL_URL؛ "
            "اضبطه يدوياً عند التشغيل محلياً بوضع webhook."
        )
    url = f"{base}{settings.webhook_path}"
    await bot.set_webhook(
        url=url,
        secret_token=settings.webhook_secret,
        drop_pending_updates=True,
        allowed_updates=["message", "callback_query"],
    )
    return url


async def on_shutdown(bot: Bot, dp: Dispatcher) -> None:
    # لا يُحذف Webhook عند إغلاق نسخة على Render؛ قد تُغلق نسخة قديمة فتمسح webhook نسخة جديدة.
    # حذف الـ Webhook يحدث فقط عند الانتقال إلى وضع Polling (انظر run_polling).
    await relay.close()
    await dp.storage.close()
    await bot.session.close()
    await db.close()


def register_webhook_route(app: web.Application, bot: Bot, dp: Dispatcher) -> None:
    handler = SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=settings.webhook_secret)
    try:
        # aiogram >= 3.34: register(app, /, path, **kwargs)
        handler.register(app, path=settings.webhook_path)
    except TypeError:
        # aiogram < 3.34: register(app, router, path, **kwargs)
        handler.register(app, app.router, path=settings.webhook_path)


def run_webhook(bot: Bot, dp: Dispatcher) -> None:
    app = web.Application(client_max_size=1024 * 1024)

    async def health(_request: web.Request) -> web.Response:
        return web.json_response({"status": "ok"})

    async def keep_webhook(bot: Bot) -> None:
        """إذا حُذف Webhook لأي سبب خارجي، أعد تثبيته تلقائياً."""
        expected = f"{settings.public_base_url}{settings.webhook_path}"
        while True:
            try:
                await asyncio.sleep(60)
                info = await bot.get_webhook_info()
                if info.url != expected:
                    await install_webhook(bot)
                    logging.getLogger(__name__).warning("Webhook was missing; reinstalled: %s", expected)
            except asyncio.CancelledError:
                raise
            except Exception:
                pass

    async def on_startup(app: web.Application) -> None:
        url = await install_webhook(bot)
        logging.getLogger(__name__).info("Webhook installed: %s", url)
        app["webhook_guard"] = asyncio.create_task(keep_webhook(bot))

    async def on_cleanup(app: web.Application) -> None:
        task = app.get("webhook_guard")
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        await on_shutdown(bot, dp)

    app.router.add_get("/health", health)
    register_webhook_route(app, bot, dp)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    web.run_app(app, host=settings.host, port=settings.port, print=None)


async def run_polling(bot: Bot, dp: Dispatcher) -> None:
    try:
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot, allowed_updates=["message", "callback_query"])
    finally:
        await relay.close()
        await dp.storage.close()
        await db.close()


async def _bootstrap() -> tuple[Bot, Dispatcher]:
    await db.init()
    bot = Bot(token=settings.bot_token)
    dp = await build_dispatcher()
    return bot, dp


async def _run_polling() -> None:
    bot, dp = await _bootstrap()
    await run_polling(bot, dp)


def main() -> None:
    setup_logging()
    log = logging.getLogger(__name__)

    if not settings.bot_token:
        raise RuntimeError("BOT_TOKEN غير مضبوط. أنشئ ملف .env من .env.example وضع التوكن.")

    log.info("Starting bot in %s mode (relay=%s)", settings.mode, RELAY_BASE_URL)
    if settings.mode == "webhook":
        # web.run_app يُنشئ event loop خاصاً به، لذا يجب استدعاؤه من سياق متزامن
        bot, dp = asyncio.run(_bootstrap())
        run_webhook(bot, dp)
    else:
        asyncio.run(_run_polling())


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, SystemExit):
        pass
