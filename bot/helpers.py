from __future__ import annotations

import uuid

from aiogram.types import CallbackQuery, Message


def account_id(telegram_id: int) -> str:
    return f"telegram:{telegram_id}"


def operation_id(telegram_id: int, kind: str) -> str:
    return f"tg-{telegram_id}-{kind}-{uuid.uuid4().hex[:12]}"


async def answer_text(target: Message | CallbackQuery, text: str, **kwargs) -> Message:
    if isinstance(target, CallbackQuery):
        message = target.message
        if message is None:
            await target.answer(text[:200], show_alert=True)
            raise RuntimeError("no message")
        try:
            return await message.edit_text(text, **kwargs)
        except Exception:
            return await message.answer(text, **kwargs)
    return await target.answer(text, **kwargs)
