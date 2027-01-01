from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from ..config import settings
from ..formatting import admin_keyboard, back_menu, code, esc
from ..helpers import answer_text
from ..middlewares import friendly_error
from ..relay import relay
from ..storage import db

log = logging.getLogger(__name__)
router = Router(name="admin")


async def require_admin(target: Message | CallbackQuery, is_admin: bool) -> bool:
    if not is_admin:
        if isinstance(target, CallbackQuery):
            await target.answer("🔒 للمدير فقط", show_alert=True)
        else:
            await target.answer("🔒 هذا الأمر متاح للمديرين المحددين في ADMIN_IDS فقط.")
        return False
    return True


@router.message(Command("admin"))
@router.callback_query(F.data == "menu:admin")
async def cmd_admin(target: Message | CallbackQuery, is_admin: bool) -> None:
    if not await require_admin(target, is_admin):
        return
    secrets = relay.creds_status()
    text = (
        "⚙️ <b>لوحة الإدارة (للقراءة والتشغيل)</b>\n\n"
        f"• المستخدمون: {await db.count_users()} • اللاعبون: {await db.count_players()} • العمليات: {await db.count_operations()}\n"
        f"• RELAY_KEY: {'✅ مضبوط من البيئة' if secrets['RELAY_KEY'] else '❌ غير مضبوط'}\n"
        f"• بيانات الوكيل: {'✅ مضبوطة من البيئة' if secrets['AGENT_USERNAME'] and secrets['AGENT_PASSWORD'] else '❌ غير مضبوطة'}\n"
        f"• التوكن: {esc(relay.token_status)}\n"
        f"• الصيانة: {'⛔ مفعّلة' if settings.maintenance else '✅ متاحة'} • "
        f"المدراء فقط: {'🔒 نعم' if settings.admins_only else '🔓 لا'}\n"
        f"• وضع التشغيل: {code(settings.mode)}\n\n"
        "🔒 الأسرار والصلاحيات تُضبط حصراً في Environment Variables على الخادم، ولا يمكن تغييرها من البوت."
    )
    await answer_text(target, text, parse_mode="HTML", reply_markup=admin_keyboard())


@router.callback_query(F.data == "admin:signin")
async def cb_signin(callback: CallbackQuery, is_admin: bool) -> None:
    if not await require_admin(callback, is_admin):
        return
    await callback.answer()
    await answer_text(callback, "⏳ جارٍ تسجيل الدخول...")
    try:
        await relay.signin()
        await answer_text(
            callback,
            f"✅ تم تسجيل الدخول • {esc(relay.token_status)}",
            parse_mode="HTML",
            reply_markup=admin_keyboard(),
        )
    except Exception as exc:
        await answer_text(callback, friendly_error(exc), parse_mode="HTML", reply_markup=admin_keyboard())


@router.callback_query(F.data == "admin:webhook")
@router.message(Command("setwebhook"))
async def cmd_setwebhook(target: Message | CallbackQuery, bot: Bot, is_admin: bool) -> None:
    if not await require_admin(target, is_admin):
        return
    if settings.mode != "webhook":
        await answer_text(target, "ℹ️ البوت يعمل بوضع Polling؛ Webhook غير مطلوب محلياً.", reply_markup=admin_keyboard())
        return
    from ..main import install_webhook

    try:
        url = await install_webhook(bot)
        await answer_text(target, f"✅ تم تحديث Webhook:\n{code(url)}", parse_mode="HTML", reply_markup=admin_keyboard())
    except Exception as exc:
        await answer_text(target, friendly_error(exc), parse_mode="HTML", reply_markup=admin_keyboard())
