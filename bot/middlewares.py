from __future__ import annotations

import logging
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from .config import settings
from .storage import db

log = logging.getLogger(__name__)


class AccessMiddleware(BaseMiddleware):
    """تسجيل المستخدم ووضع الصيانة العام فقط؛ لا توجد أي صلاحيات أو مالك داخل البوت."""

    async def __call__(self, handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        user = getattr(event, "from_user", None)
        if user is None:
            return await handler(event, data)

        await db.ensure_user(user.id, user.username, user.first_name)

        text = event.text if isinstance(event, Message) else ""
        always_allowed = text.startswith(("/start", "/help")) or (
            isinstance(event, CallbackQuery) and (event.data or "").startswith("menu:help")
        )
        if settings.maintenance and not always_allowed:
            if isinstance(event, CallbackQuery):
                await event.answer("البوت في وضع الصيانة حالياً ⛔", show_alert=True)
            else:
                await event.answer("⛔ البوت في وضع الصيانة حالياً، عُد لاحقاً.")
            return None

        return await handler(event, data)


def friendly_error(exc: Exception) -> str:
    from .relay import RelayError

    if isinstance(exc, RelayError):
        log.warning("User action failed (kind=%s, status=%s)", exc.kind, exc.status)
        if exc.kind in {"timeout", "pending", "upstream"}:
            return "⚠️ لم نتمكن من تأكيد العملية. لا تكررها الآن؛ تحقق من سجل العمليات أو تواصل مع الدعم."
        if exc.kind == "insufficient":
            return "⚠️ تعذر إتمام العملية بسبب الرصيد أو لوجود عملية قيد التنفيذ. تحقق من رصيدك وسجل العمليات."
        return "⚠️ تعذر إتمام الطلب حالياً. يرجى المحاولة لاحقاً أو التواصل مع الدعم."
    log.exception("Unexpected user action failure")
    return "⚠️ تعذر إتمام الطلب حالياً. يرجى المحاولة لاحقاً أو التواصل مع الدعم."
