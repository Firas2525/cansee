from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from ..formatting import account_text, back_menu
from ..helpers import account_id, answer_text
from ..middlewares import friendly_error
from ..relay import relay

router = Router(name="account")


@router.message(Command("balance"))
@router.callback_query(F.data == "menu:balance")
async def cmd_balance(target: Message | CallbackQuery) -> None:
    bot_account_id = account_id(target.from_user.id)
    await answer_text(target, "⏳ جارٍ قراءة الأرصدة...")
    try:
        # إنشاء حساب محلي بصفر رصيد إذا لم يكن موجوداً (idempotent)
        await relay.create_account(bot_account_id)
        account = await relay.get_account(bot_account_id)
        await answer_text(target, account_text(account), parse_mode="HTML", reply_markup=back_menu())
    except Exception as exc:
        await answer_text(target, friendly_error(exc), parse_mode="HTML", reply_markup=back_menu())
