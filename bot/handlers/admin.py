from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from ..config import settings
from ..formatting import admin_keyboard, back_menu, code, esc
from ..helpers import answer_text, delete_secret_message
from ..middlewares import friendly_error
from ..relay import relay
from ..states import AdminStates
from ..storage import db

log = logging.getLogger(__name__)
router = Router(name="admin")


async def require_admin(target: Message | CallbackQuery, is_admin: bool) -> bool:
    if not is_admin:
        if isinstance(target, CallbackQuery):
            await target.answer("🔒 للمدير فقط", show_alert=True)
        else:
            await target.answer("🔒 هذا الأمر متاح للمدير فقط.")
        return False
    return True


@router.message(Command("admin"))
@router.callback_query(F.data == "menu:admin")
async def cmd_admin(target: Message | CallbackQuery, is_admin: bool) -> None:
    if not await require_admin(target, is_admin):
        return
    secrets = relay.creds_status()
    text = (
        "⚙️ <b>لوحة الإدارة</b>\n\n"
        f"• المستخدمون: {await db.count_users()} • اللاعبون: {await db.count_players()} • العمليات: {await db.count_operations()}\n"
        f"• RELAY_KEY: {'✅' if secrets['RELAY_KEY'] else '❌'} • "
        f"بيانات الوكيل: {'✅' if secrets['AGENT_USERNAME'] and secrets['AGENT_PASSWORD'] else '❌'}\n"
        f"• التوكن: {esc(relay.token_status)}\n"
        f"• الصيانة: {'⛔ مفعّلة' if await db.maintenance_enabled() else '✅ متاحة'}\n"
        f"• وضع التشغيل: {code(settings.mode)}\n\n"
        "ℹ️ الأسرار المُدخلة عبر البوت تُحفظ في ذاكرة العملية فقط؛ "
        "للاستمرار بعد إعادة التشغيل اضبطها في Environment Variables على Render."
    )
    await answer_text(target, text, parse_mode="HTML", reply_markup=admin_keyboard())


@router.message(Command("setkey"))
async def cmd_setkey(message: Message, is_admin: bool, bot: Bot) -> None:
    if not await require_admin(message, is_admin):
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("الاستخدام: <code>/setkey &lt;RELAY_KEY&gt;</code>", parse_mode="HTML")
        return
    await delete_secret_message(bot, message)
    relay.configure(relay_key=parts[1].strip())
    await message.answer("✅ تم ضبط RELAY_KEY في ذاكرة العملية (حُذفت رسالتك).")


@router.callback_query(F.data == "admin:setkey")
async def cb_setkey(callback: CallbackQuery, state: FSMContext, is_admin: bool) -> None:
    if not await require_admin(callback, is_admin):
        return
    await state.set_state(AdminStates.relay_key)
    await answer_text(callback, "🗝 أرسل قيمة <code>RELAY_KEY</code> (ستُحذف رسالتك فوراً):", parse_mode="HTML")
    await callback.answer()


@router.message(StateFilter(AdminStates.relay_key))
async def save_relay_key(message: Message, state: FSMContext, bot: Bot, is_admin: bool) -> None:
    await state.clear()
    if not is_admin:
        await message.answer("🔒 للمدير فقط.")
        return
    value = (message.text or "").strip()
    await delete_secret_message(bot, message)
    if not value:
        await message.answer("❌ قيمة فارغة.")
        return
    relay.configure(relay_key=value)
    await message.answer("✅ تم ضبط RELAY_KEY في ذاكرة العملية.")


@router.message(Command("setagent"))
async def cmd_setagent(message: Message, state: FSMContext, is_admin: bool, bot: Bot) -> None:
    if not await require_admin(message, is_admin):
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 3:
        await message.answer("الاستخدام: <code>/setagent &lt;username&gt; &lt;password&gt;</code>", parse_mode="HTML")
        return
    await delete_secret_message(bot, message)
    relay.configure(agent_username=parts[1], agent_password=parts[2])
    relay.clear_tokens()
    await message.answer("✅ تم ضبط بيانات الوكيل. نفّذ /signin لتجديد التوكن.")


