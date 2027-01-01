from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from ..formatting import account_text, back_menu, code, esc
from ..helpers import account_id, answer_text
from ..middlewares import friendly_error
from ..relay import relay
from ..storage import db

router = Router(name="account")


@router.message(Command("balance"))
@router.callback_query(F.data == "menu:balance")
async def cmd_balance(target: Message | CallbackQuery, is_admin: bool) -> None:
    bot_account_id = account_id(target.from_user.id)
    await answer_text(target, "⏳ جارٍ قراءة الأرصدة...")
    try:
        # إنشاء حساب محلي بصفر رصيد إذا لم يكن موجوداً (idempotent)
        await relay.create_account(bot_account_id)
        account = await relay.get_account(bot_account_id)
        await answer_text(target, account_text(account), parse_mode="HTML", reply_markup=back_menu(is_admin))
    except Exception as exc:
        await answer_text(target, friendly_error(exc), parse_mode="HTML", reply_markup=back_menu(is_admin))


@router.message(Command("signin"))
async def cmd_signin(message: Message, is_admin: bool) -> None:
    if not is_admin:
        await message.answer("🔒 هذا الأمر متاح للمدير فقط.")
        return
    await message.answer("⏳ جارٍ تسجيل دخول الوكيل في iChancy...")
    try:
        await relay.signin()
        await message.answer(
            "✅ تم تسجيل الدخول بنجاح.\n"
            f"حالة التوكن: {esc(relay.token_status)}\n"
            "التوكن محفوظ في ذاكرة العملية فقط ولا يُكتب في السجلات.",
            parse_mode="HTML",
            reply_markup=back_menu(is_admin),
        )
    except Exception as exc:
        await message.answer(friendly_error(exc), parse_mode="HTML", reply_markup=back_menu(is_admin))


@router.message(Command("egress"))
async def cmd_egress(message: Message, is_admin: bool) -> None:
    if not is_admin:
        await message.answer("🔒 هذا الأمر متاح للمدير فقط.")
        return
    try:
        data = await relay.egress()
        country = str(data.get("country", "؟"))
        await message.answer(
            f"📡 عنوان خروج الوسيط: {code(data.get('ip', '؟'))}\n"
            f"الدولة: {'✅ CA (كندا)' if country.upper() == 'CA' else '⚠️ ' + esc(country)}",
            parse_mode="HTML",
            reply_markup=back_menu(is_admin),
        )
    except Exception as exc:
        await message.answer(friendly_error(exc), parse_mode="HTML", reply_markup=back_menu(is_admin))