@router.callback_query(F.data == "admin:setagent")
async def cb_setagent(callback: CallbackQuery, state: FSMContext, is_admin: bool) -> None:
    if not await require_admin(callback, is_admin):
        return
    await state.set_state(AdminStates.agent_username)
    await answer_text(callback, "👤 أرسل <b>اسم مستخدم الوكيل</b> (ستُحذف الرسالة):", parse_mode="HTML")
    await callback.answer()


@router.message(StateFilter(AdminStates.agent_username))
async def save_agent_username(message: Message, state: FSMContext, bot: Bot) -> None:
    username = (message.text or "").strip()
    await delete_secret_message(bot, message)
    await state.set_state(AdminStates.agent_password)
    await state.update_data(agent_username=username)
    await message.answer("🔑 أرسل <b>كلمة مرور الوكيل</b> (ستُحذف الرسالة):", parse_mode="HTML")


@router.message(StateFilter(AdminStates.agent_password))
async def save_agent_password(message: Message, state: FSMContext, bot: Bot) -> None:
    password = (message.text or "").strip()
    await delete_secret_message(bot, message)
    data = await state.get_data()
    await state.clear()
    relay.configure(agent_username=data.get("agent_username", ""), agent_password=password)
    relay.clear_tokens()
    await message.answer("✅ تم ضبط بيانات الوكيل. نفّذ /signin لتجديد التوكن.")


@router.callback_query(F.data == "admin:signin")
async def cb_signin(callback: CallbackQuery, is_admin: bool) -> None:
    if not await require_admin(callback, is_admin):
        return
    await callback.answer()
    await answer_text(callback, "⏳ جارٍ تسجيل الدخول...")
    try:
        await relay.signin()
        await answer_text(callback, f"✅ تم تسجيل الدخول • {esc(relay.token_status)}", parse_mode="HTML", reply_markup=admin_keyboard())
    except Exception as exc:
        await answer_text(callback, friendly_error(exc), parse_mode="HTML", reply_markup=admin_keyboard())


@router.callback_query(F.data == "admin:maintenance")
async def cb_maintenance(callback: CallbackQuery, is_admin: bool) -> None:
    if not await require_admin(callback, is_admin):
        return
    current = await db.maintenance_enabled()
    await db.set_setting("maintenance", "0" if current else "1")
    await answer_text(
        callback,
        f"{'✅ تم إيقاف وضع الصيانة' if current else '⛔ تم تفعيل وضع الصيانة'}",
        reply_markup=admin_keyboard(),
    )
    await callback.answer()


@router.callback_query(F.data == "admin:admins")
async def cb_admins(callback: CallbackQuery, is_admin: bool) -> None:
    if not await require_admin(callback, is_admin):
        return
    admins = await db.list_admins()
    lines = ["👥 <b>قائمة المدراء</b>\n"]
    for a in admins:
        tag = "👑" if a["is_owner"] else "🛡"
        lines.append(f"• {tag} {code(a['telegram_id'])} {('@' + esc(a['username'])) if a['username'] else ''}")
    lines.append("\nإضافة/إزالة مدير: <code>/setadmin &lt;telegram_id&gt;</code>")
    await answer_text(callback, "\n".join(lines), parse_mode="HTML", reply_markup=admin_keyboard())
    await callback.answer()


@router.message(Command("setadmin"))
async def cmd_setadmin(message: Message, is_admin: bool) -> None:
    if not await require_admin(message, is_admin):
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("الاستخدام: <code>/setadmin &lt;telegram_id&gt;</code>", parse_mode="HTML")
        return
    target_id = int(parts[1])
    current = await db.is_admin(target_id)
    await db.set_admin(target_id, not current)
    await message.answer(f"✅ {'تم منح' if not current else 'تم سحب'} صلاحية الإدارة لـ {code(target_id)}.", parse_mode="HTML")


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
